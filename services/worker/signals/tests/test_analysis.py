"""Unit tests for the analysis/crowd/audio_detail pure functions (synthetic data only)."""
import numpy as np

from signals import analysis as an
from signals import audio_detail as ad
from signals import crowd as cr


def test_fmt_t():
    assert an.fmt_t(154) == "02:34"
    assert an.fmt_t(4 * 3600 + 6 * 60 + 36) == "04:06:36"
    assert an.fmt_t(-3) == "00:00"


def test_chat_ratio_and_baseline_excludes_spikes():
    cnt = np.zeros(1000)
    cnt[:] = 1.0                      # 1 msg/s baseline
    cnt[800:810] = 10.0               # spike inside moment
    cnt[600:604] = 30.0               # old spike inside the baseline window: trimmed
    r = an.chat_ratio(cnt, 790, 820)
    assert 0.9 <= r["baseline_rate"] <= 1.6
    assert r["ratio"] > 5 and 795 <= r["peak_t"] <= 815
    # empty chat window -> floor protects from division blow-ups
    z = an.chat_ratio(np.zeros(500), 300, 340)
    assert z["ratio"] == 0.0


def test_chat_ratio_early_moment_uses_after_span():
    cnt = np.ones(900)
    cnt[20:30] = 8.0
    r = an.chat_ratio(cnt, 10, 40)
    assert r["baseline_rate"] > 0.5 and r["ratio"] > 3


def test_top_messages_diversity_and_spam():
    chat = [{"t_sec": 10 + i * 0.1, "text": "WWWWWW"} for i in range(5)]
    chat += [{"t_sec": 11, "text": "THE DROP IS INSANE!!!"}, {"t_sec": 11.2, "text": "the drop is insane"},
             {"t_sec": 12, "text": "this build up is crazy"}, {"t_sec": 99, "text": "outside the window"}]
    out = an.top_messages(chat, 8, 20, 11, k=8)
    texts = [m["text"].lower() for m in out]
    assert "outside the window" not in texts
    assert len([t for t in texts if "insane" in t]) == 1          # near-duplicates collapsed
    assert all(0.0 <= m["score"] <= 1.0 for m in out) and out[0]["score"] == 1.0
    assert an.top_messages([], 0, 10, 5) == []


def test_window_comments_cluster():
    comments = [{"text": "2:34 wow", "ts_refs": [154.0], "like_count": 5}, {"text": "02:35 bass", "ts_refs": [155.0], "like_count": 9},
                {"text": "2:34 again", "ts_refs": [154.0], "like_count": 1}, {"text": "far 9:00", "ts_refs": [540.0], "like_count": 99},
                {"text": "no ref", "ts_refs": []}]
    w = an.window_comments(comments, 120, 200, 140, 170, 155)
    assert w["in_moment"] == 3 and w["cluster_sec"] == 154.0
    assert [c["like_count"] for c in w["items"]] == [9, 5, 1]


def test_speech_snippet():
    segs = [{"start": 0, "end": 5, "text": "hello world", "words": [{"word": " hello", "start": 1, "end": 2}, {"word": " world", "start": 2, "end": 3}]}]
    assert an.speech_snippet(segs, 2.0) == "hello world"
    assert an.speech_snippet([], 2.0) == ""
    long = [{"start": 0, "end": 9, "text": "x" * 200, "words": []}]
    assert an.speech_snippet(long, 3.0).endswith("...")


def test_scores_and_missing_channels():
    br = {"chat_z": 1.0, "hype": 1.0, "boost": 0.0, "comment_ts_refs": 5, "audio_rms_z": 1.0, "bass_score": 1.0,
          "crowd_burst": 1.0, "asr_hit": 1.0}
    full = an.compute_scores(br, {"chat": True, "comments": True, "audio": True, "text": True, "visual": True}, 1.0)
    assert full["total"] <= 1.0 and full["audio"] == 1.0
    nochat = an.compute_scores(br, {"chat": False, "comments": False, "audio": True, "text": True, "visual": True}, 0.5)
    assert nochat["social"] == 0.0 and 0 < nochat["total"] <= 1.0
    none = an.compute_scores({}, {}, 0.0)
    assert none["total"] == 0.0


def _moment():
    return {"moment_id": "s_m001", "source_id": "s", "start_sec": 100.0, "end_sec": 140.0, "peak_sec": 120.0,
            "hype_score": 0.6, "signal_breakdown": {"audio_rms_z": 0.4, "crowd_burst": 0.7, "asr_hit": 0.6}}


