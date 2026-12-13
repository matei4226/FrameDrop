"""Evaluate moments against docs/contracts/ground_truth.json. Read-only on inputs.
Usage (from services/worker): python -m signals.eval_gt --source src1 --moments storage/ingest/src1/moments.json
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .util import REPO_ROOT

GT = REPO_ROOT / "docs" / "contracts" / "ground_truth.json"


def load_gt() -> dict:
    return json.loads(GT.read_text(encoding="utf-8"))


def set_of(t: float, sets: list[dict]) -> str | None:
    for s in sets:
        if s["start_sec"] <= t <= s["end_sec"]:
            return s["artist"]
    return None


def eval_src1(moments: list[dict], gt: dict) -> dict:
    sets = gt["src1"]["sets"]
    per = Counter()
    rows = []
    for m in moments:
        a = set_of(m["peak_sec"], sets)
        d = 0.0 if a else min(min(abs(m["peak_sec"] - s["start_sec"]), abs(m["peak_sec"] - s["end_sec"])) for s in sets)
        rows.append({"moment_id": m["moment_id"], "peak_sec": m["peak_sec"], "set": a, "dist_to_nearest_set_sec": round(d, 0)})
        if a:
            per[a] += 1
    inside = sum(1 for r in rows if r["set"])
    near = sum(1 for r in rows if not r["set"] and r["dist_to_nearest_set_sec"] <= 300)
    total_set_sec = sum(s["end_sec"] - s["start_sec"] for s in sets)
    return {
        "n_moments": len(moments), "inside": inside, "outside_within_300s_of_a_set": near,
        "precision_inside": round(inside / len(moments), 3) if moments else 0.0,
        "covered": sorted(per), "uncovered": [s["artist"] for s in sets if s["artist"] not in per],
        "per_set": {s["artist"]: per.get(s["artist"], 0) for s in sets},
        "max_in_one_set": max(per.values()) if per else 0,
        "set_time_fraction": round(total_set_sec / 36904.0, 3),
        "rows": rows,
    }


def eval_src2(moments: list[dict], gt: dict) -> dict:
    w = gt["src2"]["most_viewed_attention"][0]
    out = []
    for m in moments:
        s, e, p = m["start_sec"], m["end_sec"], m["peak_sec"]
        d_peak = 0.0 if w["start_sec"] <= p <= w["end_sec"] else min(abs(p - w["start_sec"]), abs(p - w["end_sec"]))
        overlap = max(0.0, min(e, w["end_sec"]) - max(s, w["start_sec"]))
        out.append({"moment_id": m["moment_id"], "peak_sec": p, "window": [s, e], "dist_peak_to_window_sec": round(d_peak, 1),
                    "overlap_sec": round(overlap, 1)})
    return {"window": [w["start_sec"], w["end_sec"]], "moments": out}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--moments", required=True)
    ap.add_argument("--write-sets", help="optional output file: [{moment_id, set}] (src1 artist per moment)")
    a = ap.parse_args(argv)
    gt = load_gt()
    moments = json.loads(Path(a.moments).read_text(encoding="utf-8"))
    if a.write_sets and a.source == "src1":
        sets = gt["src1"]["sets"]
        Path(a.write_sets).write_text(json.dumps(
            [{"moment_id": m["moment_id"], "set": set_of(m["peak_sec"], sets)} for m in moments],
            ensure_ascii=False, indent=1), encoding="utf-8")
    res = eval_src1(moments, gt) if a.source == "src1" else eval_src2(moments, gt)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
