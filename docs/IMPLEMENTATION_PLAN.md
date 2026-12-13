# SyntAxis UGC Clip & Distribution Engine - Implementation Plan

Owner: `cto-lead`. Audience: the agent team (`signal-ingest-agent`, `ugc-editor-agent`, `api-scoring-agent`, `qa-smoke-agent`) and the human teammate building `apps/web`.
Status: v1, 2026-12-12 (hackathon runs 12-13 Dec 2026). Rules of engagement live in `.claude/CLAUDE.md`; this document is the "what and in which order".

---

## 1. Goal and scope

**Product:** a web platform that finds key moments in media, auto-cuts them into 9:16 UGC clips with a hook, ranks them, and lets the public filter, sort and download them for viral distribution.

**Current scope (hard limits):**
- Source type: **past YouTube livestreams only**, ingested with `yt-dlp`. Fixtures:
  - `https://www.youtube.com/watch?v=arenz7bRflw`
  - `https://www.youtube.com/watch?v=MSBs8UrKWO8`
- Signals: **social (live chat + comments)** and **audio/text (librosa + faster-whisper)**.
- **Deferred (do not build):** visual / crowd-motion signal, scene detection, subject tracking, other source types (songs, films, festival feeds), BullMQ, Prometheus/Grafana.
- Everything carries a timestamp (`t_sec`, float, seconds on the VOD timeline). Chat/comments/ASR must be aligned to the exact moment they refer to.

**Principle:** use mature OSS (yt-dlp, ffmpeg, faster-whisper, librosa, Ollama, Postgres/Timescale, Redis, MinIO). Custom code only for: moment selection + NMS, hook/tag generation, variant framing/subtitles, scoring + optimizer loop, distribution API.

---

## 2. Environment findings (checked 2026-12-12) and consequences

| Finding | Consequence / decision |
|---|---|
| Python 3.13 venv at `m:\SyntAxis\.venv`; only `numpy`, `pydantic` installed | Step 0 installs the rest. If a wheel is missing for 3.13 (e.g. `ctranslate2`, `librosa` deps), report to CTO; fallback is a second venv on 3.12 (CTO decides). |
| `ffmpeg`, `ffprobe`, `yt-dlp`, `node` **not on PATH** | `yt-dlp` via `pip install yt-dlp` in the venv. `ffmpeg`: install a static build (winget or download) and put its `bin` on PATH or set `FFMPEG_BIN`/`FFPROBE_BIN`; the code must read these env vars. |
| `docker` **not found** | Docker Desktop may not be installed. Plan A: install it. **Plan B (no-Docker dev profile):** Postgres via SQLite/`DATABASE_URL` switch, Celery with in-process/eager mode or `fakeredis`, MinIO replaced by a local-filesystem storage adapter. `api-scoring-agent` must keep a storage interface so both work. This keeps us unblocked. |
| GPU: RTX 3050 Ti **4 GB VRAM** | `qwen2.5:14b` is **not viable**. Ollama has `qwen2.5:3b` (fits) and `qwen3.5:9b` (partial offload, slow). **Default `OLLAMA_MODEL=qwen2.5:3b`**, configurable; use `qwen3.5:9b` only for final candidates if time allows. Whisper: `small` or `medium` with `int8_float16` on GPU, CPU `int8` fallback; never `large-v3`. |
| Ollama installed, 3 models present | Use structured output (`format` = JSON schema) and validate with pydantic; template fallback if invalid. |

**Open input I may need from the human (only if Plan A is required):** installing Docker Desktop usually needs admin rights/reboot. Not blocking: Plan B exists.

---

## 3. Architecture (end to end)

```
yt-dlp (VOD + live_chat + comments)
   -> normalize to common timeline (t_sec)             [signal-ingest-agent]
   -> signals: chat / comments / audio / ASR
   -> per-second buckets -> rolling window -> peaks -> NMS -> moments
   -> moments.json + transcript.json + chat_slice.json
   -> LLM variants (A fast_hook, B story_context) + tags  [ugc-editor-agent]
   -> .ass subtitles -> ffmpeg 9:16 render -> thumbnail
   -> clip_manifest.json
   -> upload to MinIO/local storage, register ugc_clips,   [api-scoring-agent]
      initial rank_score, expose REST API
   -> web hub (filter/sort/tags/download)                  [teammate, apps/web]
   -> metrics/downloads -> optimizer_weights -> re-rank     [api-scoring-agent]
```

