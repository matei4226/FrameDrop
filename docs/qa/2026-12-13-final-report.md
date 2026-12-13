# Final QA report, 2026-12-13 (qa-smoke-agent)

Target: live site https://framedrop.online (Next :3000 -> API :8000) and http://127.0.0.1:8000. Scope: src1-3 (22 real clips, 11 moments). src4 (movie) was being registered during the run; treated as additive.
Logs: `storage/qa/tmp/final_*.log`, `analysis_check.log`. Screenshots and the downloaded mp4: `storage/qa/tmp/final/`.

## Pass/fail

| Stage | Command (inside wrapper) | Result | Evidence |
|---|---|---|---|
| pytest (contracts, media, edge, smoke) | `pytest -c pytest.ini` | PASS | 132 passed, 2 skipped (E-11 planned, `_models` empty) |
| smoke_runner src1 --require-api --strict | | PASS | 20 moments NMS ok, 14 clips ffprobe ok (1080x1920 h264/aac faststart) |
| smoke_runner src2 | | PASS | 2 moments, 4 clips ok |
| smoke_runner src3 | | PASS | 2 moments, 4 clips ok |
| deep_check src1 src2 src3 | | PASS | exit 0 (after validator fix, see Test-side fixes) |
| quality_check (pins + highest manifest) | | PASS | 12 manifests, FAILS=0; src1_m017 pinned v4 honoured (v5 exists), src3_m001 v4 |
| ANALYSIS.md validator, disk | `analysis_check.py` | PASS | 30 files, 1621 crowd boxes: array lengths, 0-1 ranges, peak in window, boxes in frame, images exist, why 3-6 sorted, bpm sane. Mutation test: 8 injected defects all caught |
| /api/v1/moments/{id}/analysis, 11 served moments | local and public | PASS | 241 image URLs each, all 200 + image/* |
| /api/v1/files leak probe | 70 paths (wav, chat.jsonl, moments/transcript json, npz, analysis json, traversal) | PASS | none served, all 404/denied, local and public |
| api_checks --no-download local | | PASS | 139 PASS, 0 FAIL |
| api_checks --no-download --public (allowlist) | | PASS | POST /sources 403, /signals 403, tokenless tiktok/auth 403, tokenless tiktok-draft 403, tiktok/status 200, /terms 200, /privacy 200; 147 PASS, 0 FAIL |
| Browser: homepage, no console errors | Playwright, 1440 and 390 | PASS | 11 cards, 0 console/page errors |
| Browser: clip plays (src1, src2, src3) | | PASS | currentTime > 0.3 |
| Browser: Why dashboard per source | | PASS | spectrogram naturalWidth > 0; crowd-box DOM counts src1_m006=1, src2_m002=3, src3_m001=5 |
| Browser: A/B toggle (card and analysis dialog) | | PASS | aria-pressed flips; rank changes 0.892 -> 0.884 |
| Browser: download (one clip, src2_m002_B) | | PASS | 9,265,173 B, `ftyp` box |
| Ownership guard | `smoke_runner` | PASS then REVIEW | Re-baselined once (changes: ground_truth.json src4 key, openapi.json regen, both approved). `openapi.json` changed again afterwards (new submissions/upload endpoints); not re-baselined, awaiting CTO |
| src4 | | SKIP | being ingested; its meta passes after validator fix; no src4 clip checks run |

## Bugs / findings (none blocking)

1. [LOW] Public `GET /api/v1/tiktok/status` exposes the connected account display name (`"matei"`) and the full `last_uploads` list with clip ids and error strings. No secrets or tokens. Owner: api-scoring-agent. Path: `services/api/` tiktok status route plus the proxy allowlist in `apps/web`. Repro: `curl.exe -s https://framedrop.online/api/v1/tiktok/status`. Suggested fix: on the public path return only `configured`, `connected`, `auto_draft` and counts.
2. [LOW] `docs/contracts/openapi.json` was regenerated twice during QA. The ClipOut fields are intact (11 required plus `analysis_url`), so no backward-compat break.
3. [INFO] On this Windows host `urllib` and Python clients that use `localhost` stall about 2 s per request, because `localhost` resolves to IPv6 first and uvicorn listens on IPv4 only. curl is not affected. Browsers and the proxy are not affected either. QA tooling now uses 127.0.0.1.
4. [INFO] My first public run with the default Python-urllib User-Agent got a 403 from the edge on `/api/v1/clips`; the tools now send `qa-smoke/1.0`. Transient 502s on the public site and connection refused on :8000 appeared while another agent restarted the API; the same calls returned 200 afterwards.
5. [INFO] `chat.rate` max can exceed `chat.peak_rate` (src1_m001 32.2 vs 7.6, src2_m001 12.0 vs 3.6) because the series includes the context pad. Not a contract violation, but a UI label such as "peak rate" could mislead.

## Test-side fixes made (tests/ only)

- `deep_check.py`: `signals.json` plan keys are now a subset check, so additive fields such as `visual` pass (src3 false FAIL).
- `quality_check.py`: the "hook looks Romanian" check is skipped for src3, an English/Spanish song, and for non-ro sources.
- `contract_validators.py`: `source_type=local_file` meta may have null `video_id`, `url` and `channel`, per ANALYSIS.md section 4. This was a false FAIL on src4.
- `api_checks.py`: 22 real clips for src1-3 (src4 additive), archived list tolerant (now 12), a `--public` allowlist section, relative URLs resolved, User-Agent set.
- New: `tests/smoke/analysis_check.py`, `tests/e2e/final.spec.ts` and `playwright.config.ts`. Run with `NODE_PATH=apps/web/node_modules` and `node apps/web/node_modules/@playwright/test/cli.js test -c tests/e2e/playwright.config.ts`.

## Demo risks

- TikTok auto-draft is currently paused: `spam_risk_too_many_pending_share` / pending-draft cap reached, 6 failed and 2 queued uploads. Clear the drafts in the TikTok app before demoing the draft button.
- src4 and the submissions endpoints are arriving mid-test. Any change to the API or frontend after this run is untested; rerun `analysis_check.py` and the Playwright spec after the last deploy.
- Public site latency: the hub loads 11 cards, and the first video plays within seconds on this connection, but videos stream through Cloudflare and the tunnel. Expect slow first play on poor venue wifi.
- A restart of the API makes the public site return 502 for a few seconds. Avoid restarting during judging.
- `ground_truth.json` and `openapi.json` are changing. Confirm with CTO before a final guard re-baseline.

---

# v2 final (after src4, submissions, trimmed tiktok/status)

Guard re-baselined twice on CTO approval (openapi.json: submissions/upload endpoints, TikTok queue, schemas 0.2.2).

| Stage | Result | Evidence |
|---|---|---|
| pytest | PASS | 132 passed, 2 skipped |
| smoke_runner --require-api --strict src1/src2/src3/src4 | PASS x4 | 14, 4, 4, 8 clips ffprobe ok; src4 has 6 moments, 4 variants files |
| deep_check src1-4 | PASS | exit 0 (src4 `local_file` meta accepted) |
| quality_check (12 -> 16 manifests, pins and highest honoured) | FAIL (1 finding) | src4_m004_v5/A hook, see bug 1 |
| analysis_check, disk and API, local and public | PASS | 30 files, 15 moments, 329 images each, 0 leaks over 70 paths. A first public run saw 5 transient 502s (see risk) and a rerun was clean |
| api_checks --no-download local | PASS | 139 PASS |
| api_checks --public (30 real clips, allowlist) | PASS | 148 PASS: 403s, `/terms`, `/privacy` 200, `tiktok/status` 200 and now trimmed (only configured, connected, auto_draft, queue counts, paused; no account name, clip ids or errors) |
| Playwright: hub (15 cards), play, Why dashboard src1-4, A/B, one download | PASS | crowd boxes src1_m006=1, src2_m002=3, src3_m001=5, src4_m003=1; download 9,265,173 B `ftyp` |
| Playwright: Upload flow (public) | PASS | non-YouTube blocked client-side with no POST; direct POST non-YouTube -> 422 `invalid_url`; YouTube -> 201 `pending_review`; review queue, upload-go, admin-token, tiktok-draft all absent; Choose file disabled; 0 console errors |
| Guard | PASS | re-baselined |

**Test submission created: `sub_mQNc9X0P9SgV` (status pending_review, URL youtube.com/watch?v=arenz7bRflw). CTO: please reject it.** I did not call approve, upload, tiktok-draft or tiktok/auth.

## Bugs
1. [LOW] src4_m004 hook A is `Fugi, fugi, fugi, fugi, fugi, fugi!`: the same word six times, which breaks the no-repetition rule (and is not caught by the Romanian-stopword check). It comes from `storage/clips/src4/hooks_override.json` and is rendered in `storage/clips/src4/src4_m004/clip_manifest_v5.json` (A) and served as `src4_m004_A`. Owner: ugc-editor-agent. Repro: `python tests\smoke\quality_check.py` and grep FAIL. Suggested fix: a 5-8 word, non-repeating hook (for example "Fugi, ba, fugi dupa Dracea!"), or accept it as a deliberate joke.
2. [INFO] Local API `video_url` and `thumb_url` are absolute `http://localhost:8000/...`; the public proxy serves relative or rewritten URLs correctly (browser checks pass).

## Demo risks (additions)
- A public run with about 220 sequential analysis-image requests got 5 transient 502s once (right after a deploy), then 0 on repeat. Avoid deploys during judging.
- The `src4` clips are 8 of 30; `src4_m004` A hook is odd, as above.
- TikTok queue is paused (cap reached) with 6 failed uploads; the trimmed public status shows `paused:true`, so the UI should not promise a draft.
- Submissions are open to the public (rate limiting not tested). Reject test submission `sub_mQNc9X0P9SgV` before the demo.
