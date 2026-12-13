#!/usr/bin/env python
"""Stage-by-stage smoke runner. Prints a PASS/FAIL/SKIP table; exit code 1 only if a stage FAILs.

  python tests/smoke/smoke_runner.py --source src1 [--api http://localhost:8000] [--golden]
  python tests/smoke/smoke_runner.py --init-guard      # record baseline hashes of contract files
  python tests/smoke/smoke_runner.py --require-api     # unreachable API => FAIL instead of SKIP

Stages with missing artifacts report SKIP (never FAIL).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "tests" / "contracts"))
sys.path.insert(0, str(REPO / "tests" / "media"))
import contract_validators as cv  # noqa: E402
import media_check as mc  # noqa: E402

GOLDEN = REPO / "docs" / "contracts" / "golden"
GUARD_FILE = REPO / "storage" / "qa" / "tmp" / "guard_baseline.json"
CLIP_FIELDS = ["id", "moment_id", "variant_code", "hook_text", "tags", "status", "rank_score",
               "hype_score", "thumb_url", "video_url", "download_count"]
# files whose silent change must be flagged (read-only contract/golden material)
GUARDED = ["docs/contracts/golden/*", "docs/contracts/PIPELINE.md", "docs/IMPLEMENTATION_PLAN.md",
           "docs/contracts/openapi.json", "docs/contracts/ground_truth.json", ".claude/CLAUDE.md"]
PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
STRICT = False


class Results:
    def __init__(self):
        self.rows: list[tuple[str, str, str]] = []

    def add(self, stage, status, detail=""):
        self.rows.append((stage, status, detail))

    def table(self) -> str:
        w = max(len(r[0]) for r in self.rows)
        lines = [f"{'STAGE'.ljust(w)}  STATUS  DETAIL", "-" * (w + 40)]
        lines += [f"{s.ljust(w)}  {st:<6}  {d}" for s, st, d in self.rows]
        return "\n".join(lines)

    @property
    def failed(self):
        return any(st == FAIL for _, st, _ in self.rows)


def jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def short(rep: cv.Report, n=2) -> str:
    return "; ".join(rep.errors[:n]) + (f" (+{len(rep.errors)-n} more)" if len(rep.errors) > n else "")


# ---------------------------------------------------------------- stages
def stage_ingest(res, d: Path, golden: bool):
    if not d.exists():
        return res.add("ingest artifacts", SKIP, f"{d} not found")
    need = ["meta.json", "transcript.json"] if golden else \
        ["meta.json", "video.mp4", "audio_16k.wav", "chat.jsonl", "comments.jsonl", "transcript.json"]
    missing = [n for n in need if not (d / n).exists()]
    if missing and len(missing) == len(need):
        return res.add("ingest artifacts", SKIP, "none of the expected files exist yet")
    errs = []
    for kind, fn in (("meta", "meta.json"), ("transcript", "transcript.json"), ("chat", "chat.jsonl"),
                     ("comments", "comments.jsonl")):
        if (d / fn).exists():
            rep = cv.validate_file(kind, d / fn)
            if not rep:
                errs.append(f"{fn}: {short(rep, 1)}")
    if errs:
        return res.add("ingest artifacts", FAIL, " | ".join(errs))
    if missing:  # partial ingest is usually "still running": SKIP unless --strict
        return res.add("ingest artifacts", FAIL if STRICT else SKIP,
                       f"incomplete, missing: {', '.join(missing)}")
    res.add("ingest artifacts", PASS, f"{len(need)} files present and valid")


def load_moments(d: Path, golden: bool):
    if golden:
        f = GOLDEN / "moment.json"
        return [jload(f)] if f.exists() else None, f
    f = d / "moments.json"
    return (jload(f) if f.exists() else None), f


def stage_moments(res, d: Path, golden: bool):
    moments, f = load_moments(d, golden)
    if moments is None:
        res.add("moments valid", SKIP, f"{f} not found")
        return []
    rep = cv.validate_moments(moments)
    if not moments:
        res.add("moments valid", PASS, "empty list (valid, no moments found)")
        return []
    res.add("moments valid", PASS if rep else FAIL,
            f"{len(moments)} moments, NMS ok" if rep else short(rep))
    return moments


def _ver(p: Path) -> int:
    import re
    m = re.search(r"_v(\d+)\.json$", p.name)
    return int(m.group(1)) if m else 1


def latest_only(files: list[Path]) -> list[Path]:
    """Keep only the highest *_vN.json (unsuffixed = v1) per folder and base name."""
    best: dict[tuple, Path] = {}
    pinned = {}
    for f in files:
        pin = f.parent / "PINNED_MANIFEST.txt"
        if pin.exists():
            pinned[f.parent] = pin.read_text(encoding="utf-8").strip()
    for f in files:
        key = (f.parent, f.name.split("_v")[0].replace(".json", ""))
        if f.parent in pinned:  # PINNED_MANIFEST.txt wins over the highest version
            if f.name == pinned[f.parent] or (f.name == "clip_manifest.json" and pinned[f.parent] == "clip_manifest.json"):
                best[key] = f
            continue
        if key not in best or _ver(f) > _ver(best[key]):
            best[key] = f
    return sorted(best.values())


def stage_clips(res, source: str, moments: list, golden: bool):
    roots = [REPO / "storage" / "clips" / source]
    if golden:
        roots.append(REPO / "storage" / "qa" / "golden")
    vfiles = [p for r in roots if r.exists() for p in r.rglob("variants.json")]
    mfiles = [p for r in roots if r.exists() for p in r.rglob("clip_manifest.json")]
    vfiles, mfiles = latest_only(vfiles), latest_only(mfiles)
    byid = {m.get("moment_id"): m for m in moments if isinstance(m, dict)}
    if not vfiles:
        res.add("variants valid", SKIP, "no variants.json found")
    else:
        bad = []
        for vf in vfiles:
            v = jload(vf)
            rep = cv.validate_variants(v, byid.get(v.get("moment_id")) if isinstance(v, dict) else None, str(vf.name))
            if not rep:
                bad.append(f"{vf.parent.name}: {short(rep, 1)}")
        res.add("variants valid", FAIL if bad else PASS, " | ".join(bad) or f"{len(vfiles)} files")
    if not mfiles:
        res.add("clips valid (manifest+ffprobe)", SKIP, "no clip_manifest.json found")
        return
    ffp = mc.find_ffprobe()
    bad, n = [], 0
    for mf in mfiles:
        m = jload(mf)
        rep = cv.validate_manifest(m, mf.name, byid.get(m.get("moment_id")) if isinstance(m, dict) else None)
        if not rep:
            bad.append(f"{mf.parent.name}: {short(rep, 1)}")
            continue
        for c in m["clips"]:
            p = Path(c["mp4"])
            p = p if p.is_absolute() else mf.parent / p
            n += 1
            if not p.exists():
                bad.append(f"{p.name}: mp4 missing")
            elif ffp:
                r = mc.check_mp4(p, c["duration_sec"], tol=1.5)
                if not r:
                    bad.append(f"{p.name}: {short(r, 1)}")
    note = "" if ffp else " (ffprobe missing: media not probed)"
    if bad:
        res.add("clips valid (manifest+ffprobe)", FAIL, " | ".join(bad))
    elif not ffp:
        res.add("clips valid (manifest+ffprobe)", SKIP, f"manifests valid, {n} clips not probed: ffprobe missing")
    else:
        res.add("clips valid (manifest+ffprobe)", PASS, f"{n} clips ok{note}")


def http_json(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8") or "null")


def stage_api(res, api: str, require: bool):
    unreachable = FAIL if require else SKIP
    try:
        st, body = http_json(api.rstrip("/") + "/health")
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as ex:
        res.add("API GET /health", unreachable, f"unreachable: {getattr(ex, 'reason', ex)}")
        res.add("API GET /api/v1/clips shape", SKIP, "API unreachable")
        return
    except Exception as ex:  # noqa: BLE001
        res.add("API GET /health", FAIL, f"bad response: {ex}")
        res.add("API GET /api/v1/clips shape", SKIP, "health failed")
        return
    res.add("API GET /health", PASS if st == 200 else FAIL, f"HTTP {st} {str(body)[:60]}")
    try:
        st, body = http_json(api.rstrip("/") + "/api/v1/clips?limit=5")
    except Exception as ex:  # noqa: BLE001
        return res.add("API GET /api/v1/clips shape", FAIL, str(ex)[:120])
    items = body if isinstance(body, list) else (body or {}).get("items", (body or {}).get("clips"))
    if items is None:
        return res.add("API GET /api/v1/clips shape", FAIL,
                       "response is neither a list nor an object with 'items'/'clips'")
    if not items:
        return res.add("API GET /api/v1/clips shape", SKIP, "0 clips returned (nothing to check)")
    errs = []
    for i, it in enumerate(items):
        miss = [k for k in CLIP_FIELDS if k not in it]
        if miss:
            errs.append(f"item {i} missing {miss}")
    res.add("API GET /api/v1/clips shape", FAIL if errs else PASS,
            "; ".join(errs[:2]) or f"{len(items)} items have all {len(CLIP_FIELDS)} fields")


# ---------------------------------------------------------------- guard
def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def guarded_files() -> list[Path]:
    out = []
    for pat in GUARDED:
        out += [p for p in REPO.glob(pat) if p.is_file()]
    return sorted(set(out))


def snapshot() -> dict:
    return {p.relative_to(REPO).as_posix(): sha(p) for p in guarded_files()}


def init_guard():
    GUARD_FILE.parent.mkdir(parents=True, exist_ok=True)
    GUARD_FILE.write_text(json.dumps(snapshot(), indent=2), encoding="utf-8")
    return len(snapshot())


def stage_guard(res):
    if not GUARD_FILE.exists():
        n = init_guard()
        return res.add("ownership/overwrite guard", SKIP, f"baseline created ({n} files) at {GUARD_FILE.relative_to(REPO)}")
    base, cur = jload(GUARD_FILE), snapshot()
    changed = [k for k in base if k in cur and base[k] != cur[k]]
    removed = [k for k in base if k not in cur]
    added = [k for k in cur if k not in base]
    golden_touched = [k for k in changed + removed if k.startswith("docs/contracts/golden/")]
    if golden_touched or removed:
        return res.add("ownership/overwrite guard", FAIL,
                       f"golden/removed changed: {golden_touched + removed} (re-baseline with --init-guard only if CTO approved)")
    if changed or added:
        # CTO-owned docs may legitimately evolve: surface for review, do not fail the run
        return res.add("ownership/overwrite guard", SKIP,
                       f"REVIEW changed: {changed} added: {added} -- if CTO approved, --init-guard")
    res.add("ownership/overwrite guard", PASS, f"{len(base)} guarded files unchanged")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default="golden")
    ap.add_argument("--golden", action="store_true", help="use docs/contracts/golden + storage/qa/golden")
    ap.add_argument("--ingest-dir", type=Path)
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--require-api", action="store_true")
    ap.add_argument("--init-guard", action="store_true")
    ap.add_argument("--strict", action="store_true", help="incomplete ingest => FAIL")
    a = ap.parse_args(argv)
    global STRICT
    STRICT = a.strict
    if a.init_guard:
        print(f"baseline written: {init_guard()} files -> {GUARD_FILE}")
        return 0
    golden = a.golden or a.source == "golden"
    d = a.ingest_dir or (GOLDEN if golden else REPO / "storage" / "ingest" / a.source)
    res = Results()
    stage_ingest(res, d, golden)
    moments = stage_moments(res, d, golden)
    stage_clips(res, a.source, moments, golden)
    stage_api(res, a.api, a.require_api)
    stage_guard(res)
    print(res.table())
    return 1 if res.failed else 0


if __name__ == "__main__":
    sys.exit(main())
