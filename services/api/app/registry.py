"""Register worker artifacts (moments.json, clip_manifest.json) into the DB + storage."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from sqlalchemy.orm import Session

from .config import settings
from .models import ClipMetric, DownloadEvent, MediaSource, Moment, UgcClip, utcnow
from .scorer import score_clip
from .storage import get_storage

log = logging.getLogger("syntaxis.registry")


def normalize_tags(raw) -> tuple[list[str], dict]:
    if isinstance(raw, dict):
        tags = [t for t in [raw.get("category"), raw.get("emotion"), *(raw.get("entities") or [])] if t]
        return tags, {k: raw.get(k) for k in ("category", "emotion", "entities") if k in raw}
    return [str(t) for t in (raw or [])], {}


def _resolve(p: str | None, base: Path) -> Path | None:
    if not p:
        return None
    pp = Path(p)
    for cand in ([pp] if pp.is_absolute() else [base / pp, settings.storage_root / pp, settings.repo_root / pp]):
        if cand.is_file():
            return cand
    return None


def find_preview(mp4: Path, base_dir: Path) -> Path | None:
    """preview.json (mp4 -> preview, dict or list of {mp4,preview}) else <stem>_preview.mp4 next to the mp4."""
    pj = base_dir / "preview.json"
    if pj.exists():
        try:
            data = load_json(pj)
            if isinstance(data, dict) and isinstance(data.get("previews"), (dict, list)):
                data = data["previews"]
            pairs = data.items() if isinstance(data, dict) else [(x.get("mp4"), x.get("preview")) for x in data]
            for k, v in pairs:
                if k and v and Path(str(k)).name == mp4.name:
                    r = _resolve(str(v), base_dir)
                    if r:
                        return r
        except Exception as e:  # noqa: BLE001
            log.warning("bad preview.json in %s: %s", base_dir, e)
    cand = mp4.with_name(f"{mp4.stem}_preview.mp4")
    return cand if cand.is_file() else None


def register_moments(db: Session, source_id: str, moments: list[dict]) -> int:
    n = 0
    for m in moments:
        row = db.get(Moment, m["moment_id"]) or Moment(id=m["moment_id"], source_id=source_id)
        row.start_sec, row.end_sec, row.peak_sec = m["start_sec"], m["end_sec"], m["peak_sec"]
        row.hype_score = m.get("hype_score", 0.0)
        row.signal_breakdown = m.get("signal_breakdown", {})
        row.context_summary = m.get("context_summary", "")
        row.tags = m.get("tags", [])
        db.add(row)
        n += 1
    db.commit()
    return n


def register_manifest(db: Session, source_id: str, manifest: dict, base_dir: Path,
                      variants_tags: dict | None = None, manifest_name: str | None = None,
                      extra_meta: dict | None = None) -> list[str]:
    """Upload mp4/ass/thumb to storage, upsert ugc_clips (status ready), score. Returns clip ids."""
    st = get_storage()
    moment_id = manifest["moment_id"]
    moment = db.get(Moment, moment_id)
    if moment is None:
        raise ValueError(f"moment {moment_id} not registered")
    ids: list[str] = []
    new_ids: list[str] = []
    for item in manifest.get("clips", []):
        cid = f"{moment_id}_{item['variant_code']}"
        existing = db.get(UgcClip, cid)
        if existing and existing.status == "archived":
            continue  # manually archived/dropped clips are never resurrected by re-registration
        mp4 = _resolve(item.get("mp4"), base_dir)
        prev = find_preview(mp4, base_dir) if mp4 else None
        if existing and manifest_name and (existing.tag_meta or {}).get("manifest") == manifest_name \
                and (existing.preview_key or prev is None) \
                and all((existing.tag_meta or {}).get(k) == v for k, v in (extra_meta or {}).items()) \
                and existing.status in ("ready", "published"):
            ids.append(cid)  # idempotent: same moment + same manifest version already registered
            continue
        if mp4 is None:
            continue  # nothing to publish
        prefix = f"{source_id}/{moment_id}"
        vkey = st.put_file(mp4, f"{prefix}/{mp4.name}")
        ass = _resolve(item.get("ass"), base_dir)
        thumb = _resolve(item.get("thumb"), base_dir)
        akey = st.put_file(ass, f"{prefix}/{ass.name}") if ass else None
        tkey = st.put_file(thumb, f"{prefix}/{thumb.name}") if thumb else None
        pkey = st.put_file(prev, f"{prefix}/{prev.name}") if prev else None
        tags, tag_meta = normalize_tags(item.get("tags") or variants_tags)
        tags = list(dict.fromkeys([*tags, *(moment.tags or [])]))  # artist set etc. from the moment
        if manifest_name:
            tag_meta["manifest"] = manifest_name
        tag_meta.update(extra_meta or {})  # e.g. fallback / model from variants file
        clip = db.get(UgcClip, cid) or UgcClip(id=cid, moment_id=moment_id, source_id=source_id,
                                                variant_code=item["variant_code"], status="processing")
        clip.hook_text = item.get("hook_text", "")
        clip.caption_text = item.get("caption_text", "")
        clip.tags, clip.tag_meta = tags, tag_meta
        clip.video_key, clip.thumb_key, clip.ass_key, clip.preview_key = vkey, tkey, akey, pkey
        clip.duration_sec = item.get("duration_sec")
        clip.width, clip.height = item.get("width", 1080), item.get("height", 1920)
        clip.hype_score = moment.hype_score
        was_ready = existing is not None and existing.status in ("ready", "published")
        clip.status = "ready"
        clip.updated_at = utcnow()
        db.add(clip)
        db.flush()
        db.refresh(clip)
        score_clip(db, clip)
        ids.append(cid)
        if not was_ready:
            new_ids.append(cid)
    db.commit()
    if new_ids:
        try:  # TIKTOK_AUTO_DRAFT=1; never lets a TikTok problem break registration
            from .tiktok import auto_enqueue
            auto_enqueue(new_ids)
        except Exception as e:  # noqa: BLE001
            log.warning("tiktok auto-draft enqueue failed: %s", type(e).__name__)
    return ids


def current_manifests(base: Path) -> list[Path]:
    """Per moment folder pick the highest clip_manifest[_vN].json (PIPELINE.md versioning rule)."""
    out = []
    for d in sorted(p for p in base.glob("*") if p.is_dir() and not p.name.startswith("_")) if base.exists() else []:
        best, best_n = None, -1
        pin = d / "PINNED_MANIFEST.txt"
        if pin.exists():
            name = (pin.read_text(encoding="utf-8").strip().splitlines() or [""])[0].strip()
            if name and (d / name).is_file():
                out.append(d / name)
                continue
            log.warning("PINNED_MANIFEST.txt in %s names missing file %r; using highest version", d, name)
        for f in d.glob("clip_manifest*.json"):
            m = re.fullmatch(r"clip_manifest(?:_v(\d+))?\.json", f.name)
            if m and (n := int(m.group(1) or 1)) > best_n:
                best, best_n = f, n
        if best:
            out.append(best)
    return out


def variants_meta(manifest_path: Path) -> tuple[dict | None, dict]:
    """variants[_vN].json matching clip_manifest[_vN].json -> (tags, {fallback, model})."""
    vf = manifest_path.with_name(manifest_path.name.replace("clip_manifest", "variants"))
    if not vf.exists():
        return None, {}
    v = load_json(vf)
    return v.get("tags"), {"fallback": bool(v.get("fallback", False)), "model": v.get("model")}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def set_source_status(db: Session, source_id: str, status: str, error: str | None = None) -> None:
    s = db.get(MediaSource, source_id)
    if s:
        s.status, s.error = status, error
        db.commit()


def archive_v1(db: Session, source_id: str) -> tuple[int, int]:
    """One-time: rename this source's existing moments/clips to v1_<id>, clips -> status archived, copy published
    files under 'v1/<key>' so re-renders cannot overwrite them. Skipped if v1_ rows already exist for the source."""
    if db.query(Moment).filter(Moment.source_id == source_id, Moment.id.like("v1\\_%", escape="\\")).count():
        return 0, 0
    st = get_storage()
    moments = db.query(Moment).filter(Moment.source_id == source_id).all()
    nm = nc = 0
    for m in moments:
        db.add(Moment(id=f"v1_{m.id}", source_id=m.source_id, start_sec=m.start_sec, end_sec=m.end_sec,
                      peak_sec=m.peak_sec, hype_score=m.hype_score, signal_breakdown=m.signal_breakdown,
                      context_summary=f"[superseded v1] {m.context_summary}", tags=m.tags, created_at=m.created_at))
        db.flush()
        for c in db.query(UgcClip).filter(UgcClip.moment_id == m.id).all():
            keys = {}
            for col in ("video_key", "thumb_key", "ass_key"):
                k = getattr(c, col)
                lp = st.local_path(k) if k else None
                keys[col] = st.put_file(lp, f"v1/{k}") if lp else k
            nid = f"v1_{c.id}"
            db.add(UgcClip(id=nid, moment_id=f"v1_{m.id}", source_id=c.source_id, variant_code=c.variant_code,
                           hook_text=c.hook_text, caption_text=c.caption_text, tags=c.tags, tag_meta=c.tag_meta,
                           status="archived", rank_score=c.rank_score, hype_score=c.hype_score, features=c.features,
                           duration_sec=c.duration_sec, width=c.width, height=c.height,
                           download_count=c.download_count, is_demo=c.is_demo, created_at=c.created_at, **keys))
            db.flush()
            db.query(ClipMetric).filter(ClipMetric.clip_id == c.id).update({"clip_id": nid})
            db.query(DownloadEvent).filter(DownloadEvent.clip_id == c.id).update({"clip_id": nid})
            db.flush()
            db.delete(c)
            nc += 1
        db.flush()
        db.delete(m)
        nm += 1
    db.commit()
    return nm, nc
