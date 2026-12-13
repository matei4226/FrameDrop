import json
from .config import settings
from .main import app

out = settings.repo_root / "docs" / "contracts" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
print("wrote", out)
