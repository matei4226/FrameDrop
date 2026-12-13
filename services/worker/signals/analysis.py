"""Per-moment analysis files (docs/contracts/ANALYSIS.md section 1).

  python -m signals analyze --source src1 [--moment src1_m004[,src1_m005]] [--skip-existing]

Writes storage/ingest/<src>/analysis/<moment_id>.json and images under analysis/<moment_id>/.
All times are source-timeline seconds. Pure helpers are unit-tested (tests/test_analysis.py).
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

import numpy as np

from .chat import dedupe_key, is_informative, message_boost, message_hype, spam_score
from .scoring import clean_chat
from .util import read_json, read_jsonl, smooth, write_json

CONTEXT_PAD_SEC = 30
VERSION = 1
CHAT_BASELINE_SEC = 300
CHAT_BASELINE_FLOOR = 0.05      # msgs/s, avoids x1000 ratios on near-silent chat
WHY_WEIGHTS = {"chat_spike": 0.35, "chat_boost": 0.10, "comment_refs": 0.25, "audio_drop": 0.20, "audio_loud": 0.15,
               "crowd_noise": 0.15, "beat": 0.05, "crowd_visual": 0.25, "speech": 0.15}
CHANNEL_WEIGHTS = {"social": 0.35, "audio": 0.25, "text": 0.15, "visual": 0.25}


def fmt_t(t: float) -> str:
    """mm:ss under one hour, h:mm:ss (zero padded) from one hour."""
    t = int(max(0, round(t)))
    if t >= 3600:
        return f"{t // 3600:02d}:{(t % 3600) // 60:02d}:{t % 60:02d}"
    return f"{t // 60:02d}:{t % 60:02d}"


def _r(x, nd=3):
    return None if x is None else round(float(x), nd)


# ------------------------------------------------------------------ chat
def chat_bins(chat: list[dict], n: int) -> tuple[np.ndarray, np.ndarray]:
    """Per-second message count and summed lexical hype over the whole source (length n)."""
    cnt, hyp = np.zeros(n), np.zeros(n)
    for m in chat:
        i = int(m["t_sec"])
        if 0 <= i < n:
            cnt[i] += 1
            hyp[i] += message_hype(m.get("text", ""))
    return cnt, hyp


def trimmed_mean(x: np.ndarray, trim: float = 0.10) -> float:
    """Mean after dropping the top `trim` share of values (a baseline must not include earlier spikes)."""
    if x.size == 0:
        return 0.0
    k = int(np.floor(x.size * (1 - trim)))
    return float(np.sort(x)[: max(k, 1)].mean())


def chat_ratio(cnt: np.ndarray, s: float, e: float, win: int = CHAT_BASELINE_SEC) -> dict:
    """peak_rate = max 5 s-smoothed msgs/s inside [s,e]; baseline = trimmed mean msgs/s of the `win` seconds before s
    (after e when the moment starts too early); ratio = peak/max(baseline, floor)."""
    n = cnt.size
    rate = smooth(cnt, 5)
    a, b = max(0, int(s)), min(n, int(np.ceil(e)) + 1)
    if b <= a:
        return {"peak_rate": 0.0, "baseline_rate": 0.0, "ratio": 0.0, "peak_t": s}
    seg = rate[a:b]
    pi = int(np.argmax(seg))
    lo, hi = max(0, a - win), a
    if hi - lo < win // 3:  # not enough history: use the span after the moment
        lo, hi = b, min(n, b + win)
    base = trimmed_mean(rate[lo:hi]) if hi > lo else 0.0
    return {"peak_rate": float(seg[pi]), "baseline_rate": float(base),
            "ratio": float(seg[pi] / max(base, CHAT_BASELINE_FLOOR)), "peak_t": float(a + pi)}


def top_messages(chat: list[dict], s: float, e: float, peak: float, k: int = 8) -> list[dict]:
    """Top-k messages in [s,e] by hype/boost/closeness to the peak minus spam, one per normalized text,
    informative ones first. score = rank / best rank (0..1)."""
    cand = [m for m in chat if s <= m["t_sec"] <= e and (m.get("text") or "").strip()]
    inf = [m for m in cand if is_informative(m["text"])]
    pool = inf if len(inf) >= min(k, 3) else cand

    def rank(m):
        return (message_hype(m["text"]) + 0.3 * message_boost(m) + 0.5 / (1.0 + abs(m["t_sec"] - peak) / 5.0)
                - spam_score(m["text"]))
    ranked = sorted(pool, key=rank, reverse=True)
    out, seen, best = [], set(), None
    for m in ranked:
        key = dedupe_key(m["text"])
        if key in seen:
            continue
        seen.add(key)
        rk = rank(m)
        best = rk if best is None else best
        out.append({"t_sec": round(float(m["t_sec"]), 2), "text": m["text"], "author": m.get("author", ""),
                    "score": round(float(np.clip(rk / best, 0, 1)) if best and best > 0 else 0.0, 3)})
        if len(out) >= k:
            break
    return out


def chat_block(chat: list[dict], cnt: np.ndarray | None, hyp: np.ndarray | None, ws: float, we: float,
               s: float, e: float, peak: float) -> tuple[dict, dict]:
    """(chat block, ratio info). available=false and empty arrays when the source has no chat."""
    if not chat or cnt is None:
        return {"available": False, "bin_sec": 1.0, "t": [], "rate": [], "baseline_rate": 0.0, "peak_rate": 0.0,
                "hype": [], "top_messages": [], "comments": []}, {"ratio": 0.0, "peak_t": peak}
    a, b = int(ws), int(np.ceil(we))
    a, b = max(0, a), min(cnt.size, b)
    rate = smooth(cnt, 5)[a:b]
    hy = smooth(hyp, 5)[a:b]
    hy = hy / hy.max() if hy.size and hy.max() > 0 else hy
    info = chat_ratio(cnt, s, e)
    block = {"available": True, "bin_sec": 1.0, "t": [float(x) for x in range(a, b)],
             "rate": np.round(rate, 3).tolist(), "baseline_rate": round(info["baseline_rate"], 4),
             "peak_rate": round(info["peak_rate"], 3), "hype": np.round(hy, 3).tolist(),
             "top_messages": top_messages(chat, s, e, peak), "comments": []}
    return block, info


# ------------------------------------------------------------------ comments / transcript
def window_comments(comments: list[dict], ws: float, we: float, s: float, e: float, peak: float, k: int = 10) -> dict:
    """Comments whose ts_refs fall in [ws,we]: top-k by likes for display, plus counts/cluster time for [s,e]."""
    items, in_moment, refs = [], 0, []
    for c in comments:
        near = [t for t in c.get("ts_refs", []) if ws <= t <= we]
        if not near:
            continue
        ref = min(near, key=lambda t: abs(t - peak))
        items.append({"text": c.get("text", ""), "ts_ref_sec": float(ref), "like_count": int(c.get("like_count") or 0)})
        if any(s <= t <= e for t in near):
            in_moment += 1
            refs.append(float(ref))
    items.sort(key=lambda c: (-c["like_count"], abs(c["ts_ref_sec"] - peak)))
    cluster = None
    if refs:  # most common ref second, ties -> closest to the peak
        vals, counts = np.unique(np.round(refs), return_counts=True)
        top = vals[counts == counts.max()]
        cluster = float(top[int(np.argmin(np.abs(top - peak)))])
    return {"items": items[:k], "in_moment": in_moment, "cluster_sec": cluster}


def transcript_window(segments: list[dict], ws: float, we: float) -> list[dict]:
    return [{"start": round(float(sg["start"]), 2), "end": round(float(sg["end"]), 2), "text": (sg.get("text") or "").strip()}
            for sg in segments or [] if sg["end"] >= ws and sg["start"] <= we and (sg.get("text") or "").strip()]


def speech_snippet(segments: list[dict], peak: float, before: float = 4.0, after: float = 6.0, max_len: int = 80) -> str:
    words = [w for sg in segments or [] for w in sg.get("words", []) if peak - before <= w["start"] <= peak + after]
    if words:
        txt = " ".join(w["word"].strip() for w in words)
    else:
        seg = [sg for sg in segments or [] if sg["start"] <= peak <= sg["end"]]
        txt = (seg[0].get("text") or "") if seg else ""
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt if len(txt) <= max_len else txt[: max_len - 1].rstrip() + "..."


# ------------------------------------------------------------------ scores + why
def compute_scores(br: dict, have: dict, visual: float) -> dict:
    """social/audio/text/visual/total in 0..1. Channels without data are excluded from `total` (weights renormalized)."""
    soc_items = []
    if have.get("chat"):
        soc_items += [(0.35, br.get("chat_z", 0.0)), (0.15, br.get("hype", 0.0)), (0.10, br.get("boost", 0.0))]
    if have.get("comments"):
        soc_items.append((0.40, min(1.0, br.get("comment_ts_refs", 0) / 5.0)))
    social = sum(w * v for w, v in soc_items) / sum(w for w, _ in soc_items) if soc_items else 0.0
    audio = (0.5 * br.get("audio_rms_z", 0.0) + 0.3 * br.get("bass_score", 0.0) + 0.2 * br.get("crowd_burst", 0.0)) if have.get("audio") else 0.0
    text = br.get("asr_hit", 0.0) if have.get("text") else 0.0
    vis = visual if have.get("visual") else 0.0
    parts = {"social": social if soc_items else None, "audio": audio if have.get("audio") else None,
             "text": text if have.get("text") else None, "visual": vis if have.get("visual") else None}
    avail = {k: v for k, v in parts.items() if v is not None}
    den = sum(CHANNEL_WEIGHTS[k] for k in avail)
    total = sum(CHANNEL_WEIGHTS[k] * v for k, v in avail.items()) / den if den > 0 else 0.0
    f = lambda x: round(float(np.clip(x, 0, 1)), 3)  # noqa: E731
    return {"social": f(social), "audio": f(audio), "text": f(text), "visual": f(vis), "total": f(total)}


def build_why(*, moment: dict, ratio: dict, chat_available: bool, boost_count: int, boost_amount: float,
              comments: dict, audio: dict | None, crowd: dict, segments: list[dict], max_items: int = 6) -> list[dict]:
    """3-6 deterministic plain-language reasons with real values, ordered by weight (desc)."""
    br = moment.get("signal_breakdown", {}) or {}
    peak = float(moment["peak_sec"])
    cands: list[dict] = []

    def add(signal, label, value, strength, t_sec):
        cands.append({"signal": signal, "label": label, "value": _r(value, 3), "weight": round(WHY_WEIGHTS[signal] * float(np.clip(strength, 0, 1)), 3),
                      "t_sec": _r(t_sec, 2)})

    if chat_available and ratio.get("ratio", 0) >= 1.5:
        add("chat_spike", f"Chat x{ratio['ratio']:.1f} vs 5-min baseline", ratio["ratio"], ratio["ratio"] / 5.0, ratio.get("peak_t", peak))
    if boost_count > 0:
        amt = f" (total {boost_amount:g})" if boost_amount > 0 else ""
        add("chat_boost", f"{boost_count} super-chat/boost message{'s' if boost_count != 1 else ''}{amt}", boost_count, min(1.0, boost_count / 3.0), peak)
    if comments.get("in_moment", 0) > 0 and comments.get("cluster_sec") is not None:
        n = comments["in_moment"]
        add("comment_refs", f"{n} viewer comment{'s' if n != 1 else ''} reference {fmt_t(comments['cluster_sec'])}", n, n / 6.0, comments["cluster_sec"])
    if audio:
        if audio.get("drop_sec") is not None:
            add("audio_drop", f"Bass +{audio['drop_db']:.0f} dB at {fmt_t(audio['drop_sec'])} (drop)", audio["drop_db"], audio["drop_db"] / 12.0, audio["drop_sec"])
        rms = np.asarray(audio.get("rms_db", []), dtype=float)
        if rms.size:
            over = float(rms.max() - np.median(rms))
            if over >= 6.0:
                tpk = float(audio["t"][int(np.argmax(rms))])
                add("audio_loud", f"Loudest at {fmt_t(tpk)}: {rms.max():.1f} dBFS, +{over:.0f} dB over the window median", over, over / 15.0, tpk)
        if audio.get("bpm", 0) and audio.get("bpm_confidence", 0) >= 0.4:
            add("beat", f"{audio['bpm']:.0f} BPM, beat locked", audio["bpm"], audio["bpm_confidence"], peak)
    if br.get("crowd_burst", 0) >= 0.5:
        add("crowd_noise", f"Crowd noise burst (strength {br['crowd_burst']:.2f})", br["crowd_burst"], br["crowd_burst"], peak)
    if crowd.get("available") and crowd.get("peak_frame_index") is not None:
        fr = crowd["frames"][crowd["peak_frame_index"]]
        if fr["person_count"] > 0:
            add("crowd_visual", f"{fr['person_count']} people in frame, motion {fr['motion']:.2f}", fr["person_count"], fr["hype"], fr["t_sec"])
    snip = speech_snippet(segments, peak)
    if snip:
        key = br.get("asr_hit", 0) >= 0.5
        add("speech", f"Speech: '{snip}'" + (" (key line)" if key else ""), br.get("asr_hit", 0.0), max(br.get("asr_hit", 0.0), 0.3), peak)
    cands.sort(key=lambda c: -c["weight"])
    out = cands[:max_items]
    if len(out) < 3:  # always give at least three reasons: fall back to the detector's own facts
        extra = [
            {"signal": "combined_score", "label": f"Combined activity score {float(moment.get('hype_score', 0)):.2f} at {fmt_t(peak)}",
             "value": _r(moment.get("hype_score", 0), 3), "weight": 0.05, "t_sec": _r(peak, 2)},
            {"signal": "moment_length", "label": f"{float(moment['end_sec']) - float(moment['start_sec']):.0f} s moment, peak at {fmt_t(peak)}",
             "value": _r(float(moment["end_sec"]) - float(moment["start_sec"]), 1), "weight": 0.02, "t_sec": _r(peak, 2)},
            {"signal": "audio_level", "label": f"Audio level {br.get('audio_rms_z', 0):.2f} above its local norm",
             "value": _r(br.get("audio_rms_z", 0), 3), "weight": 0.01, "t_sec": _r(peak, 2)},
        ]
        for x in extra:
            if len(out) >= 3:
                break
            out.append(x)
    return out


# ------------------------------------------------------------------ orchestration
def load_window_audio(ing: Path, ws: float, we: float, tmp: Path, log: Path):
    """(y, sr, label). 44.1 kHz slice from video.mp4 when possible, else the 16 kHz WAV window."""
    from . import audio_detail as ad

    video = ing / "video.mp4"
    if video.exists():
        w = ad.extract_slice(video, ws, we - ws, tmp / "slice44k.wav", log)
        if w is not None:
            y, sr = ad.load_wav(w)
            return y, sr, "video_44k"
    wav = ing / "audio_16k.wav"
    if wav.exists() and wav.stat().st_size > 1000:
        import soundfile as sf

        info = sf.info(str(wav))
        a = int(ws * info.samplerate)
        y, sr = sf.read(str(wav), start=a, frames=int((we - ws) * info.samplerate), dtype="float32")
        if y.ndim > 1:
            y = y.mean(axis=1)
        if y.size:
            return y, int(sr), "wav_16k"
    return None, 0, "none"


def analyze_moment(ing: Path, moment: dict, ctx: dict) -> dict:
    from . import audio_detail as ad
    from . import crowd as cr

    mid, src = moment["moment_id"], moment["source_id"]
    s, e, peak = float(moment["start_sec"]), float(moment["end_sec"]), float(moment["peak_sec"])
    dur = ctx["duration"]
    ws, we = max(0.0, s - CONTEXT_PAD_SEC), min(dur, e + CONTEXT_PAD_SEC) if dur else e + CONTEXT_PAD_SEC
    img_dir = ing / "analysis" / mid
    img_dir.mkdir(parents=True, exist_ok=True)
    timing = {}

    t0 = time.time()
    tmp = ing / "analysis" / f"_tmp_{mid}"
    tmp.mkdir(parents=True, exist_ok=True)
    audio = None
    try:
        y, sr, label = load_window_audio(ing, ws, we, tmp, ing / "logs" / "analysis.log")
        if y is not None and y.size > 0:
            audio = ad.compute_audio_detail(y, sr, ws, peak, mid, img_dir / "spectrogram.png", f"analysis/{mid}/spectrogram.png")
            audio["audio_source"] = label
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    timing["audio_sec"] = round(time.time() - t0, 1)
    if audio is None:
        audio_pub = {"hop_sec": ad.HOP_SEC, "t": [], "rms_db": [], "onset": [], "spectral_centroid_hz": [], "bands": {},
                     "band_edges_hz": ad.BAND_EDGES, "spectrogram": None, "bpm": 0.0, "bpm_confidence": 0.0, "beats": [],
                     "drop_sec": None, "loudness_peak_db": None, "key": None}
    else:
        audio_pub = {k: v for k, v in audio.items() if not k.startswith("_")}

    chat, comments, segments = ctx["chat"], ctx["comments"], ctx["segments"]
    chat_b, ratio = chat_block(chat, ctx["cnt"], ctx["hyp"], ws, we, s, e, peak)
    cw = window_comments(comments, ws, we, s, e, peak)
    chat_b["comments"] = cw["items"]
    chat_b["comments_in_moment"] = cw["in_moment"]
    boosts = [m for m in chat if s <= m["t_sec"] <= e and (m.get("is_superchat") or message_boost(m) >= 3.0)]
    boost_amount = float(sum(float(m.get("amount") or 0.0) for m in boosts))

    t0 = time.time()
    video = ing / "video.mp4"
    crowd = cr.analyze_crowd(video if video.exists() else None, mid, peak, img_dir, ing)
    timing["crowd_sec"] = round(time.time() - t0, 1)

    br = moment.get("signal_breakdown", {}) or {}
    have = {"chat": chat_b["available"], "comments": ctx["have_comment_refs"], "audio": audio is not None,
            "text": bool(segments), "visual": crowd["available"]}
    scores = compute_scores(br, have, cr.visual_score(crowd["frames"]))
    why = build_why(moment=moment, ratio=ratio, chat_available=chat_b["available"], boost_count=len(boosts),
                    boost_amount=boost_amount, comments=cw, audio=audio, crowd=crowd, segments=segments)
    return {
        "moment_id": mid, "source_id": src, "version": VERSION,
        "window": {"start_sec": s, "end_sec": e, "peak_sec": peak, "context_pad_sec": CONTEXT_PAD_SEC,
                   "series_start_sec": round(ws, 3), "series_end_sec": round(we, 3)},
        "scores": scores, "why": why, "audio": audio_pub, "chat": chat_b,
        "transcript": transcript_window(segments, ws, we), "crowd": crowd,
        "timing": timing,
    }


def analyze_source(source_id: str, ing: Path, moment_ids: list[str] | None = None, skip_existing: bool = False,
                   log=print) -> dict:
    ing = Path(ing)
    moments = read_json(ing / "moments.json", []) or []
    if moment_ids:
        order = {m: i for i, m in enumerate(moment_ids)}
        moments = sorted((m for m in moments if m["moment_id"] in order), key=lambda m: order[m["moment_id"]])
        missing = [m for m in moment_ids if m not in {x["moment_id"] for x in moments}]
        if missing:
            raise SystemExit(f"unknown moment ids: {missing}")
    meta = read_json(ing / "meta.json", {}) or {}
    chat = clean_chat(read_jsonl(ing / "chat.jsonl"))
    comments = read_jsonl(ing / "comments.jsonl")
    for c in comments:
        c["ts_refs"] = [float(t) for t in (c.get("ts_refs") or []) if isinstance(t, (int, float))]
    tr = read_json(ing / "transcript.json", {}) or {}
    duration = float(meta.get("duration_sec") or 0.0)
    if not duration and chat:
        duration = chat[-1]["t_sec"] + 1
    n = int(np.ceil(max(duration, (max((m["end_sec"] for m in moments), default=0.0)))))
    cnt, hyp = chat_bins(chat, n) if chat else (None, None)
    ctx = {"chat": chat, "comments": comments, "segments": tr.get("segments", []), "duration": duration,
           "cnt": cnt, "hyp": hyp, "have_comment_refs": any(c["ts_refs"] for c in comments)}
    res = {"source_id": source_id, "done": [], "skipped": [], "failed": []}
    t_all = time.time()
    for m in moments:
        out = ing / "analysis" / f"{m['moment_id']}.json"
        if skip_existing and out.exists():
            res["skipped"].append(m["moment_id"])
            continue
        t0 = time.time()
        try:
            doc = analyze_moment(ing, m, ctx)
        except Exception as ex:  # noqa: BLE001  one bad moment must not stop the batch
            res["failed"].append({"moment_id": m["moment_id"], "error": repr(ex)})
            log(f"FAILED {m['moment_id']}: {ex!r}")
            continue
        write_json(out, doc, indent=None)
        dt = round(time.time() - t0, 1)
        res["done"].append({"moment_id": m["moment_id"], "sec": dt, **doc["timing"]})
        log(f"{m['moment_id']}: {dt}s audio={doc['timing']['audio_sec']}s crowd={doc['timing']['crowd_sec']}s why={len(doc['why'])} total={doc['scores']['total']}")
    res["total_sec"] = round(time.time() - t_all, 1)
    return res
