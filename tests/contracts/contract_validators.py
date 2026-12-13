"""Independent contract validators (stdlib only).

Written from docs/IMPLEMENTATION_PLAN.md section 4 and docs/contracts/PIPELINE.md.
Deliberately does NOT import packages/schemas so it can cross-check their output.

Every validate_* function returns a Report with .errors (contract violations) and
.warnings (suspicious but tolerated, e.g. plan/golden mismatches). Report is falsy
when it has errors:   `rep = validate_moment(m); assert rep, rep.errors`.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

EPS = 1e-6
TRIM_EXTEND_SEC = 10.0
NMS_MAX_IOU = 0.4
VARIANT_RANGES = {"A": (15.0, 22.0), "B": (25.0, 40.0)}
CATEGORIES = {"drop", "crowd_roar", "punchline", "backstage_moment", "plot_twist", "chorus_peak"}
EMOTIONS = {"hype", "shock", "funny", "intense", "wholesome"}
MANIFEST_W, MANIFEST_H = 1080, 1920
WORD_TOL = 0.05  # seconds of slack for ASR word edges vs segment edges
MOMENT_ID_RE = re.compile(r"^[A-Za-z0-9]+_m\d{3,}$")
BREAKDOWN_KEYS = ["chat_z", "hype", "boost", "audio_rms_z", "bass_score", "crowd_burst",
                  "asr_hit", "comment_ts_refs"]
SIGNAL_KEYS = ["t_sec", "chat_z", "hype", "questions", "boost", "rms_z", "bass", "crowd",
               "asr_density", "key_line", "social_score", "audio_text_score", "score"]


@dataclass
class Report:
    name: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def err(self, msg: str) -> None:
        self.errors.append(f"{self.name}: {msg}" if self.name else msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(f"{self.name}: {msg}" if self.name else msg)

    def extend(self, other: "Report") -> "Report":
        self.errors += other.errors
        self.warnings += other.warnings
        return self

    def __bool__(self) -> bool:  # truthy == valid
        return not self.errors

    def __str__(self) -> str:
        return "OK" if self else "; ".join(self.errors)


# ----------------------------------------------------------------- primitives
def is_num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def is_str(x: Any) -> bool:
    return isinstance(x, str)


def _req(rep: Report, obj: Any, key: str, pred, desc: str, where: str = "") -> Any:
    if not isinstance(obj, dict):
        rep.err(f"{where or 'object'} is not an object")
        return None
    if key not in obj:
        rep.err(f"{where}missing field '{key}'")
        return None
    if not pred(obj[key]):
        rep.err(f"{where}field '{key}' must be {desc}, got {obj[key]!r}")
        return None
    return obj[key]


def temporal_iou(a: tuple[float, float], b: tuple[float, float]) -> float:
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    union = (a[1] - a[0]) + (b[1] - b[0]) - inter
    return inter / union if union > 0 else 0.0


# --------------------------------------------------------------------- moment
def validate_moment(m: Any, name: str = "moment") -> Report:
    r = Report(name)
    if not isinstance(m, dict):
        r.err("not an object")
        return r
    mid = _req(r, m, "moment_id", is_str, "a string")
    sid = _req(r, m, "source_id", is_str, "a string")
    if mid and not MOMENT_ID_RE.match(mid):
        r.err(f"moment_id {mid!r} does not match <source>_m<NNN>")
    if mid and sid and not mid.startswith(sid + "_m"):
        r.err(f"moment_id {mid!r} does not start with source_id {sid!r}_m")
    s = _req(r, m, "start_sec", is_num, "a finite number")
    e = _req(r, m, "end_sec", is_num, "a finite number")
    p = _req(r, m, "peak_sec", is_num, "a finite number")
    h = _req(r, m, "hype_score", is_num, "a finite number")
    if s is not None and s < 0:
        r.err(f"start_sec negative ({s})")
    if s is not None and e is not None and not s < e:
        r.err(f"start_sec {s} must be < end_sec {e}")
    if None not in (s, e, p) and not (s - EPS <= p <= e + EPS):
        r.err(f"peak_sec {p} outside [{s}, {e}]")
    if h is not None and not (0.0 <= h <= 1.0):
        r.err(f"hype_score {h} outside [0,1]")
    sb = _req(r, m, "signal_breakdown", lambda v: isinstance(v, dict), "an object")
    if sb is not None:
        for k in BREAKDOWN_KEYS:
            if k not in sb:
                r.err(f"signal_breakdown missing '{k}'")
            elif not is_num(sb[k]):
                r.err(f"signal_breakdown['{k}'] not numeric: {sb[k]!r}")
    _req(r, m, "context_summary", is_str, "a string")
    tags = _req(r, m, "tags", lambda v: isinstance(v, list), "a list")
    if tags is not None and not all(is_str(t) for t in tags):
        r.err("tags must be a list of strings")
    return r


def validate_moments(moments: Any, name: str = "moments.json", max_iou: float = NMS_MAX_IOU) -> Report:
    r = Report(name)
    if not isinstance(moments, list):
        r.err("moments.json must be a JSON list")
        return r
    ids = set()
    valid: list[dict] = []
    for i, m in enumerate(moments):
        sub = validate_moment(m, f"[{i}]")
        r.extend(sub)
        if sub:
            valid.append(m)
        mid = m.get("moment_id") if isinstance(m, dict) else None
        if mid in ids:
            r.err(f"duplicate moment_id {mid}")
        ids.add(mid)
    for i in range(len(valid)):
        for j in range(i + 1, len(valid)):
            a, b = valid[i], valid[j]
            iou = temporal_iou((a["start_sec"], a["end_sec"]), (b["start_sec"], b["end_sec"]))
            if iou > max_iou + EPS:
                r.err(f"NMS violated: {a['moment_id']} vs {b['moment_id']} IoU={iou:.3f} > {max_iou}")
    return r


# ------------------------------------------------------------------- variants
def validate_variants(v: Any, moment: dict | None = None, name: str = "variants.json",
                      strict_hook_words: bool = True) -> Report:
    r = Report(name)
    if not isinstance(v, dict):
        r.err("not an object")
        return r
    mid = _req(r, v, "moment_id", is_str, "a string")
    if moment is not None and mid is not None and mid != moment.get("moment_id"):
        r.err(f"moment_id {mid!r} != moment {moment.get('moment_id')!r}")
    _req(r, v, "model", is_str, "a string")
    _req(r, v, "fallback", lambda x: isinstance(x, bool), "a bool")
    vs = _req(r, v, "variants", lambda x: isinstance(x, list) and len(x) > 0, "a non-empty list")
    codes = []
    for i, it in enumerate(vs or []):
        w = f"variants[{i}]: "
        code = _req(r, it, "variant_code", lambda x: x in VARIANT_RANGES, "'A' or 'B'", w)
        codes.append(code)
        _req(r, it, "style", is_str, "a string", w)
        hook = _req(r, it, "hook_text", lambda x: is_str(x) and x.strip() != "", "a non-empty string", w)
        if hook:
            n = len(hook.split())
            if strict_hook_words and not (5 <= n <= 8):
                r.err(f"{w}hook_text has {n} words, plan says 5-8: {hook!r}")
        ts = _req(r, it, "trim_start_sec", is_num, "a number", w)
        te = _req(r, it, "trim_end_sec", is_num, "a number", w)
        _req(r, it, "start_on_peak", lambda x: isinstance(x, bool), "a bool", w)
        if ts is None or te is None:
            continue
        if not ts < te:
            r.err(f"{w}trim_start {ts} >= trim_end {te}")
            continue
        if code in VARIANT_RANGES:
            lo, hi = VARIANT_RANGES[code]
            d = te - ts
            if not (lo - EPS <= d <= hi + EPS):
                r.err(f"{w}variant {code} duration {d:.2f}s outside [{lo},{hi}]")
        if moment is not None and isinstance(moment, dict) and is_num(moment.get("peak_sec")):
            pk, ms, me = moment["peak_sec"], moment["start_sec"], moment["end_sec"]
            if not (ts - EPS <= pk <= te + EPS):
                r.err(f"{w}trim [{ts},{te}] does not contain peak {pk}")
            if ts < ms - TRIM_EXTEND_SEC - EPS or te > me + TRIM_EXTEND_SEC + EPS:
                r.err(f"{w}trim [{ts},{te}] outside moment [{ms},{me}] +-{TRIM_EXTEND_SEC}s")
            if it.get("start_on_peak") is True and abs(ts - pk) > 3.0:
                r.warn(f"{w}start_on_peak true but trim_start is {abs(ts-pk):.1f}s from peak")
    if vs is not None and len(set(codes)) != len(codes):
        r.err(f"duplicate variant_code in {codes}")
    if vs is not None and set(codes) != set(VARIANT_RANGES):
        r.warn(f"variant codes {sorted(c for c in codes if c)} (plan example has A and B)")
    tags = _req(r, v, "tags", lambda x: isinstance(x, dict), "an object")
    if tags is not None:
        _req(r, tags, "category", lambda x: x in CATEGORIES, f"one of {sorted(CATEGORIES)}", "tags.")
        _req(r, tags, "emotion", lambda x: x in EMOTIONS, f"one of {sorted(EMOTIONS)}", "tags.")
        _req(r, tags, "entities", lambda x: isinstance(x, list) and all(is_str(e) for e in x),
             "a list of strings", "tags.")
    return r


# ------------------------------------------------------------------- manifest
def validate_manifest(mf: Any, name: str = "clip_manifest.json", moment: dict | None = None) -> Report:
    r = Report(name)
    if not isinstance(mf, dict):
        r.err("not an object")
        return r
    mid = _req(r, mf, "moment_id", is_str, "a string")
    if moment is not None and mid is not None and mid != moment.get("moment_id"):
        r.err(f"moment_id {mid!r} != moment {moment.get('moment_id')!r}")
    clips = _req(r, mf, "clips", lambda x: isinstance(x, list) and len(x) > 0, "a non-empty list")
    seen = set()
    for i, c in enumerate(clips or []):
        w = f"clips[{i}]: "
        code = _req(r, c, "variant_code", lambda x: x in VARIANT_RANGES, "'A' or 'B'", w)
        if code in seen:
            r.err(f"{w}duplicate variant_code {code}")
        seen.add(code)
        _req(r, c, "hook_text", lambda x: is_str(x) and x.strip() != "", "a non-empty string", w)
        _req(r, c, "caption_text", is_str, "a string", w)
        for k in ("mp4", "ass", "thumb"):
            _req(r, c, k, lambda x: is_str(x) and x != "", "a non-empty path string", w)
        d = _req(r, c, "duration_sec", lambda x: is_num(x) and x > 0, "a positive number", w)
        _req(r, c, "width", lambda x: x == MANIFEST_W and not isinstance(x, bool), f"{MANIFEST_W}", w)
        _req(r, c, "height", lambda x: x == MANIFEST_H and not isinstance(x, bool), f"{MANIFEST_H}", w)
        tg = c.get("tags") if isinstance(c, dict) else None
        if tg is None:
            r.err(f"{w}missing field 'tags'")
        elif not isinstance(tg, (dict, list)):
            r.err(f"{w}tags must be object or list")
        if d is not None and code in VARIANT_RANGES:
            lo, hi = VARIANT_RANGES[code]
            # rendered duration may differ slightly from trim; allow 1s slack
            if not (lo - 1.0 <= d <= hi + 1.0):
                r.err(f"{w}duration_sec {d} far outside variant {code} range [{lo},{hi}]")
    return r


# ------------------------------------------------------------ jsonl / transcript
def read_jsonl(path: Path) -> tuple[list[Any], list[str]]:
    rows, errs = [], []
    with open(path, "r", encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as ex:
                errs.append(f"line {n}: invalid JSON ({ex.msg})")
    return rows, errs


def _validate_chat_msg(r: Report, m: Any, w: str, require_badges: bool) -> None:
    _req(r, m, "t_sec", lambda x: is_num(x) and x >= 0, "a non-negative number", w)
    _req(r, m, "text", is_str, "a string", w)
    _req(r, m, "author", is_str, "a string", w)
    _req(r, m, "is_superchat", lambda x: isinstance(x, bool), "a bool", w)
    _req(r, m, "amount", lambda x: is_num(x) and x >= 0, "a non-negative number", w)
    if isinstance(m, dict):
        if "badges" in m:
            if not (isinstance(m["badges"], list) and all(is_str(b) for b in m["badges"])):
                r.err(f"{w}badges must be a list of strings")
        elif require_badges:
            r.err(f"{w}missing field 'badges'")


def validate_chat_rows(rows: list[Any], name: str = "chat.jsonl") -> Report:
    """Normalized chat (plan 4.1): t_sec, text, author, is_superchat, amount, badges[]."""
    r = Report(name)
    prev = -math.inf
    for i, m in enumerate(rows):
        _validate_chat_msg(r, m, f"line {i+1}: ", require_badges=True)
        t = m.get("t_sec") if isinstance(m, dict) else None
        if is_num(t):
            if t < prev - EPS:
                r.err(f"line {i+1}: t_sec {t} not monotonic (prev {prev})")
            prev = max(prev, t)
    return r


def validate_chat_file(path: Path) -> Report:
    rows, errs = read_jsonl(path)
    r = validate_chat_rows(rows, Path(path).name)
    for e in errs:
        r.err(e)
    return r


def validate_chat_slice(cs: Any, moment: dict | None = None, name: str = "chat_slice.json") -> Report:
    """chat_slice_<moment_id>.json: {moment_id, messages:[...]} ; plan: top 15-30 messages."""
    r = Report(name)
    if not isinstance(cs, dict):
        r.err("not an object")
        return r
    mid = _req(r, cs, "moment_id", is_str, "a string")
    if moment and mid and mid != moment.get("moment_id"):
        r.err(f"moment_id {mid!r} != moment {moment.get('moment_id')!r}")
    msgs = _req(r, cs, "messages", lambda x: isinstance(x, list), "a list")
    if msgs is not None:
        if len(msgs) > 30:
            r.err(f"{len(msgs)} messages, plan says at most 30")
        elif len(msgs) < 15:
            r.warn(f"{len(msgs)} messages; plan says top 15-30 (tolerated: small/quiet moments)")
        prev = -math.inf
        for i, m in enumerate(msgs):
            _validate_chat_msg(r, m, f"messages[{i}]: ", require_badges=False)
            t = m.get("t_sec") if isinstance(m, dict) else None
            if is_num(t):
                if t < prev - EPS:
                    r.warn(f"messages[{i}]: t_sec not sorted ascending")
                prev = max(prev, t)
                if moment and is_num(moment.get("start_sec")) and not (
                        moment["start_sec"] - 60 <= t <= moment["end_sec"] + 60):
                    r.warn(f"messages[{i}]: t_sec {t} far from moment window")
    return r


def validate_comments_rows(rows: list[Any], name: str = "comments.jsonl") -> Report:
    r = Report(name)
    ids = set()
    for i, c in enumerate(rows):
        w = f"line {i+1}: "
        cid = _req(r, c, "comment_id", is_str, "a string", w)
        if cid in ids:
            r.err(f"{w}duplicate comment_id {cid}")
        ids.add(cid)
        _req(r, c, "text", is_str, "a string", w)
        _req(r, c, "author", is_str, "a string", w)
        _req(r, c, "like_count", lambda x: isinstance(x, int) and not isinstance(x, bool) and x >= 0,
             "a non-negative int", w)
        if isinstance(c, dict):
            if "parent" not in c:
                r.err(f"{w}missing field 'parent'")
            elif c["parent"] is not None and not is_str(c["parent"]):
                r.err(f"{w}parent must be null or string")
        _req(r, c, "ts_refs", lambda x: isinstance(x, list) and all(is_num(t) and t >= 0 for t in x),
             "a list of non-negative numbers", w)
    return r


def validate_comments_file(path: Path) -> Report:
    rows, errs = read_jsonl(path)
    r = validate_comments_rows(rows, Path(path).name)
    for e in errs:
        r.err(e)
    return r


def validate_transcript(t: Any, name: str = "transcript.json", duration: float | None = None) -> Report:
    r = Report(name)
    segs = _req(r, t, "segments", lambda x: isinstance(x, list), "a list")
    prev_start = -math.inf
    for i, s in enumerate(segs or []):
        w = f"segments[{i}]: "
        st = _req(r, s, "start", lambda x: is_num(x) and x >= 0, "a non-negative number", w)
        en = _req(r, s, "end", lambda x: is_num(x) and x >= 0, "a non-negative number", w)
        _req(r, s, "text", is_str, "a string", w)
        if st is not None and en is not None:
            if en < st:
                r.err(f"{w}end {en} < start {st}")
            if st < prev_start - EPS:
                r.err(f"{w}start {st} not monotonic (prev {prev_start})")
            prev_start = max(prev_start, st)
            if duration is not None and en > duration + 1.0:
                r.err(f"{w}end {en} beyond media duration {duration}")
        words = _req(r, s, "words", lambda x: isinstance(x, list), "a list (word_timestamps=True)", w)
        prev_w = -math.inf
        for j, wd in enumerate(words or []):
            ww = f"{w}words[{j}]: "
            _req(r, wd, "word", is_str, "a string", ww)
            ws = _req(r, wd, "start", lambda x: is_num(x) and x >= 0, "a non-negative number", ww)
            we = _req(r, wd, "end", lambda x: is_num(x) and x >= 0, "a non-negative number", ww)
            _req(r, wd, "prob", lambda x: is_num(x) and 0 <= x <= 1, "a number in [0,1]", ww)
            if None in (ws, we):
                continue
            if we < ws:
                r.err(f"{ww}end {we} < start {ws}")
            if st is not None and en is not None and (ws < st - WORD_TOL or we > en + WORD_TOL):
                r.err(f"{ww}[{ws},{we}] outside segment [{st},{en}]")
            if ws < prev_w - EPS:
                r.err(f"{ww}start {ws} not monotonic (prev {prev_w})")
            prev_w = max(prev_w, ws)
    return r


def validate_meta(meta: Any, name: str = "meta.json") -> Report:
    r = Report(name)
    local = isinstance(meta, dict) and meta.get("source_type") == "local_file"  # ANALYSIS.md s4: no video_id/url/channel
    opt = lambda x: x is None or is_str(x)  # noqa: E731
    for k, pred, d in [("source_id", is_str, "a string"), ("video_id", opt if local else is_str, "a string"),
                       ("url", opt if local else is_str, "a string"), ("title", is_str, "a string"),
                       ("channel", opt if local else is_str, "a string"),
                       ("duration_sec", lambda x: is_num(x) and x > 0, "a positive number"),
                       ("chapters", lambda x: isinstance(x, list), "a list")]:
        _req(r, meta, k, pred, d)
    if isinstance(meta, dict) and "uploaded_at" not in meta:
        r.warn("meta has no 'uploaded_at' (plan 4.1 lists it)")
    return r


def validate_signals_rows(rows: Iterable[dict], name: str = "signals") -> Report:
    r = Report(name)
    prev = -math.inf
    for i, row in enumerate(rows):
        for k in SIGNAL_KEYS:
            if k not in row:
                r.err(f"row {i}: missing '{k}'")
            elif not is_num(row[k]):
                r.err(f"row {i}: '{k}' not numeric: {row[k]!r}")
        t = row.get("t_sec")
        if is_num(t):
            if t < 0 or t < prev:
                r.err(f"row {i}: t_sec {t} negative or non-monotonic")
            prev = t
    return r


# ------------------------------------------------------------------- file API
def load_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def validate_file(kind: str, path: Path, moment: dict | None = None) -> Report:
    """kind: moment|moments|variants|manifest|chat|chat_slice|comments|transcript|meta"""
    path = Path(path)
    try:
        if kind == "chat":
            return validate_chat_file(path)
        if kind == "comments":
            return validate_comments_file(path)
        data = load_json(path)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as ex:
        r = Report(path.name)
        r.err(f"cannot read/parse: {ex}")
        return r
    fn = {
        "moment": lambda d: validate_moment(d, path.name),
        "moments": lambda d: validate_moments(d, path.name),
        "variants": lambda d: validate_variants(d, moment, path.name),
        "manifest": lambda d: validate_manifest(d, path.name, moment),
        "chat_slice": lambda d: validate_chat_slice(d, moment, path.name),
        "transcript": lambda d: validate_transcript(d, path.name),
        "meta": lambda d: validate_meta(d, path.name),
    }[kind]
    return fn(data)


if __name__ == "__main__":  # tiny CLI: python contract_validators.py <kind> <file>
    import sys
    rep = validate_file(sys.argv[1], Path(sys.argv[2]))
    for w in rep.warnings:
        print("WARN", w)
    for e in rep.errors:
        print("FAIL", e)
    print("OK" if rep else "INVALID")
    sys.exit(0 if rep else 1)
