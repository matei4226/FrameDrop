import shutil
import subprocess

import pytest

from app import sources_core, uploads
from app.db import SessionLocal
from app.models import MediaSource, Submission

ADMIN = {"X-Admin-Token": "adm"}
GOOD = "https://youtu.be/arenz7bRflw"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "adm")
    launched = []
    monkeypatch.setattr(sources_core, "launch", lambda *a, **k: launched.append((a, k)))
    monkeypatch.setattr(uploads, "launch", lambda *a, **k: launched.append((a, k)))
    with SessionLocal() as db:
        db.query(Submission).delete()
        db.commit()
    return launched


def test_url_validation(client):
    ok = [GOOD, "https://www.youtube.com/watch?v=arenz7bRflw&t=5", "https://m.youtube.com/watch?v=arenz7bRflw",
          "https://youtube.com/live/arenz7bRflw", "https://www.youtube.com/shorts/arenz7bRflw"]
    for i, u in enumerate(ok):
        r = client.post("/api/v1/submissions", json={"url": u}, headers={"CF-Connecting-IP": f"9.9.9.{i}"})
        assert r.status_code in (200, 201), (u, r.text)
    bad = ["http://youtu.be/arenz7bRflw", "https://evil.com/watch?v=arenz7bRflw", "https://youtube.com.evil.com/watch?v=arenz7bRflw",
           "https://user:pw@www.youtube.com/watch?v=arenz7bRflw", "https://www.youtube.com/playlist?list=PL1",
           "https://www.youtube.com/@chan", "https://www.youtube.com/watch?v=short", "file:///etc/passwd",
           "javascript:alert(1)", "https://www.youtube.com:8443/watch?v=arenz7bRflw", "", "https://youtu.be/arenz7bRflw extra"]
    for u in bad:
        r = client.post("/api/v1/submissions", json={"url": u}, headers={"CF-Connecting-IP": "8.8.8.8"})
        assert r.status_code == 422 and r.json()["error"]["code"] in ("invalid_url", "validation_error"), u


def test_submission_flow_never_starts_ingest(client, env):
    r = client.post("/api/v1/submissions", json={"url": GOOD, "note": "great\x00 set"}, headers={"X-Forwarded-For": "1.2.3.4, 5.6.7.8"})
    assert r.status_code == 201 and r.json()["status"] == "pending_review"
    sid = r.json()["id"]
    assert env == []  # no pipeline from the public endpoint
    g = client.get(f"/api/v1/submissions/{sid}").json()
    assert g["status"] == "pending_review" and "ip_hash" not in g and "url" not in g and "note" not in g
    with SessionLocal() as db:
        s = db.get(Submission, sid)
        assert s.url == "https://www.youtube.com/watch?v=arenz7bRflw" and "1.2.3.4" not in s.ip_hash and "\x00" not in s.note
    # duplicate link returns the same submission
    assert client.post("/api/v1/submissions", json={"url": GOOD}).json()["id"] == sid
    assert client.get("/api/v1/submissions/nope").status_code == 404
    # admin only
    assert client.post(f"/api/v1/submissions/{sid}/approve").status_code == 401
    assert client.get("/api/v1/submissions").status_code == 401
    lst = client.get("/api/v1/submissions", headers=ADMIN).json()
    assert lst[0]["url"].startswith("https://www.youtube.com") and "ip_hash" not in lst[0]
    a = client.post(f"/api/v1/submissions/{sid}/approve", headers=ADMIN)
    assert a.status_code == 200 and a.json()["status"] == "processing" and a.json()["source_id"]
    assert len(env) == 1 and env[0][0][1] == "url"
    assert client.post(f"/api/v1/submissions/{sid}/approve", headers=ADMIN).status_code == 409
    with SessionLocal() as db:  # pipeline finished -> done
        db.get(MediaSource, a.json()["source_id"]).status = "ready"
        db.commit()
    assert client.get(f"/api/v1/submissions/{sid}").json()["status"] == "done"


