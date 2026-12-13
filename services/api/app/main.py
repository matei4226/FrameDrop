"""FrameDrop API. Routes under /api/v1 are stable; additive-only (see packages/schemas/README.md)."""
from __future__ import annotations

import base64
import re
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from syntaxis_schemas import (ClipList, ClipOut, DownloadOut, ErrorResponse, Health, MetricsIn, MetricsOut,
                              OptimizerRunIn, OptimizerRunOut, SignalBatch, SignalBatchOut, SourceCreate,
                              SourceOut, SourceSummary, TagsPatch)

from . import analysis as analysis_mod
from . import submissions as submissions_mod
from . import tiktok as tiktok_mod
from . import uploads as uploads_mod
from .security import require_admin
from .sources_core import create_url_source, stages_for
from .config import settings
from .db import get_db, run_migrations
from .models import ClipMetric, DownloadEvent, MediaSource, SignalEvent, UgcClip, utcnow
from .optimizer import run_optimizer, simulate_metrics
from .scorer import get_active_weights
from .storage import get_storage

ERR = {400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


@asynccontextmanager
async def lifespan(_: FastAPI):
    run_migrations()
    tiktok_mod.ensure_admin_token()
    from .db import SessionLocal
    with SessionLocal() as db:
        get_active_weights(db)  # seed optimizer_weights v1
    tiktok_mod.start_worker()
    yield
    tiktok_mod.stop_worker()


app = FastAPI(title="FrameDrop API", version="0.2.0", lifespan=lifespan)
app.include_router(analysis_mod.router)
app.include_router(tiktok_mod.router)
app.include_router(submissions_mod.router)
app.include_router(uploads_mod.router)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["Content-Disposition"])


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.exception_handler(StarletteHTTPException)
async def _http_exc(_: Request, exc: StarletteHTTPException):
    d = exc.detail
    if isinstance(d, dict) and "code" in d:
        r = _err(exc.status_code, d["code"], d.get("message", ""))
        for k, v in (exc.headers or {}).items():
            r.headers[k] = v
        return r
    code = {404: "not_found", 400: "bad_request", 401: "unauthorized", 429: "rate_limited"}.get(exc.status_code, "error")
    r = _err(exc.status_code, code, str(d))
    for k, v in (exc.headers or {}).items():
        r.headers[k] = v
    return r


@app.exception_handler(RequestValidationError)
async def _val_exc(_: Request, exc: RequestValidationError):
    msg = "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors())
    return _err(422, "validation_error", msg)


def _nf(what: str, id_: str):
    return HTTPException(404, {"code": f"{what}_not_found", "message": f"{what} '{id_}' not found"})


# ------------------------------------------------------------------ helpers
def _src_out(s: MediaSource, with_stages: bool = False) -> SourceOut:
    return SourceOut(stages=stages_for(s) if with_stages else None, id=s.id, status=s.status, source_type=s.source_type, url=s.url, title=s.title,
                     channel=s.channel, duration_sec=s.duration_sec, error=s.error, created_at=s.created_at,
                     is_demo=s.is_demo)


def _clip_out(c: UgcClip) -> ClipOut:
    st = get_storage()
    s = c.source
    return ClipOut(
        id=c.id, moment_id=c.moment_id, variant_code=c.variant_code, hook_text=c.hook_text or "",
        caption_text=c.caption_text or "", tags=list(c.tags or []), status=c.status, rank_score=c.rank_score,
        hype_score=c.hype_score, thumb_url=st.get_url(c.thumb_key) if c.thumb_key else None,
        video_url=st.get_url(c.video_key) if c.video_key else None, download_count=c.download_count,
        duration_sec=c.duration_sec, width=c.width, height=c.height, created_at=c.created_at,
        start_sec=c.moment.start_sec if c.moment else None, end_sec=c.moment.end_sec if c.moment else None,
        peak_sec=c.moment.peak_sec if c.moment else None,
        context_summary=c.moment.context_summary if c.moment else None, is_demo=c.is_demo,
        preview_url=st.get_url(c.preview_key) if c.preview_key else None,
        signal_breakdown=(c.moment.signal_breakdown or None) if c.moment else None,
        analysis_url=analysis_mod.analysis_url(c.source_id, c.moment_id),
        source=SourceSummary(id=s.id, title=s.title, channel=s.channel, url=s.url, source_type=s.source_type,
                             duration_sec=s.duration_sec),
    )


