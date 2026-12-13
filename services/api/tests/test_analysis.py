import json

from app.config import settings


def _write(src="tsrc", mid="tsrc_m001"):
    d = settings.ingest_dir / src / "analysis" / mid
    d.mkdir(parents=True, exist_ok=True)
    (d / "spectrogram.png").write_bytes(b"\x89PNG fake")
    (d / "f_0001.jpg").write_bytes(b"\xff\xd8 fake")
    doc = {"moment_id": mid, "source_id": src, "version": 1,
           "window": {"start_sec": 1, "end_sec": 5, "peak_sec": 3, "context_pad_sec": 30},
           "scores": {"social": .5, "audio": .4, "text": .3, "visual": .2, "total": .6},
           "why": [{"signal": "chat_spike", "label": "Chat x4", "value": 4.0, "weight": .35, "t_sec": 3}],
           "audio": {"t": [0, .25], "spectrogram": {"png": f"analysis/{mid}/spectrogram.png", "mel_bins": 96}},
           "crowd": {"available": True, "frames": [{"t_sec": 3, "image": f"analysis/{mid}/f_0001.jpg", "boxes": []}],
                     "peak_frame_index": 0},
           "future_field": 1}
    (settings.ingest_dir / src / "analysis" / f"{mid}.json").write_text(json.dumps(doc))


def test_404_until_file_exists_then_works_without_restart(client, seeded):
    r = client.get("/api/v1/moments/tsrc_m001/analysis")
    assert r.status_code == 404 and r.json()["error"]["code"] == "analysis_not_found"
    assert client.get("/api/v1/clips/tsrc_m001_A").json()["analysis_url"] is None
    assert client.get("/api/v1/moments/nope/analysis").json()["error"]["code"] == "moment_not_found"
    _write()
    r = client.get("/api/v1/moments/tsrc_m001/analysis")
    assert r.status_code == 200
    j = r.json()
    assert j["audio"]["spectrogram"]["png"] == "/api/v1/files/ingest/tsrc/analysis/tsrc_m001/spectrogram.png"
    assert j["crowd"]["frames"][0]["image"] == "/api/v1/files/ingest/tsrc/analysis/tsrc_m001/f_0001.jpg"
    assert j["future_field"] == 1 and j["why"][0]["signal"] == "chat_spike"
    assert client.get("/api/v1/clips/tsrc_m001_A").json()["analysis_url"] == "/api/v1/moments/tsrc_m001/analysis"
    assert client.get("/api/v1/clips").json()["items"][0]["analysis_url"]


def test_image_serving_is_restricted(client, seeded):
    _write()
    ok = client.get("/api/v1/files/ingest/tsrc/analysis/tsrc_m001/spectrogram.png")
    assert ok.status_code == 200 and ok.headers["content-type"] == "image/png"
    (settings.ingest_dir / "tsrc" / "video.mp4").write_bytes(b"secret")
    (settings.ingest_dir / "tsrc" / "chat.jsonl").write_text("x")
    (settings.ingest_dir / "tsrc" / "analysis" / "tsrc_m001.json").exists()
    for k in ("ingest/tsrc/video.mp4", "ingest/tsrc/chat.jsonl", "ingest/tsrc/analysis/tsrc_m001.json",
              "ingest/tsrc/analysis/../video.mp4", "ingest/tsrc/analysis/%2e%2e/video.mp4", "ingest/tsrc/analysis/nope.png"):
        r = client.get(f"/api/v1/files/{k}")
        assert r.status_code == 404, k
        assert "error" in r.json()
    # published media still served
    assert client.get("/api/v1/files/tsrc/tsrc_m001/a.mp4").status_code == 200
