"""Initial scorer: rank_score = sum_k w_k * feature_k (all features in [0,1]); weights in optimizer_weights."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import OptimizerWeights, UgcClip, utcnow

FEATURES = ["comment_velocity", "crowd_energy", "audio_peak", "hype_score", "hook_type", "duration_fit", "has_speech"]
DEFAULT_WEIGHTS = {
    "comment_velocity": 0.20, "crowd_energy": 0.10, "audio_peak": 0.15, "hype_score": 0.30,
    "hook_type": 0.05, "duration_fit": 0.10, "has_speech": 0.10,
}
DURATION_TARGET = {"A": (15.0, 22.0), "B": (25.0, 40.0)}


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def duration_fit(variant_code: str, duration: float | None) -> float:
    if not duration:
        return 0.5
    lo, hi = DURATION_TARGET.get(variant_code, (15.0, 40.0))
    if lo <= duration <= hi:
        return 1.0
    d = lo - duration if duration < lo else duration - hi
    return _clip01(1.0 - d / 10.0)


def compute_features(clip: UgcClip) -> dict[str, float]:
    sb = (clip.moment.signal_breakdown or {}) if clip.moment else {}
    return {
        "comment_velocity": _clip01(sb.get("chat_z", 0.0)),
        "crowd_energy": _clip01(sb.get("crowd_burst", 0.0)),
        "audio_peak": _clip01(sb.get("audio_rms_z", 0.0)),
        "hype_score": _clip01(clip.hype_score),
        "hook_type": 1.0 if clip.variant_code == "A" else 0.6,
        "duration_fit": duration_fit(clip.variant_code, clip.duration_sec),
        "has_speech": 1.0 if sb.get("asr_hit", 0.0) > 0 else 0.0,
    }


def score(features: dict[str, float], weights: dict[str, float]) -> float:
    return round(sum(weights.get(k, 0.0) * features.get(k, 0.0) for k in FEATURES), 6)


def get_active_weights(db: Session) -> OptimizerWeights:
    row = db.scalars(select(OptimizerWeights).where(OptimizerWeights.is_active.is_(True))
                     .order_by(OptimizerWeights.version.desc())).first()
    if row is None:
        row = OptimizerWeights(version=1, weights=dict(DEFAULT_WEIGHTS), is_active=True,
                               notes="seeded defaults", created_at=utcnow())
        db.add(row)
        db.commit()
    return row


def score_clip(db: Session, clip: UgcClip, weights: dict[str, float] | None = None) -> float:
    w = weights or get_active_weights(db).weights
    clip.features = compute_features(clip)
    clip.rank_score = score(clip.features, w)
    return clip.rank_score


def score_all(db: Session, weights: dict[str, float] | None = None) -> int:
    w = weights or get_active_weights(db).weights
    clips = db.scalars(select(UgcClip)).unique().all()
    for c in clips:
        score_clip(db, c, w)
    db.commit()
    return len(clips)
