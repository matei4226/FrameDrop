"""Admin: reset real-clip stats to the seeded state. python -m app.reset_demo_stats [--include-demo] [--yes]
- download_count=0, deletes download_events + clip_metrics_timeseries rows for real (is_demo=false) clips
  (all clips with --include-demo)
- optimizer_weights: drops versions > 1, restores v1 = DEFAULT_WEIGHTS (active), re-scores all clips
Not run automatically."""
import sys

from sqlalchemy import delete, select

from .db import SessionLocal, run_migrations
from .models import ClipMetric, DownloadEvent, OptimizerWeights, UgcClip
from .scorer import DEFAULT_WEIGHTS, get_active_weights, score_all


def main() -> None:
    if "--yes" not in sys.argv:
        print("This resets download counts, metrics and optimizer weights. Re-run with --yes to confirm.")
        return
    run_migrations()
    inc = "--include-demo" in sys.argv
    with SessionLocal() as db:
        ids = [c.id for c in db.scalars(select(UgcClip)).unique() if inc or not c.is_demo]
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            db.execute(delete(DownloadEvent).where(DownloadEvent.clip_id.in_(chunk)))
            db.execute(delete(ClipMetric).where(ClipMetric.clip_id.in_(chunk)))
            for c in db.scalars(select(UgcClip).where(UgcClip.id.in_(chunk))).unique():
                c.download_count = 0
        db.execute(delete(OptimizerWeights).where(OptimizerWeights.version > 1))
        v1 = db.scalars(select(OptimizerWeights).where(OptimizerWeights.version == 1)).first()
        if v1:
            v1.weights, v1.is_active, v1.notes = dict(DEFAULT_WEIGHTS), True, "seeded defaults (reset)"
        db.commit()
        get_active_weights(db)
        print(f"reset {len(ids)} clips; weights back to v1; rescored {score_all(db)} clips")


if __name__ == "__main__":
    main()
