"""Lightweight web previews (540x960, ~700 kbps) for the clips of the current (or pinned) manifest.

Never modifies existing files or manifests: writes <clip_basename>_preview.mp4 and merges preview.json
({served mp4 name: preview name}) in the clip folder.
Usage: python -m editor.previews <clip_dir> [<clip_dir> ...]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from . import config
from .pipeline import latest_manifest_name


def current_manifest_name(clip_dir: Path) -> str:
    pin = clip_dir / "PINNED_MANIFEST.txt"
    if pin.exists():
        name = pin.read_text(encoding="utf-8").strip().splitlines()[0].strip()
        if (clip_dir / name).exists():
            return name
    return latest_manifest_name(clip_dir)


def make_preview(src: Path, dst: Path, log_path: Path) -> None:
    cmd = [
        config.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "warning", "-i", str(src),
        "-vf", "scale=540:960:flags=lanczos,setsar=1",
        "-c:v", "libx264", "-profile:v", "main", "-preset", "medium", "-crf", "30",
        "-maxrate", "700k", "-bufsize", "1400k", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "64k", "-ac", "1", "-ar", "48000",
        "-movflags", "+faststart", str(dst),
    ]
    with open(log_path, "a", encoding="utf-8", errors="replace") as log:
        r = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        raise RuntimeError(f"preview ffmpeg failed for {src}; see {log_path}")


def previews_for_folder(clip_dir, manifest_name: str | None = None) -> dict[str, str]:
    d = Path(clip_dir)
    name = manifest_name or current_manifest_name(d)
    manifest = json.loads((d / name).read_text(encoding="utf-8"))
    mapping_path = d / "preview.json"
    mapping = json.loads(mapping_path.read_text(encoding="utf-8")) if mapping_path.exists() else {}
    for clip in manifest["clips"]:
        src = d / clip["mp4"]
        dst = d / f"{src.stem}_preview.mp4"
        if not dst.exists():  # never overwrite
            make_preview(src, dst, d / "preview.log")
        mapping[src.name] = dst.name
    mapping_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    return mapping


if __name__ == "__main__":
    for folder in sys.argv[1:]:
        print(folder, json.dumps(previews_for_folder(folder)))
