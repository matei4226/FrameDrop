"""Per-second buckets, rolling-window scoring, peak picking, boundary snapping, NMS, summaries. Pure numpy."""
from __future__ import annotations

import os

import numpy as np

from .chat import message_boost, message_hype
from .util import fmt_hms, norm01, robust_z, smooth

DEFAULT_CFG = {
    "w_social": 0.5,
    "w_audio_text": 0.5,
    "window_sec": 20,          # rolling smoothing window (plan: 15-25 s)
    "pre_pad": 18.0,
    "post_pad": 22.0,
    "min_gap_sec": 30.0,
    "k_std": 1.0,              # threshold = max(mean + k*std, percentile)
    "pct": 95.0,
    "min_height": 0.08,        # absolute floor so flat/silent sources yield no moments
    "snap_tol": 6.0,
    "iou_thr": 0.4,
    "max_moments": 20,
    "min_len": 20.0,
    "max_len": 60.0,
    "chat_win": 181,
    "spread_bin_sec": 1800.0,  # long sources only (> 2 bins): at most spread_cap moments per bin
    "spread_cap": 2,
    "use_visual": 0,           # 1 = add the crowd/visual signal (visual.py) to the audio/text channel (off by default)
    "visual_weight": 0.25,
}


def cfg_from_env(base: dict | None = None) -> dict:
    cfg = dict(DEFAULT_CFG)
    cfg.update(base or {})
    for k in cfg:
        v = os.environ.get("SIG_" + k.upper())
        if v is not None:
            cfg[k] = type(DEFAULT_CFG[k])(v)
    return cfg


def clean_chat(chat: list[dict] | None) -> list[dict]:
    """Drop rows that are not dicts or whose t_sec is missing / non-numeric / non-finite; coerce t_sec to float
    (numeric strings like "12.5" are accepted) and text to str. Sorted by t_sec."""
    out = []
    for m in chat or []:
        if not isinstance(m, dict):
            continue
        try:
            t = float(m.get("t_sec"))
        except (TypeError, ValueError):
            continue
        if not np.isfinite(t):
            continue
        text = m.get("text")
        out.append({**m, "t_sec": t, "text": text if isinstance(text, str) else ("" if text is None else str(text))})
    out.sort(key=lambda m: m["t_sec"])
    return out


def chat_buckets(chat: list[dict], n: int, win: int = 181) -> dict[str, np.ndarray]:
    """1 s grid: chat_z (rolling median/MAD, scaled [0,1]), hype, questions, boost; plus raw counts."""
    cnt = np.zeros(n)
    hyp = np.zeros(n)
    qst = np.zeros(n)
    bst = np.zeros(n)
    for m in clean_chat(chat):
        i = int(m["t_sec"])
        if 0 <= i < n:
            cnt[i] += 1
            hyp[i] += message_hype(m.get("text", ""))
            qst[i] += 1 if "?" in (m.get("text") or "") else 0
            bst[i] += message_boost(m)
    rate = smooth(cnt, 5)  # msgs/s over ~5 s
    z = robust_z(rate, win, eps=0.2)
    hype_rate = smooth(hyp, 5)
    ref = np.percentile(hype_rate, 99) if n and hype_rate.max() > 0 else 1.0
    boost = smooth(bst, 5)
    return {
        "count": cnt,
        "chat_z": norm01(z, 6.0),
        "hype": np.clip(hype_rate / max(ref, 1e-6), 0, 1),
        "questions": smooth(qst, 5),
        "boost": np.clip(np.log1p(boost * 5) / np.log1p(10), 0, 1),
    }


def comment_buckets(comments: list[dict], n: int, sigma: float = 8.0) -> dict[str, np.ndarray]:
    """Timestamp refs per second + gaussian-smoothed density in [0,1]."""
    from scipy.ndimage import gaussian_filter1d

    refs = np.zeros(n)
    for c in comments or []:
        w = 1.0 + np.log1p(c.get("like_count", 0))
        for t in c.get("ts_refs") or []:
            try:
                i = int(float(t))
            except (TypeError, ValueError, OverflowError):  # non-numeric / NaN / inf ref: skip
                continue
            if 0 <= i < n:
                refs[i] += w
    dens = gaussian_filter1d(refs, sigma) if n else refs
    mx = dens.max() if n else 0
    return {"refs": refs, "density": dens / mx if mx > 0 else dens}


