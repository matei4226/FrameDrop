"""ffprobe-based checker for rendered clips (1080x1920, h264 + aac, faststart).

Faststart is verified by parsing top-level MP4 boxes (moov must precede mdat), which needs no
external tool. Everything else uses ffprobe (env FFPROBE_BIN or PATH).
"""
from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
from pathlib import Path

from contract_validators import Report


def _winget_bin(name: str) -> str | None:
    """winget installs ffmpeg without refreshing PATH in already-open shells; look there too."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    hits = sorted(Path(base, "Microsoft", "WinGet", "Packages").glob(f"Gyan.FFmpeg*/*/bin/{name}.exe"))
    return str(hits[-1]) if hits else None


def find_ffprobe() -> str | None:
    env = os.environ.get("FFPROBE_BIN")
    if env and (Path(env).exists() or shutil.which(env)):
        return env
    return shutil.which("ffprobe") or _winget_bin("ffprobe")


def find_ffmpeg() -> str | None:
    env = os.environ.get("FFMPEG_BIN")
    if env and (Path(env).exists() or shutil.which(env)):
        return env
    return shutil.which("ffmpeg") or _winget_bin("ffmpeg")


def top_level_boxes(path: Path, limit: int = 64) -> list[tuple[str, int, int]]:
    """Return [(type, offset, size)] of top-level MP4 boxes."""
    out = []
    size_total = Path(path).stat().st_size
    with open(path, "rb") as f:
        pos = 0
        while pos < size_total and len(out) < limit:
            f.seek(pos)
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            size, typ = struct.unpack(">I4s", hdr)
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
            elif size == 0:
                size = size_total - pos
            if size < 8:
                break
            out.append((typ.decode("latin1"), pos, size))
            pos += size
    return out


def is_faststart(path: Path) -> bool | None:
    """True if moov precedes mdat, False if after, None if either box is missing."""
    boxes = top_level_boxes(path)
    off = {}
    for t, o, _ in boxes:
        off.setdefault(t, o)
    if "moov" not in off or "mdat" not in off:
        return None
    return off["moov"] < off["mdat"]


def probe(path: Path, ffprobe: str | None = None) -> dict:
    ffprobe = ffprobe or find_ffprobe()
    cp = subprocess.run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                         str(path)], capture_output=True, text=True, timeout=60)
    if cp.returncode != 0:
        raise RuntimeError(f"ffprobe failed rc={cp.returncode}: {cp.stderr.strip()[:300]}")
    return json.loads(cp.stdout)


def check_mp4(path: Path, expected_duration: float | None = None, tol: float = 1.0,
              width: int = 1080, height: int = 1920, ffprobe: str | None = None) -> Report:
    path = Path(path)
    r = Report(path.name)
    if not path.exists():
        r.err("file does not exist")
        return r
    if path.stat().st_size == 0:
        r.err("file is empty")
        return r
    try:
        info = probe(path, ffprobe)
    except Exception as ex:  # noqa: BLE001
        r.err(str(ex))
        return r
    streams = info.get("streams", [])
    v = [s for s in streams if s.get("codec_type") == "video"]
    a = [s for s in streams if s.get("codec_type") == "audio"]
    if len(v) != 1:
        r.err(f"expected 1 video stream, found {len(v)}")
    else:
        v = v[0]
        if v.get("codec_name") != "h264":
            r.err(f"video codec {v.get('codec_name')} != h264")
        if (v.get("width"), v.get("height")) != (width, height):
            r.err(f"video size {v.get('width')}x{v.get('height')} != {width}x{height}")
        if v.get("pix_fmt") not in (None, "yuv420p"):
            r.warn(f"pix_fmt {v.get('pix_fmt')} (yuv420p recommended for players)")
        rot = [sd for sd in v.get("side_data_list", []) if "rotation" in sd]
        if rot and rot[0]["rotation"] % 360 != 0:
            r.err(f"rotation side data {rot[0]['rotation']} (size would be wrong when displayed)")
    if len(a) != 1:
        r.err(f"expected 1 audio stream, found {len(a)}")
    elif a[0].get("codec_name") != "aac":
        r.err(f"audio codec {a[0].get('codec_name')} != aac")
    fs = is_faststart(path)
    if fs is None:
        r.err("could not find moov/mdat boxes")
    elif not fs:
        r.err("not faststart: moov after mdat")
    try:
        dur = float(info["format"]["duration"])
    except (KeyError, ValueError, TypeError):
        r.err("no container duration")
        dur = None
    if dur is not None:
        if dur <= 0:
            r.err(f"duration {dur}")
        if expected_duration is not None and abs(dur - expected_duration) > tol:
            r.err(f"duration {dur:.2f}s differs from expected {expected_duration:.2f}s by > {tol}s")
    return r
