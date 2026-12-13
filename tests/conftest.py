"""Shared pytest config for tests/ (QA-owned). Makes helper dirs importable (no packages needed)."""
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parent
for sub in ("contracts", "media", "smoke", "edge"):
    p = str(TESTS / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

GOLDEN = REPO / "docs" / "contracts" / "golden"
QA_TMP = REPO / "storage" / "qa" / "tmp"   # QA scratch; never touch storage/qa/golden
