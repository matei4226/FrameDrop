"""Ingest: yt-dlp (video, live_chat, comments), ffmpeg audio, normalization. Cached / idempotent."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from . import chat as chatmod
from . import comments as cmod
from .util import (ffmpeg_bin, read_json, run_logged, write_json, write_jsonl, ytdlp_cmd)

VIDEO_FORMAT = "bv*[height<=720]+ba/b[height<=720]"


def video_id_from_url(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|/live/|/shorts/)([\w-]{11})", url)
    return m.group(1) if m else url


def _nonempty(p: Path) -> bool:
    return p.exists() and p.stat().st_size > 0


def probe_info(url: str, log: Path) -> dict:
    """yt-dlp --dump-json --skip-download -> info dict (cached by caller)."""
    import subprocess

    cmd = ytdlp_cmd("--dump-json", "--skip-download", url)
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as errf:
        out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=errf, check=True).stdout
    return json.loads(out.decode("utf-8"))


def ensure_meta(url: str, source_id: str, out_dir: Path, log: Path) -> dict:
    meta_p = out_dir / "meta.json"
    meta = read_json(meta_p)
    if meta and meta.get("duration_sec"):
        return meta
    info = probe_info(url, log)
    meta = {
        "source_id": source_id,
        "video_id": info.get("id"),
        "url": url,
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "duration_sec": float(info.get("duration") or 0.0),
        "uploaded_at": info.get("upload_date"),
        "chapters": [{"title": c.get("title"), "start_sec": c.get("start_time"), "end_sec": c.get("end_time")}
                     for c in (info.get("chapters") or [])],
        # additive
        "language": info.get("language"),
        "live_status": info.get("live_status"),
        "has_live_chat": "live_chat" in (info.get("subtitles") or {}),
        "comment_count": info.get("comment_count"),
    }
    write_json(meta_p, meta)
    return meta


def download_video(url: str, out_dir: Path, log: Path) -> Path:
    target = out_dir / "video.mp4"
    if _nonempty(target):
        return target
    run_logged(ytdlp_cmd("-f", VIDEO_FORMAT, "--merge-output-format", "mp4", "--no-playlist",
                         "--concurrent-fragments", "4", "-o", str(out_dir / "video.%(ext)s"), url), log)
    if not _nonempty(target):
        raise RuntimeError("video.mp4 missing after download")
    return target


def download_chat(url: str, out_dir: Path, log: Path) -> Path | None:
    target = out_dir / "live_chat.json"
    if _nonempty(target):
        return target
    dl = out_dir / "dl"
    dl.mkdir(exist_ok=True)
    found = dl / "chat.live_chat.json"
    complete = _nonempty(found) and not (dl / "chat.live_chat.json.part").exists()
    if not complete:
        # yt-dlp can exit non-zero on a Windows rename lock (AV scan) although the data is complete: retry once
        for _ in range(2):
            rc = run_logged(ytdlp_cmd("--write-subs", "--sub-langs", "live_chat", "--skip-download", "--no-playlist",
                                      "-o", str(dl / "chat.%(ext)s"), url), log, check=False)
            if rc == 0:
                break
        part = dl / "chat.live_chat.json.part"
        if not _nonempty(found) and _nonempty(part) and rc != 0:
            try:
                os.replace(part, found)  # finished download whose final rename failed
            except OSError:
                return None
    if not _nonempty(found):
        return None
    shutil.move(str(found), str(target))
    return target


def download_comments(url: str, out_dir: Path, log: Path) -> list[dict] | None:
    cache = out_dir / "dl" / "comments.info.json"
    if not _nonempty(cache):
        (out_dir / "dl").mkdir(exist_ok=True)
        maxc = os.environ.get("MAX_COMMENTS", "3000")
        rc = run_logged(ytdlp_cmd("--write-comments", "--skip-download", "--write-info-json", "--no-playlist",
                                  "--extractor-args", f"youtube:max_comments={maxc},{maxc},500,5;comment_sort=top",
                                  "-o", str(out_dir / "dl" / "comments"), url), log, check=False)
        if rc != 0 or not _nonempty(cache):
            return None
    info = read_json(cache, {}) or {}
    return info.get("comments") or []


def extract_audio(video: Path, out_wav: Path, log: Path) -> Path:
    if _nonempty(out_wav):
        return out_wav
    tmp = out_wav.with_name("audio_16k.part.wav")
    run_logged([ffmpeg_bin(), "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)], log)
    os.replace(tmp, out_wav)
    return out_wav


def probe_duration(path: Path) -> float:
    import subprocess

    from .util import ffprobe_bin

    try:
        out = subprocess.run([ffprobe_bin(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout.decode().strip()
        return float(out.splitlines()[0])
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return 0.0


def run_ingest_local(path, source_id: str, out_dir, title: str | None = None) -> dict:
    """Ingest a local media file (ANALYSIS.md section 4): no chat, no comments; video.mp4 + audio_16k.wav + meta.json.
    The original file is never moved or modified (hard link when possible, else copy; non-mp4 is remuxed/transcoded)."""
    src = Path(path)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / "logs" / "ingest.log"
    target = out_dir / "video.mp4"
    if not _nonempty(target):
        if src.suffix.lower() == ".mp4":
            try:
                os.link(src, target)
            except OSError:
                shutil.copy2(src, target)
        else:
            tmp = out_dir / "video.part.mp4"
            rc = run_logged([ffmpeg_bin(), "-y", "-i", str(src), "-c", "copy", "-movflags", "+faststart", str(tmp)], log, check=False)
            if rc != 0:
                run_logged([ffmpeg_bin(), "-y", "-i", str(src), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp)], log)
            os.replace(tmp, target)
    dur = probe_duration(target)
    meta = {"source_id": source_id, "video_id": None, "url": None, "title": title or src.stem, "channel": None,
            "duration_sec": dur, "uploaded_at": None, "chapters": [], "language": None, "live_status": "local_file",
            "has_live_chat": False, "comment_count": 0, "source_type": "local_file", "original_filename": src.name}
    write_json(out_dir / "meta.json", meta)
    # explicit "no chat / no comments" so downstream never tries to download them
    for name in ("chat.jsonl", "comments.jsonl"):
        write_jsonl(out_dir / name, [])
    (out_dir / "chat.done").write_text("1")
    (out_dir / "comments.done").write_text("1")
    wav = extract_audio(target, out_dir / "audio_16k.wav", log)
    return {"source_id": source_id, "out_dir": str(out_dir), "meta": str(out_dir / "meta.json"), "video": str(target),
            "audio": str(wav), "duration_sec": dur, "chat_messages": 0, "comments": 0}


def run_ingest(url: str, source_id: str, out_dir, *, with_video: bool = True) -> dict:
    """Download + normalize everything for one source into out_dir. Returns a summary dict (paths + counts)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / "logs" / "ingest.log"
    meta = ensure_meta(url, source_id, out_dir, log)
    dur = meta["duration_sec"] or None
    summary: dict = {"source_id": source_id, "out_dir": str(out_dir), "meta": str(out_dir / "meta.json")}

    # chat
    chat_jsonl = out_dir / "chat.jsonl"
    if not _nonempty(chat_jsonl) and not (out_dir / "chat.done").exists():
        raw = download_chat(url, out_dir, log) if meta.get("has_live_chat") else None
        msgs = chatmod.parse_live_chat(raw, dur) if raw else []
        write_jsonl(chat_jsonl, msgs)
        (out_dir / "chat.done").write_text("1")
        summary["chat_available"] = raw is not None
    summary["chat_messages"] = sum(1 for _ in open(chat_jsonl, encoding="utf-8")) if chat_jsonl.exists() else 0

    # comments
    cj = out_dir / "comments.jsonl"
    if not (out_dir / "comments.done").exists():
        raw_c = download_comments(url, out_dir, log)
        write_jsonl(cj, cmod.normalize_comments(raw_c or [], dur))
        if raw_c is not None:
            (out_dir / "comments.done").write_text("1")
    rows = [json.loads(x) for x in open(cj, encoding="utf-8") if x.strip()] if cj.exists() else []
    summary["comments"] = len(rows)
    summary["comments_with_ts_refs"] = sum(1 for r in rows if r["ts_refs"])

    # video + audio
    wav = out_dir / "audio_16k.wav"
    if with_video:
        video = download_video(url, out_dir, log)
        summary["video"] = str(video)
        extract_audio(video, wav, log)
        summary["audio"] = str(wav)
    return summary