def asr_buckets(segments: list[dict], n: int) -> dict[str, np.ndarray]:
    """asr_density (words/s, normalized) and key_line (dense + exclamatory/shouted segment spans)."""
    dens = np.zeros(n)
    key = np.zeros(n)
    for s in segments or []:
        for w in s.get("words", []):
            i = int(w["start"])
            if 0 <= i < n:
                dens[i] += 1
    d = smooth(dens, 5)
    ref = np.percentile(d[d > 0], 95) if (d > 0).any() else 1.0
    dn = np.clip(d / max(ref, 1e-6), 0, 1)
    for s in segments or []:
        a, b = int(s["start"]), int(np.ceil(s["end"]))
        if b <= a or a >= n:
            continue
        a, b = max(a, 0), min(b, n)
        text = s.get("text", "")
        letters = [c for c in text if c.isalpha()]
        upper = (sum(c.isupper() for c in letters) / len(letters)) if len(letters) >= 4 else 0.0
        excl = min(text.count("!"), 3) / 3.0
        words = max(len(s.get("words", [])), 1)
        rate = words / max(s["end"] - s["start"], 0.5)
        val = 0.4 * min(rate / 3.5, 1.0) + 0.4 * excl + 0.2 * upper
        key[a:b] = np.maximum(key[a:b], val)
    return {"asr_density": dn, "key_line": np.clip(key, 0, 1)}


def eventness(x: np.ndarray, hi: float = 0.5, free_frac: float = 0.10) -> float:
    """Weight factor in [0.2, 1]: a signal that is 'high' for a large share of the source (sustained music, continuous
    speech) is texture, not an event, so it is down-weighted. frac_hi <= 10% -> 1.0; frac_hi >= 36% -> 0.2."""
    if x.size == 0:
        return 1.0
    frac = float((x > hi).mean())
    return 1.0 - min(0.8, max(0.0, frac - free_frac) * 3.0)


def blend(items: list[tuple[np.ndarray, float, float]], n: int, dead: float = 0.05) -> np.ndarray:
    """items = (signal, nominal_weight, confidence). Dead signals (max < dead) are dropped; sustained ones are
    damped by eventness; confidence scales only the numerator (low evidence -> lower score, not renormalized away)."""
    num = np.zeros(n)
    den = 0.0
    for x, w, conf in items:
        if x.size == 0 or float(x.max()) < dead:
            continue
        w = w * eventness(x)
        num += w * conf * x
        den += w
    return num / den if den > 0 else num


def combine(sig: dict[str, np.ndarray], n: int, cfg: dict, have_chat: bool, have_comments: bool,
            have_audio: bool, have_asr: bool, comment_conf: float = 1.0, have_visual: bool = False) -> dict[str, np.ndarray]:
    """social_score, audio_text_score, score; missing/dead signals are dropped and weights renormalized.
    comment_conf in [0,1] = evidence level of timestamp refs (min(1, n_refs/30))."""
    z = np.zeros(n)
    items = []
    if have_chat:
        items += [(sig["chat_z"], 0.35, 1.0), (sig["hype"], 0.15, 1.0), (sig["boost"], 0.10, 1.0)]
    if have_comments:
        items.append((sig["comment_density"], 0.40, float(comment_conf)))
    social = blend(items, n) if items else z
    items = []
    if have_audio:
        items += [(sig["rms_z"], 0.30, 1.0), (sig["bass"], 0.20, 1.0), (sig["crowd"], 0.20, 1.0)]
    if have_asr:
        items += [(sig["key_line"], 0.15, 1.0), (sig["asr_density"], 0.15, 1.0)]
    if have_visual and "visual" in sig:  # optional crowd/visual signal rides in the audio/text channel
        items.append((sig["visual"], float(cfg.get("visual_weight", 0.25)), 1.0))
    audio_text = blend(items, n) if items else z
    ws = cfg["w_social"] if (have_chat or have_comments) and social.max() > 0 else 0.0
    wa = cfg["w_audio_text"] if (have_audio or have_asr or have_visual) and audio_text.max() > 0 else 0.0
    tot = ws + wa
    # per-source channel normalization: each channel is scaled by its own p99 (floor 0.2) so a modality with
    # structurally smaller dynamic range (sparse chat) is not drowned by a louder one (music), then clipped to [0,1].
    ns = np.clip(social / max(float(np.percentile(social, 99)), 0.2), 0, 1) if n else social
    na = np.clip(audio_text / max(float(np.percentile(audio_text, 99)), 0.2), 0, 1) if n else audio_text
    raw = (ws * ns + wa * na) / tot if tot > 0 else z
    return {"social_score": np.asarray(social, dtype=float), "audio_text_score": np.asarray(audio_text, dtype=float),
            "score": smooth(raw, cfg["window_sec"])}


