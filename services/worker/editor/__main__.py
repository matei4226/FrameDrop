"""CLI: python -m editor --moment M --transcript T --chat C --video V --out DIR"""
from __future__ import annotations

import argparse
import json
import logging

from .pipeline import pin_manifest, render_moment


def main() -> None:
    p = argparse.ArgumentParser(prog="editor", description="Render 9:16 A/B clips for one moment")
    p.add_argument("--moment", required=True)
    p.add_argument("--transcript", required=True)
    p.add_argument("--chat", required=True)
    p.add_argument("--video", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--moment-id")
    p.add_argument("--meta")
    p.add_argument("--ground-truth", help="docs/contracts/ground_truth.json (optional; artist sets -> first entity)")
    p.add_argument("--pin", action="store_true", help="after rendering, write PINNED_MANIFEST.txt naming the manifest just produced")
    p.add_argument("--previews", action="store_true", help="after rendering, also write 540x960 web previews + preview.json")
    p.add_argument("--overwrite", action="store_true", help="re-render under the unversioned names")
    p.add_argument("--lang", help="override hook language code (e.g. en, ro) when ASR language detection is wrong")
    p.add_argument("--asr-filter", action="store_true", help="hooks only: drop ASR words with prob<0.6 or not in an en/es word list")
    p.add_argument("--analysis", help="analysis/<moment_id>.json; its 'why' labels become hook context (with --asr-filter)")
    p.add_argument("--comments", help="comments.jsonl; comments with ts_refs inside the moment become hook context (with --asr-filter)")
    p.add_argument("--hooks-override", help="JSON {moment_id: {A, B, category, emotion, entities?}}: curated hooks, no LLM; variants.json gets hook_source=curated")
    p.add_argument("--no-llm", action="store_true", help="force deterministic fallback")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    m = render_moment(a.moment, a.transcript, a.chat, a.video, a.out, moment_id=a.moment_id,
                      meta_path=a.meta, overwrite=a.overwrite, use_llm=not a.no_llm, ground_truth_path=a.ground_truth, language=a.lang,
                      asr_filter=a.asr_filter, analysis_path=a.analysis, comments_path=a.comments,
                      hooks_override_path=a.hooks_override)
    if a.pin:
        pin_manifest(a.out)
    if a.previews:
        from .previews import previews_for_folder
        from .pipeline import latest_manifest_name
        previews_for_folder(a.out, latest_manifest_name(a.out))
    print(json.dumps(m, indent=2))


if __name__ == "__main__":
    main()