### Repository layout and ownership (root = `m:\Hackstage`)

```
docker-compose.yml          api-scoring-agent
apps/web/                   teammate (never edited by agents)
services/api/               api-scoring-agent
services/worker/signals/    signal-ingest-agent
services/worker/editor/     ugc-editor-agent
packages/schemas/           contracts; changes applied by api-scoring-agent after CTO approval
storage/ingest|clips|qa/    ingest -> signal-ingest-agent, clips -> ugc-editor-agent, qa -> qa-smoke-agent
tests/                      qa-smoke-agent
docs/contracts/             cto-lead
docs/qa/                    qa-smoke-agent
```

Folders created. `.gitkeep` placeholders only; no source files exist yet.

---

## 4. Contracts (frozen at Gate 0; additive-only afterwards)

All times are seconds (float) on the **source VOD timeline** unless marked `clip_local`. Full JSON Schemas go in `packages/schemas/` (pydantic models are the source of truth, exported to JSON Schema and TS types for the web teammate).

### 4.1 Ingest artifacts - `storage/ingest/<source_id>/`
| File | Content |
|---|---|
| `meta.json` | `{source_id, video_id, url, title, channel, duration_sec, uploaded_at, chapters[]}` |
| `video.mp4` | capped at 720p to save time/disk |
| `audio_16k.wav` | mono, 16 kHz |
| `live_chat.json` | raw yt-dlp output |
| `chat.jsonl` | normalized: `{t_sec, text, author, is_superchat, amount, badges[]}` |
| `comments.jsonl` | normalized: `{comment_id, text, author, like_count, parent, ts_refs:[t_sec...]}` (`ts_refs` from the timestamp regex; empty list = global context) |
| `transcript.json` | `{segments:[{start,end,text,words:[{word,start,end,prob}]}]}` |
| `signals.parquet` or `signals.json` | per-second buckets: `t_sec, chat_z, hype, questions, boost, rms_z, bass, crowd, asr_density, key_line, social_score, audio_text_score, score` |
| `moments.json` | list of moments (below) |
| `chat_slice_<moment_id>.json` | top 15-30 messages around `peak_sec` |

### 4.2 Moment
```json
{
  "moment_id": "src1_m007", "source_id": "src1",
  "start_sec": 4410.0, "end_sec": 4452.0, "peak_sec": 4425.5,
  "hype_score": 0.87,
  "signal_breakdown": {"chat_z": 0.0, "hype": 0.0, "boost": 0.0, "audio_rms_z": 0.0,
                       "bass_score": 0.0, "crowd_burst": 0.0, "asr_hit": 0.0, "comment_ts_refs": 0},
  "context_summary": "Chat spike + bass drop at 01:13:45; messages about the drop.",
  "tags": []
}
```
NMS is applied; moments are non-overlapping (IoU <= 0.4). Boundaries snap to Whisper word/phrase edges.

### 4.3 Variants - `storage/clips/<source_id>/<moment_id>/variants.json`
```json
{
  "moment_id": "src1_m007", "model": "qwen2.5:3b", "fallback": false,
  "variants": [
    {"variant_code": "A", "style": "fast_hook", "hook_text": "5-8 words",
     "trim_start_sec": 4423.5, "trim_end_sec": 4441.5, "start_on_peak": true},
    {"variant_code": "B", "style": "story_context", "hook_text": "...",
     "trim_start_sec": 4417.5, "trim_end_sec": 4451.5, "start_on_peak": false}
  ],
  "tags": {"category": "drop", "emotion": "hype", "entities": ["artist", "track_or_scene", "event_name"]}
}
```
Allowed `category`: `drop, crowd_roar, punchline, backstage_moment, plot_twist, chorus_peak`. Allowed `emotion`: `hype, shock, funny, intense, wholesome`. Trims must stay inside `[start_sec, end_sec]` extended by at most 10 s, must contain `peak_sec`, and A = 15-22 s, B = 25-40 s.

