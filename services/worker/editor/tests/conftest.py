import json
import sys
from pathlib import Path

import pytest

# make `import editor` work: parent of the package dir is services/worker
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

GOLDEN = Path(__file__).resolve().parents[4] / "docs" / "contracts" / "golden"


@pytest.fixture
def moment():
    return json.loads((GOLDEN / "moment.json").read_text(encoding="utf-8"))


@pytest.fixture
def transcript():
    return json.loads((GOLDEN / "transcript.json").read_text(encoding="utf-8"))


@pytest.fixture
def chat():
    return json.loads((GOLDEN / "chat_slice.json").read_text(encoding="utf-8"))


@pytest.fixture
def words(transcript):
    return [w for s in transcript["segments"] for w in s["words"]]
