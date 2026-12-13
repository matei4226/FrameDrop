"""Register already-ingested sources: python -m app.register_existing src1 src2
Creates media_sources from meta.json, moments from moments.json, then registers any existing
storage/clips/<src>/<moment>/clip_manifest[_vN].json. Never re-ingests; never touches demo rows."""
import sys

from .config import settings
from .db import SessionLocal, run_migrations
from .models import MediaSource
from . import registry
from .scorer import score_all


def main(ids: list[str]) -> None:
    run_migrations()
    with SessionLocal() as db:
        for sid in ids:
            d = settings.ingest_dir / sid
            meta = registry.load_json(d / "meta.json")
            src = db.get(MediaSource, sid) or MediaSource(id=sid)
            src.source_type, src.url, src.title = meta.get("source_type") or "youtube_vod", meta.get("url"), meta.get("title")
            src.channel, src.duration_sec, src.status, src.meta, src.is_demo = (
                meta.get("channel"), meta.get("duration_sec"), "ready", meta, False)
            db.add(src)
            db.commit()
            am, ac = registry.archive_v1(db, sid)
            if am:
                print(f"{sid}: archived v1 moments={am} clips={ac}")
            data = registry.load_json(d / "moments.json")
            data = data.get("moments", data) if isinstance(data, dict) else data
            sets = {}
            if (d / "moments_sets.json").exists():
                sets = {x["moment_id"]: x.get("set") for x in registry.load_json(d / "moments_sets.json")}
            for m in data:
                if sets.get(m["moment_id"]) and sets[m["moment_id"]] not in m.get("tags", []):
                    m["tags"] = [*m.get("tags", []), sets[m["moment_id"]]]
            n = registry.register_moments(db, sid, data)
            clips = []
            for mf in registry.current_manifests(settings.clips_dir / sid):
                vt, em = registry.variants_meta(mf)
                clips += registry.register_manifest(db, sid, registry.load_json(mf), mf.parent, vt, mf.name, em)
            print(f"{sid}: title={src.title!r} moments={n} clips={len(clips)}")
        score_all(db)


if __name__ == "__main__":
    main(sys.argv[1:])
