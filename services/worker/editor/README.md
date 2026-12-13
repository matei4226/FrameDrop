# editor (ugc-editor-agent)

Turns one moment into two 9:16 clips (A `fast_hook`, B `story_context`) with hook banner, karaoke-style captions, thumbnail.

## Entrypoint
```python
from editor.pipeline import render_moment
manifest = render_moment(moment_path, transcript_path, chat_slice_path, video_path, out_dir,
                         *, moment_id=None, meta_path=None, overwrite=False, use_llm=True)
```
`moment_path` may be a single-moment JSON or a `moments.json` list (then pass `moment_id`). `out_dir` is the final clip folder, e.g. `storage/clips/<source_id>/<moment_id>/`. Add `services/worker` to `PYTHONPATH`.

CLI (run from `services/worker`):
```
python -m editor --moment M.json --transcript T.json --chat C.json --video V.mp4 --out DIR [--meta meta.json] [--moment-id ID] [--overwrite] [--no-llm]
```

## Behaviour
- Trims are computed deterministically (A 18 s starting ~2 s before the peak, B = the moment window or 32 s around the peak), snapped to word edges, clamped to `[start-10, end+10]` and the video duration, and validated (contain peak, A 15-22 s, B 25-40 s).
- Ollama writes hooks (5-8 words, regex-constrained in the JSON schema, in the transcript language), category, emotion, entities. Default model `qwen3.5:9b`; set `OLLAMA_MODEL=qwen2.5:3b` for the lighter model (weaker hooks, copies chat). Env: `OLLAMA_HOST`, `OLLAMA_TIMEOUT` (default 600 s, cold load of the 9b can be slow), `OLLAMA_KEEP_ALIVE` (default `30m`, model stays loaded between moments). Needs the GPU: do not run alongside Whisper on 4 GB VRAM.
- Hooks that are a substring of a chat message (or contain a >=3 word message), after normalisation, are rejected. One retry (with the reason), then deterministic fallback from transcript sentences / `context_summary` with `"fallback": true`.
- Optional `ground_truth_path` / `--ground-truth docs/contracts/ground_truth.json`: if `peak_sec` falls inside a known artist set for the moment's `source_id`, the artist becomes the first `tags.entities` item and is given to the LLM as context. Read-only, no schema change.
- Outputs: `variants.json`, `<id>_A|B.mp4/.ass/_thumb.jpg`, `clip_manifest.json`, `render.log` (ffmpeg log). Manifest paths are relative to the additive `out_dir` field.
- Never overwrites: if outputs exist, a `_v2`, `_v3`... suffix is used for every file of that run (`--overwrite` reuses unversioned names).
- ffmpeg/ffprobe: `FFMPEG_BIN`/`FFPROBE_BIN`, PATH, or the winget install dir.

## Tests
`python -m pytest services/worker/editor/tests -q` (no ffmpeg/Ollama needed).

## Pinning a manifest (`PINNED_MANIFEST.txt`)
Each re-render adds a `clip_manifest_vN.json`; by default the highest N is current. To keep an older render current, put a file `PINNED_MANIFEST.txt` in the clip folder containing exactly one line: the manifest file name (e.g. `clip_manifest_v4.json`). Registries should honor it over the highest version. The editor only writes it when asked: `python -m editor ... --pin` (pins the manifest produced by that run), or `editor.pipeline.pin_manifest(out_dir, name=None)`. Rendering without `--pin` never touches it. The pinned version's mp4/ass/thumb/variants files must stay in the folder.

## Web previews
`python -m editor ... --previews` (or `python -m editor.previews <clip_dir>...` for existing folders) writes `<clip_basename>_preview.mp4` (540x960, h264 main, crf 30, maxrate 700k, aac 64k mono, faststart) next to each served mp4 and merges `preview.json` (`{mp4 name: preview name}`) in the folder. "Served" = the manifest named in `PINNED_MANIFEST.txt`, else the highest `clip_manifest_vN.json`. Existing files and manifests are never modified; existing previews are not regenerated.
