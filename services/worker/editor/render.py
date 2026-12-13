"""ffmpeg/ffprobe wrappers. Logs go to files, never to stdout."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import config

CROP = "crop='min(iw,ih*9/16)':'min(ih,iw*16/9)'"
SCALE = "scale=1080:1920:flags=lanczos,setsar=1"


def _run(cmd: list[str], cwd: Path, log_path: Path) -> None:
    with open(log_path, "a", encoding="utf-8", errors="replace") as log:
        log.write("$ " + " ".join(cmd) + "\n")
        log.flush()
        r = subprocess.run(cmd, cwd=str(cwd), stdout=log, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        tail = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:])
        raise RuntimeError(f"ffmpeg failed ({r.returncode}); see {log_path}\n{tail}")


def probe_duration(video: Path) -> float | None:
    try:
        out = subprocess.run(
            [config.ffprobe_bin(), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)],
            capture_output=True, text=True, check=True,
        ).stdout
        return float(json.loads(out)["format"]["duration"])
    except Exception:
        return None


def render_clip(video: Path, ass_name: str, out_name: str, start: float, end: float, out_dir: Path, log_path: Path) -> None:
    """Render one 9:16 clip. cwd=out_dir so the ass filter gets a plain relative filename."""
    cmd = [
        config.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "warning",
        "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(video),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", f"{CROP},{SCALE},ass={ass_name}",
        "-c:v", "libx264", "-crf", "20", "-preset", "fast", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", out_name,
    ]
    _run(cmd, out_dir, log_path)


def render_thumb(video: Path, at: float, out_name: str, out_dir: Path, log_path: Path) -> None:
    cmd = [
        config.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "warning",
        "-ss", f"{max(0.0, at):.3f}", "-i", str(video), "-frames:v", "1",
        "-vf", f"{CROP},{SCALE}", "-q:v", "3", out_name,
    ]
    _run(cmd, out_dir, log_path)
