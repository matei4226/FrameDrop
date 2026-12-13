"""Unit tests for pure functions with small synthetic data. Run from services/worker: python -m pytest signals/tests -q"""
import json

import numpy as np

from signals import asr, audio, chat, comments, detect, scoring as sc
from signals.util import robust_z


def test_ts_regex():
    assert comments.extract_ts_refs("drop at 1:23:45 and 03:07, also 12:60 and 7:5") == [187.0, 5025.0]
    assert comments.extract_ts_refs("nothing here") == []
    assert comments.extract_ts_refs("at 99:59", duration=100) == []
    norm = comments.normalize_comments([{"id": "a", "text": "5:00 wow", "like_count": 3}], 600)
    assert norm[0]["ts_refs"] == [300.0] and norm[0]["parent"] == "root"


def _line(ms, text, kind="liveChatTextMessageRenderer", **extra):
    r = {"message": {"runs": [{"text": text}]}, "authorName": {"simpleText": "u"}, **extra}
    return {"replayChatItemAction": {"actions": [{"addChatItemAction": {"item": {kind: r}}}], "videoOffsetTimeMsec": str(ms)}}


def test_chat_parse(tmp_path):
    p = tmp_path / "live_chat.json"
    rows = [_line(1500, "HELLO"), _line(-5000, "pre"),
            _line(2500, "thx", "liveChatPaidMessageRenderer", purchaseAmountText={"simpleText": "$5.00"}),
            {"garbage": 1}]
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
    msgs = chat.parse_live_chat(p)
    assert [m["t_sec"] for m in msgs] == [1.5, 2.5]
    assert msgs[1]["is_superchat"] and msgs[1]["amount"] == 5.0
    assert chat.parse_live_chat(tmp_path / "missing.json") == []
    assert chat.parse_amount("RON 10,50") == 10.5 and chat.parse_amount("") == 0.0


def test_hype_ordering():
    assert chat.message_hype("THE DROPPPP!!! 🔥") > chat.message_hype("ok") >= 0.0
    assert chat.message_hype("") == 0.0


def test_robust_z_flat_and_spike():
    x = np.zeros(400)
    assert np.allclose(robust_z(x, 61, eps=0.2), 0)
    x[200] = 10
    z = robust_z(x, 61, eps=0.2)
    assert z[200] > 10 and abs(z[100]) < 1e-9


def test_nms_and_iou():
    assert sc.iou((0, 10), (5, 15)) == 5 / 15
    items = [(0, 40, 0.9), (10, 50, 0.8), (60, 100, 0.5)]  # IoU(0,1)=30/50=0.6 > 0.4
    assert sc.nms(items, 0.4) == [0, 2]
    assert sc.nms(items, 0.4, max_keep=1) == [0]
    assert sc.nms([], 0.4) == []


def test_snap_and_expand():
    segs = [{"start": 10.0, "end": 14.0, "text": "a", "words": [{"word": "a", "start": 10.0, "end": 14.0, "prob": 1}]},
            {"start": 45.0, "end": 52.0, "text": "b", "words": [{"word": "b", "start": 45.0, "end": 52.0, "prob": 1}]}]
    st, en = sc.phrase_boundaries(segs)
    cfg = sc.cfg_from_env()
    s, e = sc.expand_window(30.0, 100.0, cfg, st, en)  # raw 12..52 -> snaps to 10 and 52
    assert (s, e) == (10.0, 52.0)
    s, e = sc.expand_window(30.0, 100.0, cfg, [], [])
    assert (s, e) == (12.0, 52.0)


def test_empty_chat_and_silence_pipeline(tmp_path):
    n = 300
    b = sc.chat_buckets([], n)
    assert b["chat_z"].shape == (n,) and b["chat_z"].max() == 0
    sig = {"chat_z": b["chat_z"], "hype": b["hype"], "boost": b["boost"], "comment_density": np.zeros(n),
           "rms_z": np.zeros(n), "bass": np.zeros(n), "crowd": np.zeros(n), "key_line": np.zeros(n), "asr_density": np.zeros(n)}
    r = sc.combine(sig, n, sc.cfg_from_env(), False, False, True, False)
    assert sc.find_peaks(r["score"], sc.cfg_from_env()) == []
    # silent audio features do not crash and produce no spikes
    feats = {"rms_db": np.full(n, -80.0), "low_db": np.full(n, -100.0), "flat": np.zeros(n), "hf": np.zeros(n)}
    a = audio.audio_signals(feats, 61)
    assert all(np.isfinite(v).all() and v.max() == 0 for v in a.values())


