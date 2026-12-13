"""Celery chain: ingest -> moments -> editor -> upload+register -> score.
Tasks only call worker entrypoints (by import-string); no worker logic lives here. If a worker module is
not importable yet the stage is skipped (stub) and the chain continues with artifacts already on disk."""
from __future__ import annotations

import importlib
import json
import logging
from pathlib import Path

from celery import Celery, chain

from .config import settings
from .db import SessionLocal
from .models import Moment as MomentRow
from . import registry
from .scorer import score_all

log = logging.getLogger("syntaxis.tasks")

if settings.celery_eager:
    celery_app = Celery("syntaxis", broker="memory://", backend="cache+memory://")
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True
else:
    celery_app = Celery("syntaxis", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.task_acks_late = True


def _worker_fn(import_string: str):
    """'signals.pipeline.run_ingest' -> callable or None (adds services/worker/* to sys.path lazily)."""
    import sys

    for sub in ("", "signals", "editor"):  # package may be services/worker/<x> itself or nested inside it
        p = str(settings.repo_root / "services" / "worker" / sub).rstrip("\\/")
        if p not in sys.path:
            sys.path.append(p)
    mod, _, fn = import_string.rpartition(".")
    try:
        return getattr(importlib.import_module(mod), fn)
    except Exception as e:  # noqa: BLE001
        log.warning("worker entrypoint %s unavailable (%s); stage stubbed", import_string, e)
        return None


def _set(source_id: str, status: str, error: str | None = None) -> None:
    with SessionLocal() as db:
        registry.set_source_status(db, source_id, status, error)


@celery_app.task(name="syntaxis.ingest_source", bind=True, max_retries=2, default_retry_delay=10)
def ingest_source(self, source_id: str, url: str | None = None) -> str:
    out = settings.ingest_dir / source_id
    fn = _worker_fn("signals.pipeline.run_ingest")
    _set(source_id, "processing")
    if fn and url:
        fn(url, source_id, str(out))
    return source_id


@celery_app.task(name="syntaxis.detect_moments", bind=True, max_retries=2, default_retry_delay=10)
def detect_moments(self, source_id: str, local: bool = False) -> str:
    out = settings.ingest_dir / source_id
    fn = _worker_fn("signals.pipeline.detect_moments")
    if fn:
        if local:  # local files have no chat: crowd/visual signal on, same as the CLI `run --file`
            fn(source_id, out, cfg={"use_visual": 1})
        else:
            fn(source_id, str(out))
    mp = out / "moments.json"
    if mp.exists():
        data = registry.load_json(mp)
        data = data.get("moments", data) if isinstance(data, dict) else data
        with SessionLocal() as db:
            registry.register_moments(db, source_id, data)
    return source_id


@celery_app.task(name="syntaxis.ingest_local", bind=True)
def ingest_local(self, source_id: str, path: str, title: str | None = None) -> str:
    """Local media file (uploads): signals.ingest.run_ingest_local, same as `python -m signals run --file`."""
    fn = _worker_fn("signals.ingest.run_ingest_local")
    if fn is None:
        raise RuntimeError("signals.ingest.run_ingest_local unavailable")
    _set(source_id, "processing")
    fn(path, source_id, settings.ingest_dir / source_id, title)
    return source_id


@celery_app.task(name="syntaxis.analyze_moments", bind=True)
def analyze_moments(self, source_id: str) -> str:
    """Per-moment analysis files (ANALYSIS.md). Non-fatal: clips are still rendered without them."""
    fn = _worker_fn("signals.analysis.analyze_source")
    if fn:
        try:
            fn(source_id, settings.ingest_dir / source_id, None, True, log=lambda m: log.info("analyze: %s", m))
        except Exception as e:  # noqa: BLE001
            log.warning("analysis for %s failed (non-fatal): %s", source_id, e)
    return source_id


@celery_app.task(name="syntaxis.render_clips", bind=True, max_retries=1, default_retry_delay=10)
def render_clips(self, source_id: str) -> str:
    """Call editor.pipeline.render_moment per registered moment; writes clip_manifest.json via the editor."""
    fn = _worker_fn("editor.pipeline.render_moment")
    ingest = settings.ingest_dir / source_id
    if fn:
        with SessionLocal() as db:
            rows = [dict(moment_id=m.id, source_id=m.source_id, start_sec=m.start_sec, end_sec=m.end_sec,
                         peak_sec=m.peak_sec, hype_score=m.hype_score, signal_breakdown=m.signal_breakdown,
                         context_summary=m.context_summary, tags=m.tags)
                    for m in db.query(MomentRow).filter(MomentRow.source_id == source_id)]
        for row in rows:
            mid = row["moment_id"]
            out_dir = settings.clips_dir / source_id / mid
            if (out_dir / "clip_manifest.json").exists():
                continue  # idempotent: never re-render / overwrite
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "moment.json").write_text(json.dumps(row), encoding="utf-8")
            fn(str(out_dir / "moment.json"),
               str(ingest / "transcript.json"), str(ingest / f"chat_slice_{mid}.json"),
               str(ingest / "video.mp4"), str(out_dir))
    return source_id


@celery_app.task(name="syntaxis.upload_and_register", bind=True, max_retries=2, default_retry_delay=10)
def upload_and_register(self, source_id: str) -> str:
    base = settings.clips_dir / source_id
    n = 0
    with SessionLocal() as db:
        for mf in registry.current_manifests(base):
            vt, em = registry.variants_meta(mf)
            try:
                n += len(registry.register_manifest(db, source_id, registry.load_json(mf), mf.parent, vt, mf.name, em))
            except ValueError as e:
                log.warning("skip %s: %s", mf, e)
    _set(source_id, "ready" if n else "failed", None if n else "no clips registered (worker stages missing or produced nothing)")
    return source_id


@celery_app.task(name="syntaxis.score_clips")
def score_clips(source_id: str | None = None) -> int:
    with SessionLocal() as db:
        return score_all(db)


def start_pipeline(source_id: str, url: str | None):
    return chain(ingest_source.si(source_id, url), detect_moments.si(source_id), analyze_moments.si(source_id),
                 render_clips.si(source_id), upload_and_register.si(source_id),
                 score_clips.si(source_id)).apply_async()


def start_local_pipeline(source_id: str, path: str, title: str | None = None):
    return chain(ingest_local.si(source_id, path, title), detect_moments.si(source_id, True),
                 analyze_moments.si(source_id), render_clips.si(source_id), upload_and_register.si(source_id),
                 score_clips.si(source_id)).apply_async()
