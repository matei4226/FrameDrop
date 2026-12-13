"""Shared source-creation helpers (POST /sources, submissions approve, uploads)."""
from __future__ import annotations

import os
import re
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .models import MediaSource

STAGES = ("ingest", "detect", "analyze", "render", "register")


def _reserved() -> set[str]:
    # ids owned by a pipeline run started from the CLI (not yet in the DB), e.g. the movie src4
    return {x.strip() for x in os.environ.get("SOURCE_ID_RESERVED", "src4").split(",") if x.strip()}


def next_source_id(db: Session) -> str:
    taken = {i for (i,) in db.execute(select(MediaSource.id))} | _reserved()
    for base in (settings.ingest_dir, settings.clips_dir):
        if base.is_dir():
            taken |= {p.name for p in base.iterdir() if p.is_dir()}
    n = max([int(m.group(1)) for i in taken if (m := re.fullmatch(r"src(\d+)", i))], default=0)
    return f"src{n + 1}"


def _run(source_id: str, kind: str, arg: str | None, title: str | None) -> None:
    from .tasks import start_local_pipeline, start_pipeline
    try:
        if kind == "local":
            start_local_pipeline(source_id, arg, title)
        else:
            start_pipeline(source_id, arg)
    except Exception as e:  # noqa: BLE001
        from .db import SessionLocal
        from .registry import set_source_status
        with SessionLocal() as db:
            set_source_status(db, source_id, "failed", f"pipeline error: {e}"[:500])


def launch(source_id: str, kind: str = "url", arg: str | None = None, title: str | None = None) -> None:
    """eager (no-Docker) mode runs in a thread so the request returns immediately."""
    if settings.celery_eager:
        threading.Thread(target=_run, args=(source_id, kind, arg, title), daemon=True).start()
    else:
        _run(source_id, kind, arg, title)


def create_url_source(db: Session, url: str | None, source_id: str | None, title: str | None,
                      source_type: str = "youtube_vod") -> MediaSource:
    """Idempotent: an existing source (by id or url) is returned untouched, pipeline not restarted."""
    existing = db.get(MediaSource, source_id) if source_id else (
        db.scalars(select(MediaSource).where(MediaSource.url == url)).first())
    if existing:
        return existing
    sid = source_id or next_source_id(db)
    src = MediaSource(id=sid, source_type=source_type, url=url, title=title, status="queued", meta={})
    db.add(src)
    db.commit()
    launch(sid, "url", url)
    return src


def stages_for(src: MediaSource) -> list[dict]:
    """Derive pipeline progress from artifacts on disk + source status. Statuses: pending|running|done|failed."""
    ing = settings.ingest_dir / src.id
    clips = settings.clips_dir / src.id
    n_mom = 0
    mp = ing / "moments.json"
    if mp.is_file():
        try:
            import json
            d = json.loads(mp.read_text(encoding="utf-8"))
            n_mom = len(d.get("moments", d) if isinstance(d, dict) else d)
        except (OSError, ValueError):
            n_mom = 0
    n_an = len(list((ing / "analysis").glob("*.json"))) if (ing / "analysis").is_dir() else 0
    n_cl = len([d for d in clips.glob("*") if d.is_dir() and any(d.glob("clip_manifest*.json"))]) if clips.is_dir() else 0
    done = {
        "ingest": (ing / "meta.json").is_file() and (ing / "video.mp4").is_file(),
        "detect": mp.is_file(),
        "analyze": mp.is_file() and n_an >= n_mom,
        "render": n_mom > 0 and n_cl >= n_mom,
        "register": src.status == "ready",
    }
    if src.status == "ready" and not any(done.values()):  # seeded/demo rows have no artifacts
        done = {k: True for k in STAGES}
    out, running_set = [], False
    for k in STAGES:
        if done[k]:
            st = "done"
        elif src.status == "failed" and not running_set:
            st, running_set = "failed", True
        elif src.status in ("queued", "processing") and not running_set:
            st, running_set = ("running" if src.status == "processing" else "pending"), True
        else:
            st = "pending"
        out.append({"name": k, "status": st})
    return out