### 4.4 Clip manifest - `clip_manifest.json`
`{moment_id, clips:[{variant_code, hook_text, caption_text, mp4, ass, thumb, duration_sec, width:1080, height:1920, tags}]}`

### 4.5 API (stable routes; response shapes versioned under `/api/v1`)
- `POST /api/v1/sources` - register source (URL or already-ingested id), start analysis job; returns `{id, status}`.
- `POST /api/v1/sources/{id}/signals` - batch of timestamped signals (`signal_type`, `timestamp_sec`, `intensity`, `payload`).
- `GET /api/v1/clips?sort_by=rank_score|hype_score|downloads|created_at&tag=&source_type=&status=&limit=&cursor=` - list; each item includes `id, moment_id, variant_code, hook_text, tags, status, rank_score, hype_score, thumb_url, video_url, download_count, source{title,...}`.
- `PATCH /api/v1/clips/{id}/tags` - add/replace tags and/or status.
- `GET /api/v1/clips/{id}/download` - increments `download_count`, logs event, streams/redirects (signed URL) the MP4.
- `POST /api/v1/clips/{id}/metrics` - `{views, avg_watch_pct, shares, likes, comments, downloads}`; appends to the timeseries.
- `POST /api/v1/optimizer/run` - re-rank cycle; returns updated weights and rank changes.
- Plus `GET /health` and `GET /api/v1/sources/{id}` (job status) as additive routes. OpenAPI is exported to `docs/contracts/openapi.json` for the web teammate.

### 4.6 DB tables
`media_sources`, `signal_events` (Timescale hypertable on `timestamp_sec`/ingest time, or plain table with index), `moments`, `ugc_clips`, `clip_metrics_timeseries` (hypertable), `optimizer_weights`, plus `download_events` (additive, for the loop). Alembic migrations, additive only.

---

## 5. Technical design per module

### 5.1 Ingest (signal-ingest-agent)
1. **Probe first:** `yt-dlp --dump-json --skip-download` for both URLs -> duration, availability, whether a `live_chat` subtitle exists. Record in `docs/contracts/fixtures.md`. If chat replay is unavailable for a video, continue with comments + audio + ASR and flag it (the score weights renormalize).
2. Download (cached, idempotent, never re-download if files exist):
   - video: `-f "bv*[height<=720]+ba/b[height<=720]" --merge-output-format mp4`
   - chat: `--write-subs --sub-langs live_chat --skip-download`
   - comments: `--write-comments --skip-download` -> read `.info.json` -> write `comments.jsonl`.
3. `ffmpeg -i video.mp4 -vn -ac 1 -ar 16000 audio_16k.wav`.
4. **Chat parsing:** each line is a JSON object; read `replayChatItemAction.videoOffsetTimeMsec` (fallback `offsetTimeMsec`); `t_sec = msec / 1000.0`; handle negative offsets (pre-stream) by clamping/dropping; extract text runs, author, super-chat amount, badges (member/moderator), pinned items.
5. **Comments:** regex `\b(?:(\d{1,2}):)?(\d{1,2}):([0-5]\d)\b` -> `t_sec`; keep untimed comments as global context (used for `context_summary` and entity extraction, not for bucket scores).
6. **Chat velocity:** msgs/sec per bucket (dt = 1 s), rolling median over 120-300 s, `chat_z = (rate - median) / (MAD*1.4826 + eps)`, clipped and scaled to [0,1]; epsilon protects dead chats.
7. **Hype:** per message: uppercase ratio, `!`/`?` counts, letter elongation (`(.)\1{2,}`), emoji and RO/EN hype lexicon; aggregated per bucket; boost multiplier for super-chats/members/pinned. Optional LLM classification (hype/question/reaction/quote) only on top peak windows.
8. **Audio:** `librosa.feature.rms` (hop 0.25-0.5 s) -> dBFS and z-score; low-band energy 20-150 Hz via STFT band sum (bass/drop); crowd burst = high spectral flatness + HF energy sustained > ~1.5 s. Compute chunked so long VODs do not blow RAM.
9. **ASR:** `faster-whisper` `word_timestamps=True`, VAD filter on, chunked/resumable, cached to `transcript.json`. `key_line` = high word density + exclamations + overlap with chat spike. Chorus detection (MFCC/chroma self-similarity) is a **stretch goal**.
10. **Aggregation:** common 1 s grid; `social_score` and `audio_text_score` in [0,1]; `score(t) = w_social*S_social + w_audio_text*S_audio_text` smoothed over a 15-25 s window (stride 2-5 s). Weights loaded from config and (later) `optimizer_weights`; defaults 0.5 / 0.5. If a signal is missing, renormalize.
11. **Extraction:** local maxima above an adaptive threshold (e.g. top percentile and > mean + k*std), `peak_sec = argmax`, expand `[peak-pre_pad, peak+post_pad]`, snap to nearest Whisper phrase boundary, NMS on temporal IoU > 0.4 (keep higher score), cap candidates per source (e.g. top 20), min gap between peaks.
12. `context_summary`: deterministic (top messages + ASR snippet + signal names); optional LLM refinement on final candidates only.

