"""Public link submissions (moderated) + admin approve/reject. The public endpoint NEVER starts ingest."""
from __future__ import annotations

import re
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from syntaxis_schemas import ErrorResponse, SubmissionCreate, SubmissionOut

from .db import get_db
from .models import MediaSource, Submission, utcnow
from .security import client_ip, ip_hash, require_admin
from .sources_core import create_url_source

router = APIRouter()
ERR = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse},
       422: {"model": ErrorResponse}, 429: {"model": ErrorResponse}}
PER_IP_HOUR = 5
GLOBAL_DAY = 200
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
_VID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def _bad(msg: str) -> HTTPException:
    return HTTPException(422, {"code": "invalid_url", "message": msg})


def normalize_youtube_url(raw: str) -> str:
    """https youtube.com / m.youtube.com / youtu.be video links only -> https://www.youtube.com/watch?v=<id>."""
    raw = (raw or "").strip()
    if not raw or len(raw) > 300 or _CTRL.search(raw) or " " in raw:
        raise _bad("url must be a single https YouTube link")
    try:
        u = urlsplit(raw)
        port = u.port
    except ValueError:
        raise _bad("malformed url")
    host = (u.hostname or "").lower()
    if u.scheme != "https" or host not in _HOSTS or u.username or u.password or port not in (None, 443):
        raise _bad("only https links to youtube.com, m.youtube.com or youtu.be are accepted")
    parts = [p for p in u.path.split("/") if p]
    vid = None
    if host == "youtu.be":
        vid = parts[0] if len(parts) == 1 else None
    elif u.path == "/watch":
        vid = (parse_qs(u.query).get("v") or [None])[0]
    elif len(parts) == 2 and parts[0] in ("live", "shorts", "embed"):
        vid = parts[1]
    if not vid or not _VID.match(vid):
        raise _bad("link must point to a single YouTube video (no playlists or channels)")
    return f"https://www.youtube.com/watch?v={vid}"


def _out(s: Submission, error: str | None = None) -> SubmissionOut:
    return SubmissionOut(id=s.id, status=s.status, source_id=s.source_id, created_at=s.created_at, error=error)


def _sync(db: Session, s: Submission) -> str | None:
    """processing -> done/failed following the linked source. Returns an error message for failed."""
    if s.status != "processing" or not s.source_id:
        return None
    src = db.get(MediaSource, s.source_id)
    if src and src.status == "ready":
        s.status = "done"
    elif src and src.status == "failed":
        s.status = "failed"
        db.commit()
        return (src.error or "processing failed")[:200]
    db.commit()
    return None


def _rate_limited(msg: str, retry: int) -> HTTPException:
    return HTTPException(429, {"code": "rate_limited", "message": msg}, headers={"Retry-After": str(retry)})


@router.post("/api/v1/submissions", response_model=SubmissionOut, status_code=201, responses=ERR,
             response_model_exclude_none=True)
def create_submission(body: SubmissionCreate, request: Request, db: Session = Depends(get_db)):
    url = normalize_youtube_url(body.url)
    note = _CTRL.sub(" ", body.note or "").strip()[:500] or None
    ih = ip_hash(client_ip(request))
    dup = db.scalars(select(Submission).where(Submission.url == url, Submission.status != "rejected")
                     .order_by(Submission.created_at)).first()
    if dup:  # same link already submitted: no new row, no extra rate-limit cost
        return JSONResponse(status_code=200, content=_out(dup).model_dump(mode="json", exclude_none=True))
    now = utcnow()
    n_ip = db.scalar(select(func.count()).select_from(Submission).where(
        Submission.ip_hash == ih, Submission.created_at > now - timedelta(hours=1)))
    if n_ip >= PER_IP_HOUR:
        raise _rate_limited("too many submissions, try again later", 3600)
    n_all = db.scalar(select(func.count()).select_from(Submission).where(Submission.created_at > now - timedelta(days=1)))
    if n_all >= GLOBAL_DAY:
        raise _rate_limited("daily submission limit reached, try again tomorrow", 3600)
    s = Submission(id="sub_" + secrets.token_urlsafe(9), url=url, note=note, status="pending_review", ip_hash=ih,
                   created_at=now)
    db.add(s)
    db.commit()
    return SubmissionOut(id=s.id, status=s.status)


@router.get("/api/v1/submissions/{sub_id}", response_model=SubmissionOut, responses=ERR, response_model_exclude_none=True)
def get_submission(sub_id: str, db: Session = Depends(get_db)):
    s = db.get(Submission, sub_id)
    if not s:
        raise HTTPException(404, {"code": "submission_not_found", "message": "submission not found"})
    return _out(s, _sync(db, s))


@router.get("/api/v1/submissions", response_model=list[SubmissionOut], responses=ERR,
            dependencies=[Depends(require_admin)])
def list_submissions(status: str | None = None, limit: int = 100, db: Session = Depends(get_db)):
    """Admin: review queue. Includes url/note (extra fields) for moderation; never ip data."""
    q = select(Submission).order_by(Submission.created_at.desc()).limit(max(1, min(limit, 500)))
    if status:
        q = q.where(Submission.status == status)
    return [SubmissionOut(id=s.id, status=s.status, source_id=s.source_id, created_at=s.created_at,
                          url=s.url, note=s.note) for s in db.scalars(q)]


def _admin_get(db: Session, sub_id: str) -> Submission:
    s = db.get(Submission, sub_id)
    if not s:
        raise HTTPException(404, {"code": "submission_not_found", "message": "submission not found"})
    return s


@router.post("/api/v1/submissions/{sub_id}/approve", response_model=SubmissionOut, responses=ERR,
             dependencies=[Depends(require_admin)])
def approve_submission(sub_id: str, db: Session = Depends(get_db)):
    s = _admin_get(db, sub_id)
    if s.status != "pending_review":
        raise HTTPException(409, {"code": "bad_state", "message": f"submission is {s.status}"})
    src = create_url_source(db, s.url, None, None)  # same logic as POST /sources (idempotent per url)
    s.source_id, s.status = src.id, "processing"
    db.commit()
    _sync(db, s)
    return _out(s)


@router.post("/api/v1/submissions/{sub_id}/reject", response_model=SubmissionOut, responses=ERR,
             dependencies=[Depends(require_admin)])
def reject_submission(sub_id: str, db: Session = Depends(get_db)):
    s = _admin_get(db, sub_id)
    if s.status != "pending_review":
        raise HTTPException(409, {"code": "bad_state", "message": f"submission is {s.status}"})
    s.status = "rejected"
    db.commit()
    return _out(s)
