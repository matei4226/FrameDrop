<p align="center">
  <img src="docs/assets/logo.svg" width="72" alt="FrameDrop logo"/>
</p>

<h1 align="center">FRAME<span>DROP</span></h1>

<p align="center">
  <b>The autonomous clip &amp; distribution engine for live media.</b><br/>
  <code>Detect · Cut · Rank · Ship</code><br/>
  <a href="https://framedrop.online"><b>framedrop.online</b></a> · Hackstage 2026
</p>

<p align="center">
  <a href="https://github.com/matei4226/FrameDrop/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/matei4226/FrameDrop/actions/workflows/tests.yml/badge.svg"/></a>
  <img alt="license" src="https://img.shields.io/badge/license-MIT-C8FF2E?style=flat-square&labelColor=000"/>
  <a href="https://framedrop.online"><img alt="live" src="https://img.shields.io/badge/live-framedrop.online-8FD3FF?style=flat-square&labelColor=000"/></a>
</p>

<p align="center">
  <img src="docs/assets/banner.png" alt="FrameDrop cover" width="100%"/>
</p>

<p align="center">
  <img alt="black" src="https://img.shields.io/badge/-%23000000-000000?style=flat-square"/>
  <img alt="acid" src="https://img.shields.io/badge/signal-%23C8FF2E-C8FF2E?style=flat-square&labelColor=000"/>
  <img alt="infrared" src="https://img.shields.io/badge/social-%23FF5B2E-FF5B2E?style=flat-square&labelColor=000"/>
  <img alt="ice" src="https://img.shields.io/badge/audio-%238FD3FF-8FD3FF?style=flat-square&labelColor=000"/>
  <img alt="text" src="https://img.shields.io/badge/text-%23ECEEE6-ECEEE6?style=flat-square&labelColor=000"/>
</p>

---

## 01 · The problem

Live and long-form media hides its most shareable moments inside hours of footage. A single festival day is **10 h 15 min of video and 61,832 chat messages**. Clipping is done by hand, so it is slow, it misses the real audience spikes, and it never learns from what was actually shared.

## 02 · What FrameDrop does

> Live and long-form media hides its most shareable moments in hours of footage. FrameDrop finds them automatically from chat, audio, speech and crowd signals, cuts A/B vertical clips with grounded hooks, explains each cut, ranks them, and sends them to TikTok drafts.

| Step | What happens |
|---|---|
| **Listens** | Live chat, comments, audio, speech and crowd video, all aligned on one `t_sec` timeline |
| **Understands** | Multimodal scoring over rolling windows, then non-max suppression to pick the moments |
| **Cuts** | Two 9:16 variants per moment: **A** `fast_hook` (~18 s) and **B** `story_context` (~32 s), with LLM hooks that must be grounded in the transcript, chat or metadata, plus word-highlight captions |
| **Ships** | A ranked public hub with 1-click MP4 download, a *Why this clip* dashboard, and automatic delivery to **TikTok drafts** |
| **Learns** | Downloads and metrics re-weight the signals (`optimizer_weights`) and re-rank the catalog |

## 03 · Proof: real data, this weekend

<p align="center"><img src="docs/assets/proof.png" alt="Proof slide" width="100%"/></p>

| Metric | Value |
|---|---|
| Chat messages analysed | **61,832** (Beach, Please! Festival 2026, Day 1, 10 h 15 min) |
| Sources | 4: festival livestream, BuzzHouse trailer, INNA *Ruleta* (Global Records), *Buzz House: The Movie* (2024) |
| Clips shipped | **30** real A/B 1080×1920 clips with previews |
| Peak chat spike | **x11.8** vs the 5-minute baseline |
| Crowd detections | **1,621** YOLO11 person boxes |
| Trailer peak | 0:58, inside the viewers' hottest window (1:00–1:30) |
| TikTok drafts | 5 delivered through the official Content Posting API |
| QA | 148/148 public proxy and API checks; LCP 432 ms on framedrop.online |

## 04 · Every clip explains itself

<p align="center"><img src="docs/assets/why.png" alt="Why this clip dashboard" width="100%"/></p>

A tactical **Why** panel per moment: a scrubbable timeline with the A/B trims, the mel spectrogram, 7 frequency bands (sub-bass to brilliance), RMS, BPM and the beat grid, the bass drop, chat rate against the baseline, top messages and timestamped comments, YOLO crowd frames with corner-bracket boxes and motion/density/hype gauges, and a ranked list of plain-language reasons.

## 05 · Architecture

