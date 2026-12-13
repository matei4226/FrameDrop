"""faster-whisper ASR with word timestamps: chunked, cached per chunk, resumable.

Env: WHISPER_MODEL (small), WHISPER_DEVICE (auto|cuda|cpu), WHISPER_LANGUAGE (optional), ASR_CHUNK_SEC (600).
Never run concurrently with other GPU jobs (4 GB VRAM).
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np

from .util import read_json, write_json

SR = 16000


def plan_ranges(duration: float, chunk: float = 600.0, windows: list[tuple[float, float]] | None = None):
    """Full coverage chunks, or chunks covering only the given (start,end) windows (merged, chunked)."""
    if windows is None:
        windows = [(0.0, duration)]
    merged: list[list[float]] = []
    for s, e in sorted((max(0.0, a), min(duration, b)) for a, b in windows if b > a):
        if merged and s <= merged[-1][1] + 1.0:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    out = []
    for s, e in merged:
        t = s
        while t < e - 1e-6:
            out.append((round(t, 3), round(min(e, t + chunk), 3)))
            t += chunk
    return out


def _register_cuda_dlls() -> None:
    """Make pip-installed nvidia-cublas-cu12 / nvidia-cudnn-cu12 DLLs visible to ctranslate2 (Windows)."""
    import site
    import sys

    if os.name != "nt":
        return
    roots = list(site.getsitepackages()) + [os.path.join(sys.prefix, "Lib", "site-packages")]
    for root in roots:
        for sub in ("cublas", "cudnn", "cuda_nvrtc"):
            d = os.path.join(root, "nvidia", sub, "bin")
            if os.path.isdir(d):
                os.add_dll_directory(d)
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


def _make_model(model_name: str, device: str):
    _register_cuda_dlls()
    from faster_whisper import WhisperModel

    errs = []
    cands = []
    if device in ("auto", "cuda"):
        cands.append(("cuda", "int8_float16"))
    if device in ("auto", "cpu", "cuda"):
        cands.append(("cpu", "int8"))
    for dev, ctype in cands:
        try:
            m = WhisperModel(model_name, device=dev, compute_type=ctype)
            # warm-up forces lazy CUDA lib loading to fail here rather than mid-run
            list(m.transcribe(np.zeros(SR, dtype=np.float32), beam_size=1)[0])
            return m, dev, ctype
        except Exception as ex:  # noqa: BLE001
            errs.append(f"{dev}/{ctype}: {type(ex).__name__}: {ex}")
    raise RuntimeError("no usable whisper device: " + " | ".join(errs))


def words_to_segments_shape(segments) -> list[dict]:
    out = []
    for s in segments:
        words = [{"word": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3),
                  "prob": round(float(w.probability), 3)} for w in (s.words or []) if w.word.strip()]
        out.append({"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip(), "words": words})
    return out


def shift_segments(segs: list[dict], offset: float) -> list[dict]:
    res = []
    for s in segs:
        res.append({"start": round(s["start"] + offset, 3), "end": round(s["end"] + offset, 3), "text": s["text"],
                    "words": [{**w, "start": round(w["start"] + offset, 3), "end": round(w["end"] + offset, 3)} for w in s["words"]]})
    return res


def split_long_segment(seg: dict, max_len: float = 30.0, min_piece: float = 3.0) -> list[dict]:
    """Split a segment longer than max_len at the largest inter-word gap that leaves both pieces >= min_piece.
    Word timestamps are untouched. Segments without word timing are returned as is."""
    words = seg.get("words") or []
    if seg["end"] - seg["start"] <= max_len or len(words) < 2:
        return [seg]
    best, best_gap = None, -1.0
    for i in range(1, len(words)):
        gap = words[i]["start"] - words[i - 1]["end"]
        short = words[i - 1]["end"] - seg["start"] < min_piece or seg["end"] - words[i]["start"] < min_piece
        if short and gap < 5.0:  # tiny pieces only allowed across a long silence
            continue
        if gap > best_gap:
            best, best_gap = i, gap
    if best is None:
        return [seg]
    left, right = words[:best], words[best:]
    parts = []
    for ws in (left, right):
        parts.append({"start": ws[0]["start"], "end": ws[-1]["end"], "text": " ".join(w["word"] for w in ws), "words": ws})
    out = []
    for p in parts:
        out.extend(split_long_segment(p, max_len, min_piece))
    return out


def merge_chunks(chunks: list[dict], max_seg_len: float = 30.0) -> list[dict]:
    """Merge chunk transcripts that may overlap (e.g. caches from different candidate windows).
    Each time point is owned by the covering chunk whose centre is closest (so chunk-edge artefacts lose); a segment
    is kept only if its midpoint is owned by its own chunk. Result is sorted by start (non-decreasing) and
    overlong segments are split at word gaps. Kept words keep their original timestamps."""
    segs: list[dict] = []
    rejected: list[dict] = []
    for ci, c in enumerate(chunks):
        for s in c["segments"]:
            mid = (s["start"] + s["end"]) / 2.0
            cover = [(abs(mid - (o["start"] + o["end"]) / 2.0), oi) for oi, o in enumerate(chunks)
                     if o["start"] - 1e-6 <= mid <= o["end"] + 1e-6]
            owner = min(cover)[1] if cover else ci
            (segs if owner == ci else rejected).append(s)
    # Rescue speech that only a non-owner chunk transcribed (the owner's VAD skipped it): keep the rejected
    # segment's words that are not inside a kept segment's span, regrouped into runs (words are not altered).
    spans = sorted((s["start"], s["end"]) for s in segs)
    starts = [a for a, _ in spans]

    def covered(t: float) -> bool:
        import bisect
        i = bisect.bisect_right(starts, t) - 1
        while i >= 0 and spans[i][0] > t - 600:  # segments are short; bounded look-back
            if spans[i][0] - 0.2 <= t <= spans[i][1] + 0.2:
                return True
            i -= 1
        return False

    for s in rejected:
        run: list[dict] = []
        for w in s.get("words") or []:
            c_mid = (w["start"] + w["end"]) / 2.0
            if covered(c_mid):
                if run:
                    segs.append({"start": run[0]["start"], "end": run[-1]["end"], "text": " ".join(x["word"] for x in run), "words": run})
                    run = []
            elif run and w["start"] - run[-1]["end"] > 1.5:
                segs.append({"start": run[0]["start"], "end": run[-1]["end"], "text": " ".join(x["word"] for x in run), "words": run})
                run = [w]
            else:
                run.append(w)
        if run:
            segs.append({"start": run[0]["start"], "end": run[-1]["end"], "text": " ".join(x["word"] for x in run), "words": run})
    segs.sort(key=lambda s: (s["start"], s["end"]))
    # residual duplicates between neighbouring segments: drop leading words that start before the previous word ended
    clean: list[dict] = []
    last_end = -1.0
    for s in segs:
        ws = s.get("words") or []
        if ws and ws[0]["start"] < last_end - 0.05:
            ws = [w for w in ws if w["start"] >= last_end - 0.05]
            if not ws:
                continue
            s = {"start": ws[0]["start"], "end": ws[-1]["end"], "text": " ".join(w["word"] for w in ws), "words": ws}
        clean.append(s)
        last_end = max(last_end, s["end"])
    out: list[dict] = []
    for s in sorted(clean, key=lambda s: (s["start"], s["end"])):
        out.extend(split_long_segment(s, max_seg_len))
    return out


def rebuild_transcript(out_dir: Path, out_name: str = "transcript.json") -> dict:
    """Re-merge cached ASR chunks (asr_chunks/c_*.json) into out_name. No ASR is run."""
    cache = out_dir / "asr_chunks"
    chunks = [c for c in (read_json(p) for p in sorted(cache.glob("c_*.json"))) if c]
    lang = (read_json(cache / "lang.json") or {}).get("language")
    transcript = {"language": lang, "segments": merge_chunks(chunks),
                  "covered": [[c["start"], c["end"]] for c in sorted(chunks, key=lambda c: c["start"])]}
    write_json(out_dir / out_name, transcript, indent=None)
    return transcript


def transcribe(wav: Path, out_dir: Path, duration: float, windows: list[tuple[float, float]] | None = None,
               log=print, language: str | None = None, out_name: str = "transcript.json") -> dict:
    """Transcribe (full or windows). Returns transcript dict and writes transcript.json. Stats in ['_stats']."""
    import soundfile as sf

    chunk_sec = float(os.environ.get("ASR_CHUNK_SEC", "600"))
    model_name = os.environ.get("WHISPER_MODEL", "small")
    device = os.environ.get("WHISPER_DEVICE", "auto").lower()
    cache = out_dir / "asr_chunks"
    cache.mkdir(parents=True, exist_ok=True)
    ranges = plan_ranges(duration, chunk_sec, windows)
    todo = [r for r in ranges if not (cache / f"c_{int(r[0]*1000):09d}_{int(r[1]*1000):09d}.json").exists()]
    model = None
    lang = (os.environ.get("WHISPER_LANGUAGE") or language
            or (read_json(cache / "lang.json") or {}).get("language"))
    stats = {"model": model_name, "chunks_total": len(ranges), "chunks_done_now": 0, "audio_sec_now": 0.0, "wall_sec_now": 0.0}
    t_all = time.time()
    for (s, e) in todo:
        if model is None:
            model, dev, ctype = _make_model(model_name, device)
            stats.update(device=dev, compute_type=ctype)
        with sf.SoundFile(str(wav)) as f:
            f.seek(int(s * f.samplerate))
            y = f.read(int((e - s) * f.samplerate), dtype="float32")
        if y.ndim > 1:
            y = y.mean(axis=1)
        t0 = time.time()
        seg_iter, tinfo = model.transcribe(y, language=lang, word_timestamps=True, vad_filter=True,
                                           beam_size=int(os.environ.get("WHISPER_BEAM", "1")),
                                           condition_on_previous_text=False,
                                           initial_prompt=os.environ.get("WHISPER_PROMPT") or None)
        segs = words_to_segments_shape(list(seg_iter))
        if lang is None and segs:
            lang = tinfo.language
            write_json(cache / "lang.json", {"language": lang, "probability": float(tinfo.language_probability)})
        write_json(cache / f"c_{int(s*1000):09d}_{int(e*1000):09d}.json",
                   {"start": s, "end": e, "language": lang, "segments": shift_segments(segs, s)}, indent=None)
        stats["chunks_done_now"] += 1
        stats["audio_sec_now"] += e - s
        log(f"asr chunk {s:.0f}-{e:.0f}s in {time.time()-t0:.1f}s ({len(segs)} segs)")
    stats["wall_sec_now"] = round(time.time() - t_all, 1)
    stats["rtf_now"] = round(stats["wall_sec_now"] / stats["audio_sec_now"], 4) if stats["audio_sec_now"] else None

    transcript = rebuild_transcript(out_dir, out_name)
    if stats["chunks_done_now"]:
        write_json(out_dir / ("asr_stats.json" if out_name == "transcript.json" else "asr_stats_" + out_name), stats)
    transcript["_stats"] = stats
    return transcript
