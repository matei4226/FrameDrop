"""Optional ASR clean-up for hook generation (sung lyrics produce confident-looking garbage).

`filter_transcript` drops words with ASR probability < MIN_PROB or that are not in an English/Spanish word list
(pyspellchecker dictionaries). `build_extra_context` turns the analysis `why` list and the comments whose
timestamp references fall inside the moment into prompt/grounding text. Used for hooks only: subtitles keep the
original word timings.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

MIN_PROB = 0.6
_spell: dict = {}


def _known(word: str) -> bool:
    if not _spell:
        from spellchecker import SpellChecker
        _spell["en"], _spell["es"] = SpellChecker(language="en"), SpellChecker(language="es")
    w = re.sub(r"[^\w']+", "", word.lower())
    if not w:
        return False
    if w.isdigit():
        return True
    return bool(_spell["en"].known([w]) or _spell["es"].known([w]))


def filter_transcript(transcript: dict, min_prob: float = MIN_PROB) -> dict:
    allw = [w for seg in transcript.get("segments", []) for w in (seg.get("words") or [])]
    # no Romanian dictionary is available: for languages other than en/es only the probability test applies
    use_dict = str(transcript.get("language") or "en") in ("en", "es")
    ok = [float(w.get("prob", 1.0)) >= min_prob and (not use_dict or _known(str(w.get("word", "")))) for w in allw]
    # a surviving word whose neighbours were both rejected is almost always a lucky dictionary hit inside garbage
    keep = {id(w) for i, w in enumerate(allw)
            if ok[i] and not (0 < i < len(allw) - 1 and not ok[i - 1] and not ok[i + 1])}
    segs = [{**seg, "words": [w for w in (seg.get("words") or []) if id(w) in keep]}
            for seg in transcript.get("segments", [])]
    return {**transcript, "segments": segs}


def key_moment_label(moment: dict, ground_truth: dict | None) -> str | None:
    """Nearest user-labelled key moment (ground_truth[source_id].key_moments) to the moment peak, else None."""
    km = ((ground_truth or {}).get(str(moment.get("source_id"))) or {}).get("key_moments") or []
    peak = float(moment["peak_sec"])
    def dist(k):
        if "t_sec" in k:
            return abs(peak - float(k["t_sec"]))
        return 0.0 if k["start_sec"] <= peak <= k["end_sec"] else min(abs(peak - k["start_sec"]), abs(peak - k["end_sec"]))
    best = min(km, key=dist, default=None)
    return best["label"] if best and dist(best) <= 120 else None


def build_extra_context(moment: dict, analysis_path=None, comments_path=None, max_comments: int = 8) -> str:
    lines: list[str] = []
    s, e = float(moment["start_sec"]), float(moment["end_sec"])
    if analysis_path and Path(analysis_path).exists():
        a = json.loads(Path(analysis_path).read_text(encoding="utf-8"))
        lines += [f"- {w['label']}" for w in a.get("why", []) if w.get("label") and w.get("signal") != "speech"]
        refs = [float(w["t_sec"]) for w in a.get("why", []) if w.get("signal") == "comment_refs" and "t_sec" in w]
        if refs:  # only comments pointing at the hot spot the analysis found, not every stamp in the window
            s, e = max(s, min(refs) - 5), min(e, max(refs) + 5)
    if comments_path and Path(comments_path).exists():
        n = 0
        for line in Path(comments_path).read_text(encoding="utf-8").splitlines():
            if not line.strip() or n >= max_comments:
                continue
            c = json.loads(line)
            if any(s <= float(t) <= e for t in c.get("ts_refs") or []):
                lines.append(f"- viewer comment: {str(c.get('text', '')).strip()[:140]}")
                n += 1
    return "\n".join(lines)
