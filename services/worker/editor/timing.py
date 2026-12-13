"""Trim planning/validation and source->clip-local time mapping."""
from __future__ import annotations

from typing import Iterable

from .models import LENGTH_RANGE, MAX_EXTEND_SEC, VariantsFile

EPS = 1e-6


def to_clip_local(t: float, trim_start: float) -> float:
    return t - trim_start


def bounds(moment: dict, duration: float | None) -> tuple[float, float]:
    lo = max(0.0, float(moment["start_sec"]) - MAX_EXTEND_SEC)
    hi = float(moment["end_sec"]) + MAX_EXTEND_SEC
    if duration is not None:
        hi = min(hi, duration)
    return lo, hi


def check_trim(code: str, s: float, e: float, moment: dict, duration: float | None = None) -> list[str]:
    """Return list of problems (empty = valid)."""
    errs: list[str] = []
    lo, hi = bounds(moment, duration)
    peak = float(moment["peak_sec"])
    mn, mx = LENGTH_RANGE[code]
    if s < lo - EPS or e > hi + EPS:
        errs.append(f"{code}: trim [{s:.2f},{e:.2f}] outside allowed [{lo:.2f},{hi:.2f}]")
    if not (s - EPS <= peak <= e + EPS):
        errs.append(f"{code}: trim does not contain peak_sec {peak}")
    if not (mn - 0.01 <= e - s <= mx + 0.01):
        errs.append(f"{code}: duration {e - s:.2f}s outside {mn}-{mx}s")
    return errs


def validate_variants(vf: VariantsFile, moment: dict, duration: float | None = None) -> None:
    errs: list[str] = []
    if vf.moment_id != moment["moment_id"]:
        errs.append("moment_id mismatch")
    for v in vf.variants:
        errs += check_trim(v.variant_code, v.trim_start_sec, v.trim_end_sec, moment, duration)
    if errs:
        raise ValueError("; ".join(errs))


def _fit(s: float, length: float, lo: float, hi: float) -> tuple[float, float]:
    """Shift a window of `length` into [lo, hi]; shrink if it does not fit."""
    if hi - lo < length:
        return lo, hi
    if s < lo:
        s = lo
    if s + length > hi:
        s = hi - length
    return s, s + length


def _snap(value: float, edges: list[float], tol: float) -> float:
    best = min(edges, key=lambda x: abs(x - value), default=None)
    return best if best is not None and abs(best - value) <= tol else value


def plan_trims(moment: dict, words: Iterable[dict] = (), duration: float | None = None) -> dict[str, tuple[float, float]]:
    """Deterministic trims for A and B satisfying section 4.3 constraints."""
    words = list(words)
    lo, hi = bounds(moment, duration)
    peak = float(moment["peak_sec"])
    start, end = float(moment["start_sec"]), float(moment["end_sec"])
    starts = [float(w["start"]) for w in words]
    ends = [float(w["end"]) for w in words]

    # A: tight cut, hook starts ~2 s before the peak, 18 s long.
    a = _fit(peak - 2.0, 18.0, lo, hi)
    # B: setup then payoff = the moment window (25-40 s), else re-centred around the peak.
    length = end - start
    if 25.0 <= length <= 39.5:  # margin: encoded mp4 runs up to ~0.1 s longer than the trim
        b = _fit(start, length, lo, hi)
    else:
        b = _fit(peak - 12.0, 32.0, lo, hi)
    out: dict[str, tuple[float, float]] = {}
    for code, (s, e) in (("A", a), ("B", b)):
        s2, e2 = _snap(s, starts, 1.0), _snap(e, ends, 1.0)
        # snapping may only be applied if it keeps the trim valid
        if not check_trim(code, s2, e2, moment, duration):
            s, e = s2, e2
        out[code] = (round(s, 3), round(e, 3))
    return out