def _next_source_id(db: Session) -> str:
    nums = [int(m.group(1)) for (i,) in db.execute(select(MediaSource.id)) if (m := re.fullmatch(r"src(\d+)", i))]
    return f"src{max(nums, default=0) + 1}"


def _run_pipeline(source_id: str, url: str | None) -> None:
    from .tasks import start_pipeline
    try:
        start_pipeline(source_id, url)
    except Exception as e:  # noqa: BLE001
        from .db import SessionLocal
        from .registry import set_source_status
        with SessionLocal() as db:
            set_source_status(db, source_id, "failed", f"pipeline error: {e}")


# ------------------------------------------------------------------ routes
@app.get("/health", response_model=Health)
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return Health(storage_backend=settings.storage_backend, database=db.get_bind().dialect.name)


@app.post("/api/v1/sources", response_model=SourceOut, status_code=201, responses=ERR,
          dependencies=[Depends(require_admin)])
def create_source(body: SourceCreate, db: Session = Depends(get_db)):
    """Admin only (X-Admin-Token). Public link intake goes through POST /api/v1/submissions."""
    if not body.url and not body.source_id:
        raise HTTPException(422, {"code": "validation_error", "message": "url or source_id required"})
    return _src_out(create_url_source(db, body.url, body.source_id, body.title, body.source_type))


@app.get("/api/v1/sources/{source_id}", response_model=SourceOut, responses=ERR)
def get_source(source_id: str, db: Session = Depends(get_db)):
    s = db.get(MediaSource, source_id)
    if not s:
        raise _nf("source", source_id)
    return _src_out(s, with_stages=True)


@app.post("/api/v1/sources/{source_id}/signals", response_model=SignalBatchOut, status_code=201, responses=ERR)
def add_signals(source_id: str, body: SignalBatch, db: Session = Depends(get_db)):
    if not db.get(MediaSource, source_id):
        raise _nf("source", source_id)
    db.add_all([SignalEvent(source_id=source_id, signal_type=s.signal_type, timestamp_sec=s.timestamp_sec,
                            intensity=s.intensity, payload=s.payload) for s in body.signals])
    db.commit()
    return SignalBatchOut(source_id=source_id, inserted=len(body.signals))


SORT_COLS = {"rank_score": UgcClip.rank_score, "hype_score": UgcClip.hype_score,
             "downloads": UgcClip.download_count, "created_at": UgcClip.created_at}


def _dec(cursor: str | None) -> int:
    try:
        return int(base64.urlsafe_b64decode(cursor.encode()).decode()) if cursor else 0
    except Exception:  # noqa: BLE001
        raise HTTPException(400, {"code": "bad_cursor", "message": "invalid cursor"})


@app.get("/api/v1/clips", response_model=ClipList, responses=ERR)
def list_clips(
    sort_by: str | None = Query(None, pattern="^(rank_score|hype_score|downloads|created_at)$"),
    tag: str | None = None, source_type: str | None = None, status: str | None = None,
    include_demo: bool = True,
    limit: int = Query(20, ge=1, le=100), cursor: str | None = None, db: Session = Depends(get_db),
):
    q = select(UgcClip).join(UgcClip.source)
    if status:
        q = q.where(UgcClip.status == status)
    else:
        q = q.where(UgcClip.status.in_(["ready", "published"]))  # default: only publishable clips
    if source_type:
        q = q.where(MediaSource.source_type == source_type)
    if not include_demo:
        q = q.where(UgcClip.is_demo.is_(False))
    if sort_by:  # explicit sort = true global ordering, tie-break by id
        q = q.order_by(SORT_COLS[sort_by].desc(), UgcClip.id)
    else:  # default: real clips first, then demo, then rank_score desc
        q = q.order_by(UgcClip.is_demo.asc(), UgcClip.rank_score.desc(), UgcClip.id)
    rows = list(db.scalars(q).unique())
    if tag:  # tags are a JSON list: filter in Python for sqlite/postgres portability
        t = tag.lower()
        rows = [c for c in rows if t in [x.lower() for x in (c.tags or [])]]
    off = _dec(cursor)
    page = rows[off: off + limit]
    nxt = base64.urlsafe_b64encode(str(off + limit).encode()).decode() if off + limit < len(rows) else None
    return ClipList(items=[_clip_out(c) for c in page], next_cursor=nxt, total=len(rows))


