"""Isolated env: temp storage + sqlite DB, set BEFORE the app package is imported."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="fd_api_test_")
os.environ["STORAGE_LOCAL_ROOT"] = _tmp
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp, 'test.db').as_posix()}"
os.environ["CELERY_EAGER"] = "true"
os.environ["TIKTOK_QUEUE_WORKER"] = "0"  # tests drive tiktok.tick() by hand
for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_AUTO_DRAFT", "ADMIN_TOKEN"):
    os.environ.pop(k, None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def seeded(client):
    """One source/moment/clip with a tiny fake mp4 in published storage."""
    from app.config import settings
    from app.db import SessionLocal
    from app.models import MediaSource, Moment, UgcClip
    pub = settings.storage_root / "published" / "tsrc" / "tsrc_m001"
    pub.mkdir(parents=True, exist_ok=True)
    (pub / "a.mp4").write_bytes(b"\x00" * 2048)
    with SessionLocal() as db:
        if not db.get(MediaSource, "tsrc"):
            db.add(MediaSource(id="tsrc", title="t", status="ready", meta={}))
            db.add(Moment(id="tsrc_m001", source_id="tsrc", start_sec=1, end_sec=5, peak_sec=3))
            db.flush()
            db.add(UgcClip(id="tsrc_m001_A", moment_id="tsrc_m001", source_id="tsrc", variant_code="A",
                           status="ready", video_key="tsrc/tsrc_m001/a.mp4"))
            db.commit()
    return "tsrc_m001_A"
