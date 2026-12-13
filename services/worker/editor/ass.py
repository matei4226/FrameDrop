"""ASS subtitle generation: hook banner + word-highlight captions (clip-local time)."""
from __future__ import annotations

import re
from typing import Iterable

from .timing import to_clip_local

W, H = 1080, 1920
HOOK_STRONG_SEC = 3.5
MAX_GROUP = 4
GAP_BREAK = 0.7
MIN_EVENT = 0.05

WHITE = "&H00FFFFFF&"
HIGHLIGHT = "&H0000E5FF&"  # BGR -> warm yellow

HEADER = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: None

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,Arial,78,&H00FFFFFF,&H00FFFFFF,&H00301810,&H00000000,-1,0,0,0,100,100,0,0,3,16,0,8,90,90,260,1
Style: HookSmall,Arial,46,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,8,90,90,250,1
Style: Caption,Arial,74,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,70,70,520,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def escape_ass(text: str) -> str:
    """Neutralise ASS control characters in user text."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)
    text = text.replace("\\", "/").replace("{", "(").replace("}", ")")
    text = re.sub(r"\s*\r?\n\s*", "\\\\N", text)  # real newlines -> ASS hard break
    return text.strip()


def fmt_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def clip_words(words: Iterable[dict], trim_start: float, trim_end: float) -> list[dict]:
    """Words overlapping the trim window, mapped to clip-local time and clamped to [0, dur]."""
    dur = trim_end - trim_start
    out = []
    for w in sorted(words, key=lambda x: float(x["start"])):
        text = str(w.get("word", "")).strip()
        s, e = float(w["start"]), float(w["end"])
        if not text or e <= trim_start or s >= trim_end:
            continue
        ls = max(0.0, to_clip_local(s, trim_start))
        le = min(dur, to_clip_local(e, trim_start))
        if le - ls < MIN_EVENT:
            le = min(dur, ls + MIN_EVENT)
            if le - ls < MIN_EVENT / 2:
                continue
        out.append({"word": text, "start": ls, "end": le})
    return out


def group_words(words: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        brk = (
            nxt is None
            or len(cur) >= MAX_GROUP
            or (len(cur) >= 2 and re.search(r"[.!?,;:]$", w["word"]) is not None)
            or nxt["start"] - w["end"] > GAP_BREAK
        )
        if brk:
            groups.append(cur)
            cur = []
    return groups


def caption_events(words: list[dict]) -> list[tuple[float, float, str]]:
    events = []
    groups = group_words(words)
    for gi, g in enumerate(groups):
        next_group_start = groups[gi + 1][0]["start"] if gi + 1 < len(groups) else None
        for i, w in enumerate(g):
            t0 = w["start"]
            t1 = g[i + 1]["start"] if i + 1 < len(g) else w["end"]
            if next_group_start is not None:
                t1 = min(t1, next_group_start)
            t1 = max(t1, t0 + MIN_EVENT)
            parts = []
            for j, x in enumerate(g):
                tx = escape_ass(x["word"])
                parts.append(f"{{\\c{HIGHLIGHT}}}{tx}{{\\c{WHITE}}}" if j == i else tx)
            events.append((t0, t1, " ".join(parts)))
    return events


def build_ass(hook_text: str, words: Iterable[dict], trim_start: float, trim_end: float) -> str:
    """Return full .ass text. `words` carry SOURCE-timeline seconds; output is clip-local."""
    dur = trim_end - trim_start
    hook = escape_ass(hook_text)
    lines = [HEADER.rstrip("\n")]
    if hook:
        strong_end = min(HOOK_STRONG_SEC, dur)
        lines.append(f"Dialogue: 1,{fmt_time(0)},{fmt_time(strong_end)},Hook,,0,0,0,,{{\\fad(150,250)}}{hook}")
        if dur - strong_end > 0.1:
            lines.append(f"Dialogue: 1,{fmt_time(strong_end)},{fmt_time(dur)},HookSmall,,0,0,0,,{{\\fad(250,0)}}{hook}")
    for t0, t1, text in caption_events(clip_words(words, trim_start, trim_end)):
        lines.append(f"Dialogue: 0,{fmt_time(t0)},{fmt_time(t1)},Caption,,0,0,0,,{text}")
    return "\n".join(lines) + "\n"


def caption_text(words: Iterable[dict], trim_start: float, trim_end: float) -> str:
    return " ".join(w["word"] for w in clip_words(words, trim_start, trim_end))
