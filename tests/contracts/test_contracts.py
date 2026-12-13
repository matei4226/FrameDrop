"""Contract tests: golden files must pass; deliberately broken copies (written to
storage/qa/tmp/broken/) must fail. Also validates real artifacts when present."""
import copy
import json
import shutil
from pathlib import Path

import pytest

import contract_validators as cv
from conftest import GOLDEN, QA_TMP, REPO

BROKEN = QA_TMP / "contracts_broken"   # created and removed by this module only


def jl(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def moment():
    return jl(GOLDEN / "moment.json")


@pytest.fixture(scope="module", autouse=True)
def scratch():
    BROKEN.mkdir(parents=True, exist_ok=True)
    yield
    shutil.rmtree(BROKEN, ignore_errors=True)


def good_variants(m):
    pk = m["peak_sec"]
    return {
        "moment_id": m["moment_id"], "model": "qwen2.5:3b", "fallback": False,
        "variants": [
            {"variant_code": "A", "style": "fast_hook", "hook_text": "Wait for this insane drop",
             "trim_start_sec": pk - 6.5, "trim_end_sec": pk + 11.5, "start_on_peak": False},
            {"variant_code": "B", "style": "story_context", "hook_text": "The crowd lost it completely here",
             "trim_start_sec": pk - 14.5, "trim_end_sec": pk + 17.5, "start_on_peak": False},
        ],
        "tags": {"category": "drop", "emotion": "hype", "entities": ["artist", "track", "event"]},
    }


def good_manifest(m):
    c = lambda code, d: {"variant_code": code, "hook_text": "Wait for this insane drop",
                         "caption_text": "Wait for this insane drop", "mp4": f"{m['moment_id']}_{code}.mp4",
                         "ass": f"{m['moment_id']}_{code}.ass", "thumb": f"{m['moment_id']}_{code}.jpg",
                         "duration_sec": d, "width": 1080, "height": 1920, "tags": {"category": "drop"}}
    return {"moment_id": m["moment_id"], "clips": [c("A", 18.0), c("B", 32.0)]}


def write(name, data):
    p = BROKEN / name
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return p


# ------------------------------------------------------------- golden (pass)
def test_golden_moment(moment):
    rep = cv.validate_file("moment", GOLDEN / "moment.json")
    assert rep, rep.errors


def test_golden_transcript():
    rep = cv.validate_file("transcript", GOLDEN / "transcript.json")
    assert rep, rep.errors


def test_golden_chat_slice(moment):
    rep = cv.validate_file("chat_slice", GOLDEN / "chat_slice.json", moment)
    assert rep, rep.errors


def test_golden_meta():
    rep = cv.validate_file("meta", GOLDEN / "meta.json")
    assert rep, rep.errors


def test_golden_moments_list_nms(moment):
    assert cv.validate_moments([moment])


def test_synthetic_good_variants_and_manifest(moment):
    assert cv.validate_variants(good_variants(moment), moment), "variants"
    assert cv.validate_manifest(good_manifest(moment), moment=moment), "manifest"


def test_chat_and_comments_good():
    chat = [{"t_sec": 1.0, "text": "hi", "author": "a", "is_superchat": False, "amount": 0, "badges": []},
            {"t_sec": 1.0, "text": "yo", "author": "b", "is_superchat": True, "amount": 5.0, "badges": ["member"]}]
    assert cv.validate_chat_rows(chat)
    com = [{"comment_id": "c1", "text": "01:13:45 drop", "author": "x", "like_count": 3, "parent": None,
            "ts_refs": [4425.0]},
           {"comment_id": "c2", "text": "lol", "author": "y", "like_count": 0, "parent": "c1", "ts_refs": []}]
    assert cv.validate_comments_rows(com)


def test_empty_chat_and_comments_are_valid():
    assert cv.validate_chat_rows([])
    assert cv.validate_comments_rows([])


# ------------------------------------------------------ broken copies (fail)
def _m(f):
    def g(m):
        m = copy.deepcopy(m)
        f(m)
        return m
    return g


MOMENT_BREAKS = {
    "peak_before_start": lambda m: m.update(peak_sec=m["start_sec"] - 1),
    "peak_after_end": lambda m: m.update(peak_sec=m["end_sec"] + 0.5),
    "start_ge_end": lambda m: m.update(start_sec=60, end_sec=50),
    "negative_start": lambda m: m.update(start_sec=-3.0),
    "hype_over_1": lambda m: m.update(hype_score=1.7),
    "missing_breakdown_key": lambda m: m["signal_breakdown"].pop("bass_score"),
    "missing_field": lambda m: m.pop("context_summary"),
    "msec_as_seconds_string": lambda m: m.update(peak_sec="34.5"),
    "id_not_prefixed": lambda m: m.update(moment_id="other_m001"),
}


@pytest.mark.parametrize("case", sorted(MOMENT_BREAKS))
def test_broken_moment_rejected(moment, case):
    bad = _m(MOMENT_BREAKS[case])(moment)
    p = write(f"moment_{case}.json", bad)
    assert not cv.validate_file("moment", p), f"{case} should be invalid"


def test_nms_violation_rejected(moment):
    a = copy.deepcopy(moment)
    b = copy.deepcopy(moment)
    b.update(moment_id="golden_m002", start_sec=22.0, end_sec=54.0)  # IoU ~ 0.88
    p = write("moments_overlap.json", [a, b])
    rep = cv.validate_file("moments", p)
    assert not rep and any("NMS" in e for e in rep.errors)


def test_nms_disjoint_and_edge_iou_ok(moment):
    a = copy.deepcopy(moment)
    b = copy.deepcopy(moment)
    b.update(moment_id="golden_m002", start_sec=52.0, end_sec=84.0, peak_sec=60.0)
    assert cv.validate_moments([a, b])
    # x=[0,10]; y=[6,16] IoU 4/16=0.25 (ok); z=[4,14] IoU 6/14=0.4286 (> 0.4, rejected)
    x = copy.deepcopy(moment); x.update(start_sec=0.0, end_sec=10.0, peak_sec=5.0, moment_id="golden_m003")
    y = copy.deepcopy(moment); y.update(start_sec=6.0, end_sec=16.0, peak_sec=10.0, moment_id="golden_m004")
    z = copy.deepcopy(moment); z.update(start_sec=4.0, end_sec=14.0, peak_sec=8.0, moment_id="golden_m005")
    assert cv.temporal_iou((0, 10), (6, 16)) == pytest.approx(4 / 16)
    assert cv.temporal_iou((0, 10), (4, 14)) == pytest.approx(6 / 14)
    assert not cv.validate_moments([x, z])
    assert cv.validate_moments([x, y])


def test_duplicate_moment_id_rejected(moment):
    assert not cv.validate_moments([moment, copy.deepcopy(moment)])


def _v(f):
    def g(m):
        v = good_variants(m)
        f(v)
        return v
    return g


VARIANT_BREAKS = {
    "A_too_short": lambda v: v["variants"][0].update(trim_start_sec=28.0, trim_end_sec=40.0),   # 12 s
    "A_too_long": lambda v: v["variants"][0].update(trim_start_sec=26.0, trim_end_sec=49.0),    # 23 s
    "B_too_short": lambda v: v["variants"][1].update(trim_start_sec=24.0, trim_end_sec=48.0),   # 24 s
    "B_too_long": lambda v: v["variants"][1].update(trim_start_sec=15.0, trim_end_sec=56.0),    # 41 s
    "trim_misses_peak": lambda v: v["variants"][0].update(trim_start_sec=36.0, trim_end_sec=54.0),
    "trim_outside_plus10": lambda v: v["variants"][0].update(trim_start_sec=60.0, trim_end_sec=78.0),
    "trim_start_ge_end": lambda v: v["variants"][0].update(trim_start_sec=40.0, trim_end_sec=30.0),
    "bad_category": lambda v: v["tags"].update(category="banger"),
    "bad_emotion": lambda v: v["tags"].update(emotion="sad"),
    "hook_too_long": lambda v: v["variants"][0].update(hook_text="one two three four five six seven eight nine"),
    "hook_empty": lambda v: v["variants"][0].update(hook_text=""),
    "fallback_not_bool": lambda v: v.update(fallback="no"),
    "dup_code": lambda v: v["variants"][1].update(variant_code="A"),
    "wrong_moment": lambda v: v.update(moment_id="golden_m009"),
    "no_tags": lambda v: v.pop("tags"),
}


@pytest.mark.parametrize("case", sorted(VARIANT_BREAKS))
def test_broken_variants_rejected(moment, case):
    p = write(f"variants_{case}.json", _v(VARIANT_BREAKS[case])(moment))
    assert not cv.validate_file("variants", p, moment), f"{case} should be invalid"


def test_variant_boundaries_inclusive(moment):
    v = good_variants(moment)
    pk = moment["peak_sec"]
    v["variants"][0].update(trim_start_sec=pk - 4.0, trim_end_sec=pk + 11.0)    # exactly 15
    v["variants"][1].update(trim_start_sec=pk - 14.5, trim_end_sec=pk + 25.5)   # exactly 40, end 60 = 52+8
    assert cv.validate_variants(v, moment), cv.validate_variants(v, moment).errors


def _mf(f):
    def g(m):
        mf = good_manifest(m)
        f(mf)
        return mf
    return g


MANIFEST_BREAKS = {
    "wrong_width": lambda m: m["clips"][0].update(width=1920),
    "wrong_height": lambda m: m["clips"][0].update(height=1080),
    "width_720": lambda m: m["clips"][1].update(width=720, height=1280),
    "zero_duration": lambda m: m["clips"][0].update(duration_sec=0),
    "missing_mp4": lambda m: m["clips"][0].pop("mp4"),
    "missing_thumb": lambda m: m["clips"][1].pop("thumb"),
    "missing_ass": lambda m: m["clips"][1].pop("ass"),
    "no_clips": lambda m: m.update(clips=[]),
    "dur_wild": lambda m: m["clips"][0].update(duration_sec=90.0),
    "dup_variant": lambda m: m["clips"][1].update(variant_code="A"),
}


@pytest.mark.parametrize("case", sorted(MANIFEST_BREAKS))
def test_broken_manifest_rejected(moment, case):
    p = write(f"manifest_{case}.json", _mf(MANIFEST_BREAKS[case])(moment))
    assert not cv.validate_file("manifest", p, moment), f"{case} should be invalid"


def test_broken_transcripts_rejected():
    t = jl(GOLDEN / "transcript.json")
    cases = {}
    x = copy.deepcopy(t); x["segments"][1]["words"][0]["start"] = 10.0; cases["word_before_segment"] = x
    x = copy.deepcopy(t); x["segments"][1]["words"][-1]["end"] = 99.0; cases["word_after_segment"] = x
    x = copy.deepcopy(t); x["segments"][1]["start"] = 10.0; cases["segments_not_monotonic"] = x
    x = copy.deepcopy(t); x["segments"][0]["end"] = 20.0; cases["end_lt_start"] = x
    x = copy.deepcopy(t); x["segments"][0]["start"] = -1.0; cases["negative_start"] = x
    x = copy.deepcopy(t); x["segments"][0].pop("words"); cases["no_words"] = x
    x = copy.deepcopy(t); x["segments"][0]["words"][2]["prob"] = 1.5; cases["bad_prob"] = x
    x = copy.deepcopy(t); x["segments"][0]["words"][3]["start"] = 24.5; cases["words_not_monotonic"] = x
    for name, data in cases.items():
        p = write(f"transcript_{name}.json", data)
        assert not cv.validate_file("transcript", p), f"{name} should be invalid"


def test_broken_chat_and_comments_rejected():
    ok = {"t_sec": 5.0, "text": "x", "author": "a", "is_superchat": False, "amount": 0, "badges": []}
    bad = {
        "negative_t": [{**ok, "t_sec": -1}],
        "non_monotonic": [ok, {**ok, "t_sec": 2.0}],
        "msec_not_sec_nan": [{**ok, "t_sec": float("nan")}],
        "t_as_string": [{**ok, "t_sec": "5"}],
        "no_badges": [{k: v for k, v in ok.items() if k != "badges"}],
        "superchat_not_bool": [{**ok, "is_superchat": 1}],
    }
    for name, rows in bad.items():
        assert not cv.validate_chat_rows(rows), name
    com = {"comment_id": "c1", "text": "t", "author": "a", "like_count": 1, "parent": None, "ts_refs": []}
    bad_c = {
        "neg_like": [{**com, "like_count": -1}],
        "refs_str": [{**com, "ts_refs": ["01:02"]}],
        "refs_neg": [{**com, "ts_refs": [-5]}],
        "dup_id": [com, com],
        "no_parent": [{k: v for k, v in com.items() if k != "parent"}],
    }
    for name, rows in bad_c.items():
        assert not cv.validate_comments_rows(rows), name


def test_chat_jsonl_file_roundtrip_and_garbage_line():
    p = BROKEN / "chat_garbage.jsonl"
    p.write_text('{"t_sec":1,"text":"a","author":"b","is_superchat":false,"amount":0,"badges":[]}\nnot json\n',
                 encoding="utf-8")
    assert not cv.validate_file("chat", p)


def test_chat_slice_too_many_rejected(moment):
    cs = jl(GOLDEN / "chat_slice.json")
    cs["messages"] = cs["messages"] * 8  # 40
    assert not cv.validate_chat_slice(cs, moment)


def test_golden_warnings_are_reported_not_fatal(moment):
    """Plan/golden mismatches surface as warnings (see docs/qa report)."""
    cs = cv.validate_file("chat_slice", GOLDEN / "chat_slice.json", moment)
    meta = cv.validate_file("meta", GOLDEN / "meta.json")
    assert cs.warnings and meta.warnings


# ------------------------------------------------- real artifacts (if present)
def _ingest_dirs():
    root = REPO / "storage" / "ingest"
    return sorted(p for p in root.glob("*") if p.is_dir()) if root.exists() else []


@pytest.mark.needs_artifacts
@pytest.mark.parametrize("src", _ingest_dirs() or [None], ids=lambda p: p.name if p else "no-ingest")
def test_real_ingest_artifacts(src):
    if src is None:
        pytest.skip("no storage/ingest/<source_id>/ artifacts yet")
    checks = [("meta", "meta.json"), ("transcript", "transcript.json"), ("moments", "moments.json"),
              ("chat", "chat.jsonl"), ("comments", "comments.jsonl")]
    ran = 0
    for kind, fn in checks:
        f = src / fn
        if f.exists():
            ran += 1
            rep = cv.validate_file(kind, f)
            assert rep, rep.errors
    if not ran:
        pytest.skip(f"{src} has no known artifacts yet")


def _variant_files():
    root = REPO / "storage" / "clips"
    return sorted(root.glob("*/*/variants.json")) if root.exists() else []


@pytest.mark.needs_artifacts
@pytest.mark.parametrize("vf", _variant_files() or [None], ids=lambda p: p.parent.name if p else "no-clips")
def test_real_variants_and_manifest(vf):
    if vf is None:
        pytest.skip("no storage/clips/<src>/<moment>/variants.json yet")
    mid, sid = vf.parent.name, vf.parent.parent.name
    mpath = REPO / "storage" / "ingest" / sid / "moments.json"
    moment = None
    if mpath.exists():
        moment = next((m for m in jl(mpath) if m.get("moment_id") == mid), None)
    rep = cv.validate_file("variants", vf, moment)
    assert rep, rep.errors
    mf = vf.parent / "clip_manifest.json"
    if mf.exists():
        rep = cv.validate_file("manifest", mf, moment)
        assert rep, rep.errors