def test_why_rich_and_minimal():
    audio = {"drop_sec": 119.5, "drop_db": 9.2, "rms_db": [-30, -25, -10, -28], "t": [118, 119, 120, 121], "bpm": 127, "bpm_confidence": 0.8}
    crowd = {"available": True, "peak_frame_index": 0, "frames": [{"t_sec": 120, "person_count": 38, "motion": 0.81, "hype": 0.7}]}
    segs = [{"start": 118, "end": 124, "text": "go go go", "words": [{"word": "go", "start": 119, "end": 120}]}]
    why = an.build_why(moment=_moment(), ratio={"ratio": 4.2, "peak_t": 121}, chat_available=True, boost_count=0, boost_amount=0,
                       comments={"in_moment": 6, "cluster_sec": 154.0}, audio=audio, crowd=crowd, segments=segs, max_items=12)
    labels = [w["label"] for w in why]
    assert len(an.build_why(moment=_moment(), ratio={"ratio": 4.2, "peak_t": 121}, chat_available=True, boost_count=0, boost_amount=0,
                            comments={"in_moment": 6, "cluster_sec": 154.0}, audio=audio, crowd=crowd, segments=segs)) == 6
    assert "Chat x4.2 vs 5-min baseline" in labels and "Bass +9 dB at 02:00 (drop)" in labels
    assert "127 BPM, beat locked" in labels and "38 people in frame, motion 0.81" in labels
    assert any(l.startswith("6 viewer comments reference 02:34") for l in labels)
    assert [w["weight"] for w in why] == sorted([w["weight"] for w in why], reverse=True)
    m = {**_moment(), "signal_breakdown": {}}
    mini = an.build_why(moment=m, ratio={}, chat_available=False, boost_count=0, boost_amount=0, comments={}, audio=None,
                        crowd={"available": False}, segments=[])
    assert len(mini) == 3 and all(w["label"] for w in mini)


def test_find_drop():
    t = np.arange(0, 40, 0.25) + 100.0
    bass = np.full(t.size, -50.0)
    bass[t >= 115.0] = -38.0
    d, db = ad.find_drop(t, bass, 117.0)
    assert d is not None and abs(d - 115.0) <= 0.5 and 11.0 <= db <= 12.5
    flat = ad.find_drop(t, np.full(t.size, -40.0), 117.0)
    assert flat[0] is None
    assert ad.find_drop(t[:3], bass[:3], 100.0)[0] is None


def test_normalize_db_band_and_tempo_conf():
    x = ad.normalize_db_band(np.array([-60.0, -55.0, -50.0]))
    assert x.min() == 0.0 and 0 < x.max() < 1.0          # 10 dB range < 12 dB floor
    assert ad.normalize_db_band(np.full(5, -120.0)).max() == 0.0
    bpms = np.linspace(40, 240, 200)
    prof = np.exp(-((bpms - 128) / 3) ** 2)
    bpm, conf = ad.tempo_confidence(prof, bpms)
    assert abs(bpm - 128) < 2 and conf > 0.5
    assert ad.tempo_confidence(np.ones(200), bpms)[1] == 0.0


def test_audio_detail_on_synthetic_clicks(tmp_path):
    sr = 22050
    t = np.arange(sr * 20) / sr
    y = 0.02 * np.sin(2 * np.pi * 440 * t)
    for k in range(0, 20 * 2, 1):                                   # 120 BPM clicks
        i = int(k * 0.5 * sr)
        y[i:i + 600] += 0.8 * np.sin(2 * np.pi * 80 * np.arange(600) / sr) * np.hanning(600)
    d = ad.compute_audio_detail(y.astype(np.float32), sr, 50.0, 60.0, "m", tmp_path / "s.png", "analysis/m/s.png")
    n = len(d["t"])
    assert n == len(d["rms_db"]) == len(d["onset"]) == len(d["spectral_centroid_hz"]) == len(d["bands"]["bass"])
    assert d["t"][0] == 50.0 and set(d["bands"]) == set(ad.BAND_EDGES)
    assert 100 <= d["bpm"] <= 140 or 50 <= d["bpm"] <= 70                      # tempo or its octave
    assert (tmp_path / "s.png").exists() and d["spectrogram"]["mel_bins"] == 96
    from PIL import Image
    assert Image.open(tmp_path / "s.png").height == 192
    # silence must not crash
    s = ad.compute_audio_detail(np.zeros(sr * 8, dtype=np.float32), sr, 0.0, 4.0, "m", tmp_path / "z.png", "z.png")
    assert s["bpm"] == 0.0 and s["drop_sec"] is None and s["beats"] == []


