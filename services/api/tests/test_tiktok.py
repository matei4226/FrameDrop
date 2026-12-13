import json
import os
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app import tiktok
from app.config import settings

ADMIN = {"X-Admin-Token": "adm"}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_AUTO_DRAFT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ADMIN_TOKEN", "adm")
    tiktok._tok_file().unlink(missing_ok=True)
    yield
    tiktok._tok_file().unlink(missing_ok=True)


class _Clock:
    def __init__(self, monkeypatch, t=1_000_000.0):
        self.t = t
        monkeypatch.setattr(tiktok, "_now", lambda: self.t)
        monkeypatch.setattr(tiktok, "_sleep", lambda s: None)

    def advance(self, s):
        self.t += s


def _connect():
    tiktok.save_tokens({"access_token": "AT", "refresh_token": "RT", "expires_at": time.time() + 99999,
                        "refresh_expires_at": time.time() + 999999})


def _reset_queue():
    from app.db import SessionLocal
    from app.models import AppState, TikTokUpload
    with SessionLocal() as db:
        db.query(TikTokUpload).delete()
        db.query(AppState).delete()
        db.commit()


def _resp(status=200, body=None, url="https://x"):
    return httpx.Response(status, json=body if body is not None else {}, request=httpx.Request("POST", url))


class Fake:
    """Records calls and plays TikTok."""
    def __init__(self):
        self.calls = []

    def __call__(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if url == tiktok.TOKEN_URL:
            d = kw["data"]
            if d["grant_type"] == "authorization_code":
                assert d["code"] == "CODE" and d["code_verifier"] and d["client_key"] == "ck"
            return _resp(200, {"access_token": "AT" + str(len(self.calls)), "refresh_token": "RT", "open_id": "oid",
                               "expires_in": 86400, "refresh_expires_in": 31536000, "scope": tiktok.SCOPE})
        if url.startswith(tiktok.USER_URL):
            return _resp(200, {"data": {"user": {"display_name": "Frame Drop"}}, "error": {"code": "ok"}})
        if url == tiktok.INIT_URL:
            assert kw["json"]["source_info"]["source"] == "FILE_UPLOAD"
            assert kw["headers"]["Authorization"].startswith("Bearer AT")
            return _resp(200, {"data": {"publish_id": "v_pub_1", "upload_url": "https://upload.tiktok/u"},
                               "error": {"code": "ok"}})
        if method == "PUT":
            assert kw["headers"]["Content-Range"] == "bytes 0-2047/2048"
            return _resp(201)
        if url == tiktok.STATUS_URL:
            return _resp(200, {"data": {"status": "SEND_TO_USER_INBOX"}, "error": {"code": "ok"}})
        raise AssertionError(url)


def test_unconfigured_reports_false_cleanly(client, seeded):
    j = client.get("/api/v1/tiktok/status").json()  # public view
    assert j["configured"] is False and j["connected"] is False and j["auto_draft"] is False
    assert set(j) == {"configured", "connected", "auto_draft", "paused", "queue"}
    a = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert a["last_uploads"] == [] and "account" not in a  # no account when unconfigured
    assert client.get("/api/v1/tiktok/auth", params={"token": "adm"}).json()["error"]["code"] == "tiktok_not_configured"
    assert client.get("/api/v1/tiktok/callback").status_code == 503
    r = client.post(f"/api/v1/clips/{seeded}/tiktok-draft", headers=ADMIN)
    assert r.status_code == 503 and r.json()["error"]["code"] == "tiktok_not_configured"


def test_admin_protection(client, seeded):
    assert client.post(f"/api/v1/clips/{seeded}/tiktok-draft").status_code == 401
    assert client.post(f"/api/v1/clips/{seeded}/tiktok-draft", headers={"X-Admin-Token": "bad"}).status_code == 401
    assert client.get("/api/v1/tiktok/auth").status_code == 401
    assert client.get("/api/v1/tiktok/auth", params={"token": "bad"}).status_code == 401


def test_full_flow_mock(client, seeded, monkeypatch):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    fake = Fake()
    monkeypatch.setattr(tiktok, "_request", fake)
    monkeypatch.setattr(tiktok, "_sleep", lambda s: None)

    st = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert st["configured"] is True and st["connected"] is False
    r = client.post(f"/api/v1/clips/{seeded}/tiktok-draft", headers=ADMIN)
    assert r.status_code == 409 and r.json()["error"]["code"] == "tiktok_not_connected"

    r = client.get("/api/v1/tiktok/auth", params={"token": "adm"}, follow_redirects=False)
    assert r.status_code == 302
    u = urlparse(r.headers["location"])
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    assert f"{u.scheme}://{u.netloc}{u.path}" == tiktok.AUTH_URL
    assert q["client_key"] == "ck" and q["scope"] == "user.info.basic,video.upload" and q["response_type"] == "code"
    assert q["redirect_uri"] == "https://framedrop.online/api/v1/tiktok/callback"
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) == 64

    assert client.get("/api/v1/tiktok/callback", params={"code": "CODE", "state": "forged"}).status_code == 400
    r = client.get("/api/v1/tiktok/callback", params={"code": "CODE", "state": q["state"]})
    assert r.status_code == 200
    # state is single-use
    assert client.get("/api/v1/tiktok/callback", params={"code": "CODE", "state": q["state"]}).status_code == 400

    st = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert st["connected"] is True and st["account"] == {"display_name": "Frame Drop"}
    assert "AT" not in json.dumps(st) and "RT" not in json.dumps(st) and "oid" not in json.dumps(st)

    r = client.post(f"/api/v1/clips/{seeded}/tiktok-draft", headers=ADMIN)  # enqueue only
    assert r.status_code == 202, r.text
    assert client.get("/api/v1/tiktok/status", headers=ADMIN).json()["queue"]["queued"] == 1
    assert tiktok.tick().startswith("processed")
    st = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    up = st["last_uploads"][0]
    assert up["clip_id"] == seeded and up["publish_id"] == "v_pub_1" and up["status"] == "SEND_TO_USER_INBOX"
    assert [c[0] for c in fake.calls if c[1] == tiktok.INIT_URL] == ["POST"]
    assert any(c[0] == "PUT" for c in fake.calls)
    # duplicate guarded, force allowed
    assert client.post(f"/api/v1/clips/{seeded}/tiktok-draft", headers=ADMIN).status_code == 409
    assert client.post(f"/api/v1/clips/{seeded}/tiktok-draft?force=true", headers=ADMIN).status_code == 202
    assert client.get("/api/v1/tiktok/status", headers=ADMIN).json()["queue"]["done"] == 1
    assert client.post("/api/v1/clips/nope/tiktok-draft", headers=ADMIN).status_code == 404


