
# CLAUDE.md — UGC Clip & Distribution Engine (Backend & Media Pipeline)

## Shell & Environment Execution Rule

Every shell command executed on Windows PowerShell MUST run inside this exact activation wrapper:

```powershell
(Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned) ; (& m:\SyntAxis\.venv\Scripts\Activate.ps1)
```

## Role, Command Hierarchy & Anti-Overwrite Rules

- Primary entry point (cto-lead): The user talks primarily to the CTO / Systems Architect agent. The CTO coordinates work, decomposes tasks, assigns clear file/module ownership, tracks interfaces, and integrates results—without blindly overwriting another agent's completed work.
- Strict Non-Overwriting & Ownership Rule:
  - Never overwrite another agent's work or unrelated files. Before editing an existing file owned by another domain, inspect the current state, propose the exact contract/interface change, or hand the scoped task to the owning agent.
  - Shared contracts (packages/schemas) are additive/versioned first: Do not silently rename or delete fields already consumed by another service or by the teammate's apps/web frontend without updating the shared schema and calling out the change explicitly.
  - Keep changes surgical, modular, and scoped to the assigned task.

## Engineering Principles

- You are building a hackathon UGC Clip & Distribution Engine focused on media/entertainment (past YouTube livestreams first, plus songs, music videos, festival lives, movies, social/chat signals, and crowd/audio cues).
- Do not rewrite mature open-source primitives from scratch: use yt-dlp, FFmpeg, faster-whisper, librosa, PySceneDetect/OpenCV, PostgreSQL/TimescaleDB, Redis, Celery/BullMQ, MinIO/S3, Ollama, embeddings, and LightGBM/XGBoost.
- Write custom logic where differentiation lives: candidate moment selection & NMS, hook generation & tagging, A/B variant framing/subtitles/jump-cuts, scoring & feedback optimization loop, and fast clip distribution APIs.

## Current Scope & Constraints

- Ingestion focus: Past YouTube livestreams via yt-dlp ([https://www.youtube.com/watch?v=arenz7bRflw](https://www.youtube.com/watch?v=arenz7bRflw) and [https://www.youtube.com/watch?v=MSBs8UrKWO8](https://www.youtube.com/watch?v=MSBs8UrKWO8) as primary test fixtures), preserving exact timestamps (t_sec) for live chat (live_chat.json), comments (comments.jsonl), and ASR segments (word_timestamps=True).
- Visual / crowd signal: Explicitly deferred for now (###momentan nu implementa asta semnal vizual/mulțime, doar celelalte doua). Focus on Social/Chat/Comments + Audio/Text signals first.
- Frontend division: My teammate builds the Next.js App Router + TypeScript + Tailwind UI using Newly.app and Claude against our shared API contracts and schemas. Keep API response shapes and schema contracts stable.

## Monorepo Layout & Ownership

Plaintext

```text
platform/

├── docker-compose.yml               # Owned by api-scoring-agent (infra/storage/DB/queue)

├── apps/

│   └── web/                         # Teammate (Newly.app + Claude) - Hub, Sort, Tags, Download

├── services/

│   ├── api/                         # Owned by api-scoring-agent - FastAPI, endpoints, scoring loop

│   └── worker/                      # Split by module:

│       ├── signals/ (or ingest)     # Owned by signal-ingest-agent

│       └── editor/  (or ugc)        # Owned by ugc-editor-agent

├── packages/

│   └── schemas/                     # Shared contracts - changes require explicit coordination

└── storage/                         # Local MinIO mount (dev)
```

## Core Data & API Contracts

- Tables: media_sources, signal_events, moments, ugc_clips, clip_metrics_timeseries, optimizer_weights.
- Key FastAPI routes:
  - POST /api/v1/sources
  - POST /api/v1/sources/{id}/signals
  - GET /api/v1/clips (sort_by=rank_score|hype_score|downloads|created_at, tag, source_type, status)
  - PATCH /api/v1/clips/{id}/tags
  - GET /api/v1/clips/{id}/download
  - POST /api/v1/clips/{id}/metrics
  - POST /api/v1/optimizer/run

## Workflow & Context Hygiene

- Offload heavy command outputs, long ffmpeg/yt-dlp logs, and large test runs via context-mode when available, and use Graphify to inspect cross-service relationships before broad edits.
- Verify changes with concrete commands, sample payloads, or tests rather than assuming success.
