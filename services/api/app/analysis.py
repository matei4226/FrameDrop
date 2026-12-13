"""Moment analysis ("why was this clipped"): serves storage/ingest/<src>/analysis/<moment_id>.json written by the
signal worker, and the analysis images only (never video/audio/raw chat under storage/ingest). Files are read per
request, so analyses appear without a restart."""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session
from syntaxis_schemas import ErrorResponse, MomentAnalysis

from .config import settings
from .db import get_db
from .models import Moment

router = APIRouter()

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
_REL_IMG = re.compile(r"^analysis/.+\.(png|jpe?g|webp)$", re.IGNORECASE)
_FILE_KEY = re.compile(r"^ingest/([A-Za-z0-9][A-Za-z0-9_.-]*)/(analysis/.+\.(?:png|jpe?g|webp))$", re.IGNORECASE)
_MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
ERR = {404: {"model": ErrorResponse}}


def analysis_path(source_id: str, moment_id: str) -> Path | None:
    if not (_ID.match(source_id) and _ID.match(moment_id)):
        return None
    p = settings.ingest_dir / source_id / "analysis" / f"{moment_id}.json"
    return p if p.is_file() else None


def analysis_url(source_id: str, moment_id: str) -> str | None:
    return f"/api/v1/moments/{moment_id}/analysis" if analysis_path(source_id, moment_id) else None


def _rewrite(o, src: str):
    if isinstance(o, str):
        if _REL_IMG.match(o) and ".." not in o.split("/"):
            return f"/api/v1/files/ingest/{src}/{o}"
        return o
    if isinstance(o, list):
        return [_rewrite(x, src) for x in o]
    if isinstance(o, dict):
        return {k: _rewrite(v, src) for k, v in o.items()}
    return o


def analysis_file_response(key: str) -> FileResponse | None:
    """Read-only image serving for /api/v1/files/ingest/<src>/analysis/**; anything else returns None (-> 404)."""
    m = _FILE_KEY.match(key)
    if not m or ".." in key.split("/"):
        return None
    src, rel = m.group(1), m.group(2)
    base = (settings.ingest_dir / src / "analysis").resolve()
    p = (settings.ingest_dir / src / rel).resolve()
    if base not in p.parents or not p.is_file():
        return None
    return FileResponse(p, media_type=_MEDIA.get(p.suffix.lower()), headers={"Cache-Control": "no-cache"})


@router.get("/api/v1/moments/{moment_id}/analysis", response_model=MomentAnalysis, responses=ERR,
            response_model_exclude_unset=True)
def get_analysis(moment_id: str, db: Session = Depends(get_db)):
    m = db.get(Moment, moment_id)
    if not m:
        raise HTTPException(404, {"code": "moment_not_found", "message": f"moment '{moment_id}' not found"})
    p = analysis_path(m.source_id, moment_id)
    if p is None:
        raise HTTPException(404, {"code": "analysis_not_found", "message": f"no analysis for moment '{moment_id}' yet"})
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # still being written
        raise HTTPException(404, {"code": "analysis_not_found", "message": f"analysis for '{moment_id}' not readable yet"})
    return JSONResponse(_rewrite(data, m.source_id), headers={"Cache-Control": "no-cache"})
