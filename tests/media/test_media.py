"""Media checks. Box parsing is tested with synthetic bytes (no ffmpeg needed); the ffprobe checks
run on real clips under storage/clips/** and storage/qa/golden/** and skip with a clear message."""
import struct
from pathlib import Path

import pytest

import media_check as mc
from conftest import QA_TMP, REPO


def box(typ: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), typ) + payload


@pytest.fixture(scope="module")
def tmpdir():
    d = QA_TMP / "media"
    d.mkdir(parents=True, exist_ok=True)
    yield d
    for f in d.glob("*"):
        f.unlink()
    try:
        d.rmdir()
    except OSError:
        pass


def test_faststart_detection(tmpdir):
    fast = tmpdir / "fast.mp4"
    fast.write_bytes(box(b"ftyp", b"isom0000") + box(b"moov", b"x" * 10) + box(b"mdat", b"y" * 100))
    slow = tmpdir / "slow.mp4"
    slow.write_bytes(box(b"ftyp", b"isom0000") + box(b"mdat", b"y" * 100) + box(b"moov", b"x" * 10))
    junk = tmpdir / "junk.mp4"
    junk.write_bytes(b"not an mp4 at all")
    assert mc.is_faststart(fast) is True
    assert mc.is_faststart(slow) is False
    assert mc.is_faststart(junk) is None


def test_check_mp4_missing_and_empty(tmpdir):
    assert not mc.check_mp4(tmpdir / "nope.mp4")
    e = tmpdir / "empty.mp4"
    e.write_bytes(b"")
    assert not mc.check_mp4(e)


def _real_clips():
    out = []
    for root in (REPO / "storage" / "clips", REPO / "storage" / "qa" / "golden"):
        if root.exists():
            out += sorted(root.rglob("*_[AB].mp4"))
    return out


@pytest.mark.needs_artifacts
@pytest.mark.parametrize("clip", _real_clips() or [None], ids=lambda p: p.name if p else "no-clips")
def test_real_clip_media(clip):
    if mc.find_ffprobe() is None:
        pytest.skip("ffprobe not found (set FFPROBE_BIN or add ffmpeg to PATH)")
    if clip is None:
        pytest.skip("no rendered *_A.mp4 / *_B.mp4 under storage/clips or storage/qa/golden yet")
    rep = mc.check_mp4(clip)
    assert rep, rep.errors


def test_ffprobe_availability_is_reported():
    if mc.find_ffprobe() is None:
        pytest.skip("ffprobe missing: real-clip checks cannot run (install ffmpeg / set FFPROBE_BIN)")
