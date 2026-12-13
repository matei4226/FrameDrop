"""Validate docs/contracts/golden/*.json against the models. Exit 1 on mismatch."""
import json, sys
from pathlib import Path
from syntaxis_schemas import Moment, Transcript, ChatSlice, Meta

g = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "golden"
ok = True
for fn, model in [("moment.json", Moment), ("transcript.json", Transcript), ("chat_slice.json", ChatSlice), ("meta.json", Meta)]:
    try:
        model.model_validate(json.loads((g / fn).read_text(encoding="utf-8")))
        print("OK  ", fn)
    except Exception as e:
        ok = False
        print("FAIL", fn, e)
sys.exit(0 if ok else 1)