def test_reject(client):
    sid = client.post("/api/v1/submissions", json={"url": "https://youtu.be/AAAAAAAAAAA"}).json()["id"]
    assert client.post(f"/api/v1/submissions/{sid}/reject", headers=ADMIN).json()["status"] == "rejected"
    assert client.get(f"/api/v1/submissions/{sid}").json()["status"] == "rejected"


def test_rate_limits(client, monkeypatch):
    h = {"CF-Connecting-IP": "7.7.7.7"}
    codes = [client.post("/api/v1/submissions", json={"url": f"https://youtu.be/{i:011d}"}, headers=h).status_code
             for i in range(7)]
    assert codes == [201] * 5 + [429] * 2
    r = client.post("/api/v1/submissions", json={"url": "https://youtu.be/00000000009"}, headers=h)
    assert r.json()["error"]["code"] == "rate_limited" and r.headers["retry-after"]
    assert client.post("/api/v1/submissions", json={"url": "https://youtu.be/00000000010"},
                       headers={"CF-Connecting-IP": "7.7.7.8"}).status_code == 201  # other IP unaffected
    from app import submissions
    monkeypatch.setattr(submissions, "GLOBAL_DAY", 6)
    assert client.post("/api/v1/submissions", json={"url": "https://youtu.be/00000000011"},
                       headers={"CF-Connecting-IP": "7.7.7.9"}).status_code == 429


def test_post_sources_requires_admin(client, env):
    body = {"url": GOOD}
    assert client.post("/api/v1/sources", json=body).status_code == 401
    assert client.post("/api/v1/sources", json=body, headers={"X-Admin-Token": "x"}).status_code == 401
    r = client.post("/api/v1/sources", json=body, headers=ADMIN)
    assert r.status_code == 201 and r.json()["id"] != "src4"  # src4 is reserved for the CLI movie run
    assert client.get(f"/api/v1/sources/{r.json()['id']}").json()["stages"][0]["status"] == "pending"
    again = client.post("/api/v1/sources", json=body, headers=ADMIN)
    assert again.json()["id"] == r.json()["id"] and len(env) == 1  # idempotent, no second pipeline


def test_stages_derivation(client):
    from app.config import settings
    with SessionLocal() as db:
        db.add(MediaSource(id="stg1", status="processing", meta={}))
        db.commit()
    d = settings.ingest_dir / "stg1"
    (d / "analysis").mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text("{}")
    (d / "video.mp4").write_bytes(b"x")
    (d / "moments.json").write_text('{"moments":[{"moment_id":"stg1_m001"},{"moment_id":"stg1_m002"}]}')
    (d / "analysis" / "stg1_m001.json").write_text("{}")
    st = {s["name"]: s["status"] for s in client.get("/api/v1/sources/stg1").json()["stages"]}
    assert st == {"ingest": "done", "detect": "done", "analyze": "running", "render": "pending", "register": "pending"}


def _mp4(tmp_path):
    out = tmp_path / "t.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5:duration=1",
                    "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg missing")
def test_upload(client, env, tmp_path):
    from app.config import settings
    mp4 = _mp4(tmp_path)
    up = lambda name, data, ct, h=ADMIN: client.post("/api/v1/sources/upload", headers=h, data={"title": "My movie"},
                                                    files={"file": (name, data, ct)})
    assert up("a.mp4", mp4.read_bytes(), "video/mp4", {}).status_code == 401
    assert up("a.exe", b"MZ", "application/octet-stream").status_code == 415
    assert up("a.mp4", b"x", "text/plain").status_code == 415
    r = up("a.mp4", b"not really a video", "video/mp4")
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_media"
    assert not list((settings.storage_root / "raw" / "uploads").glob("*"))  # rejected files are removed
    r = up("a.mp4", mp4.read_bytes(), "video/mp4")
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["id"].startswith("src") and j["id"] != "src4" and j["title"] == "My movie" and j["source_type"] == "upload"
    files = list((settings.storage_root / "raw" / "uploads").glob("*.mp4"))
    assert len(files) == 1
    (args, _kw) = env[-1]
    assert args[0] == j["id"] and args[1] == "local" and args[2] == str(files[0])