def test_synthetic_spike_detected():
    n = 600
    chat_msgs = [{"t_sec": 300 + i * 0.1, "text": "LETS GOOO!!!", "author": "x", "is_superchat": False, "amount": 0, "badges": []}
                 for i in range(100)] + [{"t_sec": float(t), "text": "hi", "author": "y", "is_superchat": False, "amount": 0, "badges": []}
                                         for t in range(0, 600, 20)]
    cfg = sc.cfg_from_env()
    sig, have = detect._signals(n, chat_msgs, [], None, [], cfg)
    assert have["have_chat"] and not have["have_audio"]
    peaks = sc.find_peaks(sig["score"], cfg)
    assert peaks and abs(peaks[0] - 305) < 20


def test_bad_chat_t_sec_skipped(tmp_path):
    good = {"t_sec": 5.0, "text": "hi", "author": "a", "is_superchat": False, "amount": 0, "badges": []}
    bad = [{"t_sec": "abc", "text": "x"}, {"t_sec": None}, {"text": "no t"}, {"t_sec": float("nan")},
           {"t_sec": float("inf")}, "junk", {"t_sec": "7.5", "text": None}]
    cleaned = sc.clean_chat([good] + bad)
    assert [m["t_sec"] for m in cleaned] == [5.0, 7.5] and cleaned[1]["text"] == ""
    b = sc.chat_buckets([good] + bad, 20)  # must not raise
    assert b["count"].sum() == 2
    # detect_moments end to end with a corrupt chat.jsonl row, no audio
    (tmp_path / "meta.json").write_text('{"duration_sec": 60.0}')
    rows = [json.dumps(good), json.dumps({"t_sec": "abc", "text": "x"}), json.dumps({"t_sec": None, "text": "y"})]
    (tmp_path / "chat.jsonl").write_text("\n".join(rows))
    import os
    os.environ["ASR_MODE"] = "off"
    try:
        r = detect.detect_moments("t", tmp_path)
    finally:
        os.environ.pop("ASR_MODE", None)
    assert r["moments"] >= 0


def test_spam_filter_and_top_message():
    assert chat.spam_score("WWWWW") == 1.0 and chat.spam_score("w") >= 0.7 and chat.spam_score("what a drop") == 0.0
    msgs = [{"text": "WWWWW"}, {"text": "WWWWW"}, {"text": "that bass drop was insane"}]
    assert detect.pick_top_message(msgs) == "that bass drop was insane"
    assert detect.pick_top_message([{"text": "WWWWW"}]) == "WWWWW"  # fallback
    assert detect.pick_top_message([]) is None
    assert chat.dedupe_key("WWWWW!!") == chat.dedupe_key("wwww")
    chat_rows = [{"t_sec": 10 + i * 0.1, "text": "WWWWW", "author": "a"} for i in range(5)] + \
                [{"t_sec": 11.0, "text": "insane drop", "author": "b"}]
    out = detect._slice_messages(chat_rows, 0, 30, 10.5)
    assert [m["text"] for m in out] == ["insane drop", "WWWWW"]  # best first, duplicates collapsed


def test_blend_dead_and_sustained():
    n = 100
    dead = np.zeros(n)
    spike = np.zeros(n)
    spike[50] = 1.0
    sustained = np.ones(n) * 0.9  # high everywhere -> texture
    assert abs(sc.eventness(sustained) - 0.2) < 1e-9 and sc.eventness(spike) == 1.0
    out = sc.blend([(spike, 0.5, 1.0), (dead, 0.5, 1.0)], n)
    assert out[50] == 1.0  # dead component does not dilute
    out2 = sc.blend([(spike, 0.5, 1.0), (sustained, 0.5, 1.0)], n)
    assert out2[50] > out2[10]
    low_conf = sc.blend([(spike, 0.5, 0.2)], n)
    assert abs(low_conf[50] - 0.2) < 1e-9  # confidence scales, is not renormalized away


def test_nms_spread_cap():
    items = [(0, 40, 0.9), (100, 140, 0.8), (200, 240, 0.7), (2000, 2040, 0.1)]
    assert sc.nms(items, 0.4, bin_sec=1800, bin_cap=2) == [0, 1, 3]
    assert sc.nms(items, 0.4) == [0, 1, 2, 3]


