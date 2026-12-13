#!/usr/bin/env python
"""Deep invariant check of storage/ingest/<source>: python deep_check.py src1 [src2 ...]"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests" / "contracts"))
import contract_validators as cv  # noqa: E402


def main(sources):
    bad = 0
    for s in sources:
        d = REPO / "storage" / "ingest" / s
        meta = cv.load_json(d / "meta.json")
        dur = meta.get("duration_sec")
        print(f"== {s}: duration_sec={dur}")
        res = []
        res.append(cv.validate_meta(meta, "meta.json"))
        res.append(cv.validate_transcript(cv.load_json(d / "transcript.json"), "transcript.json", dur))
        moments = cv.load_json(d / "moments.json")
        res.append(cv.validate_moments(moments))
        r = cv.Report("moments.vs.duration")
        for m in moments:
            if dur and m["end_sec"] > dur + 1:
                r.err(f"{m['moment_id']} end {m['end_sec']} > duration")
            if not m["moment_id"].startswith(s + "_m"):
                r.err(f"{m['moment_id']} wrong source prefix")
        res.append(r)
        rows, errs = cv.read_jsonl(d / "chat.jsonl")
        cr = cv.validate_chat_rows(rows, "chat.jsonl")
        for e in errs:
            cr.err(e)
        if dur:
            late = [x["t_sec"] for x in rows if x.get("t_sec", 0) > dur + 1]
            if late:
                cr.err(f"{len(late)} chat rows beyond duration (max {max(late)})")
        res.append(cr)
        print(f"   chat rows={len(rows)}")
        crow, errs = cv.read_jsonl(d / "comments.jsonl")
        cc = cv.validate_comments_rows(crow, "comments.jsonl")
        for e in errs:
            cc.err(e)
        if dur:
            for x in crow:
                for t in x.get("ts_refs", []):
                    if t > dur + 1:
                        cc.err(f"{x.get('comment_id')} ts_ref {t} beyond duration")
        res.append(cc)
        print(f"   comments rows={len(crow)}")
        for m in moments:
            f = d / f"chat_slice_{m['moment_id']}.json"
            if not f.exists():
                x = cv.Report(f.name); x.err("missing"); res.append(x)
            else:
                res.append(cv.validate_file("chat_slice", f, m))
        sig = d / "signals.json"
        sj = cv.load_json(sig)
        rows_s = sj if isinstance(sj, list) else sj.get("rows")
        if isinstance(sj, dict) and rows_s and isinstance(rows_s[0], list):  # columnar {fields, rows}
            flds = sj.get("fields", [])
            if not set(cv.SIGNAL_KEYS) <= set(flds):  # additive fields allowed (e.g. v0.2 'visual')
                x = cv.Report("signals.json"); x.err(f"fields {flds} != plan keys"); res.append(x)
            rows_s = [dict(zip(flds, r)) for r in rows_s]
        if rows_s is None:
            x = cv.Report("signals.json"); x.err(f"unknown layout, keys={list(sj)[:8]}"); res.append(x)
        else:
            res.append(cv.validate_signals_rows(rows_s, "signals.json"))
            print(f"   signals rows={len(rows_s)}")
        for r in res:
            n = len(r.errors)
            bad += n
            print(f"   {'PASS' if not n else 'FAIL'}  {r.name or '?'}  warnings={len(r.warnings)}")
            for e in r.errors[:5]:
                print("        ERR", e)
            for w in sorted(set(r.warnings))[:3]:
                print("        warn", w)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
