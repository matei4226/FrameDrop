"""Source-wide visual/crowd signal for moment detection (optional, SIG_USE_VISUAL=1 or `--visual`).

One low-res frame every `step` seconds is piped from ffmpeg, YOLO counts persons, frame-diff gives motion. The per-sample
hype (0.5 motion + 0.3 density + 0.2 count, each scaled by its own p95 with floors) is turned into a per-second
0..1 signal by a rolling robust z-score, like the other signals. Cached to visual_feats.npz.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import numpy as np

from . import crowd as cr
from .util import ffmpeg_bin, norm01, robust_z, smooth

W, H = 640, 360
BATCH = 16


def samples_to_signal(raw_motion: np.ndarray, coverage: np.ndarray, count: np.ndarray, step: float, n: int) -> np.ndarray:
    """Per-sample raw features -> per-second 0..1 visual signal of length n (pure, unit-tested)."""
    if raw_motion.size == 0 or n <= 0:
        return np.zeros(max(n, 0))

    def scale(x, floor):
        return np.clip(x / max(float(np.percentile(x, 95)), floor), 0.0, 1.0)

    hype = 0.5 * scale(raw_motion, cr.MOTION_FLOOR) + 0.3 * scale(coverage, cr.DENSITY_FLOOR) + 0.2 * scale(count, cr.COUNT_FLOOR)
    t_samples = np.arange(hype.size) * step + step / 2.0
    per_sec = np.interp(np.arange(n) + 0.5, t_samples, hype)
    z = robust_z(smooth(per_sec, max(3, int(step) * 2 + 1)), 181, eps=0.05)
    return norm01(z, 4.0)


def compute_visual_feats(video: Path, duration: float, out_npz: Path | None, log: Path, step: float | None = None,
                         start: float = 0.0, length: float | None = None) -> dict | None:
    """Stream frames from `video`, return {"visual": per-second array, ...} and cache to out_npz. None if unreadable.
    start/length (optional) read only that window of the video; the result is then relative to `start` (length n)."""
    import cv2

    out_npz = Path(out_npz) if out_npz else None
    if out_npz is not None and out_npz.exists():
        z = np.load(out_npz)
        return {k: z[k] for k in z.files}
    step = float(step or os.environ.get("SIG_VISUAL_STEP") or (2.0 if duration <= 7200 else 3.0))
    log.parent.mkdir(parents=True, exist_ok=True)
    vf = f"fps=1/{step:g},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2"
    pre = ["-ss", f"{start:.3f}", "-t", f"{length:.3f}"] if length else []
    cmd = [ffmpeg_bin(), "-v", "error", *pre, "-i", str(video), "-an", "-sn", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    fsz = W * H * 3
    motion, cover, count = [], [], []
    prev = None
    batch: list[np.ndarray] = []
    t0 = time.time()
    with open(log, "ab") as errf:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf)

        def flush():
            nonlocal prev
            if not batch:
                return
            boxes = cr.detect_persons(batch)
            for im, bx in zip(batch, boxes):
                g = cv2.cvtColor(cv2.resize(im, (160, 90)), cv2.COLOR_BGR2GRAY)
                motion.append(cr.frame_motion(prev, g))
                prev = g
                cover.append(cr.box_coverage(bx, W, H))
                count.append(len(bx))
            batch.clear()

        while True:
            buf = proc.stdout.read(fsz)
            if len(buf) < fsz:
                break
            batch.append(np.frombuffer(buf, dtype=np.uint8).reshape(H, W, 3).copy())
            if len(batch) >= BATCH:
                flush()
                if (len(motion) // BATCH) % 25 == 0:
                    with open(log, "a", encoding="utf-8") as fh:
                        fh.write(f"visual: {len(motion)} samples, {time.time() - t0:.0f}s\n")
        flush()
        proc.stdout.close()
        proc.wait()
    if not motion:
        return None
    n = int(np.ceil(length)) if length else (int(np.ceil(duration)) if duration else int(len(motion) * step))
    m, c, k = np.asarray(motion), np.asarray(cover), np.asarray(count, dtype=float)
    feats = {"visual": samples_to_signal(m, c, k, step, n), "motion_raw": m, "coverage": c, "count": k, "step": np.asarray(step)}
    if out_npz is not None:
        np.savez_compressed(out_npz, **feats)
    return feats


def compute_visual_windows(video: Path, duration: float, windows: list[tuple[float, float]], out_npz: Path, log: Path) -> dict | None:
    """Visual signal only inside `windows` (source-timeline seconds); zeros elsewhere. Cached to out_npz.
    Returns {"visual": per-second array of length ceil(duration), "windows": Nx2}."""
    out_npz = Path(out_npz)
    if out_npz.exists():
        z = np.load(out_npz)
        return {k: z[k] for k in z.files}
    n = int(np.ceil(duration))
    vis = np.zeros(n)
    got = False
    for (a, b) in windows:
        a, b = max(0.0, float(a)), min(float(duration), float(b))
        if b - a < 10:
            continue
        f = compute_visual_feats(video, b - a, None, log, start=a, length=b - a)
        if f is None:
            continue
        got = True
        v = f["visual"]
        i0 = int(round(a))
        m = min(v.size, n - i0)
        vis[i0:i0 + m] = v[:m]
    if not got:
        return None
    feats = {"visual": vis, "windows": np.asarray(windows, dtype=float)}
    np.savez_compressed(out_npz, **feats)
    return feats
