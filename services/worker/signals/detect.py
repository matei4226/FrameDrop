"""detect_moments(source_id, out_dir): signals -> score -> peaks -> snap -> NMS -> moments + slices."""
from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np

from . import scoring as sc
from .chat import dedupe_key, is_informative, message_boost, message_hype, spam_score
from .util import read_json, read_jsonl, write_json

SIGNAL_FIELDS = ["chat_z", "hype", "questions", "boost", "rms_z", "bass", "crowd", "asr_density", "key_line",
                 "social_score", "audio_text_score", "score"]


def _audio(out_dir: Path, n_hint: int):
    wav = out_dir / "audio_16k.wav"
    cache = out_dir / "audio_feats.npz"
    if cache.exists():
        z = np.load(cache)
        return {k: z[k] for k in z.files}
    if not wav.exists() or wav.stat().st_size < 1000:
        return None
    from .audio import compute_audio_buckets

    feats = compute_audio_buckets(wav)
    np.savez_compressed(cache, **feats)
    return feats


def _num_refs(refs) -> list[float]:
    out = []
    for t in refs or []:
        try:
            v = float(t)
        except (TypeError, ValueError):
            continue
        if np.isfinite(v):
            out.append(v)
    return out


def _pad(arr: np.ndarray, n: int) -> np.ndarray:
    out = np.zeros(n)
    out[: min(n, arr.size)] = arr[:n]
    return out


def _signals(n, chat, comments, feats, segments, cfg, vis=None):
    from .audio import audio_signals

    sig: dict[str, np.ndarray] = {}
    cb = sc.chat_buckets(chat, n, cfg["chat_win"])
    sig.update({k: cb[k] for k in ("chat_z", "hype", "questions", "boost")})
    sig["chat_count"] = cb["count"]
    mb = sc.comment_buckets(comments, n)
    sig["comment_density"], sig["comment_refs"] = mb["density"], mb["refs"]
    if feats is not None:
        a = audio_signals({k: _pad(v, n) for k, v in feats.items()}, cfg["chat_win"])
        sig.update(a)
    else:
        for k in ("rms_z", "bass", "crowd"):
            sig[k] = np.zeros(n)
    ab = sc.asr_buckets(segments, n)
    sig.update(ab)
    have = {
        "have_chat": len(chat) > 0,
        "have_comments": bool(mb["refs"].sum() > 0),
        "have_audio": feats is not None,
        "have_asr": bool(segments),
    }
    n_refs = sum(len(c.get("ts_refs", [])) for c in comments)
    if vis is not None:
        sig["visual"] = _pad(vis, n)
    sig.update(sc.combine(sig, n, cfg, comment_conf=min(1.0, n_refs / 30.0), have_visual=vis is not None, **have))
    return sig, have


