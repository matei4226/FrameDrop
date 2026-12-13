"""Optimizer skeleton: ridge regression of engagement target on clip features, damped + bounded weight update.

target(clip) = 0.35*watch_pct + 0.25*share_rate + 0.20*like_rate + 0.20*download_norm  (each min-max normalised)
new_w = clip((1-step)*w + step*w_ridge, min_w, max_w) renormalised to sum 1. A new optimizer_weights version is written.
"""
from __future__ import annotations

import random

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ClipMetric, OptimizerWeights, UgcClip, utcnow
from .scorer import FEATURES, compute_features, get_active_weights, score

MIN_SAMPLES = 4
RIDGE_LAMBDA = 1.0


def _minmax(a: np.ndarray) -> np.ndarray:
    rng = a.max() - a.min()
    return (a - a.min()) / rng if rng > 1e-9 else np.zeros_like(a)


def _latest_metrics(db: Session) -> dict[str, ClipMetric]:
    out: dict[str, ClipMetric] = {}
    for m in db.scalars(select(ClipMetric).order_by(ClipMetric.recorded_at)):
        out[m.clip_id] = m  # last row wins (metrics are cumulative snapshots)
    return out


def simulate_metrics(db: Session, seed: int | None = None) -> int:
    """Insert synthetic cumulative metrics. Hidden 'true taste' favours crowd_energy, duration_fit and
    comment_velocity, so the optimizer should shift weight toward them. Demonstration only."""
    rnd = random.Random(seed)
    n = 0
    for c in db.scalars(select(UgcClip)).unique():
        f = compute_features(c)
        appeal = 0.45 * f["crowd_energy"] + 0.30 * f["duration_fit"] + 0.25 * f["comment_velocity"]
        views = int(200 + 4000 * appeal * rnd.uniform(0.8, 1.2))
        db.add(ClipMetric(
            clip_id=c.id, recorded_at=utcnow(), views=views,
            avg_watch_pct=round(min(1.0, 0.25 + 0.7 * appeal + rnd.uniform(-0.05, 0.05)), 4),
            shares=int(views * (0.01 + 0.08 * appeal)), likes=int(views * (0.03 + 0.12 * appeal)),
            comments=int(views * 0.01), downloads=int(views * (0.005 + 0.05 * appeal)),
        ))
        n += 1
    db.commit()
    return n


def run_optimizer(db: Session, step: float = 0.2, min_w: float = 0.02, max_w: float = 0.6,
                  include_demo: bool = True) -> dict:
    active = get_active_weights(db)
    old_w = {k: float(active.weights.get(k, 0.0)) for k in FEATURES}
    clips = list(db.scalars(select(UgcClip)).unique())
    old_order = {c.id: i + 1 for i, c in enumerate(sorted(clips, key=lambda c: (-c.rank_score, c.id)))}
    old_scores = {c.id: c.rank_score for c in clips}
    metrics = _latest_metrics(db)
    rows = [(c, metrics[c.id]) for c in clips if c.id in metrics and metrics[c.id].views > 0]

    new_w, notes, used = dict(old_w), "no-op: not enough samples", len(rows)
    if len(rows) >= MIN_SAMPLES:
        X = np.array([[compute_features(c)[k] for k in FEATURES] for c, _ in rows])
        watch = np.array([m.avg_watch_pct for _, m in rows])
        share = np.array([m.shares / m.views for _, m in rows])
        like = np.array([m.likes / m.views for _, m in rows])
        dl = np.array([max(m.downloads, c.download_count) for c, m in rows], dtype=float)
        y = 0.35 * _minmax(watch) + 0.25 * _minmax(share) + 0.20 * _minmax(like) + 0.20 * _minmax(dl)
        sd = X.std(axis=0)
        Z = (X - X.mean(axis=0)) / np.where(sd > 1e-9, sd, 1.0)
        yc = y - y.mean()
        beta = np.linalg.solve(Z.T @ Z + RIDGE_LAMBDA * np.eye(Z.shape[1]), Z.T @ yc)
        target = np.clip(beta, 0, None)
        if target.sum() > 1e-9:
            target = target / target.sum()
            blended = {k: (1 - step) * old_w[k] + step * float(t) for k, t in zip(FEATURES, target)}
            blended = {k: min(max(v, min_w), max_w) for k, v in blended.items()}
            s = sum(blended.values())
            new_w = {k: round(v / s, 6) for k, v in blended.items()}
            notes = f"ridge step={step} samples={len(rows)}"

    version = active.version
    if new_w != old_w:
        active.is_active = False
        version = active.version + 1
        db.add(OptimizerWeights(version=version, weights=new_w, is_active=True, notes=notes, created_at=utcnow()))
        db.flush()
    for c in clips:
        c.features = compute_features(c)
        c.rank_score = score(c.features, new_w)
    db.commit()
    new_order = {c.id: i + 1 for i, c in enumerate(sorted(clips, key=lambda c: (-c.rank_score, c.id)))}
    changes = [dict(clip_id=c.id, old_rank=old_order[c.id], new_rank=new_order[c.id],
                    old_score=old_scores[c.id], new_score=c.rank_score)
               for c in sorted(clips, key=lambda c: new_order[c.id])
               if old_order[c.id] != new_order[c.id] and (include_demo or not c.is_demo)]
    return dict(version=version, previous_version=active.version if version != active.version else None,
                weights=new_w, previous_weights=old_w, clips_scored=len(clips), samples_used=used,
                rank_changes=changes)
