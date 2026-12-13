# Pipeline contract v0.1 (CTO-owned)
Authoritative detail: `docs/IMPLEMENTATION_PLAN.md` section 4. This file adds the working rules.

- Times: float seconds on the source VOD timeline; `clip_local = t - trim_start_sec`.
- IDs: source `src<N>`; moment `src<N>_m<NNN>`; clip `<moment_id>_<variant_code>`. Golden fixture: source `golden`, moment `golden_m001`.
- Golden samples in `docs/contracts/golden/` (read-only for agents). The editor agent builds a synthetic 60 s 16:9 test video (ffmpeg `testsrc2` + sine/noise audio) into `storage/qa/golden/video.mp4` until real ingest lands.
- Config via env (all optional): `FFMPEG_BIN`, `FFPROBE_BIN`, `OLLAMA_MODEL` (default `qwen2.5:3b`), `OLLAMA_HOST`, `WHISPER_MODEL` (`small`), `WHISPER_DEVICE` (`auto`), `DATABASE_URL`, `REDIS_URL`, `STORAGE_BACKEND` (`minio`|`local`), `STORAGE_LOCAL_ROOT` (`storage/`), `MINIO_*`.
- Python package roots (no cross-imports of internals, only the entrypoints below):
  - `services/worker/signals/` -> package `signals`; entrypoints `signals.pipeline.run_ingest(url, source_id, out_dir)` and `signals.pipeline.detect_moments(source_id, out_dir)`.
  - `services/worker/editor/` -> package `editor`; entrypoint `editor.pipeline.render_moment(moment_path, transcript_path, chat_slice_path, video_path, out_dir) -> clip_manifest dict`.
  - `packages/schemas/` -> package `syntaxis_schemas` (pydantic v2): `Moment`, `VariantsFile`, `ClipManifest`, `ChatMessage`, `Transcript`, API models.
  - `services/api/` -> package `app`.
- Each service has its own `requirements.txt` and `README.md` listing its entrypoints.

## CTO decisions (2026-12-12, v0.1.1)
1. Versioned re-runs: the editor never overwrites. The **current** manifest is the highest `clip_manifest[_vN].json` in the moment folder; `api-scoring-agent` must resolve it that way (or follow an explicit `latest.json` pointer if the editor adds one).
2. Tags: pipeline files use the object `{category, emotion, entities[]}`; the API exposes `tags` as a flat list of strings (`category`, `emotion`, entities) plus `tags_detail` object (additive field to be added by api-scoring-agent).
3. NMS IoU is 1-D temporal interval IoU. Hook length = whitespace-split tokens, 5-8.
4. Golden gaps are accepted: chat_slice may have <15 messages; `badges`, `uploaded_at` optional.
5. Only `signal-ingest-agent` may start real ingests; tests on the API must not POST real fixture URLs (use `synthetic://` or CELERY_EAGER with stubs).
6. The QA ownership guard baseline may be re-initialized by qa-smoke-agent after each gate once CTO approves.
7. Pinned manifests: a clip folder may contain `PINNED_MANIFEST.txt` whose first line names a manifest file (e.g. `clip_manifest_v4.json`); `api-scoring-agent` then registers that manifest instead of the highest `clip_manifest[_vN].json`, and falls back to the highest version with a warning if the named file is missing.
8. Ingest v2 is canonical (2026-12-12): `storage/ingest/<src>/{moments,transcript,signals,chat_slice_*}.json` are v2; v1 is kept as `*_v1.json`; `id_map_v1_to_v2.json` maps old ids to new. `moments_sets.json` (artist per moment) is optional and separate from `moments.json`. The src1 transcript was de-duplicated (backup `transcript_presort.json`).
9. Clip registration: `include_demo`, global `sort_by`, archived clips excluded from the default list; `v1_` prefixed ids are archived history.