def test_refresh_and_chunks(monkeypatch):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    tiktok.save_tokens({"access_token": "old", "refresh_token": "RT", "expires_at": time.time() - 5,
                        "refresh_expires_at": time.time() + 1000})
    seen = []

    def fake(method, url, **kw):
        seen.append(kw["data"]["grant_type"])
        return _resp(200, {"access_token": "new", "expires_in": 100})
    monkeypatch.setattr(tiktok, "_request", fake)
    assert tiktok.access_token() == "new" and seen == ["refresh_token"]
    assert tiktok.load_tokens()["refresh_token"] == "RT"  # kept when the refresh response omits it
    assert tiktok._chunks(10) == [(0, 9)]
    big = 70 * 1024 * 1024
    ch = tiktok._chunks(big)
    assert ch[0][0] == 0 and ch[-1][1] == big - 1 and len(ch) == 2
    assert all(b + 1 == nxt[0] for (_, b), nxt in zip(ch, ch[1:]))


def test_api_error_marks_upload_failed_after_two_attempts(client, seeded, monkeypatch):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    _connect()
    _reset_queue()
    monkeypatch.setattr(tiktok, "_request", lambda m, u, **kw: _resp(
        403, {"error": {"code": "scope_not_authorized", "message": "no scope"}}))
    clock = _Clock(monkeypatch)
    assert client.post(f"/api/v1/clips/{seeded}/tiktok-draft?force=true", headers=ADMIN).status_code == 202
    tiktok.tick()
    up = client.get("/api/v1/tiktok/status", headers=ADMIN).json()["last_uploads"][0]
    assert up["status"] == "queued" and up["attempts"] == 1  # first failure: retry later
    clock.advance(100)
    tiktok.tick()
    st = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert st["last_uploads"][0]["status"] == "failed" and "scope_not_authorized" in st["last_uploads"][0]["error"]
    assert st["queue"]["failed"] == 1 and "AT" not in json.dumps(st)


def test_auto_draft_enqueue_rows_only(client, seeded, monkeypatch):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    _reset_queue()
    assert tiktok.auto_enqueue([seeded]) == []  # auto off
    monkeypatch.setenv("TIKTOK_AUTO_DRAFT", "1")
    assert tiktok.auto_enqueue([seeded]) == []  # not connected
    _connect()
    ids = tiktok.auto_enqueue([seeded])
    assert len(ids) == 1 and not hasattr(tiktok, "_spawn")  # a row, nothing uploaded
    assert client.get("/api/v1/tiktok/status", headers=ADMIN).json()["queue"]["queued"] == 1
    assert tiktok.auto_enqueue([seeded]) == []  # idempotent