Performance: process in stages with caching, run ASR only on windows around candidates for the first pass if full-VOD ASR is too slow (decision after measuring real-time factor on the fixtures).

### 5.2 Editor (ugc-editor-agent)
1. Ollama call with strict JSON schema; inputs = moment, top 15-30 chat messages near peak, transcript slice, VOD metadata. Temperature low; retry once; then deterministic fallback (`fallback: true`).
2. Hook rules: 5-8 words, readable in < 1.5 s, no "look what happened" cliches; A direct/curiosity/reaction, B contrast/stakes/context.
3. `.ass` generation: 1080x1920, two layers: hook banner (top-middle safe zone, strong in the first 2.5-4 s, discreet afterwards) and word-highlight captions (center-lower, 2-4 word groups, active word highlighted) from word timestamps converted to **clip-local** time. Only emit words inside the trim window; escape ASS control characters; handle no-speech clips (hook only).
4. Framing: center-crop `crop=ih*9/16:ih` + `scale=1080:1920` as the baseline. Optional x-offset from a config rule. Motion tracking is out of scope.
5. Jump-cuts (optional, after baseline works): remove dead pauses using the speech/energy mask, 2-4 sub-segments, never cut across `peak_sec`.
6. Render one pass per variant: `-ss/-to`, crop+scale, `ass=...`, `-c:v libx264 -crf 20 -preset fast -r 30 -c:a aac -b:a 192k -ar 48000 -movflags +faststart`. Thumbnail: `-ss <peak or hook frame> -frames:v 1`.
7. Output only to `storage/clips/<source_id>/<moment_id>/`; never overwrite an existing render (use `_v2` suffix unless re-run is explicit). Render queue limited to 1-2 concurrent ffmpeg processes.

### 5.3 API, storage, scoring (api-scoring-agent)
1. Infra: `docker-compose.yml` with Postgres+TimescaleDB, Redis, MinIO (+ bucket init); `.env.example`; health checks. Plan B dev profile (see section 2) behind env switches.
2. Pydantic models and JSON Schema in `packages/schemas`; Alembic migrations; repository layer.
3. FastAPI app with CORS enabled for the web teammate; consistent error shape `{error: {code, message}}`; pagination cursor; OpenAPI export.
4. Celery tasks: `ingest_source -> detect_moments -> generate_variants -> render_clips -> upload_and_register -> score_clips`; idempotent, retryable, status written to `media_sources.status` and `ugc_clips.status` (`queued, processing, ready, published, archived`). The tasks call worker entrypoints; they do not contain worker logic.
5. Storage adapter interface (`put_file`, `get_url`) with MinIO and local-FS implementations; presigned URLs for download.
6. **Initial scorer:** `rank_score = sum(weight_k * feature_k)` with features such as `comment_velocity, crowd_energy, audio_peak, hype_score, hook_type, duration_fit, has_speech`, weights in `optimizer_weights` (seeded defaults). LightGBM/XGBoost is **stretch** only.
7. **Optimizer loop:** `POST /optimizer/run` reads `clip_metrics_timeseries` + `download_events`, computes a target per clip (e.g. normalized downloads, shares, watch pct), updates weights with a bounded, regularized step (e.g. ridge regression or EMA gradient step, weights clipped, normalized), writes a new version of weights, re-ranks all clips. Provide a **simulated-metrics endpoint/script** so the loop can be demonstrated without real traffic.

