"""Processing windows for long local films: key moments (ground_truth.json) -> merged +-half windows -> process_windows.json.
All times stay on the ORIGINAL film timeline (video.mp4 is the untouched film, so no offset map is needed)."""
from __future__ import annotations

from pathlib import Path

from .util import read_json, write_json


def build_windows(key_moments: list[dict], duration: float, half: float = 150.0) -> list[list[float]]:
    spans = []
    for k in key_moments:
        a = float(k.get("start_sec", k.get("t_sec", 0.0)))
        b = float(k.get("end_sec", k.get("t_sec", a)))
        spans.append((max(0.0, a - half), min(duration, b + half)))
    spans.sort()
    merged: list[list[float]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def write_process_windows(out_dir, source_id: str, language: str | None, gt_path: str | None, half: float = 150.0) -> dict:
    out_dir = Path(out_dir)
    meta_p = out_dir / "meta.json"
    meta = read_json(meta_p, {}) or {}
    if language:
        meta["language"] = language
        write_json(meta_p, meta)
    if not gt_path:
        return {"language": language}
    gt = read_json(Path(gt_path), {}) or {}
    kms = (gt.get(source_id) or {}).get("key_moments") or []
    dur = float(meta.get("duration_sec") or 0.0)
    wins = build_windows(kms, dur, half)
    spec = {"source_id": source_id, "half_sec": half, "windows": wins, "priors": kms,
            "note": "times on the original film timeline; video.mp4 is a hard link to storage/raw/..."}
    write_json(out_dir / "process_windows.json", spec)
    return spec
