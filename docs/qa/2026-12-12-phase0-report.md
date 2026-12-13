# QA report #0 - Phase 0/1 tooling (2026-12-12)

Run: `cd m:\Hackstage\tests; python -m pytest -c pytest.ini -q -p no:cacheprovider` -> log `storage/qa/tmp/pytest_run3.log`:
`64 passed, 12 skipped in 45.75s` (skips = no `storage/ingest/<id>/transcript.json` yet, 1 planned ASS test).

| Stage | Result | Evidence |
|---|---|---|
| Contract validators vs golden (moment, transcript, chat_slice, meta) | PASS | pytest contracts |
| Broken copies rejected (moments 9, NMS, variants 15, manifest 10, transcript 8, chat/comments) | PASS | pytest contracts |
| Real clips `storage/clips/golden/golden_m001` variants + manifest + ffprobe (1080x1920 h264/aac faststart) | PASS | smoke `--golden`: "2 clips ok" |
| Edge: Ollama down -> fallback, ffmpeg missing -> clean error, rerun no overwrite | PASS | pytest edge (ran against golden video) |
| Edge: empty chat / no comments / silent audio / invalid timestamps | SKIP | ingest not complete (src1 has only meta.json + partial download) |
| API /health, /api/v1/clips shape (11 required fields) | PASS (when API up; API was refused at the last run -> SKIP) | smoke |
| Ownership guard | baseline set; REVIEW: `docs/contracts/openapi.json` added | smoke |

## Findings (reported, not fixed)
1. [LOW] Golden `chat_slice.json` has 5 messages and no `badges`; plan 4.1 says "top 15-30 messages" and chat.jsonl has `badges[]`. Validator tolerates badges absence and warns below 15 (>30 is an error). Owner: CTO (golden).
2. [LOW] Golden `meta.json` lacks `uploaded_at` listed in plan 4.1 (warning only).
3. [LOW] No golden `variants.json` / `clip_manifest.json` exist in `docs/contracts/golden/`. QA used synthetic ones plus the editor's real output. Suggest CTO promote editor's `storage/clips/golden/golden_m001/*` as golden.
4. [INFO] PIPELINE.md says editor builds the video in `storage/qa/golden/video.mp4` (true) but its outputs landed in `storage/clips/golden/golden_m001/` (production tree, fine, but golden clips can be confused with real data by `GET /clips` scans).
5. [INFO] Editor re-run versioning: second run writes `*_v2` files (`variants_v2.json`, `clip_manifest_v2.json`, `<id>_A_v2.mp4`). Good for no-overwrite, but plan/API do not mention the suffix; downstream registry/upload must pick the right manifest. Smoke globs only the unsuffixed names.
6. [INFO] Plan 4.3 says hook "5-8 words" but plan does not say if it counts punctuation tokens; QA counts whitespace-split tokens. Editor fallback B hook in golden has exactly 8 words (borderline but OK).
7. [INFO] NMS "IoU <= 0.4" is not defined as temporal IoU; QA assumes 1-D interval IoU.
8. [INFO] API clip `tags` is a flat list (`["backstage_moment","intense",...]`) whereas variants.json `tags` is an object `{category,emotion,entities}` and manifest clip `tags` mirrors the object. Fine if intentional; document the mapping for the web teammate.
9. [INFO] Env: ffmpeg is installed by winget but absent from the current PATH; QA helper falls back to `%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*`. Other shells may need `FFMPEG_BIN`/`FFPROBE_BIN`.
10. [INFO] `src1` ingest in progress: `storage/ingest/src1/dl/chat.live_chat.json.part` present; smoke reports SKIP (incomplete) unless `--strict`.

No ownership violations detected in this pass (guard compares golden/contract docs only; add `openapi.json` to baseline once approved).

## Gate 1 addendum - real ingest src1 / src2
Tools: `python tests\smoke\smoke_runner.py --source src1 --strict`, `python tests\smoke\deep_check.py src1 src2` (log `storage/qa/tmp/deep.log`), full pytest (`storage/qa/tmp/pytest_run4.log`: 75 passed, 1 failed, 1 skipped).

