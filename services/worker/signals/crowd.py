"""Crowd / visual signal: YOLO person detection on 1 fps frames + frame-diff motion + box density.

Pure helpers (motion, coverage, normalization, hype) are unit-tested; the YOLO model is lazy-loaded.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import numpy as np

from .util import DEFAULT_INGEST_ROOT, ffmpeg_bin, run_logged

MODEL_NAME = "yolo11n"
MODEL_DIR = DEFAULT_INGEST_ROOT / "_models"
FRAME_WIDTH = 1280
JPEG_QUALITY = 80
# per-moment normalization floors (raw frame-diff / coverage / count), so a quiet shot is not stretched to 1.0
MOTION_FLOOR, DENSITY_FLOOR, COUNT_FLOOR = 0.08, 0.15, 10.0

_MODEL = None


def _load_model():
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    from ultralytics import YOLO

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    w = MODEL_DIR / f"{MODEL_NAME}.pt"
    if not w.exists():  # ultralytics downloads into the cwd when given a bare name
        cwd = os.getcwd()
        try:
            os.chdir(MODEL_DIR)
            YOLO(f"{MODEL_NAME}.pt")
        finally:
            os.chdir(cwd)
    _MODEL = YOLO(str(w))
    return _MODEL


def device_info() -> tuple[str, bool]:
    """(device, half). GPU half precision when CUDA torch is available, else CPU fp32. Override: SIG_YOLO_DEVICE."""
    forced = os.environ.get("SIG_YOLO_DEVICE")
    try:
        import torch

        cuda = torch.cuda.is_available()
    except Exception:  # noqa: BLE001
        cuda = False
    dev = forced or ("cuda:0" if cuda else "cpu")
    return dev, dev.startswith("cuda")


def detect_persons(frames_bgr: list[np.ndarray]) -> list[list[dict]]:
    """YOLO11n, class person only, conf 0.25, imgsz 640. Boxes in pixels of the given frames."""
    if not frames_bgr:
        return []
    model = _load_model()
    dev, half = device_info()
    kw = {"half": True} if half else {}  # only pass on GPU: 'half' is deprecated on newer ultralytics for CPU
    res = model.predict(frames_bgr, classes=[0], conf=0.25, imgsz=640, device=dev, verbose=False, **kw)
    out = []
    for r in res:
        boxes = []
        if r.boxes is not None and len(r.boxes):
            xyxy = r.boxes.xyxy.cpu().numpy()
            cf = r.boxes.conf.cpu().numpy()
            for (x1, y1, x2, y2), c in zip(xyxy, cf):
                boxes.append({"x": int(round(x1)), "y": int(round(y1)), "w": int(round(x2 - x1)), "h": int(round(y2 - y1)),
                              "conf": round(float(c), 3), "label": "person"})
        out.append(boxes)
    return out


# ------------------------------------------------------------------ pure helpers
def frame_motion(prev_gray: np.ndarray | None, gray: np.ndarray) -> float:
    """Mean absolute difference of two equally-sized uint8 gray frames, in 0..1 (raw, not normalized)."""
    if prev_gray is None or prev_gray.shape != gray.shape:
        return 0.0
    return float(np.mean(np.abs(gray.astype(np.int16) - prev_gray.astype(np.int16))) / 255.0)


def box_coverage(boxes: list[dict], width: int, height: int, scale: int = 4) -> float:
    """Fraction of the frame covered by the UNION of boxes (overlaps counted once)."""
    if not boxes or width <= 0 or height <= 0:
        return 0.0
    mask = np.zeros((max(1, height // scale), max(1, width // scale)), dtype=bool)
    for b in boxes:
        x0, y0 = max(0, int(b["x"] // scale)), max(0, int(b["y"] // scale))
        x1, y1 = int(np.ceil((b["x"] + b["w"]) / scale)), int(np.ceil((b["y"] + b["h"]) / scale))
        mask[y0:y1, x0:x1] = True
    return float(mask.mean())


def frame_hype(motion: float, density: float, count_norm: float) -> float:
    return float(0.5 * motion + 0.3 * density + 0.2 * count_norm)


def normalize_frames(raw: list[dict]) -> list[dict]:
    """raw items: {person_count, motion_raw, coverage}. Adds motion, density, hype (0..1, per-moment normalized with
    floors) and returns new dicts."""
    if not raw:
        return []
    mmax = max(max(r["motion_raw"] for r in raw), MOTION_FLOOR)
    dmax = max(max(r["coverage"] for r in raw), DENSITY_FLOOR)
    cmax = max(max(r["person_count"] for r in raw), COUNT_FLOOR)
    out = []
    for r in raw:
        m = float(np.clip(r["motion_raw"] / mmax, 0, 1))
        d = float(np.clip(r["coverage"] / dmax, 0, 1))
        c = float(np.clip(r["person_count"] / cmax, 0, 1))
        out.append({**r, "motion": round(m, 3), "density": round(d, 3), "hype": round(frame_hype(m, d, c), 3)})
    return out


def peak_frame(frames: list[dict], peak_sec: float) -> int | None:
    """Index of the max-hype frame; ties resolve to the frame closest to peak_sec."""
    if not frames:
        return None
    return int(max(range(len(frames)), key=lambda i: (frames[i]["hype"], -abs(frames[i]["t_sec"] - peak_sec))))


def visual_score(frames: list[dict]) -> float:
    """Mean of the 3 highest frame hype values (0..1)."""
    if not frames:
        return 0.0
    top = sorted((f["hype"] for f in frames), reverse=True)[:3]
    return float(np.mean(top))


# ------------------------------------------------------------------ frame sampling + orchestration
def sample_frames(video: Path, t0: float, n: int, tmp: Path, log: Path) -> list[np.ndarray]:
    """n frames at 1 fps starting at t0 (seconds), scaled to 1280 px wide, BGR uint8. May return fewer."""
    import cv2

    tmp.mkdir(parents=True, exist_ok=True)
    run_logged([ffmpeg_bin(), "-y", "-ss", f"{max(0.0, t0):.3f}", "-i", str(video), "-an", "-sn",
                "-vf", f"fps=1,scale={FRAME_WIDTH}:-2", "-frames:v", str(n), str(tmp / "%04d.png")], log, check=False)
    frames = []
    for p in sorted(tmp.glob("*.png")):
        im = cv2.imread(str(p))
        if im is not None:
            frames.append(im)
    return frames


def analyze_crowd(video: Path | None, moment_id: str, peak_sec: float, out_dir: Path, source_dir: Path,
                  half_span: float = 10.0, log: Path | None = None) -> dict:
    """Crowd block of the analysis file. Frame images are written to <source_dir>/analysis/<moment_id>/f_NNNN.jpg."""
    import cv2

    unavailable = {"available": False, "model": MODEL_NAME, "sample_every_sec": 1.0, "frames": [], "peak_frame_index": None}
    if video is None or not Path(video).exists():
        return unavailable
    log = log or (source_dir / "logs" / "crowd.log")
    start = max(0.0, peak_sec - half_span)
    n = int(2 * half_span) + 1
    (source_dir / "analysis").mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f"crowd_{moment_id}_", dir=str(source_dir / "analysis")))
    try:
        # one extra leading sample (start-1) only serves as the 'previous frame' for the first motion value
        lead = 1 if start >= 1.0 else 0
        frames = sample_frames(Path(video), start - lead, n + lead, tmp, log)
        if len(frames) <= lead:
            return unavailable
        grays = [cv2.cvtColor(cv2.resize(f, (320, 180)), cv2.COLOR_BGR2GRAY) for f in frames]
        use = frames[lead:]
        boxes_all = detect_persons(use)
        raw = []
        for i, (f, bx) in enumerate(zip(use, boxes_all)):
            h, w = f.shape[:2]
            gi = i + lead
            prev = grays[gi - 1] if gi >= 1 else None
            raw.append({"t_sec": round(start + i, 2), "width": int(w), "height": int(h), "boxes": bx,
                        "person_count": len(bx), "motion_raw": frame_motion(prev, grays[gi]),
                        "coverage": box_coverage(bx, w, h)})
        norm = normalize_frames(raw)
        img_dir = out_dir
        img_dir.mkdir(parents=True, exist_ok=True)
        for old in img_dir.glob("f_*.jpg"):
            old.unlink()
        rel_dir = f"analysis/{moment_id}"
        frames_out = []
        for i, (f, r) in enumerate(zip(use, norm), 1):
            name = f"f_{i:04d}.jpg"
            cv2.imwrite(str(img_dir / name), f, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
            frames_out.append({"t_sec": r["t_sec"], "image": f"{rel_dir}/{name}", "width": r["width"], "height": r["height"],
                               "boxes": r["boxes"], "person_count": r["person_count"], "motion": r["motion"],
                               "density": r["density"], "hype": r["hype"],
                               "motion_raw": round(r["motion_raw"], 4), "coverage": round(r["coverage"], 4)})
        return {"available": True, "model": MODEL_NAME, "sample_every_sec": 1.0, "frames": frames_out,
                "peak_frame_index": peak_frame(frames_out, peak_sec), "device": device_info()[0]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
