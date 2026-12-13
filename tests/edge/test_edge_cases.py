"""Edge-case tests (plan section 6, Phase 3). Every test skips with a clear reason until the
artifacts / entrypoints it needs exist. Work happens on COPIES under storage/qa/tmp/edge/;
only directories created here are removed. Production code and storage/qa/golden are never written.

Planned-only cases (no test body yet) are listed in docs/qa/TEST_PLAN.md.
"""
import hashlib
import importlib
import json
import math
import os
import shutil
import sys
import wave
from pathlib import Path

import pytest

import contract_validators as cv
import media_check as mc
from conftest import GOLDEN, QA_TMP, REPO

EDGE = QA_TMP / "edge"
WORKER = REPO / "services" / "worker"
GOLDEN_VIDEO = REPO / "storage" / "qa" / "golden" / "video.mp4"


# ------------------------------------------------------------------ helpers
def _import(mod: str):
    if str(WORKER) not in sys.path:
        sys.path.insert(0, str(WORKER))
    try:
        return importlib.import_module(mod)
    except Exception as ex:  # noqa: BLE001
        pytest.skip(f"cannot import {mod}: {type(ex).__name__}: {ex}")


def _sources():
    root = REPO / "storage" / "ingest"
    return [p for p in sorted(root.glob("*")) if (p / "transcript.json").exists()] if root.exists() else []


@pytest.fixture
def work():
    EDGE.mkdir(parents=True, exist_ok=True)
    made = []

    def mk(name):
        d = EDGE / name
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        made.append(d)
        return d
    yield mk
    for d in made:
        shutil.rmtree(d, ignore_errors=True)
    try:
        EDGE.rmdir()
    except OSError:
        pass


@pytest.fixture
def ingest_copy(work):
    srcs = _sources()
    if not srcs:
        pytest.skip("no storage/ingest/<source_id>/ with transcript.json yet (Phase 1 ingest not done)")
    # smallest source (by audio size): edge tests copy the audio and rerun detection
    s = min(srcs, key=lambda p: (p / "audio_16k.wav").stat().st_size if (p / "audio_16k.wav").exists() else 0)
    dst = work(f"ingest_{s.name}") / s.name
    # copy everything except the (large) video; detect_moments works from signals/audio/text
    shutil.copytree(s, dst, ignore=shutil.ignore_patterns("video.mp4", "moments.json", "signals.*",
                                                           "chat_slice_*.json"))
    return s.name, dst


def run_detect(source_id, d: Path):
    pl = _import("signals.pipeline")
    if not hasattr(pl, "detect_moments"):
        pytest.skip("signals.pipeline.detect_moments not implemented yet")
    pl.detect_moments(source_id, d)
    for cand in (d / "moments.json", d.parent / "moments.json"):
        if cand.exists():
            return json.loads(cand.read_text(encoding="utf-8"))
    pytest.fail(f"detect_moments wrote no moments.json under {d}")


# ------------------------------------------------- ingest/detect edge cases
@pytest.mark.parametrize("case", ["empty_chat_file", "no_chat_file"])
def test_empty_chat(ingest_copy, case):
    sid, d = ingest_copy
    if case == "empty_chat_file":
        (d / "chat.jsonl").write_text("", encoding="utf-8")
    else:
        (d / "chat.jsonl").unlink(missing_ok=True)
        (d / "live_chat.json").unlink(missing_ok=True)
    moments = run_detect(sid, d)  # must not crash; renormalized weights, chat_z == 0
    rep = cv.validate_moments(moments)
    assert rep, rep.errors
    assert all(m["signal_breakdown"]["chat_z"] == 0 for m in moments), "chat_z must be 0 without chat"


@pytest.mark.parametrize("case", ["empty_comments_file", "no_comments_file"])
def test_no_comments(ingest_copy, case):
    sid, d = ingest_copy
    if case == "empty_comments_file":
        (d / "comments.jsonl").write_text("", encoding="utf-8")
    else:
        (d / "comments.jsonl").unlink(missing_ok=True)
    rep = cv.validate_moments(run_detect(sid, d))
    assert rep, rep.errors


def test_silent_audio(ingest_copy):
    sid, d = ingest_copy
    wav = d / "audio_16k.wav"
    if not wav.exists():
        pytest.skip("no audio_16k.wav in ingest copy")
    with wave.open(str(wav), "rb") as r:
        params, n = r.getparams(), r.getnframes()
    with wave.open(str(wav), "wb") as w:  # rewrite the COPY with digital silence
        w.setparams(params)
        w.writeframes(b"\x00" * (n * params.sampwidth * params.nchannels))
    moments = run_detect(sid, d)  # no NaN/inf from rms_z on zero-variance audio
    rep = cv.validate_moments(moments)
    assert rep, rep.errors
    for m in moments:
        assert all(math.isfinite(v) for v in m["signal_breakdown"].values())


