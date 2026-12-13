"""Public entrypoints: run_ingest(url, source_id, out_dir) and detect_moments(source_id, out_dir)."""
from __future__ import annotations

from .ingest import run_ingest  # noqa: F401  (re-export)

try:  # detect_moments is defined in detect.py once signals are implemented
    from .detect import detect_moments  # noqa: F401
except ImportError:  # pragma: no cover
    pass