### 5.4 Web (teammate, `apps/web`)
Consumes `/api/v1/*` and the exported OpenAPI/TS types. Pages: hub grid (thumbnail, hook, tags, scores), filter/sort bar, 9:16 preview player, Download button (1-click), optimizer panel. We provide: stable shapes, CORS, seeded demo data early (Gate 2) so the UI is never blocked on the pipeline.

---

## 6. Phased plan (hackathon timeline), owners, gates

Estimates assume 2 days; Gate times are targets. Tasks inside a phase marked `||` run in parallel because they touch disjoint paths.

### Phase 0 - Foundations (CTO + all) - Gate 0
- [x] Agents defined, folder structure created, this plan written.
- [ ] CTO writes `docs/contracts/` (pipeline contract, JSON examples, naming, env vars, config defaults) and the golden sample payloads.
- [ ] `api-scoring-agent`: `packages/schemas` v0.1 (pydantic) matching section 4; `.env.example`.
- [ ] Environment fixes: `pip install` of pinned deps into the venv (requirements files per service), ffmpeg on PATH, yt-dlp present, Docker or Plan B.
- **Gate 0 exit:** contracts reviewed by CTO; `python -c "import yt_dlp, faster_whisper, librosa"` works; `ffmpeg -version` works.

### Phase 1 - Vertical slice on one fixture (parallel) - Gate 1
`||` **signal-ingest-agent:** probe both URLs, download fixture 1 (and a short excerpt for tests), parse chat/comments, audio WAV, ASR, buckets, first moments.json.
`||` **api-scoring-agent:** compose/Plan B, DB models + migrations, `POST/GET sources`, `GET clips` with seeded demo rows, storage adapter, OpenAPI export.
`||` **ugc-editor-agent:** against a **hand-written sample moment + sample transcript** (golden files from the CTO), produce variants (Ollama + fallback), `.ass`, render one 9:16 clip + thumbnail. Does not wait for ingest.
`||` **qa-smoke-agent:** schema validators, fixtures, `tests/` skeleton, `ffprobe` checks, smoke script outline.
- **Gate 1 exit:** one real moments.json from a real VOD; one rendered 1080x1920 clip with burned captions; `GET /api/v1/clips` returns seeded rows; QA report #1.

### Phase 2 - Integration - Gate 2
- Celery chain wired; ingest -> detect -> variants -> render -> upload -> register -> list works end to end on fixture 1.
- `PATCH tags`, `download` (count + stream), `metrics`, `optimizer/run` implemented and demonstrated with simulated metrics.
- Hand `apps/web` the OpenAPI + seeded/real data; resolve any shape feedback through CTO (additive only).
- **Gate 2 exit:** QA end-to-end smoke passes on fixture 1; web teammate can list, sort, filter, download.

### Phase 3 - Second fixture, quality, edge cases - Gate 3
- Run fixture 2; tune thresholds, pre/post padding, hook quality, caption timing; jump-cuts if time.
- QA edge cases: empty chat, no comments, silent/music-heavy audio, long VOD (memory/time), invalid timestamps, yt-dlp failure/rate limit, missing ffmpeg, Ollama down/invalid JSON (fallback), re-run idempotency, no-overwrite checks, ASS escaping.
- **Gate 3 exit:** both fixtures run without manual intervention; documented known limits.

### Phase 4 - Demo hardening (all, CTO leads)
- Pre-generate the demo catalog (cache all heavy outputs), demo script, one-command startup (`docs/RUNBOOK.md`), recorded fallback video, short architecture slide, final QA pass.
- Freeze contracts 2 h before demo; only bug fixes after.

### Stretch (only if all gates pass early)
Chorus/refrain detection via self-similarity; LLM emotion classification on peaks; LightGBM scorer; jump-cuts; motion-aware crop; chapters-based tags; Prometheus/Grafana.

---

## 7. Team protocol

