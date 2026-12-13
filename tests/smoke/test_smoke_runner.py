"""Runs the smoke runner against golden data; asserts it never FAILs because of missing artifacts."""
import smoke_runner as sr


def test_golden_run_has_no_failures(capsys):
    rc = sr.main(["--golden", "--api", "http://127.0.0.1:9"])  # port 9: unreachable -> SKIP
    out = capsys.readouterr().out
    assert "ingest artifacts" in out and "API GET /health" in out
    assert rc == 0, out


def test_require_api_fails_when_unreachable(capsys):
    rc = sr.main(["--golden", "--api", "http://127.0.0.1:9", "--require-api"])
    assert rc == 1


def test_missing_source_is_skip_not_fail(capsys):
    rc = sr.main(["--source", "does_not_exist_xyz", "--api", "http://127.0.0.1:9"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "SKIP" in out
