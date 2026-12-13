"""Admin file upload: POST /api/v1/sources/upload (mp4/mov/mkv, <= 4 GB) -> local-file pipeline."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session
from syntaxis_schemas import ErrorResponse, SourceOut

from .config import settings
from .db import get_db
from .models import MediaSource
from .security import require_admin
from .sources_core import launch, next_source_id

router = APIRouter()
MAX_BYTES = 4 * 1024**3
EXT_TYPES = {".mp4": {"video/mp4", "video/x-m4v"}, ".mov": {"video/quicktime"},
             ".mkv": {"video/x-matroska", "video/matroska"}}
ERR = {401: {"model": ErrorResponse}, 413: {"model": ErrorResponse}, 415: {"model": ErrorResponse},
       422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


def _fail(status: int, code: str, msg: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": msg})


def probe_video(path: Path) -> float:
    """ffprobe the saved file: must contain a decodable video stream with a positive duration."""
    exe = shutil.which("ffprobe")
    if not exe:
        raise _fail(503, "ffprobe_unavailable", "ffprobe is not installed on the server")
    try:
        r = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
                           capture_output=True, text=True, timeout=60)
        info = json.loads(r.stdout or "{}")
    except (subprocess.SubprocessError, ValueError):
        raise _fail(422, "invalid_media", "file is not a readable media file")
    if r.returncode != 0 or not any(s.get("codec_type") == "video" for s in info.get("streams", [])):
        raise _fail(422, "invalid_media", "file has no video stream")
    dur = float((info.get("format") or {}).get("duration") or 0)
    if dur <= 0:
        raise _fail(422, "invalid_media", "file has no duration")
    return dur


@router.post("/api/v1/sources/upload", response_model=SourceOut, status_code=201, responses=ERR,
             dependencies=[Depends(require_admin)], response_model_exclude_none=True)
def upload_source(request: Request, file: UploadFile = File(...), title: str | None = Form(None),
                  db: Session = Depends(get_db)):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_BYTES + 1024 * 1024:
        raise _fail(413, "too_large", "file exceeds the 4 GB limit")
    name = file.filename or ""
    ext = Path(name).suffix.lower()
    if ext not in EXT_TYPES:
        raise _fail(415, "unsupported_type", "only .mp4, .mov and .mkv files are accepted")
    ctype = (file.content_type or "").split(";")[0].strip().lower()
    if ctype not in EXT_TYPES[ext]:
        raise _fail(415, "unsupported_type", f"content type '{ctype}' does not match {ext}")
    dest_dir = settings.storage_root / "raw" / "uploads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex}{ext}"
    size = 0
    try:
        with dest.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise _fail(413, "too_large", "file exceeds the 4 GB limit")
                out.write(chunk)
        if size == 0:
            raise _fail(422, "invalid_media", "empty file")
        duration = probe_video(dest)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    t = (re.sub(r"[\x00-\x1f\x7f]", " ", title or "").strip() or Path(name).stem)[:200]
    sid = next_source_id(db)
    src = MediaSource(id=sid, source_type="upload", url=None, title=t, duration_sec=duration, status="queued",
                      meta={"upload": dest.name, "bytes": size})
    db.add(src)
    db.commit()
    launch(sid, "local", str(dest), t)
    return SourceOut(id=sid, status=src.status, source_type="upload", title=t, duration_sec=duration,
                     created_at=src.created_at)
