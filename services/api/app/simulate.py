"""Simulated-metrics demo: python -m app.simulate [--runs 3]  -> inserts fake metrics, runs optimizer, prints weight drift."""
import json
import sys

from .db import SessionLocal, run_migrations
from .optimizer import run_optimizer, simulate_metrics


def main() -> None:
    run_migrations()
    runs = int(sys.argv[sys.argv.index("--runs") + 1]) if "--runs" in sys.argv else 1
    with SessionLocal() as db:
        for i in range(runs):
            simulate_metrics(db, seed=i)
            r = run_optimizer(db)
            print(f"run {i + 1}: version={r['version']} samples={r['samples_used']} rank_changes={len(r['rank_changes'])}")
            print(json.dumps(r["weights"]))


if __name__ == "__main__":
    main()
