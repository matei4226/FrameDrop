"""TikTok drafts via the official Content Posting API only (upload to inbox, scope video.upload, FILE_UPLOAD).

Config (env, read at call time): TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REDIRECT_URI, TIKTOK_AUTO_DRAFT,
ADMIN_TOKEN. Tokens live in storage/secrets/tiktok_tokens.json (gitignored) and are never logged or returned."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from syntaxis_schemas import ErrorResponse, TikTokDraftOut, TikTokStatus

from .config import settings
from .db import SessionLocal, get_db
from .models import AppState, TikTokUpload, UgcClip, utcnow
from .storage import get_storage

log = logging.getLogger("syntaxis.tiktok")
router = APIRouter()
ERR = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse},
       503: {"model": ErrorResponse}}

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
USER_URL = "https://open.tiktokapis.com/v2/user/info/"
SCOPE = "user.info.basic,video.upload"
SINGLE_CHUNK_MAX = 64 * 1024 * 1024
CHUNK = 32 * 1024 * 1024
_lock = threading.Lock()
_pending: dict[str, tuple[str, float]] = {}  # oauth state -> (code_verifier, created)


class TikTokError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


# ------------------------------------------------------------------ config / admin
def client_key() -> str:
    return os.environ.get("TIKTOK_CLIENT_KEY", "").strip()


def client_secret() -> str:
    return os.environ.get("TIKTOK_CLIENT_SECRET", "").strip()


def redirect_uri() -> str:
    return os.environ.get("TIKTOK_REDIRECT_URI", "").strip() or "https://framedrop.online/api/v1/tiktok/callback"


def is_configured() -> bool:
    return bool(client_key() and client_secret())


def auto_draft() -> bool:
    return os.environ.get("TIKTOK_AUTO_DRAFT", "0").strip().lower() in ("1", "true", "yes", "on")


def ensure_admin_token() -> None:
    """ADMIN_TOKEN env wins; else reuse/generate storage/secrets/admin_token.txt. Prints only a pointer."""
    if os.environ.get("ADMIN_TOKEN", "").strip():
        return
    f = settings.secrets_dir / "admin_token.txt"
    settings.secrets_dir.mkdir(parents=True, exist_ok=True)
    (settings.secrets_dir / ".gitignore").write_text("*\n!.gitignore\n", encoding="utf-8")
    if not (f.is_file() and f.read_text(encoding="utf-8").strip()):
        f.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    os.environ["ADMIN_TOKEN"] = f.read_text(encoding="utf-8").strip()
    print(f"[tiktok] ADMIN_TOKEN not set; using the token in {f}")


def check_admin(supplied: str | None) -> None:
    expected = os.environ.get("ADMIN_TOKEN", "").strip()
    if not expected or not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(401, {"code": "unauthorized", "message": "valid admin token required"})


def _need_configured() -> None:
    if not is_configured():
        raise HTTPException(503, {"code": "tiktok_not_configured",
                                  "message": "configured:false - set TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET"})


# ------------------------------------------------------------------ token store
def _tok_file() -> Path:
    return settings.secrets_dir / "tiktok_tokens.json"


def load_tokens() -> dict | None:
    try:
        return json.loads(_tok_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_tokens(t: dict) -> None:
    settings.secrets_dir.mkdir(parents=True, exist_ok=True)
    gi = settings.secrets_dir / ".gitignore"
    if not gi.exists():
        gi.write_text("*\n!.gitignore\n", encoding="utf-8")
    tmp = _tok_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(t), encoding="utf-8")
    os.replace(tmp, _tok_file())


def is_connected() -> bool:
    t = load_tokens()
    return bool(t and t.get("refresh_token") and t.get("refresh_expires_at", 0) > time.time())


# ------------------------------------------------------------------ HTTP (single seam, monkeypatched in tests)
def _request(method: str, url: str, **kw) -> httpx.Response:
    kw.setdefault("timeout", 120)
    return httpx.request(method, url, **kw)


def _sleep(s: float) -> None:
    time.sleep(s)


def _api_json(r: httpx.Response) -> dict:
    try:
        body = r.json()
    except ValueError:
        raise TikTokError("bad_response", f"HTTP {r.status_code} non-JSON")
    err = body.get("error")
    if isinstance(err, dict) and err.get("code") not in (None, "ok"):
        raise TikTokError(str(err.get("code")), str(err.get("message", ""))[:300])
    if "error" in body and isinstance(err, str):  # oauth style {"error": "...", "error_description": "..."}
        raise TikTokError(err, str(body.get("error_description", ""))[:300])
    if r.status_code >= 400:
        raise TikTokError("http_error", f"HTTP {r.status_code}")
    return body


# ------------------------------------------------------------------ OAuth
def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    # TikTok expects the hex-encoded SHA256 of the verifier (not base64url) as code_challenge.
    return verifier, hashlib.sha256(verifier.encode()).hexdigest()


def build_auth_url() -> str:
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    with _lock:
        now = time.time()
        for k in [k for k, (_, ts) in _pending.items() if now - ts > 600]:
            _pending.pop(k, None)
        _pending[state] = (verifier, now)
    q = {"client_key": client_key(), "scope": SCOPE, "response_type": "code", "redirect_uri": redirect_uri(),
         "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{AUTH_URL}?{urlencode(q)}"


def _store_token_response(body: dict, prev: dict | None = None) -> dict:
    now = time.time()
    t = dict(prev or {})
    t.update({
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token") or t.get("refresh_token"),
        "open_id": body.get("open_id") or t.get("open_id"),
        "scope": body.get("scope") or t.get("scope"),
        "expires_at": now + int(body.get("expires_in", 86400)),
        "refresh_expires_at": now + int(body.get("refresh_expires_in", 31536000)),
    })
    save_tokens(t)
    return t


def exchange_code(code: str, verifier: str) -> dict:
    r = _request("POST", TOKEN_URL, data={
        "client_key": client_key(), "client_secret": client_secret(), "code": code, "grant_type": "authorization_code",
        "redirect_uri": redirect_uri(), "code_verifier": verifier},
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    body = _api_json(r)
    if "access_token" not in body:
        raise TikTokError("bad_response", "no access_token")
    t = _store_token_response(body)
    try:  # display name for the status page; failure is non-fatal
        u = _api_json(_request("GET", USER_URL, params={"fields": "display_name"},
                               headers={"Authorization": f"Bearer {t['access_token']}"}))
        name = ((u.get("data") or {}).get("user") or {}).get("display_name")
        if name:
            t["display_name"] = name
            save_tokens(t)
    except Exception as e:  # noqa: BLE001
        log.info("tiktok user info unavailable: %s", getattr(e, "code", type(e).__name__))
    return t


def access_token() -> str:
    t = load_tokens()
    if not t:
        raise TikTokError("not_connected", "no TikTok account connected")
    if t.get("expires_at", 0) - 60 > time.time():
        return t["access_token"]
    if not t.get("refresh_token") or t.get("refresh_expires_at", 0) <= time.time():
        raise TikTokError("not_connected", "refresh token expired; reconnect via /api/v1/tiktok/auth")
    r = _request("POST", TOKEN_URL, data={
        "client_key": client_key(), "client_secret": client_secret(), "grant_type": "refresh_token",
        "refresh_token": t["refresh_token"]}, headers={"Content-Type": "application/x-www-form-urlencoded"})
    body = _api_json(r)
    if "access_token" not in body:
        raise TikTokError("bad_response", "no access_token on refresh")
    return _store_token_response(body, t)["access_token"]


# ------------------------------------------------------------------ upload
def _chunks(size: int) -> list[tuple[int, int]]:
    """(start, end_inclusive) ranges: one chunk under 64 MB, else 32 MB chunks with the remainder in the last."""
    if size < SINGLE_CHUNK_MAX:
        return [(0, size - 1)]
    n = size // CHUNK
    return [(i * CHUNK, (i + 1) * CHUNK - 1 if i < n - 1 else size - 1) for i in range(n)]


def upload_file_as_draft(path: Path, on_init=None, on_init_ok=None) -> str:
    """init -> PUT chunk(s). Returns publish_id. on_init fires just before the init call, on_init_ok right after it succeeds."""
    size = path.stat().st_size
    ranges = _chunks(size)
    chunk_size = size if len(ranges) == 1 else CHUNK
    tok = access_token()
    if on_init:
        on_init()
    r = _request("POST", INIT_URL, json={"source_info": {
        "source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk_size, "total_chunk_count": len(ranges)}},
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8"})
    data = _api_json(r).get("data") or {}
    publish_id, upload_url = data.get("publish_id"), data.get("upload_url")
    if not publish_id or not upload_url:
        raise TikTokError("bad_response", "init returned no publish_id/upload_url")
    if on_init_ok:
        on_init_ok()
    with path.open("rb") as fh:
        for a, b in ranges:
            fh.seek(a)
            body = fh.read(b - a + 1)
            pr = _request("PUT", upload_url, content=body, headers={
                "Content-Type": "video/mp4", "Content-Length": str(len(body)),
                "Content-Range": f"bytes {a}-{b}/{size}"})
            if pr.status_code not in (200, 201, 206):
                raise TikTokError("upload_failed", f"HTTP {pr.status_code} on bytes {a}-{b}")
    return publish_id


def fetch_status(publish_id: str) -> tuple[str, str | None]:
    r = _request("POST", STATUS_URL, json={"publish_id": publish_id},
                 headers={"Authorization": f"Bearer {access_token()}", "Content-Type": "application/json; charset=UTF-8"})
    d = _api_json(r).get("data") or {}
    return str(d.get("status", "UNKNOWN")), d.get("fail_reason")


def _video_path(c: UgcClip) -> tuple[Path, bool]:
    """(path, is_temp). Local backend uses the file directly; MinIO is downloaded to a temp file."""
    st = get_storage()
    lp = st.local_path(c.video_key) if c.video_key else None
    if lp is not None:
        return lp, False
    if not c.video_key or not st.exists(c.video_key):
        raise TikTokError("media_not_available", "clip file not available")
    fd, tmp = tempfile.mkstemp(suffix=".mp4")
    with os.fdopen(fd, "wb") as out, httpx.stream("GET", st.get_url(c.video_key), timeout=300) as r:
        for b in r.iter_bytes():
            out.write(b)
    return Path(tmp), True


def _set_upload(upload_id: int, **fields) -> None:
    with SessionLocal() as db:
        u = db.get(TikTokUpload, upload_id)
        for k, v in fields.items():
            setattr(u, k, v)
        u.updated_at = utcnow()
        db.commit()


# ------------------------------------------------------------------ persistent queue
MIN_INIT_GAP = 90.0          # seconds between init calls
RATE_LIMIT_BACKOFF = 300.0   # on rate_limit_exceeded
CAP_RECHECK = 900.0          # on spam_risk_too_many_pending_share
MAX_ATTEMPTS = 2
CAP_CODE = "spam_risk_too_many_pending_share"
PAUSED = "paused_pending_cap"
DONE = ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE")
ACTIVE = ("uploading", "PROCESSING_UPLOAD", "PROCESSING_DOWNLOAD")
_tick_lock = threading.Lock()
_stop = threading.Event()
_worker: threading.Thread | None = None


def _now() -> float:
    return time.time()


def get_state() -> dict:
    with SessionLocal() as db:
        row = db.get(AppState, "tiktok_queue")
        return dict(row.value or {}) if row else {}


def set_state(**kv) -> None:
    with SessionLocal() as db:
        row = db.get(AppState, "tiktok_queue")
        if row is None:
            row = AppState(key="tiktok_queue", value={})
            db.add(row)
        row.value = {**(row.value or {}), **kv}
        row.updated_at = utcnow()
        db.commit()


def _set_upload(upload_id: int, **fields) -> None:
    with SessionLocal() as db:
        u = db.get(TikTokUpload, upload_id)
        for k, v in fields.items():
            setattr(u, k, v)
        u.updated_at = utcnow()
        db.commit()


def _process(upload_id: int, poll_tries: int = 6, poll_every: float = 5.0) -> None:
    """One attempt for one queued row. Outcome rules: rate limit -> back off 5 min; pending cap -> pause queue;
    other errors -> failed after MAX_ATTEMPTS. Never raises; errors on the row carry no secrets."""
    tmp: Path | None = None
    try:
        with SessionLocal() as db:
            u = db.get(TikTokUpload, upload_id)
            c = db.get(UgcClip, u.clip_id)
            path, is_tmp = _video_path(c)
        tmp = path if is_tmp else None
        _set_upload(upload_id, status="uploading")

        def ok() -> None:  # an init succeeded: the cap/back-off is over
            set_state(paused=False, pause_reason=None, backoff_until=0)

        pid = upload_file_as_draft(path, on_init=lambda: set_state(last_init_at=_now()), on_init_ok=ok)
        _set_upload(upload_id, publish_id=pid, status="PROCESSING_UPLOAD", error=None, next_attempt_ts=None)
        for _ in range(poll_tries):
            _sleep(poll_every)
            st, why = fetch_status(pid)
            _set_upload(upload_id, status=st, error=why if st == "FAILED" else None)
            if st in (*DONE, "FAILED"):
                break
    except TikTokError as e:
        _handle_error(upload_id, e.code, e.message)
    except Exception as e:  # noqa: BLE001
        _handle_error(upload_id, type(e).__name__, "")
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def _handle_error(upload_id: int, code: str, message: str) -> None:
    log.warning("tiktok upload %s: %s", upload_id, code)
    now = _now()
    err = f"{code}: {message}"[:500] if message else code[:500]
    if code == "rate_limit_exceeded":
        set_state(backoff_until=now + RATE_LIMIT_BACKOFF)
        _set_upload(upload_id, status="queued", error=err, next_attempt_ts=now + RATE_LIMIT_BACKOFF)
    elif code == CAP_CODE:
        set_state(paused=True, backoff_until=0, paused_at=now,
                  pause_reason="TikTok pending-draft cap reached (too many unpublished drafts); publish or delete "
                               "drafts in the TikTok app. Re-checking every 15 min.")
        _set_upload(upload_id, status=PAUSED, error=err, next_attempt_ts=now + CAP_RECHECK)
    else:
        with SessionLocal() as db:
            u = db.get(TikTokUpload, upload_id)
            n = (u.attempts or 0) + 1
        if n >= MAX_ATTEMPTS:
            _set_upload(upload_id, status="failed", error=err, attempts=n)
        else:
            _set_upload(upload_id, status="queued", error=err, attempts=n, next_attempt_ts=now + MIN_INIT_GAP)


def tick() -> str:
    """One scheduling step of the single worker: returns what happened (for logs/tests)."""
    if not (is_configured() and is_connected()):
        return "idle"
    with _tick_lock:
        now, st = _now(), get_state()
        if now < st.get("last_init_at", 0) + MIN_INIT_GAP:
            return "spacing"
        if now < st.get("backoff_until", 0):
            return "backoff"
        paused = bool(st.get("paused"))
        with SessionLocal() as db:
            q = select(TikTokUpload).where(
                TikTokUpload.status == PAUSED if paused else TikTokUpload.status.in_(("queued", PAUSED)),
                (TikTokUpload.next_attempt_ts.is_(None)) | (TikTokUpload.next_attempt_ts <= now)
            ).order_by(TikTokUpload.id).limit(1)
            u = db.scalars(q).first()
            uid = u.id if u else None
        if uid is None:
            return "paused" if paused else "idle"
        _process(uid)
        return f"processed {uid}"


def recover() -> None:
    """After a restart: rows left 'uploading' go back to the queue; mid-processing rows get one status refresh."""
    with SessionLocal() as db:
        rows = db.scalars(select(TikTokUpload).where(TikTokUpload.status.in_(ACTIVE))).all()
        todo = [(r.id, r.status, r.publish_id) for r in rows]
    for uid, status, pid in todo:
        if status == "uploading" or not pid:
            _set_upload(uid, status="queued")
        elif is_configured() and is_connected():
            try:
                stt, why = fetch_status(pid)
                _set_upload(uid, status=stt, error=why if stt == "FAILED" else None)
            except Exception:  # noqa: BLE001
                pass


def _loop() -> None:
    while not _stop.wait(5.0):
        try:
            tick()
        except Exception as e:  # noqa: BLE001
            log.warning("tiktok queue tick failed: %s", type(e).__name__)


def start_worker() -> None:
    """Started once inside the API process (lifespan). TIKTOK_QUEUE_WORKER=0 disables (tests)."""
    global _worker
    if os.environ.get("TIKTOK_QUEUE_WORKER", "1").strip() in ("0", "false", "no") or (_worker and _worker.is_alive()):
        return
    try:
        recover()
    except Exception as e:  # noqa: BLE001
        log.warning("tiktok queue recovery failed: %s", type(e).__name__)
    _stop.clear()
    _worker = threading.Thread(target=_loop, name="tiktok-queue", daemon=True)
    _worker.start()


def stop_worker() -> None:
    _stop.set()


def create_upload(db: Session, clip_id: str, force: bool = False) -> TikTokUpload | None:
    """New queued row, or None if the clip already has a non-failed upload (unless force)."""
    if not force:
        prior = db.scalars(select(TikTokUpload).where(TikTokUpload.clip_id == clip_id,
                                                      TikTokUpload.status != "failed")).first()
        if prior:
            return None
    u = TikTokUpload(clip_id=clip_id, status="queued")
    db.add(u)
    db.commit()
    return u


def auto_enqueue(clip_ids: list[str]) -> list[int]:
    """TIKTOK_AUTO_DRAFT=1: insert queue rows for newly registered ready clips. Rows only (safe in CLI processes);
    the API process worker does the uploading."""
    if not (auto_draft() and is_configured() and is_connected()):
        return []
    out = []
    with SessionLocal() as db:
        for cid in clip_ids:
            c = db.get(UgcClip, cid)
            if not c or c.status != "ready" or c.is_demo:
                continue
            u = create_upload(db, cid)
            if u:
                out.append(u.id)
    return out


# ------------------------------------------------------------------ routes
def _upload_out(u: TikTokUpload) -> dict:
    return dict(id=u.id, clip_id=u.clip_id, publish_id=u.publish_id, status=u.status, error=u.error,
                attempts=u.attempts or 0, created_at=u.created_at, updated_at=u.updated_at)


@router.get("/api/v1/tiktok/status", response_model=TikTokStatus, response_model_exclude_none=True)
def tiktok_status(x_admin_token: str | None = Header(None), db: Session = Depends(get_db)):
    """Public: {configured, connected, auto_draft, paused, queue}. With a valid X-Admin-Token also account,
    last_uploads, pause_reason and backoff_until (absent, not null, publicly). A wrong token is treated as public."""
    expected = os.environ.get("ADMIN_TOKEN", "").strip()
    admin = bool(expected and x_admin_token and hmac.compare_digest(x_admin_token.encode(), expected.encode()))
    t = load_tokens() if is_configured() else None
    rows = db.scalars(select(TikTokUpload).order_by(TikTokUpload.id.desc()).limit(10)).all()
    counts = dict(db.execute(select(TikTokUpload.status, func.count()).group_by(TikTokUpload.status)).all())
    queue = {"queued": counts.get("queued", 0), "paused": counts.get(PAUSED, 0),
             "uploading": sum(counts.get(k, 0) for k in ACTIVE),
             "done": sum(counts.get(k, 0) for k in DONE), "failed": counts.get("failed", 0)}
    st = get_state()
    paused = bool(st.get("paused"))
    backoff = st.get("backoff_until", 0) or 0
    kw = dict(configured=is_configured(), connected=is_configured() and is_connected(),
              auto_draft=auto_draft(), queue=queue, paused=paused)
    if admin:
        kw.update(account={"display_name": (t or {}).get("display_name")} if t and is_connected() else None,
                  last_uploads=[_upload_out(u) for u in rows],
                  pause_reason=st.get("pause_reason") if paused else None,
                  backoff_until=datetime.fromtimestamp(backoff, timezone.utc) if backoff > _now() else None)
    return TikTokStatus(**kw)


@router.get("/api/v1/tiktok/auth", responses=ERR, status_code=302)
def tiktok_auth(token: str | None = Query(None)):
    check_admin(token)
    _need_configured()
    return RedirectResponse(build_auth_url(), status_code=302)


@router.get("/api/v1/tiktok/callback", responses=ERR)
def tiktok_callback(code: str | None = None, state: str | None = None, error: str | None = None,
                    error_description: str | None = None):
    _need_configured()
    if error:
        raise HTTPException(400, {"code": "tiktok_denied", "message": f"{error}: {error_description or ''}"[:300]})
    with _lock:
        v = _pending.pop(state or "", None)
    if not code or not v or time.time() - v[1] > 600:
        raise HTTPException(400, {"code": "bad_state", "message": "missing code or unknown/expired state"})
    try:
        exchange_code(code, v[0])
    except TikTokError as e:
        raise HTTPException(400, {"code": "tiktok_token_error", "message": f"{e.code}: {e.message}"[:300]})
    return HTMLResponse("<html><body><h3>TikTok connected.</h3><p>You can close this tab.</p></body></html>")


@router.post("/api/v1/clips/{clip_id}/tiktok-draft", response_model=TikTokDraftOut, status_code=202, responses=ERR)
def tiktok_draft(clip_id: str, force: bool = False,
                 x_admin_token: str | None = Header(None), db: Session = Depends(get_db)):
    check_admin(x_admin_token)
    _need_configured()
    c = db.get(UgcClip, clip_id)
    if not c:
        raise HTTPException(404, {"code": "clip_not_found", "message": f"clip '{clip_id}' not found"})
    if not is_connected():
        raise HTTPException(409, {"code": "tiktok_not_connected",
                                  "message": "no TikTok account connected; open /api/v1/tiktok/auth?token=..."})
    if not c.video_key:
        raise HTTPException(404, {"code": "media_not_available", "message": "clip file not available"})
    u = create_upload(db, clip_id, force=force)
    if not u:
        raise HTTPException(409, {"code": "already_uploaded", "message": "clip already has a draft upload (use force=true)"})
    return TikTokDraftOut(clip_id=clip_id, upload_id=u.id, status=u.status)