| Check | src1 (20 moments, 36904 s, 61832 chat rows) | src2 (1 moment, 164 s, 457 chat rows) |
|---|---|---|
| meta, transcript (word ts inside segment, monotonic, <= duration) | PASS | PASS |
| moments.json (peak in window, NMS IoU <= 0.4, ids, within duration) | PASS | PASS |
| chat.jsonl (t_sec >= 0, monotonic, <= duration) / comments.jsonl (ts_refs <= duration) | PASS | PASS |
| chat_slice_<id>.json shape (15-30 msgs, fields) | PASS 20/20 | PASS 1/1 |
| signals.json (columnar `{fields, rows}`, 13 fields == plan keys, t_sec monotonic) | PASS | PASS |
| variants / clip manifest (golden + src1 as they appear) | PASS where present, rest SKIP | SKIP (no clips yet) |
| API | SKIP (API was down) | SKIP |
| Edge on src2 copy: empty chat, no chat, no comments, silent audio, negative/huge/out-of-order/garbage-line chat ts, bad comment ts_refs | PASS | - |
| Edge: non-numeric chat `t_sec` ("abc") | FAIL | - |

Findings
- [LOW] Non-numeric `t_sec` in chat.jsonl crashes detection. Owner: signal-ingest-agent. File: `services/worker/signals/scoring.py:47` (`i = int(m["t_sec"])` in `chat_buckets`) called from `detect.py:43`. Repro: copy src2 ingest to `storage/qa/tmp/edge/...`, set chat.jsonl to a row with `"t_sec":"abc"`, call `signals.pipeline.detect_moments`. Expected: bad row skipped like negative/huge/garbage rows. Actual: `ValueError: invalid literal for int() with base 10: 'abc'`. Suggested fix: coerce/skip rows with non-finite or non-numeric t_sec in `chat_buckets` (or in the loader). Unlikely from the real normalizer, so low severity.
- [INFO] `signals.json` is columnar (`fields` + `rows` of arrays), not a list of row objects; plan 4.1 only lists the columns. Document it for consumers.
- [INFO] Ownership guard: `docs/contracts/PIPELINE.md` changed and `openapi.json` added since baseline (CTO files, review only).
- Edge tests now copy the smallest source (src2); src1 audio is ~1 GB.

## API pass (src1/src2 registered, API on :8000)
Tools: `python tests\smoke\smoke_runner.py --source src1|src2 --require-api` and `python tests\smoke\api_checks.py [--no-download]` (logs `storage/qa/tmp/api_checks.log`, `api_checks2.log`).

| Check | Result |
|---|---|
| smoke src1 / src2 `--require-api` (all 7 stages incl. guard re-baselined) | PASS / PASS (src1: 4 clips probed, src2: 2) |
| list envelope `{items,next_cursor,total}`, total=30, 11 required fields on all items | PASS |
| 6 real clips (is_demo=false) listed before 24 demo clips | PASS |
| 6 thumb_url -> 200 image/jpeg; 6 video_url -> 200 video/mp4 | PASS |
| ffprobe + faststart on 6 `storage/published/src*/**.mp4` (1080x1920 h264/aac) | PASS |
| tag=drop (n=7, all contain tag), tag=nonexistent -> empty, source_type filter, cursor pagination (no overlap) | PASS |
| sort_by=downloads / rank_score / hype_score / created_at, desc within real group and within demo group | PASS |
| sort_by strict global order | FAIL (see bug) |
| error shape `{error:{code,message}}`: 404 clip, 404 source, 404 route, 422 bad sort_by | PASS |
| download src2_m001_A: 200, mp4 body 4453156 B, download_count 1 -> 2 (one call only) | PASS |

(First run of api_checks reported content-type FAILs; that was my own bug, header-name case, fixed. That run also made the single download call; no other clip was downloaded.)

```
[MEDIUM] sort_by is applied only within the real/demo groups; real clips are pinned first
Owner: api-scoring-agent   File: services/api/app/ (clips list query; exact line not inspected, read-only)
Repro: GET http://localhost:8000/api/v1/clips?sort_by=downloads&limit=100
Expected (plan 4.5): globally ordered by download_count desc.
Actual: download_count sequence [2,0,0,0,0,0,40,38,...]: the 6 real clips come first, then demo clips sorted.
Suggested fix: keep is_demo pinning only for the default sort, or make it an explicit parameter; document it for the web teammate. May be intentional for the demo; needs CTO decision.
```