@pytest.mark.parametrize("case", ["negative", "nan_string", "beyond_duration", "out_of_order", "garbage_line"])
def test_invalid_chat_timestamps(ingest_copy, case):
    sid, d = ingest_copy
    base = {"text": "LOL", "author": "x", "is_superchat": False, "amount": 0, "badges": []}
    lines = {
        "negative": [{**base, "t_sec": -5.0}, {**base, "t_sec": 10.0}],
        "nan_string": [{**base, "t_sec": "abc"}, {**base, "t_sec": 10.0}],
        "beyond_duration": [{**base, "t_sec": 9e9}, {**base, "t_sec": 10.0}],
        "out_of_order": [{**base, "t_sec": 50.0}, {**base, "t_sec": 10.0}],
        "garbage_line": [],
    }[case]
    txt = "\n".join(json.dumps(x) for x in lines) + ("\nnot json{{\n" if case == "garbage_line" else "\n")
    (d / "chat.jsonl").write_text(txt, encoding="utf-8")
    rep = cv.validate_moments(run_detect(sid, d))  # either skip bad rows or fail cleanly; no crash/garbage output
    assert rep, rep.errors


def test_comment_ts_refs_out_of_range(ingest_copy):
    sid, d = ingest_copy
    row = {"comment_id": "c1", "text": "99:99:99 omg", "author": "a", "like_count": 1, "parent": None,
           "ts_refs": [-1.0, 1e9]}
    (d / "comments.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    rep = cv.validate_moments(run_detect(sid, d))
    assert rep, rep.errors


# --------------------------------------------------------- editor edge cases
def _golden_inputs():
    if not GOLDEN_VIDEO.exists():
        pytest.skip(f"{GOLDEN_VIDEO} not built yet (ugc-editor-agent)")
    ffm, ffp = mc.find_ffmpeg(), mc.find_ffprobe()
    if not ffm or not ffp:
        pytest.skip("ffmpeg/ffprobe not found (set FFMPEG_BIN/FFPROBE_BIN)")
    os.environ.setdefault("FFMPEG_BIN", ffm)    # process-local; helps editor find winget install
    os.environ.setdefault("FFPROBE_BIN", ffp)
    return (GOLDEN / "moment.json", GOLDEN / "transcript.json", GOLDEN / "chat_slice.json", GOLDEN_VIDEO)


def _sha_tree(d: Path):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.glob("*")) if p.is_file()}


def test_ollama_down_uses_fallback(work, monkeypatch):
    ins = _golden_inputs()
    ed = _import("editor.pipeline")
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:9")  # closed port
    out = work("ollama_down")
    mf = ed.render_moment(*ins, out)
    mpath = next(out.glob("variants*.json"))
    v = json.loads(mpath.read_text(encoding="utf-8"))
    assert v["fallback"] is True, "Ollama down must produce fallback=true variants"
    moment = json.loads(ins[0].read_text(encoding="utf-8"))
    rep = cv.validate_variants(v, moment)
    assert rep, rep.errors
    assert cv.validate_manifest(mf, moment=moment)
    for c in mf["clips"]:
        r = mc.check_mp4(out / c["mp4"], c["duration_sec"], tol=1.5)
        assert r, r.errors


def test_ffmpeg_missing_fails_cleanly(work, monkeypatch):
    mom, tr, cs, vid = (GOLDEN / "moment.json", GOLDEN / "transcript.json", GOLDEN / "chat_slice.json",
                        GOLDEN_VIDEO)
    if not vid.exists():
        pytest.skip(f"{vid} not built yet")
    ed = _import("editor.pipeline")
    monkeypatch.setenv("FFMPEG_BIN", str(EDGE / "definitely_missing_ffmpeg.exe"))
    monkeypatch.setenv("FFPROBE_BIN", str(EDGE / "definitely_missing_ffprobe.exe"))
    out = work("ffmpeg_missing")
    with pytest.raises(Exception) as ei:
        ed.render_moment(mom, tr, cs, vid, out, use_llm=False)
    assert str(ei.value), "error must carry a message naming the missing binary / env var"
    assert not list(out.glob("*.mp4")), "no partial mp4 may be left behind"
    assert not list(out.glob("clip_manifest*.json")), "no manifest for a failed render"


def test_rerun_does_not_overwrite_existing_clips(work):
    ins = _golden_inputs()
    ed = _import("editor.pipeline")
    out = work("rerun")
    ed.render_moment(*ins, out, use_llm=False)
    first = _sha_tree(out)
    mp4s = [n for n in first if n.endswith(".mp4")]
    assert mp4s
    ed.render_moment(*ins, out, use_llm=False)
    second = _sha_tree(out)
    for name, h in first.items():
        if name.startswith("render") and name.endswith(".log"):
            continue
        assert name in second and second[name] == h, f"existing artifact {name} was modified/removed by re-run"


def test_ass_special_chars_hook(work):
    pytest.skip("planned: needs a hook-injection API on editor (see docs/qa/TEST_PLAN.md E-11); "
                "verify {\\an8}, backslash, newline, commas, unicode are escaped in .ass")
