"""Regenerate packages/schemas/jsonschema/*.json from the pydantic models.
Usage: python packages/schemas/scripts/export_jsonschema.py"""
import json
from pathlib import Path

from pydantic import BaseModel

import syntaxis_schemas as s

out = Path(__file__).resolve().parents[1] / "jsonschema"
out.mkdir(exist_ok=True)
n = 0
for name in s.__all__:
    obj = getattr(s, name, None)
    if isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel and not name.startswith("_"):
        (out / f"{name}.json").write_text(json.dumps(obj.model_json_schema(), indent=2), encoding="utf-8")
        n += 1
print(f"wrote {n} schemas to {out}")