def find_peaks(score: np.ndarray, cfg: dict) -> list[int]:
    """Local maxima above adaptive threshold with minimum spacing; returns indices sorted by score desc."""
    from scipy.signal import find_peaks as _fp

    if score.size < 3 or float(score.max()) <= 0:
        return []
    # short sources: p95 would leave only a few contiguous seconds; relax so that ~1 candidate per minute can pass
    pct = min(cfg["pct"], max(50.0, 100.0 - 3000.0 / score.size))
    thr = max(float(score.mean() + cfg["k_std"] * score.std()), float(np.percentile(score, pct)), cfg["min_height"])
    idx, _ = _fp(score, height=thr, distance=max(1, int(cfg["min_gap_sec"])))
    return [int(i) for i in sorted(idx, key=lambda i: -score[i])]


def iou(a: tuple[float, float], b: tuple[float, float]) -> float:
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    union = (a[1] - a[0]) + (b[1] - b[0]) - inter
    return inter / union if union > 0 else 0.0


def nms(items: list[tuple[float, float, float]], iou_thr: float = 0.4, max_keep: int | None = None,
        bin_sec: float | None = None, bin_cap: int | None = None) -> list[int]:
    """Greedy temporal NMS. items = (start, end, score). Returns kept indices, highest score first.
    Optional temporal-spread regularizer: at most bin_cap kept items whose centre falls in the same bin_sec bin."""
    order = sorted(range(len(items)), key=lambda i: -items[i][2])
    kept: list[int] = []
    per_bin: dict[int, int] = {}
    for i in order:
        b = int((items[i][0] + items[i][1]) / 2 // bin_sec) if bin_sec else 0
        if bin_sec and bin_cap and per_bin.get(b, 0) >= bin_cap:
            continue
        if all(iou(items[i][:2], items[j][:2]) <= iou_thr for j in kept):
            kept.append(i)
            per_bin[b] = per_bin.get(b, 0) + 1
            if max_keep and len(kept) >= max_keep:
                break
    return kept


def phrase_boundaries(segments: list[dict], gap: float = 0.6) -> tuple[list[float], list[float]]:
    """(starts, ends) of phrases: segment edges plus intra-segment pauses > gap between words."""
    starts, ends = [], []
    for s in segments or []:
        words = s.get("words") or []
        if not words:
            starts.append(s["start"])
            ends.append(s["end"])
            continue
        starts.append(words[0]["start"])
        for a, b in zip(words, words[1:]):
            if b["start"] - a["end"] > gap:
                ends.append(a["end"])
                starts.append(b["start"])
        ends.append(words[-1]["end"])
    return sorted(starts), sorted(ends)


def snap(t: float, edges: list[float], tol: float, prefer: str) -> float:
    """Snap t to the nearest edge within tol. prefer: 'before' (<= t) or 'after' (>= t) for ties."""
    if not edges:
        return t
    arr = np.asarray(edges)
    j = int(np.argmin(np.abs(arr - t)))
    return float(arr[j]) if abs(arr[j] - t) <= tol else t


def expand_window(peak: float, duration: float, cfg: dict, starts: list[float], ends: list[float]) -> tuple[float, float]:
    s = max(0.0, peak - cfg["pre_pad"])
    e = min(duration, peak + cfg["post_pad"])
    s2 = snap(s, starts, cfg["snap_tol"], "before")
    e2 = snap(e, ends, cfg["snap_tol"], "after")
    if not (s2 < peak < e2):  # snapping must keep the peak inside
        s2, e2 = s, e
    if e2 - s2 > cfg["max_len"]:
        s2, e2 = s, e
    return round(max(0.0, s2), 2), round(min(duration, e2), 2)


def window_max(arr: np.ndarray, s: float, e: float) -> float:
    a, b = max(0, int(s)), min(arr.size, int(np.ceil(e)) + 1)
    return float(arr[a:b].max()) if b > a else 0.0


def context_summary(peak: float, br: dict, top_msg: str | None, asr_snip: str | None) -> str:
    names = []
    if br["chat_z"] >= 0.5:
        names.append("Chat spike")
    if br["bass_score"] >= 0.5:
        names.append("bass drop")
    if br["crowd_burst"] >= 0.5:
        names.append("crowd burst")
    if br["audio_rms_z"] >= 0.6 and "crowd burst" not in names:
        names.append("loud audio")
    if br.get("visual", 0.0) >= 0.6:  # only present when the optional visual signal was used
        names.append("busy crowd on screen")
    if br["boost"] >= 0.3:
        names.append("super-chat boost")
    if br["comment_ts_refs"] > 0:
        names.append(f"{br['comment_ts_refs']} comment timestamp refs")
    if br["asr_hit"] >= 0.5:
        names.append("emphatic speech")
    head = (", ".join(names) if names else "Elevated combined activity") + f" at {fmt_hms(peak)}."
    if names:
        head = head[0].upper() + head[1:]
    parts = [head]
    if top_msg:
        parts.append(f'Top chat: "{top_msg[:60]}".')
    if asr_snip:
        parts.append(f'Speech: "{asr_snip[:90]}".')
    return " ".join(parts)
