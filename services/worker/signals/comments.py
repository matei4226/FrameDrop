"""Comments normalization and timestamp-reference extraction. Pure functions."""
from __future__ import annotations

import re

TS_RE = re.compile(r"\b(?:(\d{1,2}):)?(\d{1,2}):([0-5]\d)\b")


def extract_ts_refs(text: str, duration: float | None = None) -> list[float]:
    """mm:ss / h:mm:ss -> sorted unique t_sec (float). Refs beyond duration are dropped."""
    out: list[float] = []
    for m in TS_RE.finditer(text or ""):
        h = int(m.group(1)) if m.group(1) else 0
        mi, s = int(m.group(2)), int(m.group(3))
        t = float(h * 3600 + mi * 60 + s)
        if duration is not None and t > duration:
            continue
        if t not in out:
            out.append(t)
    return sorted(out)


def normalize_comments(raw: list[dict], duration: float | None = None) -> list[dict]:
    rows = []
    for c in raw or []:
        text = c.get("text") or ""
        rows.append({
            "comment_id": str(c.get("id", "")),
            "text": text,
            "author": c.get("author") or "",
            "like_count": int(c.get("like_count") or 0),
            "parent": c.get("parent") or "root",
            "ts_refs": extract_ts_refs(text, duration),
        })
    return rows