```
 YouTube URL / local film
        │  yt-dlp (VOD + live_chat + comments)        ffmpeg 16 kHz mono
        ▼
 ┌────────────── services/worker/signals ──────────────┐
 │ chat z-score · hype lexicon · boost · comment ts    │
 │ librosa RMS · 7 bands · bass drop · crowd burst     │
 │ faster-whisper word timestamps (GPU)                │
 │ YOLO11 person detection · motion · density          │
 │ rolling windows → peaks → NMS → moments.json        │
 │ analyze → analysis/<moment>.json + spectrogram      │
 └───────────────────────────┬─────────────────────────┘
                             ▼
 ┌────────────── services/worker/editor ───────────────┐
 │ Ollama qwen3.5:9b hooks (JSON schema, grounded)     │
 │ .ass captions (hook banner + active-word highlight) │
 │ FFmpeg 9:16 1080×1920 h264/aac +faststart, previews │
 └───────────────────────────┬─────────────────────────┘
                             ▼
 ┌─────────────────── services/api ────────────────────┐
 │ FastAPI · SQLAlchemy/Alembic · Celery (eager dev)   │
 │ clips, analysis, submissions, uploads, optimizer    │
 │ TikTok OAuth (PKCE) + throttled drafts queue        │
 └───────────────────────────┬─────────────────────────┘
                             ▼
 ┌──────────────────── apps/web ───────────────────────┐
 │ Next.js App Router · allowlisted API proxy          │
 │ GSAP ScrollTrigger + Lenis hero · Motion UI         │
 │ Hub · Why dashboard · Upload · admin mode           │
 └───────────────────────────┬─────────────────────────┘
                             ▼
            Cloudflare Tunnel → https://framedrop.online
```

### Repository layout

| Path | Owner agent | Contents |
|---|---|---|
| `apps/web/` | frontend-spatial-agent | Next.js 15 + TypeScript + Tailwind v4 site, proxy route handlers, Playwright e2e |
| `services/api/` | api-scoring-agent | FastAPI app, models, migrations, scorer and optimizer, TikTok, uploads, submissions |
| `services/worker/signals/` | signal-ingest-agent | Ingest, signals, ASR, crowd vision, detection, NMS, analysis |
| `services/worker/editor/` | ugc-editor-agent | Variants (Ollama), grounding filter, ASS subtitles, render, previews |
| `packages/schemas/` | api-scoring-agent | `syntaxis_schemas`: pydantic v2 contracts plus exported JSON Schema |
| `tests/` | qa-smoke-agent | Contract validators, smoke runner, deep, quality and analysis checks, API and e2e checks |
| `docs/contracts/` | cto-lead | Pipeline and analysis contracts, OpenAPI, ground truth, frontend handoff |
| `docs/pitch/` | cto-lead | Pitch deck, demo-video build script, QR code |
| `.claude/` | cto-lead | `CLAUDE.md` and the agent definitions for the multi-agent team |
| `docker-compose.yml` | api-scoring-agent | PostgreSQL/TimescaleDB, Redis, MinIO production profile |

### Key API routes

| Method | Route | Access |
|---|---|---|
| GET | `/api/v1/clips?sort_by=rank_score\|hype_score\|downloads\|created_at&tag=&source_type=&status=&include_demo=` | public |
| GET | `/api/v1/clips/{id}/download` | public, counts the download |
| PATCH | `/api/v1/clips/{id}/tags` | public, demo |
| POST | `/api/v1/clips/{id}/metrics` · `/api/v1/optimizer/run` | public, demo |
| GET | `/api/v1/moments/{id}/analysis` | public |
| POST | `/api/v1/submissions` | public, YouTube links only, rate-limited, queued for review |
| POST | `/api/v1/sources` · `/api/v1/sources/upload` · `/submissions/{id}/approve` | admin token |
| GET | `/api/v1/tiktok/status` · POST `/api/v1/clips/{id}/tiktok-draft` | public, trimmed · admin |

The full spec is in [`docs/contracts/openapi.json`](docs/contracts/openapi.json). The contracts are in [`PIPELINE.md`](docs/contracts/PIPELINE.md) and [`ANALYSIS.md`](docs/contracts/ANALYSIS.md).

## 06 · Run it locally

Requirements: Windows with PowerShell, Python 3.13 venv, Node 20+, FFmpeg, Ollama (`qwen3.5:9b`), and an NVIDIA GPU (optional; it is used for Whisper).

```powershell
(Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned) ; (& m:\SyntAxis\.venv\Scripts\Activate.ps1)
pip install -r services/api/requirements.txt -r services/worker/signals/requirements.txt -r services/worker/editor/requirements.txt
pip install -e packages/schemas
cd apps/web; npm install; npm run build; cd ../..
copy .env.example .env        # add TIKTOK_CLIENT_KEY / SECRET to enable drafts
.\start.ps1                   # API :8000 + site :3000   (-Public adds the Cloudflare tunnel, -Stop stops everything)
```

Pipeline by hand:

```powershell
cd services/worker
python -m signals run --source src5 --url https://www.youtube.com/watch?v=<id> --visual --analyze
python -m editor --moment ../../storage/ingest/src5/moments.json --moment-id src5_m001 `
  --transcript ../../storage/ingest/src5/transcript.json --chat ../../storage/ingest/src5/chat_slice_src5_m001.json `
  --video ../../storage/ingest/src5/video.mp4 --out ../../storage/clips/src5/src5_m001 --previews
cd ../api; python -m app.register_existing src5
```

