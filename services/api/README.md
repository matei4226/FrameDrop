# services/api (package `app`)

Run (no-Docker dev profile: sqlite + local storage + eager Celery), from `services/api`:

    pip install -r requirements.txt
    $env:CELERY_EAGER="true"                      # optional; STORAGE_BACKEND defaults to local, DATABASE_URL to sqlite
    python -m app.seed                            # demo rows (is_demo=true), idempotent; --reset to rebuild
    uvicorn app.main:app --port 8000              # migrations run at startup
    python -m app.simulate --runs 3               # simulated metrics -> optimizer weight drift

Docker profile: `docker compose up -d` at repo root, copy `.env.example` to `.env` (postgres + minio).
OpenAPI: `python -m app.export_openapi` -> `docs/contracts/openapi.json`.

Routes: GET /health; POST /api/v1/sources; GET /api/v1/sources/{id}; POST /api/v1/sources/{id}/signals;
GET /api/v1/clips (sort_by, tag, source_type, status, limit, cursor); GET /api/v1/clips/{id} (additive);
PATCH /api/v1/clips/{id}/tags; GET /api/v1/clips/{id}/download (?format=json); POST /api/v1/clips/{id}/metrics;
POST /api/v1/optimizer/run (optional body {simulate,step}); GET /api/v1/files/{key} (local storage only).
Errors: `{"error": {"code", "message"}}`. GET /clips without `status` returns only ready+published clips.

Celery: `celery -A app.tasks.celery_app worker -l info`. Chain: ingest -> detect_moments -> render_clips ->
upload_and_register -> score_clips; worker entrypoints called by import-string (stubbed if not importable).

Ordering: with `sort_by` given, clips are ordered only by that key (desc, tie-break id) across real and demo rows.
Without `sort_by`: real clips (is_demo=false) first, then demo, each by rank_score desc. `include_demo=false` (default true)
excludes demo rows.
QA start command (no-Docker profile), from repo root in the venv:
    powershell -File services/api/run_dev.ps1

Pinned manifests: if a clip folder contains `PINNED_MANIFEST.txt` (first line = manifest file name, e.g.
`clip_manifest_v4.json`), the registry uses that manifest instead of the highest `clip_manifest[_vN].json`.
A missing named file logs a warning and falls back to the highest version. Archived clips stay archived.

Additive clip fields: `preview_url` (lightweight preview mp4 or null; found via `preview.json` or `<stem>_preview.mp4`
next to the clip, copied to storage/published, served via /api/v1/files) and `signal_breakdown` (from the moment).
`POST /optimizer/run` accepts `include_demo` (default true) to filter `rank_changes`. `HEAD /clips/{id}/download` does not
count. Admin: `python -m app.reset_demo_stats --yes` (not run automatically; `--include-demo` also wipes demo stats).

## Moment analysis (v0.2, additive)
`GET /api/v1/moments/{moment_id}/analysis` reads `storage/ingest/<src>/analysis/<moment_id>.json` (written by the signal
worker; contract in docs/contracts/ANALYSIS.md) per request, so new files appear with no restart. Relative image paths
(`analysis/...png|jpg`) are rewritten to `/api/v1/files/ingest/<src>/analysis/...`. 404 `moment_not_found` /
`analysis_not_found` otherwise. `GET /api/v1/files/ingest/<src>/analysis/**.(png|jpg|jpeg|webp)` is the only part of
`storage/ingest` that is served (no video/audio/chat/json). Clip items gain optional `analysis_url` (null until the file exists).

## TikTok drafts (v0.2, official Content Posting API only)
Endpoints: `GET /api/v1/tiktok/status` (public, no secrets: `{configured, connected, account, auto_draft, last_uploads[]}`),
`GET /api/v1/tiktok/auth?token=<ADMIN_TOKEN>` (302 to TikTok OAuth v2 with state + PKCE), `GET /api/v1/tiktok/callback`,
`POST /api/v1/clips/{id}/tiktok-draft[?force=true]` (header `X-Admin-Token`; 202, uploads in background to the account's
drafts via `inbox/video/init` FILE_UPLOAD + PUT with Content-Range, then polls `status/fetch`). Without TIKTOK_CLIENT_KEY /
TIKTOK_CLIENT_SECRET everything reports `configured:false` (status) or 503 `tiktok_not_configured` (others).
Tokens: `storage/secrets/tiktok_tokens.json` (folder is self-gitignored; never logged or returned). Refresh is automatic.
Admin token: `ADMIN_TOKEN` env, else generated once into `storage/secrets/admin_token.txt` (startup prints only the path).
Auto mode: `TIKTOK_AUTO_DRAFT=1` queues every newly registered ready (non-demo) clip, once it is configured and connected.
Tests: `cd services/api; python -m pytest tests -q` (isolated temp DB/storage; TikTok HTTP is monkeypatched).

### What you must do (one time)
1. Go to https://developers.tiktok.com, log in, create an app ("Manage apps" -> "Connect an app").
2. In the app, add products **Login Kit** and **Content Posting API**; enable scopes `user.info.basic` and `video.upload`
   (Content Posting API: turn on "Upload to inbox / drafts"; no Direct Post needed).
