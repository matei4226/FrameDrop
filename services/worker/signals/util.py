"""Shared helpers: binaries, subprocess with log redirection, json io, math."""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

# repo root = services/worker/signals/util.py -> parents[3]
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INGEST_ROOT = REPO_ROOT / "storage" / "ingest"

KNOWN_FIXTURES = {
    "src1": "https://www.youtube.com/watch?v=arenz7bRflw",
    "src2": "https://www.youtube.com/watch?v=MSBs8UrKWO8",
}


def _find_winget(name: str) -> str | None:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    pats = glob.glob(os.path.join(base, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "**", "bin", name + ".exe"), recursive=True)
    return pats[0] if pats else None


def ffmpeg_bin() -> str:
    return os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or _find_winget("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return os.environ.get("FFPROBE_BIN") or shutil.which("ffprobe") or _find_winget("ffprobe") or "ffprobe"


def run_logged(cmd: list[str], log_path: Path, check: bool = True) -> int:
    """Run a command, redirecting stdout+stderr to log_path (never to our context)."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "ab") as fh:
        fh.write(("\n$ " + " ".join(cmd) + "\n").encode("utf-8", "replace"))
        fh.flush()
        rc = subprocess.call(cmd, stdout=fh, stderr=subprocess.STDOUT)
    if check and rc != 0:
        raise RuntimeError(f"command failed rc={rc}; see {log_path}")
    return rc


def log_tail(path: Path, n: int = 5) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except OSError:
        return []


def ytdlp_cmd(*args: str) -> list[str]:
    cmd = [sys.executable, "-m", "yt_dlp", "--no-colors", "--no-warnings"]
    ff = ffmpeg_bin()
    if os.path.isabs(ff):
        cmd += ["--ffmpeg-location", os.path.dirname(ff)]
    return cmd + list(args)


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, obj, indent: int | None = 2) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent), encoding="utf-8")
    os.replace(tmp, path)


def read_jsonl(path: Path) -> list[dict]:
    out: list[dict] = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def robust_z(x: np.ndarray, win: int = 181, eps: float = 1e-3) -> np.ndarray:
    """Rolling-median / MAD z-score: (x - med) / (MAD*1.4826 + eps)."""
    from scipy.ndimage import median_filter

    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return x
    win = max(3, int(win) | 1)
    med = median_filter(x, size=win, mode="nearest")
    mad = median_filter(np.abs(x - med), size=win, mode="nearest")
    return (x - med) / (mad * 1.4826 + eps)


def norm01(z: np.ndarray, scale: float) -> np.ndarray:
    return np.clip(np.asarray(z, dtype=np.float64) / scale, 0.0, 1.0)


def smooth(x: np.ndarray, width: int) -> np.ndarray:
    from scipy.ndimage import uniform_filter1d

    x = np.asarray(x, dtype=np.float64)
    if x.size == 0 or width <= 1:
        return x
    return uniform_filter1d(x, size=int(width), mode="nearest")


def fmt_hms(t: float) -> str:
    t = int(max(0, round(t)))
    return f"{t // 3600:02d}:{(t % 3600) // 60:02d}:{t % 60:02d}"