def detect_moments(source_id: str, out_dir, cfg: dict | None = None, suffix: str = "") -> dict:
    """suffix (e.g. "_v2") writes moments{suffix}.json, signals{suffix}.json, transcript{suffix}.json and
    chat_slice_<id>{suffix}.json instead of the canonical names (canonical artifacts stay untouched)."""
    t_start = time.time()
    out_dir = Path(out_dir)
    cfg = sc.cfg_from_env(cfg)
    meta = read_json(out_dir / "meta.json", {}) or {}
    chat = sc.clean_chat(read_jsonl(out_dir / "chat.jsonl"))
    comments = [{**c, "ts_refs": _num_refs(c.get("ts_refs"))} for c in read_jsonl(out_dir / "comments.jsonl")]
    feats = _audio(out_dir, 0)
    duration = float(meta.get("duration_sec") or 0.0)
    wav = out_dir / "audio_16k.wav"
    if feats is not None:
        duration = max(duration, float(len(feats["rms_db"]))) if not duration else duration
    if duration <= 0 and chat:
        duration = float(chat[-1]["t_sec"]) + 1
    n = int(np.ceil(duration))
    timings = {}
    if n <= 0:
        write_json(out_dir / f"moments{suffix}.json", [])
        return {"source_id": source_id, "moments": 0, "note": "no duration"}

    # optional windowed mode (local films): process_windows.json = {"windows": [[s,e],..], "priors": [{"t_sec"|"start_sec","end_sec","label"}]}
    # absent for src1-src3, so their results are unchanged
    pw = read_json(out_dir / "process_windows.json")
    pw_windows = [(float(a), float(b)) for a, b in (pw or {}).get("windows", [])] or None
    pw_priors = (pw or {}).get("priors", []) if pw_windows else []

    # optional crowd/visual signal (off by default: canonical src1/src2 results never change)
    vis = None
    if int(cfg.get("use_visual", 0)) and (out_dir / "video.mp4").exists() and pw_windows:
        from .visual import compute_visual_windows

        t0 = time.time()
        vf = compute_visual_windows(out_dir / "video.mp4", duration, pw_windows, out_dir / "visual_feats.npz", out_dir / "logs" / "visual.log")
        vis = vf["visual"] if vf else None
        timings["visual_sec"] = round(time.time() - t0, 1)
    elif int(cfg.get("use_visual", 0)) and (out_dir / "video.mp4").exists():
        from .visual import compute_visual_feats

        t0 = time.time()
        vf = compute_visual_feats(out_dir / "video.mp4", duration, out_dir / "visual_feats.npz", out_dir / "logs" / "visual.log")
        vis = vf["visual"] if vf else None
        timings["visual_sec"] = round(time.time() - t0, 1)

    # ASR
    mode = os.environ.get("ASR_MODE", "full").lower()
    transcript = read_json(out_dir / f"transcript{suffix}.json") or read_json(out_dir / "transcript.json") if mode == "off" else None
    asr_stats = None
    if mode != "off" and feats is not None:
        windows = pw_windows  # None = full coverage
        if mode == "candidates" and not pw_windows:
            pre_sig, _ = _signals(n, chat, comments, feats, [], cfg, vis)
            peaks = sc.find_peaks(pre_sig["score"], {**cfg, "min_height": 0.0})[: cfg["max_moments"] * 2]
            windows = [(p - cfg["pre_pad"] - 30, p + cfg["post_pad"] + 30) for p in peaks]
        from .asr import transcribe

        t0 = time.time()
        logf = (out_dir / "logs" / "asr.log")
        logf.parent.mkdir(exist_ok=True)

        def log(msg):
            with open(logf, "a", encoding="utf-8") as fh:
                fh.write(msg + "\n")

        transcript = transcribe(wav, out_dir, duration, windows, log=log, language=meta.get("language"),
                                out_name=f"transcript{suffix}.json")
        asr_stats = transcript.pop("_stats", None)
        timings["asr_sec"] = round(time.time() - t0, 1)
    segments = (transcript or {}).get("segments", [])

    t0 = time.time()
    sig, have = _signals(n, chat, comments, feats, segments, cfg, vis)
    timings["signals_sec"] = round(time.time() - t0, 1)

    # signals.json (per-second rows, rounded); an extra "visual" column only when the visual signal was used
    fields = SIGNAL_FIELDS + (["visual"] if vis is not None else [])
    have_out = {**have, "have_visual": True} if vis is not None else have
    cols = {k: np.round(sig[k], 3).tolist() for k in fields}
    write_json(out_dir / f"signals{suffix}.json", {"source_id": source_id, "dt": 1.0, "have": have_out, "fields": ["t_sec"] + fields,
                                          "rows": [[i] + [cols[k][i] for k in fields] for i in range(n)]}, indent=None)

    # peaks -> windows -> NMS
    score = sig["score"]
    if pw_windows:
        score = _apply_windows(score, pw_windows, pw_priors, n)
        sig["score"] = score
    starts, ends = sc.phrase_boundaries(segments)
    peaks = sc.find_peaks(score, {**cfg, "min_height": max(cfg["min_height"], 0.05)} if pw_windows else cfg)
    forced_peaks: list[int] = []
    if pw_windows:  # every prior gets at least one candidate: argmax of the score within +-pad of the prior
        for pr in pw_priors:
            lo, hi = _prior_range(pr, pw_windows)
            seg = score[int(lo):int(hi) + 1]
            if seg.size and float(seg.max()) > 0:
                forced_peaks.append(int(lo) + int(np.argmax(seg)))
        peaks = list(dict.fromkeys(forced_peaks + [p for p in peaks if all(abs(p - f) > cfg["min_gap_sec"] for f in forced_peaks)]))
    cands = []
    for p in peaks:
        peak = float(p) + 0.5
        s, e = sc.expand_window(peak, duration, cfg, starts, ends)
        if e - s >= cfg["min_len"]:
            cands.append((s, e, float(score[p]) + (10.0 if p in forced_peaks else 0.0), peak))
    long_src = duration > 2 * cfg["spread_bin_sec"]
    kept = sc.nms([(c[0], c[1], c[2]) for c in cands], cfg["iou_thr"], cfg["max_moments"],
                  cfg["spread_bin_sec"] if long_src else None, cfg["spread_cap"] if long_src else None)
    chosen = sorted((cands[i] for i in kept), key=lambda c: c[3])
    p99 = float(np.percentile(score[score > 0] if pw_windows and (score > 0).any() else score, 99.5)) if n else 1.0
    words = [w for s_ in segments for w in s_.get("words", [])]

    moments, slices = [], {}
    for k, (s, e, val, peak) in enumerate(chosen, 1):
        mid = f"{source_id}_m{k:03d}"
        refs_in = int(sum(1 for c in comments for t in c.get("ts_refs", []) if s <= t <= e))
        br = {
            "chat_z": window_max(sig["chat_z"], s, e),
            "hype": window_max(sig["hype"], s, e),
            "boost": window_max(sig["boost"], s, e),
            "audio_rms_z": window_max(sig["rms_z"], s, e),
            "bass_score": window_max(sig["bass"], s, e),
            "crowd_burst": window_max(sig["crowd"], s, e),
            "asr_hit": window_max(sig["key_line"], s, e),
            "comment_ts_refs": refs_in,
        }
        if vis is not None:
            br["visual"] = window_max(sig["visual"], s, e)
        br = {k_: (round(v, 3) if isinstance(v, float) else v) for k_, v in br.items()}
        msgs = _slice_messages(chat, s, e, peak)
        top_msg = pick_top_message(msgs)
        snip = " ".join(w["word"] for w in words if peak - 4 <= w["start"] <= peak + 6)
        moments.append({
            "moment_id": mid, "source_id": source_id,
            "start_sec": s, "end_sec": e, "peak_sec": round(peak, 2),
            "hype_score": round(float(min(1.0, (val % 10.0 if val >= 10.0 else val) / max(p99, 0.5))), 3),
            "signal_breakdown": br,
            "context_summary": sc.context_summary(peak, br, top_msg, snip or None),
            "tags": [],
        })
        slices[mid] = sorted(msgs, key=lambda m: m["t_sec"])
    write_json(out_dir / f"moments{suffix}.json", moments)
    for mid, ms in slices.items():
        write_json(out_dir / f"chat_slice_{mid}{suffix}.json", {"moment_id": mid, "messages": ms})
    tp = out_dir / f"transcript{suffix}.json"
    if not segments and not tp.exists():  # keep contract file present even without ASR
        write_json(tp, {"language": None, "segments": []})
    timings["total_sec"] = round(time.time() - t_start, 1)
    return {"source_id": source_id, "duration_sec": duration, "moments": len(moments), "have": have,
            "candidates": len(cands), "asr": asr_stats, "timings": timings,
            "files": {"moments": str(out_dir / f"moments{suffix}.json"), "transcript": str(out_dir / f"transcript{suffix}.json"),
                      "signals": str(out_dir / f"signals{suffix}.json"), "audio": str(wav)}}