1. **One owner per file.** CTO checks the ownership table before delegating; overlapping tasks are serialized.
2. **Handoffs are files + a short message** (paths, counts, sample). No agent reads another agent's in-progress state; they read published artifacts.
3. **Contract change flow:** proposal (old -> new, consumers) -> CTO approval -> `api-scoring-agent` applies -> QA validates -> CTO tells the user/teammate. Additive only.
4. **Branching on conflict:** if two agents need the same module, the CTO splits the task or sequences it.
5. **Context hygiene:** every shell command goes through the activation wrapper from `CLAUDE.md`; long logs to files / `context-mode`; Graphify before broad edits.
6. **Definition of done per task:** command run, output shown (counts/sample payload), QA validator passes.
7. **Reporting to the user:** the CTO posts a status after each gate: done, in progress, blockers, decisions needed, and anything touching `apps/web`.

---

## 8. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Live chat replay unavailable / disabled on a fixture | No social signal | Probe first (Phase 1 day 1); fall back to comments timestamps + audio/ASR; renormalize weights; choose a substitute VOD with chat only with user approval |
| Comments rarely contain timestamps | Weak comment signal | Treat as bonus; chat is the primary social signal |
| VOD very long (hours) | ASR/audio too slow | Chunked, cached, resumable processing; measure RTF; ASR only around chat/audio candidates if needed; 720p cap |
| 4 GB VRAM | Whisper/Ollama OOM | `small/medium` int8, `qwen2.5:3b`, never run Whisper and Ollama simultaneously; CPU fallback |
| ffmpeg/Docker missing | Blocked infra | Step 0 install; Plan B no-Docker profile |
| yt-dlp breakage/rate limit | Ingest fails | Pin version, `-U` allowed once, cached downloads; keep a short pre-downloaded excerpt for demo/tests |
| LLM invalid JSON/slow | Editor stalls | Schema-constrained output, one retry, deterministic fallback, small model |
| Hook quality poor | Weak demo | Fixed prompt rules, few-shot examples, QA review of hooks, manual override via `PATCH` |
| Contract drift breaks the web UI | Frontend rework | Additive-only rule, OpenAPI export, QA compat check |
| Python 3.13 wheel gaps | Install failures | Detect in Step 0; fallback 3.12 venv decided by CTO |
| Copyright / terms of the downloaded VODs | Legal/ethical | Hackathon-internal use of the two given fixtures; no public redistribution of source media; mention in the demo that clips are test artifacts |
| Time overrun | No end-to-end | Vertical slice first; stretch items gated; demo catalog pre-generated |

---

## 9. Definition of done (demo-ready)

- Both fixtures ingested with timestamp-aligned chat/comments/ASR; `moments.json` produced with NMS applied.
- For top moments: A and B 1080x1920 H.264/AAC `+faststart` MP4s with hook banner, word-highlight captions and thumbnails.
- API serves, sorts, filters, tags and downloads clips; download count and events recorded.
- Optimizer demonstrably changes `optimizer_weights` and the ranking from (simulated) metrics.
- Web teammate's UI works against the API without special-casing.
- QA report shows all smoke and edge-case checks, with known limits documented.
- One-command run documented; no secrets committed.

---

## 10. Decisions taken by the CTO (can be overridden by the user)

1. Default Ollama model `qwen2.5:3b` instead of `qwen2.5:14b` (hardware).
2. Source/clip IDs: `src<N>`, `src<N>_m<NNN>`; clip id = `<moment_id>_<variant_code>`.
3. Video capped at 720p; clips rendered at 30 fps.
4. Pydantic is the contract source of truth; JSON Schema + TS types exported for the web teammate.
5. A no-Docker dev profile (Plan B) is supported so infra setup can never block the pipeline.
6. Stretch items (LightGBM, chorus detection, jump-cuts, tracking) only after Gate 3.

## 11. Immediate next actions (CTO queue)

1. Write `docs/contracts/` golden samples and `docs/contracts/fixtures.md` skeleton.
2. Delegate Phase 0/1 tasks in parallel: environment + schemas (`api-scoring-agent`), fixture probe + ingest (`signal-ingest-agent`), editor on golden sample (`ugc-editor-agent`), validators (`qa-smoke-agent`).
3. Report Gate 0 status to the user.
