"""Seed DEMO rows (is_demo=true, source ids prefixed 'demo', titles prefixed '[DEMO]').
Run: python -m app.seed [--reset]   (from services/api).  Files go to storage/published/demo/ (own folder)."""
from __future__ import annotations

import random
import struct
import sys
import zlib

from sqlalchemy import delete

from .config import settings
from .db import SessionLocal, run_migrations
from .models import (ClipMetric, DownloadEvent, MediaSource, Moment, SignalEvent, UgcClip, utcnow)
from .scorer import get_active_weights, score_clip

CATS = ["drop", "crowd_roar", "punchline", "backstage_moment", "plot_twist", "chorus_peak"]
EMOS = ["hype", "shock", "funny", "intense", "wholesome"]
HOOKS = ["Nobody expected this drop", "The crowd completely lost it", "Wait for the punchline", "This changed the whole set",
         "Chat went absolutely wild", "Three seconds before chaos", "The moment everyone screamed", "He actually said it live",
         "Best 20 seconds of the night", "You hear that bass?", "Plot twist nobody saw", "The chorus hits different"]
SOURCES = [("demo1", "[DEMO] Festival Night Live Set", "Demo Channel A", 5400.0),
           ("demo2", "[DEMO] Late Night Stream Highlights", "Demo Channel B", 7200.0)]


def _png(path, rgb, w=108, h=192) -> None:
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def seed(reset: bool = False, n_per_source: int = 6) -> int:
    run_migrations()
    rnd = random.Random(42)
    root = settings.storage_root / "published" / "demo"
    with SessionLocal() as db:
        if reset:
            db.execute(delete(DownloadEvent).where(DownloadEvent.clip_id.like("demo%")))
            db.execute(delete(ClipMetric).where(ClipMetric.clip_id.like("demo%")))
            db.execute(delete(UgcClip).where(UgcClip.id.like("demo%")))
            db.execute(delete(Moment).where(Moment.id.like("demo%")))
            db.execute(delete(SignalEvent).where(SignalEvent.source_id.like("demo%")))
            db.execute(delete(MediaSource).where(MediaSource.id.like("demo%")))
            db.commit()
        weights = get_active_weights(db)
        created = 0
        for si, (sid, title, chan, dur) in enumerate(SOURCES):
            if db.get(MediaSource, sid):
                continue
            db.add(MediaSource(id=sid, source_type="youtube_vod", url=f"demo://{sid}", title=title, channel=chan,
                               duration_sec=dur, status="ready", is_demo=True, meta={"demo": True}))
            db.flush()
            for i in range(1, n_per_source + 1):
                mid = f"{sid}_m{i:03d}"
                peak = round(rnd.uniform(300, dur - 300), 1)
                hype = round(rnd.uniform(0.45, 0.97), 2)
                db.add(Moment(id=mid, source_id=sid, start_sec=peak - 14, end_sec=peak + 18, peak_sec=peak,
                              hype_score=hype, context_summary=f"[DEMO] chat spike near {int(peak // 60)}:{int(peak % 60):02d}",
                              signal_breakdown=dict(chat_z=round(rnd.random(), 2), hype=round(rnd.random(), 2),
                                                    boost=round(rnd.random() * 0.3, 2), audio_rms_z=round(rnd.random(), 2),
                                                    bass_score=round(rnd.random(), 2), crowd_burst=round(rnd.random(), 2),
                                                    asr_hit=float(rnd.random() > 0.3), comment_ts_refs=rnd.randint(0, 5)),
                              tags=[]))
                db.flush()
                for v, (style, dmin, dmax) in {"A": ("fast_hook", 15, 22), "B": ("story_context", 25, 40)}.items():
                    cid = f"{mid}_{v}"
                    cat, emo = rnd.choice(CATS), rnd.choice(EMOS)
                    base = f"demo/{sid}/{mid}"
                    mp4 = root / sid / mid / f"{v}.mp4"
                    mp4.parent.mkdir(parents=True, exist_ok=True)
                    mp4.write_bytes(b"DEMO PLACEHOLDER - not a real video\n")
                    _png(root / sid / mid / f"{v}.png", [rnd.randint(40, 220) for _ in range(3)])
                    clip = UgcClip(
                        id=cid, moment_id=mid, source_id=sid, variant_code=v, hook_text=rnd.choice(HOOKS),
                        caption_text="[DEMO]", tags=[cat, emo, "demo"], tag_meta=dict(category=cat, emotion=emo, entities=[]),
                        status="ready", hype_score=hype, video_key=f"{base}/{v}.mp4", thumb_key=f"{base}/{v}.png",
                        duration_sec=float(rnd.randint(dmin, dmax)), download_count=rnd.randint(0, 40), is_demo=True,
                        created_at=utcnow())
                    db.add(clip)
                    db.flush()
                    db.refresh(clip)
                    score_clip(db, clip, weights.weights)
                    created += 1
        db.commit()
    return created


if __name__ == "__main__":
    print("demo clips created:", seed(reset="--reset" in sys.argv))