def _prior_range(pr: dict, windows, pad: float = 150.0, range_pad: float = 45.0) -> tuple[float, float]:
    """Search range for the forced peak: +-150 s around a point prior (rough human time), +-45 s around an explicit start/end range."""
    a = float(pr.get("start_sec", pr.get("t_sec", 0.0)))
    b = float(pr.get("end_sec", pr.get("t_sec", a)))
    p = range_pad if "start_sec" in pr else pad
    return max(0.0, a - p), b + p


def _apply_windows(score: np.ndarray, windows, priors, n: int) -> np.ndarray:
    """Zero the score outside the processing windows; add a soft Gaussian prior bump (sigma 60 s, +0.15) around each key moment
    so the peak search prefers real peaks near it but still lands on the actual audio/visual maximum."""
    out = np.zeros(n)
    mask = np.zeros(n, dtype=bool)
    for a, b in windows:
        mask[max(0, int(a)):min(n, int(np.ceil(b)) + 1)] = True
    out[mask] = score[mask]
    t = np.arange(n) + 0.5
    for pr in priors:
        a = float(pr.get("start_sec", pr.get("t_sec", 0.0)))
        b = float(pr.get("end_sec", pr.get("t_sec", a)))
        d = np.where(t < a, a - t, np.where(t > b, t - b, 0.0))
        out = out + np.where(mask, 0.15 * np.exp(-(d / 60.0) ** 2), 0.0)
    return np.clip(out, 0.0, 1.0)


def _slice_messages(chat: list[dict], s: float, e: float, peak: float, k: int = 25) -> list[dict]:
    """Top-k chat messages in [s,e] by hype/boost/closeness to peak, returned best-first."""
    cand = [m for m in chat if s <= m["t_sec"] <= e and (m.get("text") or "").strip()]
    if not cand:
        return []

    def rank(m):
        return (message_hype(m["text"]) + 0.3 * message_boost(m) + 0.5 / (1.0 + abs(m["t_sec"] - peak) / 5.0)
                - 1.0 * spam_score(m["text"]))
    cand.sort(key=rank, reverse=True)
    out, seen = [], set()
    for m in cand:  # diversity: one message per normalized text
        key = dedupe_key(m["text"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"t_sec": m["t_sec"], "text": m["text"], "author": m.get("author", ""),
                    "is_superchat": bool(m.get("is_superchat")), "amount": float(m.get("amount") or 0.0)})
        if len(out) >= k:
            break
    return out


def pick_top_message(msgs: list[dict]) -> str | None:
    """First (best-ranked) informative message; fall back to the best one if none qualifies."""
    for m in msgs:
        if is_informative(m["text"]):
            return m["text"]
    return msgs[0]["text"] if msgs else None


def window_max(arr: np.ndarray, s: float, e: float) -> float:
    return sc.window_max(arr, s, e)