def test_admin_token_file_generated(monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN")
    tiktok.ensure_admin_token()
    f = settings.secrets_dir / "admin_token.txt"
    assert f.read_text().strip() == os.environ["ADMIN_TOKEN"] and len(os.environ["ADMIN_TOKEN"]) > 20


def _init_ok():
    return _resp(200, {"data": {"publish_id": "pid", "upload_url": "https://u"}, "error": {"code": "ok"}})


def test_queue_rate_limit_cap_pause_and_resume(client, seeded, monkeypatch):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    _connect()
    _reset_queue()
    clock = _Clock(monkeypatch)
    mode = {"init": "rate"}
    inits = []

    def fake(method, url, **kw):
        if url == tiktok.INIT_URL:
            inits.append(clock.t)
            if mode["init"] == "rate":
                return _resp(429, {"error": {"code": "rate_limit_exceeded", "message": "slow"}})
            if mode["init"] == "cap":
                return _resp(403, {"error": {"code": tiktok.CAP_CODE, "message": "cap"}})
            return _init_ok()
        if method == "PUT":
            return _resp(201)
        if url == tiktok.STATUS_URL:
            return _resp(200, {"data": {"status": "SEND_TO_USER_INBOX"}, "error": {"code": "ok"}})
        raise AssertionError(url)
    monkeypatch.setattr(tiktok, "_request", fake)
    for _ in range(2):  # two queued rows for the same clip is fine with force
        assert client.post(f"/api/v1/clips/{seeded}/tiktok-draft?force=true", headers=ADMIN).status_code == 202

    assert tiktok.tick().startswith("processed")           # rate limited
    assert tiktok.tick() == "spacing"                      # >= 90 s between inits
    clock.advance(91)
    assert tiktok.tick() == "backoff"                      # 5 min back-off after rate_limit_exceeded
    st = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert st.get("backoff_until") and st["queue"]["queued"] == 2 and st["queue"]["failed"] == 0
    clock.advance(300)
    mode["init"] = "cap"
    assert tiktok.tick().startswith("processed")           # cap hit -> pause
    st = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert st["paused"] is True and "cap" in st["pause_reason"].lower()
    assert st["queue"]["paused"] == 1 and st["queue"]["queued"] == 1
    assert st["last_uploads"][0]["status"] == "queued" or any(u["status"] == tiktok.PAUSED for u in st["last_uploads"])
    n = len(inits)
    clock.advance(120)
    assert tiktok.tick() == "paused" and len(inits) == n   # not due for 15 min
    clock.advance(900)
    assert tiktok.tick().startswith("processed") and len(inits) == n + 1   # re-check, still capped
    assert client.get("/api/v1/tiktok/status", headers=ADMIN).json()["paused"] is True
    clock.advance(1000)
    mode["init"] = "ok"
    assert tiktok.tick().startswith("processed")           # cap cleared -> resumes automatically
    st = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert st["paused"] is False and st.get("pause_reason") is None and st["queue"]["done"] == 1
    clock.advance(91)
    assert tiktok.tick().startswith("processed")           # next queued row
    st = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert st["queue"] == {"queued": 0, "paused": 0, "uploading": 0, "done": 2, "failed": 0}
    assert all(b - a >= 90 for a, b in zip(inits, inits[1:]))


def test_recover_requeues_interrupted(client, seeded):
    from app.db import SessionLocal
    from app.models import TikTokUpload
    _reset_queue()
    with SessionLocal() as db:
        db.add(TikTokUpload(clip_id=seeded, status="uploading"))
        db.commit()
    tiktok.recover()
    assert client.get("/api/v1/tiktok/status", headers=ADMIN).json()["last_uploads"][0]["status"] == "queued"


def test_status_public_view_hides_detail(client, seeded, monkeypatch):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    _connect()
    _reset_queue()
    tiktok.save_tokens({**tiktok.load_tokens(), "display_name": "Frame Drop"})
    client.post(f"/api/v1/clips/{seeded}/tiktok-draft?force=true", headers=ADMIN)
    tiktok.set_state(paused=True, pause_reason="cap")
    pub = client.get("/api/v1/tiktok/status").json()
    assert set(pub) == {"configured", "connected", "auto_draft", "paused", "queue"}
    assert pub["connected"] is True and pub["paused"] is True and pub["queue"]["queued"] == 1
    assert "Frame Drop" not in json.dumps(pub) and seeded not in json.dumps(pub)
    bad = client.get("/api/v1/tiktok/status", headers={"X-Admin-Token": "wrong"}).json()
    assert bad == pub
    adm = client.get("/api/v1/tiktok/status", headers=ADMIN).json()
    assert adm["account"] == {"display_name": "Frame Drop"} and adm["last_uploads"][0]["clip_id"] == seeded
    assert adm["pause_reason"] == "cap"
    tiktok.set_state(paused=False, pause_reason=None)