## Full pass on catalog v2 (final state: 18 real clips, 9 moments)
Tools: smoke_runner `--require-api --strict` (src1, src2; now uses highest `_vN` manifest per folder), `deep_check.py`, `api_checks.py --no-download` (log `api_checks5.log`: 91 PASS, 0 FAIL), `quality_check.py --snapshot-v1` (log `quality.log`).

| Area | Result |
|---|---|
| smoke src2 (all 7 stages) | PASS |
| smoke src1 | FAIL on ingest stage only: transcript.json segment-start monotonicity (bug 1); other 6 stages PASS |
| deep_check src2 / src1 (moments, NMS, chat, comments, chat_slice, signals) | PASS / PASS except transcript.json |
| API: 18 real, include_demo=false, archived=8 (6 v1_ + src1_m011 A/B), default excludes archived, real-first default, global sort_by (4 keys), tags/filters/pagination, error shapes, HEAD+GET thumb/video, ffprobe+duration on all 18 published mp4 | PASS (91 checks) |
| variants_vN vs clip_manifest_vN (hook equality, duration == trim span), ass/thumb exist, ffprobe 1080x1920 h264/aac faststart, A 15-22 s / B 25-40 s on the 10 current manifests (incl. archived m011) | PASS |
| hooks: 5-8 words, Romanian, A != B, no verbatim chat copy, no 'da, da, da' | PASS for all 18 live clips; FAIL only on archived src1_m011 B (`'da, da, da, da...'`), not served |
| entities (artist first, <= 3) | FAIL src1_m006 (5 entities); src2_m001 has none |
| ownership guard | golden/PIPELINE/plan/ground_truth unchanged; `docs/contracts/openapi.json` changed since baseline (REVIEW, not re-baselined without CTO) |
| v1 intact | baseline of `storage/clips/_v1/**` and `storage/ingest/*/*_v1*` (59 files) recorded now in `storage/qa/tmp/v1_baseline.json`; re-run `quality_check.py --snapshot-v1` to compare. No earlier baseline existed, so "unchanged since v1 creation" cannot be proven |

Bugs
```
[MEDIUM] src1 transcript.json segment starts not monotonic (8 places, back-steps up to ~75 s)
Owner: signal-ingest-agent   File: storage/ingest/src1/transcript.json (segments 74,77,151,191,221,286,347,463; e.g. idx 286 prev start 26254.22 end 26308.84, next start 26210.14; idx 191 near src1_m012)
Repro: python tests\smoke\deep_check.py src1   (or contract_validators.py transcript <file>)
Expected: segments sorted by start (plan 4.1/PIPELINE). Actual: later segment starts earlier; also a 54 s segment at idx 286 (src1_m015 area).
Suggested fix: sort/dedupe segments at chunk seams when merging ASR chunks; split overlong segments.
```
```
[LOW] src1_m006 entities has 5 items (max 3 expected)
Owner: ugc-editor-agent   File: storage/clips/src1/src1_m006/variants_v4.json (tags.entities)
Repro: python tests\smoke\quality_check.py
Suggested fix: cap at 3, artist first (pending editor's next pass).
```
```
[INFO] archived src1_m011_v4 B hook 'da, da, da, da, da, da, da, da...' (token repetition, non-Romanian check)
Owner: ugc-editor-agent  File: storage/clips/src1/src1_m011/variants_v4.json. Replaced by m012; keep archived, never re-publish.
```
Demo quality notes: all 18 live hooks are Romanian, distinct A/B, no chat copying; src2_m001 has no entities; A/B durations all within contract; clip folders keep every old version (_v2.._vN) so disk grows, not an error.

## Final re-check (post-fixes)
Logs: `storage/qa/tmp/deep3.log`, `quality2.log`, `api_checks6.log`. All PASS: smoke src1/src2 `--require-api --strict` (pin-aware), deep_check src1+src2 (0 transcript back-steps), api_checks 91/91, quality_check 0 FAIL (9 served moments; archived m011 excluded), v1 baseline intact (59 files), m017 served = v4 (hooks equal variants_v4, differ from v5), entities <= 3 everywhere, 18 served mp4 ffprobe/duration ok, guard re-baselined (9 files).
Remaining: src2_m001 has no entities; m017 v5 hooks are garbled ('ca bulgi dupa mine Plec mine zici') so keep the pin; smoke/quality tooling now honors PINNED_MANIFEST.txt.