def test_bad_comment_ts_refs_skipped():
    cs = [{"like_count": 1, "ts_refs": ["abc", None, float("nan"), float("inf"), 5.0, "7"]},
          {"like_count": 0, "ts_refs": None}, {"like_count": 0}]
    b = sc.comment_buckets(cs, 20)  # must not raise
    assert b["refs"][5] > 0 and b["refs"][7] > 0 and np.count_nonzero(b["refs"]) == 2


def test_asr_plan_and_merge():
    assert asr.plan_ranges(1500, 600) == [(0.0, 600.0), (600.0, 1200.0), (1200.0, 1500.0)]
    assert asr.plan_ranges(1000, 600, [(100, 150), (140, 200), (900, 2000)]) == [(100.0, 200.0), (900.0, 1000.0)]
    c1 = {"start": 0, "end": 10, "segments": [{"start": 0, "end": 5, "text": "a", "words": []},
                                              {"start": 6, "end": 9, "text": "dup", "words": []}]}
    c2 = {"start": 5, "end": 15, "segments": [{"start": 6, "end": 9, "text": "dup", "words": []},
                                              {"start": 11, "end": 12, "text": "b", "words": []}]}
    assert [s["text"] for s in asr.merge_chunks([c2, c1])] == ["a", "dup", "b"]


def _seg(words):
    ws = [{"word": w, "start": s, "end": e, "prob": p} for w, s, e, p in words]
    return {"start": ws[0]["start"], "end": ws[-1]["end"], "text": " ".join(w["word"] for w in ws), "words": ws}


def test_merge_overlapping_chunks_sorted_dedup_split():
    # chunk A 0-20 and chunk B 10-30 both transcribed 12-16 s (duplicate); B also has speech A's VAD skipped (17-19)
    dup_a = _seg([("hello", 12.0, 12.5, 0.9), ("world", 12.6, 13.0, 0.9)])
    dup_b = _seg([("hello", 12.0, 12.5, 0.8), ("world", 12.6, 13.0, 0.8)])
    only_b = _seg([("extra", 25.0, 25.5, 0.9)])
    a = {"start": 0.0, "end": 20.0, "segments": [_seg([("intro", 1.0, 1.5, 0.9)]), dup_a]}
    b = {"start": 10.0, "end": 30.0, "segments": [dup_b, only_b]}
    out = asr.merge_chunks([b, a])  # input order must not matter
    starts = [s["start"] for s in out]
    assert starts == sorted(starts)
    words = [(w["word"], w["start"]) for s in out for w in s["words"]]
    assert words.count(("hello", 12.0)) == 1 and ("extra", 25.0) in words and ("intro", 1.0) in words
    # words the owner chunk skipped are rescued with unchanged timestamps
    c = {"start": 0.0, "end": 40.0, "segments": [_seg([("skipped", 30.0, 30.4, 0.7)])]}
    d = {"start": 20.0, "end": 60.0, "segments": []}  # nearer centre owns t=30 but produced nothing
    out2 = asr.merge_chunks([c, d])
    assert [(w["word"], w["start"], w["end"]) for s in out2 for w in s["words"]] == [("skipped", 30.0, 30.4)]


def test_split_overlong_segment_at_word_gap():
    ws = [(f"w{i}", float(i), i + 0.5, 0.9) for i in range(20)] + [(f"x{i}", 60.0 + i, 60.5 + i, 0.9) for i in range(5)]
    seg = _seg(ws)  # 20..60 s of silence in the middle
    parts = asr.split_long_segment(seg, 30.0)
    assert len(parts) == 2 and parts[0]["end"] < 21 and parts[1]["start"] == 60.0
    assert sum(len(p["words"]) for p in parts) == 25
    assert all(p["end"] - p["start"] <= 30 for p in parts)
    assert asr.split_long_segment({"start": 0, "end": 50, "text": "x", "words": []}, 30.0)[0]["end"] == 50  # no words: untouched


def test_context_summary_deterministic():
    br = {"chat_z": 0.9, "hype": 0.8, "boost": 0.0, "audio_rms_z": 0.7, "bass_score": 0.6, "crowd_burst": 0.1,
          "asr_hit": 0.0, "comment_ts_refs": 2}
    s1 = sc.context_summary(4425.5, br, "THE DROP", "three two one")
    assert s1 == sc.context_summary(4425.5, br, "THE DROP", "three two one")
    assert "01:13:46" in s1 or "01:13:45" in s1 and s1.startswith("Chat spike")
