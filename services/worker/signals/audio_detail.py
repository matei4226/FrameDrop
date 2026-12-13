"""Per-moment audio detail (ANALYSIS.md section 1): bands, onset, centroid, mel spectrogram PNG, BPM, drop.

Pure functions operating on a mono float array `y` at sample rate `sr` that starts at source time `t0`.
A 44.1 kHz slice is extracted from video.mp4 when available (full 20 Hz - 16 kHz band range); otherwise the
16 kHz WAV is used (bands above 8 kHz are then empty/capped).
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from .util import ffmpeg_bin, run_logged

HOP_SEC = 0.25
N_FFT = 4096
BAND_EDGES = {
    "sub_bass": [20, 60], "bass": [60, 250], "low_mid": [250, 500], "mid": [500, 2000],
    "high_mid": [2000, 4000], "presence": [4000, 6000], "brilliance": [6000, 16000],
}
MEL_BINS = 96
MEL_PX_PER_SEC = 16          # 4 px per 0.25 s hop
MEL_HEIGHT = 192             # 2 px per mel bin
MEL_TOP_DB = 70.0
MIN_BAND_RANGE_DB = 12.0
DROP_MIN_DB = 3.0


def extract_slice(media: Path, t0: float, dur: float, out_wav: Path, log: Path, sr: int = 44100) -> Path | None:
    """ffmpeg: mono PCM slice [t0, t0+dur] of `media` at `sr`. Returns None when the slice is empty/unreadable."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    rc = run_logged([ffmpeg_bin(), "-y", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(media), "-vn", "-ac", "1",
                     "-ar", str(sr), "-c:a", "pcm_s16le", str(out_wav)], log, check=False)
    if rc != 0 or not out_wav.exists() or out_wav.stat().st_size < 2000:
        return None
    return out_wav


def load_wav(path: Path) -> tuple[np.ndarray, int]:
    import soundfile as sf

    y, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if y.ndim > 1:
        y = y.mean(axis=1)
    return np.ascontiguousarray(y), int(sr)


def band_power_db(S: np.ndarray, sr: int, n_fft: int, edges: dict | None = None) -> dict[str, np.ndarray]:
    """S = power spectrogram (freq x frames). Returns band -> dB power per frame (floor -120 dB)."""
    import librosa

    edges = edges or BAND_EDGES
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    nyq = sr / 2.0
    out = {}
    for name, (lo, hi) in edges.items():
        m = (freqs >= lo) & (freqs < min(hi, nyq + 1))
        if lo >= nyq or not m.any():
            out[name] = np.full(S.shape[1], -120.0)
        else:
            out[name] = 10.0 * np.log10(S[m].sum(axis=0) + 1e-12)
    return out


def normalize_db_band(db: np.ndarray, min_range: float = MIN_BAND_RANGE_DB) -> np.ndarray:
    """dB -> 0..1 per moment (min-max, with a minimum dB range so quiet noise is not stretched to full scale)."""
    db = np.asarray(db, dtype=np.float64)
    if db.size == 0 or db.max() <= -100.0:
        return np.zeros_like(db)
    lo = float(db.min())
    rng = max(float(db.max()) - lo, min_range)
    return np.clip((db - lo) / rng, 0.0, 1.0)


def find_drop(t: np.ndarray, bass_db: np.ndarray, peak_sec: float, radius: float = 10.0, look: int = 4,
              min_db: float = DROP_MIN_DB) -> tuple[float | None, float]:
    """Biggest positive jump of bass energy near the peak: mean(next `look` frames) - mean(previous `look` frames).
    Returns (time of the jump or None when below min_db, jump in dB)."""
    n = len(bass_db)
    if n < 2 * look + 1:
        return None, 0.0
    best_i, best = -1, 0.0
    for i in range(look, n - look + 1):
        if abs(float(t[i]) - peak_sec) > radius:
            continue
        j = float(np.mean(bass_db[i:i + look]) - np.mean(bass_db[i - look:i]))
        if j > best:
            best_i, best = i, j
    if best_i < 0 or best < min_db:
        return None, round(best, 2)
    return round(float(t[best_i]), 2), round(best, 2)


def tempo_confidence(profile: np.ndarray, bpms: np.ndarray, lo: float = 60.0, hi: float = 200.0) -> tuple[float, float]:
    """Sharpness of the tempogram peak in lo..hi BPM: z = (max - mean)/std of the mean-tempogram profile, mapped to
    0..1 as z/8. Returns (bpm at the peak, confidence)."""
    m = (bpms >= lo) & (bpms <= hi) & np.isfinite(bpms)
    if m.sum() < 5:
        return 0.0, 0.0
    p, b = np.asarray(profile)[m], np.asarray(bpms)[m]
    sd = float(p.std())
    if sd < 1e-9 or float(p.max()) <= 0:
        return 0.0, 0.0
    z = (float(p.max()) - float(p.mean())) / sd
    return float(b[int(np.argmax(p))]), float(np.clip(z / 8.0, 0.0, 1.0))


