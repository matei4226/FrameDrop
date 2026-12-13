"""Audio features per 1 s bucket from audio_16k.wav, computed in chunks (bounded RAM). Cached to audio_feats.npz."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .util import norm01, robust_z

SR = 16000
N_FFT = 2048
HOP = 4000  # 0.25 s
BLOCK_SEC = 120


def frame_features(y: np.ndarray, sr: int = SR) -> dict[str, np.ndarray]:
    """Per-frame (hop 0.25 s) rms dBFS, low-band (20-150 Hz) dB, spectral flatness, HF (>2 kHz) energy ratio."""
    import librosa

    if y.size < N_FFT:
        y = np.pad(y, (0, N_FFT - y.size))
    S = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=HOP, center=False)) ** 2  # power
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    low = (freqs >= 20) & (freqs <= 150)
    hf = freqs >= 2000
    total = S.sum(axis=0) + 1e-12
    rms = librosa.feature.rms(y=y, frame_length=N_FFT, hop_length=HOP, center=False)[0]
    n = min(rms.size, S.shape[1])
    flat = librosa.feature.spectral_flatness(S=np.sqrt(S[:, :n]) + 1e-10)[0]
    return {
        "rms_db": 20 * np.log10(rms[:n] + 1e-9),
        "low_db": 10 * np.log10(S[low, :n].sum(axis=0) + 1e-12),
        "flat": flat,
        "hf": (S[hf, :n].sum(axis=0) / total[:n]),
    }


def compute_audio_buckets(wav: Path, duration: float | None = None) -> dict[str, np.ndarray]:
    """Return 1 s arrays: rms_db, low_db, flat, hf (means of 4 frames/s)."""
    import soundfile as sf

    info = sf.info(str(wav))
    total_sec = info.frames / info.samplerate
    n = int(np.ceil(total_sec))
    acc = {k: [] for k in ("rms_db", "low_db", "flat", "hf")}
    block = BLOCK_SEC * info.samplerate
    with sf.SoundFile(str(wav)) as f:
        while True:
            y = f.read(block, dtype="float32")
            if y.size == 0:
                break
            if y.ndim > 1:
                y = y.mean(axis=1)
            if y.size < N_FFT:
                break
            ff = frame_features(y, info.samplerate)
            for k in acc:
                acc[k].append(ff[k])
    out = {}
    for k, parts in acc.items():
        arr = np.concatenate(parts) if parts else np.zeros(0)
        fps = 4
        m = (arr.size // fps) * fps
        sec = arr[:m].reshape(-1, fps).mean(axis=1) if m else np.zeros(0)
        fill = {"rms_db": -80.0, "low_db": -100.0, "flat": 0.0, "hf": 0.0}[k]
        full = np.full(n, fill)
        full[: min(n, sec.size)] = sec[:n]
        out[k] = full
    return out


def audio_signals(feats: dict[str, np.ndarray], win: int = 181) -> dict[str, np.ndarray]:
    """Normalized per-second signals in [0,1]: rms_z, bass, crowd (+ raw dBFS)."""
    from scipy.ndimage import minimum_filter1d

    rms_z = robust_z(feats["rms_db"], win, eps=1.5)  # eps in dB: silence/constant -> z ~ 0
    bass_z = robust_z(feats["low_db"], win, eps=1.5)
    # crowd burst: noise-like (flatness) + HF energy, sustained >= 2 s
    crowd_raw = np.log10(feats["flat"] + 1e-4) + 2.0 * feats["hf"]
    crowd_z = robust_z(crowd_raw, win, eps=0.25)
    crowd_z = minimum_filter1d(crowd_z, size=2, mode="nearest")
    # a crowd burst must also be loud: gate by positive rms_z
    crowd_z = np.where(rms_z > 0.5, crowd_z, 0.0)
    return {
        "rms_z": norm01(rms_z, 4.0),
        "bass": norm01(bass_z, 4.0),
        "crowd": norm01(crowd_z, 4.0),
    }