3. Login Kit -> Web -> Redirect URI: `https://framedrop.online/api/v1/tiktok/callback` (exact match).
4. Add your TikTok account as a Target/Sandbox user while the app is unaudited (drafts to inbox work in sandbox).
5. Copy Client key and Client secret and set before starting the API (repo-root `.env` or the shell):
   `TIKTOK_CLIENT_KEY=...`, `TIKTOK_CLIENT_SECRET=...`, optional `TIKTOK_REDIRECT_URI`, `TIKTOK_AUTO_DRAFT=1`, `ADMIN_TOKEN=...`
   (or read the generated token from `storage/secrets/admin_token.txt`). Restart the API.
6. Open `https://framedrop.online/api/v1/tiktok/auth?token=<ADMIN_TOKEN>` once, log in to TikTok and approve.
   `/api/v1/tiktok/status` then shows `connected:true`. Drafts appear in the TikTok app inbox notification to finish and post.

## Public submissions, uploads, admin gate (v0.2.1, additive except POST /sources)
- **`POST /api/v1/sources` now requires `X-Admin-Token`** (401 otherwise; internal tooling/tests must send the header).
  `POST /sources/{id}/signals` is unchanged.
- `POST /api/v1/submissions` (public) `{url, note?}` -> 201 `{id, status:"pending_review"}`. Only https `youtube.com`,
  `www.`/`m.youtube.com`, `youtu.be` single-video links (watch, youtu.be, live, shorts, embed) are accepted and normalized to
  `https://www.youtube.com/watch?v=<id>`; anything else is 422 `invalid_url`. Limits: 5/hour per client IP
  (`CF-Connecting-IP`, else first `X-Forwarded-For`; stored only as a salted HMAC) and 200/day globally -> 429 `rate_limited`
  with `Retry-After`. The same link submitted twice returns the existing submission (200). **Never starts ingest.**
- `GET /api/v1/submissions/{id}` (public): `{id, status, source_id?, created_at, error?}`; status is one of
  `pending_review|approved|rejected|processing|done|failed` (`failed` is an additive value: the linked source failed).
- Admin (`X-Admin-Token`): `GET /api/v1/submissions[?status=]` (review queue with url/note), `POST /submissions/{id}/approve`
  (runs the same logic as POST /sources, links `source_id`, status `processing`, later `done`), `POST /submissions/{id}/reject`.
- `POST /api/v1/sources/upload` (admin, multipart `file` + optional `title`): `.mp4/.mov/.mkv`, content type must match,
  <= 4 GB, streamed to `storage/raw/uploads/<uuid>.<ext>`, validated with ffprobe (video stream + duration; rejected files are
  deleted), then the local-file chain runs (`signals.ingest.run_ingest_local` -> detect (visual on) -> analyze -> render ->
  register -> score). Returns 201 `SourceOut` with `source_type:"upload"`. `storage/raw` is never served.
- `GET /api/v1/sources/{id}` gains `stages: [{name, status}]` for ingest/detect/analyze/render/register
  (`pending|running|done|failed`), derived from artifacts under storage/ingest + storage/clips and the source status.
- The URL pipeline now also runs the per-moment analysis step (non-fatal). New source ids skip ids that already exist in
  the DB, `storage/ingest`, `storage/clips`, and `SOURCE_ID_RESERVED` (default `src4`, the movie run from the CLI).
- Proxy note for `apps/web`: public = `POST /submissions`, `GET /submissions/{id}`; admin-token only = approve, reject, list, upload, POST /sources.

Example:
    POST /api/v1/submissions  {"url":"https://youtu.be/arenz7bRflw","note":"festival set"}
    -> 201 {"id":"sub_Xk3...","status":"pending_review"}
    POST /api/v1/submissions/sub_Xk3.../approve  (X-Admin-Token)  -> {"id":"sub_Xk3...","status":"processing","source_id":"src5"}

## TikTok upload queue (v0.2.2)
Uploads are DB-backed rows in `tiktok_uploads` (migration 0005: `attempts`, `next_attempt_ts`; plus `app_state` for the pause flag).
`POST /clips/{id}/tiktok-draft` and `TIKTOK_AUTO_DRAFT=1` registration (including CLI processes such as `register_existing`)
only insert `queued` rows. One worker thread inside the API process (started at startup, `TIKTOK_QUEUE_WORKER=0` disables it)
uploads one clip at a time, >= 90 s between init calls:
- `rate_limit_exceeded`: back off 5 min, row stays queued (no attempt counted).
- `spam_risk_too_many_pending_share` (pending-draft cap): the row becomes `paused_pending_cap`, the queue pauses, the oldest
  paused row is retried every 15 min, and the queue resumes automatically after an init succeeds. Fix on the TikTok side by
  publishing or deleting pending drafts in the app.
- any other error: retried once, then `failed` (2 attempts).
After a restart, rows left `uploading` are re-queued. `GET /api/v1/tiktok/status` adds
`queue {queued, paused, uploading, done, failed}`, `paused`, `pause_reason`, `backoff_until` (no secrets; counts cover all rows).
**Public view (v0.2.3):** only `{configured, connected, auto_draft, paused, queue}`. With a valid `X-Admin-Token` header the response
also has `account`, `last_uploads`, `pause_reason`, `backoff_until` (absent, not null, for the public). A wrong token gets the public view.
