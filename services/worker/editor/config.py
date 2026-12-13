"""Environment-driven config and binary discovery."""
from __future__ import annotations

import glob
import os
import shutil


def ollama_model() -> str:
    return os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")


def ollama_timeout() -> float:
    """Per-request timeout; the 9b model can need several minutes for a cold load on 4 GB VRAM."""
    return float(os.environ.get("OLLAMA_TIMEOUT", "600"))


def ollama_keep_alive() -> str:
    """Keep the model loaded between moments."""
    return os.environ.get("OLLAMA_KEEP_ALIVE", "30m")


def ollama_host() -> str:
    h = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    if not h.startswith("http"):
        h = "http://" + h
    return h.rstrip("/")


def find_bin(name: str, env_var: str) -> str:
    explicit = os.environ.get(env_var)
    if explicit:
        return explicit
    found = shutil.which(name)
    if found:
        return found
    # winget installs are not always on the current process PATH
    local = os.environ.get("LOCALAPPDATA", "")
    pats = glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", f"{name}.exe"))
    if pats:
        return sorted(pats)[-1]
    raise FileNotFoundError(f"{name} not found; set {env_var} or add it to PATH")


def ffmpeg_bin() -> str:
    return find_bin("ffmpeg", "FFMPEG_BIN")


def ffprobe_bin() -> str:
    return find_bin("ffprobe", "FFPROBE_BIN")
