"""CLI: python -m signals {ingest|detect|run|analyze} --source src1 [--url URL] [--out DIR]
      python -m signals run --file movie.mp4 --source src4 --title "..."   (local file, no chat/comments)
      python -m signals analyze --source src1 [--moment id[,id]] [--skip-existing]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .util import DEFAULT_INGEST_ROOT, KNOWN_FIXTURES


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="signals")
    ap.add_argument("cmd", choices=["ingest", "detect", "run", "analyze"])
    ap.add_argument("--source", required=True, help="source id, e.g. src1")
    ap.add_argument("--moment", help="analyze: comma-separated moment ids (default: all, in moments.json order)")
    ap.add_argument("--skip-existing", action="store_true", help="analyze: keep analysis files that already exist")
    ap.add_argument("--url", help="YouTube URL (defaults to the known fixture for src1/src2)")
    ap.add_argument("--out", help="output dir (default storage/ingest/<source>)")
    ap.add_argument("--suffix", default="", help="detect: write moments<suffix>.json etc. (e.g. _v2) instead of canonical names")
    ap.add_argument("--file", help="run: ingest a local media file instead of a URL (no chat/comments)")
    ap.add_argument("--title", help="run --file: title stored in meta.json")
    ap.add_argument("--visual", action="store_true", help="detect/run: add the crowd/visual signal to scoring (default on for --file)")
    ap.add_argument("--no-visual", action="store_true", help="run --file: disable the crowd/visual detection signal")
    ap.add_argument("--language", help="run --file: force the ASR language (e.g. ro), stored in meta.json")
    ap.add_argument("--priors", help="run --file: ground_truth.json (key moments of this source id -> processing windows, ASR/visual only inside)")
    ap.add_argument("--window-half", type=float, default=150.0, help="--priors: half window around each key moment, seconds")
    ap.add_argument("--analyze", action="store_true", help="run: also write per-moment analysis files afterwards")
    ap.add_argument("--probe", action="store_true", help="ingest/run: only print duration / chat / comment count for the URL, download nothing")
    args = ap.parse_args(argv)

    from . import pipeline

    out = Path(args.out) if args.out else DEFAULT_INGEST_ROOT / args.source
    url = args.url or KNOWN_FIXTURES.get(args.source)
    res = {}
    if args.probe:
        from .ingest import probe_info

        info = probe_info(url, out / "logs" / "probe.log")
        res["probe"] = {"id": info.get("id"), "title": info.get("title"), "channel": info.get("channel"),
                        "duration_sec": info.get("duration"), "live_status": info.get("live_status"),
                        "has_live_chat": "live_chat" in (info.get("subtitles") or {}),
                        "comment_count": info.get("comment_count"), "height_max": max((f.get("height") or 0 for f in info.get("formats", [])), default=0),
                        "language": info.get("language"), "upload_date": info.get("upload_date")}
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "run" and args.file:
        res["ingest"] = pipeline_local(args.file, args.source, out, args.title)
        if args.language or args.priors:
            from .windows import write_process_windows

            res["windows"] = write_process_windows(out, args.source, args.language, args.priors, args.window_half)
        cfg = {"use_visual": 0 if args.no_visual else 1}
        res["detect"] = pipeline.detect_moments(args.source, out, cfg=cfg, suffix=args.suffix)
        if args.analyze:
            from .analysis import analyze_source

            res["analyze"] = analyze_source(args.source, out, None, False, log=lambda s: print(s, flush=True))
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
        return 0
    if args.cmd == "analyze":
        from .analysis import analyze_source

        ids = [x.strip() for x in args.moment.split(",") if x.strip()] if args.moment else None
        res["analyze"] = analyze_source(args.source, out, ids, args.skip_existing, log=lambda s: print(s, flush=True))
    if args.cmd in ("ingest", "run"):
        if not url:
            ap.error("--url required for unknown source id")
        res["ingest"] = pipeline.run_ingest(url, args.source, out)
    if args.cmd in ("detect", "run"):
        res["detect"] = pipeline.detect_moments(args.source, out, cfg={"use_visual": 1} if args.visual else None, suffix=args.suffix)
        if args.analyze:
            from .analysis import analyze_source

            res["analyze"] = analyze_source(args.source, out, None, False, log=lambda s: print(s, flush=True))
    print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    return 0


def pipeline_local(path, source_id, out, title):
    from .ingest import run_ingest_local

    return run_ingest_local(path, source_id, out, title)


if __name__ == "__main__":
    sys.exit(main())