def _clip_or_404(db: Session, clip_id: str) -> UgcClip:
    c = db.get(UgcClip, clip_id)
    if not c:
        raise _nf("clip", clip_id)
    return c


@app.get("/api/v1/clips/{clip_id}", response_model=ClipOut, responses=ERR)
def get_clip(clip_id: str, db: Session = Depends(get_db)):
    return _clip_out(_clip_or_404(db, clip_id))


@app.patch("/api/v1/clips/{clip_id}/tags", response_model=ClipOut, responses=ERR)
def patch_tags(clip_id: str, body: TagsPatch, db: Session = Depends(get_db)):
    c = _clip_or_404(db, clip_id)
    if body.tags is not None:
        new = [t.strip() for t in body.tags if t.strip()]
        merged = list(dict.fromkeys([*(c.tags or []), *new])) if body.mode == "add" else list(dict.fromkeys(new))
        c.tags = merged
    if body.status:
        c.status = body.status
    if body.hook_text is not None:
        c.hook_text = body.hook_text
    c.updated_at = utcnow()
    db.commit()
    return _clip_out(c)


@app.get("/api/v1/clips/{clip_id}/download", responses={**ERR, 200: {"content": {"video/mp4": {}}}, 302: {}})
def download(clip_id: str, request: Request, format: str = Query("file", pattern="^(file|json)$"),
             db: Session = Depends(get_db)):
    """Counts the download, logs the event, then redirects (MinIO presigned) or streams (local) the MP4.
    ?format=json returns {clip_id,url,download_count} instead."""
    c = _clip_or_404(db, clip_id)
    st = get_storage()
    if not c.video_key or not st.exists(c.video_key):
        raise HTTPException(404, {"code": "media_not_available", "message": "clip file not available"})
    if request.method != "HEAD":  # HEAD probes never count
        c.download_count += 1
        db.add(DownloadEvent(clip_id=c.id, client=(request.headers.get("user-agent") or "")[:128]))
        db.commit()
    name = f"{c.id}.mp4"
    if format == "json":
        return DownloadOut(clip_id=c.id, url=st.get_url(c.video_key, download_name=name), download_count=c.download_count)
    lp = st.local_path(c.video_key)
    if lp is not None:
        return FileResponse(lp, media_type="video/mp4", filename=name)
    return RedirectResponse(st.get_url(c.video_key, download_name=name), status_code=302)


@app.get("/api/v1/files/{key:path}", responses=ERR)
def get_file(key: str):
    """Local-storage backend only: serves published media (thumbs/mp4) for the web UI."""
    if key.startswith("ingest/"):  # only analysis images under storage/ingest; nothing else there is public
        r = analysis_mod.analysis_file_response(key)
        if r is None:
            raise _nf("file", key)
        return r
    lp = get_storage().local_path(key)
    if lp is None:
        raise _nf("file", key)
    return FileResponse(lp)


app.add_api_route("/api/v1/clips/{clip_id}/download", download, methods=["HEAD"], include_in_schema=False)
app.add_api_route("/api/v1/files/{key:path}", get_file, methods=["HEAD"], include_in_schema=False)


@app.post("/api/v1/clips/{clip_id}/metrics", response_model=MetricsOut, status_code=201, responses=ERR)
def post_metrics(clip_id: str, body: MetricsIn, db: Session = Depends(get_db)):
    c = _clip_or_404(db, clip_id)
    row = ClipMetric(clip_id=c.id, recorded_at=body.recorded_at or utcnow(), views=body.views,
                     avg_watch_pct=body.avg_watch_pct, shares=body.shares, likes=body.likes,
                     comments=body.comments, downloads=body.downloads)
    db.add(row)
    db.commit()
    return MetricsOut(clip_id=c.id, recorded_at=row.recorded_at, views=row.views, avg_watch_pct=row.avg_watch_pct,
                      shares=row.shares, likes=row.likes, comments=row.comments, downloads=row.downloads)


@app.post("/api/v1/optimizer/run", response_model=OptimizerRunOut, responses=ERR)
def optimizer_run(body: OptimizerRunIn | None = None, db: Session = Depends(get_db)):
    body = body or OptimizerRunIn()
    if body.simulate:
        simulate_metrics(db)
    return OptimizerRunOut(**run_optimizer(db, step=body.step, min_w=body.min_weight, max_w=body.max_weight,
                                      include_demo=body.include_demo))