def analyze_beats(y: np.ndarray, sr: int, t0: float, fine_hop: int) -> tuple[float, float, list[float], np.ndarray]:
    """(bpm, confidence, beat times (abs sec), fine onset envelope). Silent/short input -> (0, 0, [], env)."""
    import librosa

    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=fine_hop)
    if y.size < sr * 6 or float(env.max()) < 1e-6:
        return 0.0, 0.0, [], env
    tempo, frames = librosa.beat.beat_track(onset_envelope=env, sr=sr, hop_length=fine_hop)
    bpm = float(np.atleast_1d(tempo)[0])
    win = min(384, max(32, env.size))
    tg = librosa.feature.tempogram(onset_envelope=env, sr=sr, hop_length=fine_hop, win_length=win)
    bpms = librosa.tempo_frequencies(win, sr=sr, hop_length=fine_hop)
    _, conf = tempo_confidence(tg.mean(axis=1), bpms)
    beats = [round(float(t0 + b), 3) for b in librosa.frames_to_time(frames, sr=sr, hop_length=fine_hop)]
    if conf < 0.2:
        beats = []
    return bpm, conf, beats, env


def _group_max(env: np.ndarray, per: int, n: int) -> np.ndarray:
    """Max-pool a fine envelope onto n coarse frames, each centred on i*per fine frames."""
    half = per // 2
    padded = np.concatenate([np.zeros(half), env, np.zeros(per * (n + 1))])
    out = np.zeros(n)
    for i in range(n):
        seg = padded[i * per: i * per + per]
        out[i] = seg.max() if seg.size else 0.0
    return out


def render_spectrogram(y: np.ndarray, sr: int, out_png: Path) -> dict:
    """Mel spectrogram PNG: 96 mel bins x 2 px = 192 px high, 16 px/s wide, magma on dark, no axes.
    Returns {"frames", "fmax"}."""
    import librosa
    from matplotlib import colormaps
    from PIL import Image

    n_fft = 8192 if sr >= 32000 else 4096
    hop = max(1, int(round(sr / MEL_PX_PER_SEC)))
    fmax = float(min(16000, sr / 2.0))
    M = librosa.feature.melspectrogram(y=y, sr=sr, n_fft=n_fft, hop_length=hop, n_mels=MEL_BINS, fmin=20, fmax=fmax,
                                       power=2.0, center=True)
    db = librosa.power_to_db(M, ref=max(float(M.max()), 1e-10), top_db=MEL_TOP_DB)
    norm = np.clip((db + MEL_TOP_DB) / MEL_TOP_DB, 0.0, 1.0)
    rgb = (colormaps["magma"](norm)[..., :3] * 255).astype(np.uint8)       # (mel, frames, 3)
    rgb = np.repeat(rgb[::-1], MEL_HEIGHT // MEL_BINS, axis=0)             # low frequencies at the bottom
    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(out_png, optimize=True)
    return {"frames": int(norm.shape[1]), "fmax": fmax}


def compute_audio_detail(y: np.ndarray, sr: int, t0: float, peak_sec: float, moment_id: str,
                         png_path: Path, png_rel: str) -> dict:
    """Full `audio` block of the analysis file (+ additive `drop_db`, `sample_rate`)."""
    import librosa

    hop = int(round(sr * HOP_SEC))
    if y.size < N_FFT:
        y = np.pad(y, (0, N_FFT - y.size))
    S = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=hop, center=True)) ** 2
    n = S.shape[1]
    t = np.round(t0 + np.arange(n) * HOP_SEC, 3)
    bands_db = band_power_db(S, sr, N_FFT)
    rms = librosa.feature.rms(y=y, frame_length=N_FFT, hop_length=hop, center=True)[0][:n]
    rms_db = 20.0 * np.log10(rms + 1e-9)
    cent = librosa.feature.spectral_centroid(S=np.sqrt(S), sr=sr, n_fft=N_FFT)[0][:n]
    fine = max(64, hop // 20)
    bpm, conf, beats, env = analyze_beats(y, sr, t0, fine)
    onset = _group_max(env, hop // fine, n)
    onset = onset / onset.max() if onset.max() > 0 else onset
    # floor at -80 dB so digital silence before a drop does not fake a 100 dB jump
    bass_db = np.maximum(10.0 * np.log10(10 ** (bands_db["sub_bass"] / 10.0) + 10 ** (bands_db["bass"] / 10.0)), -80.0)
    drop_t, drop_db = find_drop(t, bass_db, peak_sec)
    spec = render_spectrogram(y, sr, png_path)
    return {
        "hop_sec": HOP_SEC,
        "t": t.tolist(),
        "rms_db": np.round(rms_db, 2).tolist(),
        "onset": np.round(onset, 3).tolist(),
        "spectral_centroid_hz": np.round(cent, 1).tolist(),
        "bands": {k: np.round(normalize_db_band(v), 3).tolist() for k, v in bands_db.items()},
        "band_edges_hz": BAND_EDGES,
        "spectrogram": {"png": png_rel, "mel_bins": MEL_BINS, "t0": float(t0),
                        "t1": round(float(t0) + spec["frames"] / MEL_PX_PER_SEC, 3),
                        "fmin": 20, "fmax": spec["fmax"], "px_per_sec": MEL_PX_PER_SEC},
        "bpm": round(bpm, 1), "bpm_confidence": round(conf, 3), "beats": beats,
        "drop_sec": drop_t, "drop_db": drop_db,
        "loudness_peak_db": round(float(rms_db.max()), 2),
        "key": None,
        "sample_rate": sr,
        "_bass_db": bass_db,  # internal (stripped by caller): used for the 'why' text
    }