Tests: `python -m pytest tests -q` · `python tests/smoke/smoke_runner.py --source src1 --require-api` · `cd apps/web; npx playwright test`.

## 07 · Design system

| Token | Hex | Meaning |
|---|---|---|
| Void | `#000000` | background |
| Acid | `#C8FF2E` | the peak, primary action, selected moment |
| Infrared | `#FF5B2E` | social heat: chat rate, drops |
| Ice | `#8FD3FF` | audio: bass, spectrum, glass rim light |
| Text / Muted | `#ECEEE6` / `#8E948A` | typography |

Big Shoulders (display), Geist (body) and Martian Mono (data) on the site; Bahnschrift, Segoe UI and Consolas in the deck. The visual language is liquid glass (SVG displacement refraction), grain, scanlines, a magnetic cursor and decode-in hooks.

## 08 · Tools we used

| Area | Tools |
|---|---|
| AI coding & agents | **Claude Code** (Opus, Sonnet, Haiku; a CTO agent plus 5 specialist sub-agents), **ChatGPT**, **Gemini**, Newly.app |
| Generative media | **Higgsfield** CLI (storyboard for B-roll), **Ollama** with Qwen 3.5 9B / Qwen 2.5 3B |
| Media & ML | yt-dlp, FFmpeg/ffprobe, faster-whisper (small, large-v3-turbo), librosa, Ultralytics **YOLO11**, NumPy, SciPy, PyTorch, CTranslate2 |
| Backend | Python 3.13, **FastAPI**, Uvicorn, Pydantic v2, SQLAlchemy 2, Alembic, Celery, Redis, httpx |
| Data & infra | SQLite (dev), **Docker Compose** profile with PostgreSQL/TimescaleDB, Redis and MinIO, local storage adapter |
| Frontend | **Next.js** 15 (App Router), React, TypeScript, Tailwind CSS v4, **GSAP** + ScrollTrigger, Lenis, Motion |
| Distribution | **TikTok** Content Posting API (Login Kit, drafts), **Cloudflare** DNS and Tunnel, GoDaddy domain |
| QA | Playwright, pytest, jsonschema, custom contract, smoke and ownership-guard tools |
| Pitch | PptxGenJS, react-icons, sharp, qrcode, FFmpeg/ASS motion titles |

## 09 · How we used AI

FrameDrop was built in 48 hours by **one human product owner leading a team of Claude Code agents**, organised like a real engineering team:

| Agent | Role | Owns |
|---|---|---|
| **cto-lead** | CTO / systems architect, and the only agent the human talks to. Breaks goals into non-overlapping tasks, writes the contracts, delegates, reconciles, reports | `docs/contracts/` |
| **signal-ingest-agent** | Ingest, signals, ASR, crowd vision, detection and NMS, analysis | `services/worker/signals/` |
| **ugc-editor-agent** | Grounded LLM hooks, subtitles, 9:16 render, previews | `services/worker/editor/` |
| **api-scoring-agent** | API, schemas, storage, optimizer, TikTok, uploads | `services/api/`, `packages/schemas/` |
| **frontend-spatial-agent** | Next.js spatial UI, Playwright e2e, Cloudflare deploy | `apps/web/` |
| **qa-smoke-agent** | Independent validators, smoke, regression and edge cases, ownership guard | `tests/` |

How it worked:
- **Contracts first.** The CTO agent froze JSON contracts and golden samples before any code, so the agents built in parallel against the same shapes ([`PIPELINE.md`](docs/contracts/PIPELINE.md), [`ANALYSIS.md`](docs/contracts/ANALYSIS.md)).
- **Strict ownership, no overwrites.** Every agent writes only to its own paths, and cross-boundary changes go through the CTO agent. Shared schemas change only by additive versions. The QA agent's ownership guard hashes the guarded files to catch unexpected changes.
- **Evidence over claims.** Every handoff came with commands, sample payloads and test results. The QA agent validated independently, without importing the code it checked.
- **AI inside the product.** A local Qwen model (Ollama) writes hooks that a filter forces to be grounded in the transcript, chat or metadata, so they cannot invent facts. Whisper and YOLO feed the signals.
- **Other tools.** ChatGPT and Gemini for ideation, Higgsfield for the B-roll storyboard, Newly.app for frontend prototyping. The agent definitions live in [`.claude/agents/`](.claude/agents).

## 10 · Roadmap

- **Shipped:** multimodal peaks · A/B 9:16 · Why panel · YOLO crowd vision · TikTok drafts · public upload
- **Next:** real-time clipping while the stream is live · direct publish to TikTok, Reels and Shorts
- **Then:** a ranker learned from real engagement · creator and label dashboards · multi-language hooks

---

<p align="center"><sub>Built in 48 hours at Hackstage 2026 · media in <code>storage/</code> is excluded from the repo · <a href="https://framedrop.online">framedrop.online</a></sub></p>