def test_crowd_helpers():
    a = np.zeros((18, 32), dtype=np.uint8)
    b = np.full((18, 32), 51, dtype=np.uint8)
    assert cr.frame_motion(None, a) == 0.0 and abs(cr.frame_motion(a, b) - 0.2) < 1e-6
    boxes = [{"x": 0, "y": 0, "w": 400, "h": 400}, {"x": 200, "y": 200, "w": 400, "h": 400}]   # overlapping
    cov = cr.box_coverage(boxes, 800, 800)
    assert abs(cov - (400 * 400 * 2 - 200 * 200) / 640000) < 0.02
    assert cr.box_coverage([], 800, 800) == 0.0
    assert abs(cr.frame_hype(1, 1, 1) - 1.0) < 1e-9 and abs(cr.frame_hype(1, 0, 0) - 0.5) < 1e-9
    raw = [{"person_count": 0, "motion_raw": 0.0, "coverage": 0.0}, {"person_count": 20, "motion_raw": 0.16, "coverage": 0.3}]
    nf = cr.normalize_frames(raw)
    assert nf[0]["hype"] == 0.0 and nf[1]["motion"] == 1.0 and nf[1]["density"] == 1.0 and abs(nf[1]["hype"] - 1.0) < 1e-6
    quiet = cr.normalize_frames([{"person_count": 1, "motion_raw": 0.01, "coverage": 0.01}])
    assert quiet[0]["hype"] < 0.2                                   # floors stop quiet shots from reaching 1.0
    frames = [{"t_sec": 0, "hype": 0.5}, {"t_sec": 1, "hype": 0.9}, {"t_sec": 2, "hype": 0.9}]
    assert cr.peak_frame(frames, 2.0) == 2 and cr.peak_frame([], 0) is None
    assert abs(cr.visual_score(frames) - (0.9 + 0.9 + 0.5) / 3) < 1e-9 and cr.visual_score([]) == 0.0


def test_crowd_unavailable_without_video(tmp_path):
    out = cr.analyze_crowd(None, "m", 10.0, tmp_path / "m", tmp_path)
    assert out["available"] is False and out["frames"] == [] and out["peak_frame_index"] is None
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    out2 = cr.analyze_crowd(bad, "m", 10.0, tmp_path / "m", tmp_path)
    assert out2["available"] is False


def test_visual_signal_shape_and_event():
    from signals import visual

    k = 200
    motion = np.full(k, 0.02)
    cover = np.full(k, 0.05)
    count = np.full(k, 2.0)
    motion[100:110], cover[100:110], count[100:110] = 0.3, 0.5, 30.0
    sig = visual.samples_to_signal(motion, cover, count, 2.0, 400)
    assert sig.shape == (400,) and sig.min() >= 0 and sig.max() <= 1
    assert sig[200:220].max() > 0.6 and sig[:100].max() < 0.2
    assert visual.samples_to_signal(np.zeros(0), np.zeros(0), np.zeros(0), 2.0, 50).shape == (50,)
    assert visual.samples_to_signal(np.zeros(5), np.zeros(5), np.zeros(5), 2.0, 0).size == 0


def test_combine_with_visual_only_and_unchanged_without():
    from signals import scoring as sc

    n = 300
    cfg = sc.cfg_from_env()
    base = {k: np.zeros(n) for k in ("chat_z", "hype", "boost", "comment_density", "rms_z", "bass", "crowd", "key_line", "asr_density")}
    vis = np.zeros(n)
    vis[150:170] = 1.0
    off = sc.combine({**base}, n, cfg, False, False, False, False)
    assert off["score"].max() == 0.0                                   # no signal at all, visual not used
    on = sc.combine({**base, "visual": vis}, n, cfg, False, False, False, False, have_visual=True)
    assert on["score"].argmax() in range(145, 175) and on["score"].max() > 0.3
    # existing behaviour identical when have_visual is False even if a visual array is present
    a = sc.combine({**base, "rms_z": vis}, n, cfg, False, False, True, False)
    b = sc.combine({**base, "rms_z": vis, "visual": vis}, n, cfg, False, False, True, False)
    assert np.allclose(a["score"], b["score"])


def test_run_ingest_local_missing_file(tmp_path):
    import pytest
    from signals.ingest import run_ingest_local

    with pytest.raises(FileNotFoundError):
        run_ingest_local(tmp_path / "nope.mp4", "srcX", tmp_path / "out")
