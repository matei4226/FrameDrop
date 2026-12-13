# Fixture probe results (signal-ingest-agent, 2026-12-12)

Probed with `yt-dlp --dump-json --skip-download` (yt-dlp 2026.12.06). Source ids: `src1`, `src2`.

| | src1 | src2 |
|---|---|---|
| URL | https://www.youtube.com/watch?v=arenz7bRflw | https://www.youtube.com/watch?v=MSBs8UrKWO8 |
| Title | LIVE: BEACH, PLEASE! FESTIVAL 2026 - DAY 1 | BUZZ HOUSE: THE MOVIE - Official Trailer |
| Channel | BEACH, PLEASE! Festival | Selly |
| Kind | past livestream (`live_status=was_live`) | regular upload, NOT a livestream (`not_live`) |
| Duration | 36904 s (10 h 15 min) | 164 s (2 min 44 s) |
| Language (metadata) | ro | ro |
| `live_chat` subtitle listed | yes | yes (premiere chat replay) |
| Chat messages parsed | see "Measured" below | 478 (t_sec 0.0 - 175.2, 0 super-chats), 661 KiB raw |
| `comment_count` (metadata) | 134 | 1500 |
| Max height available | 1080 (capped to 720 on download) | 1608 (capped to 720) |
| Chapters | 0 | 0 |
| Views | 651134 | 1591523 |

Processing decisions (CTO): src1 uses `ASR_MODE=candidates` (ASR only on windows around the top ~40 non-ASR score peaks, +-30 s margin on the moment padding); src2 uses full ASR. src2 is a trailer/premiere, not a livestream: its chat is premiere chat and timings are 0-175 s only.

Consequences
- src1 is very long (10 h): video download is multi-GB; full-VOD ASR cost is dominated by Whisper real-time factor (see `services/worker/signals/README.md` for ASR modes `ASR_MODE=full|candidates`).
- src2 is a 2.7 min trailer, not a stream: its "chat" is the premiere chat (t_sec 0-175). A 164 s source yields at most 1-3 moments; it is a good smoke/edge-case fixture, not a quality fixture.
- src1 has only 134 comments, so timestamp refs will be sparse (bonus signal only).
- Languages are Romanian; Whisper language is auto-detected once per source and cached (override with `WHISPER_LANGUAGE`).

## src3 (added 2026-12-13, signal-ingest-agent)

Probed with `python -m signals ingest --source src3 --url <url> --probe` (yt-dlp `--dump-json --skip-download`).

| | src3 |
|---|---|
| URL | https://www.youtube.com/watch?v=E3uarNEXeBc |
| Title | INNA - Ruleta (feat. Erik) \| Hit Rewind |
| Channel | Global Records |
| Kind | regular music-video upload (`not_live`), uploaded 2019-07-03 |
| Duration | 194 s (3 min 14 s) |
| `live_chat` subtitle listed | no: no chat, `chat.jsonl` is empty, social weight comes from comments only |
| `comment_count` (metadata) | 1800; 1213 comments fetched, 20 of them carry a mm:ss timestamp reference |
| Max height available | 1080 (capped to 720 on download) |
| Language (metadata) | none (Whisper auto-detect; lyrics are English/Spanish, ASR text is noisy on sung vocals) |

Processing: full ASR (`ASR_MODE` default, video is far below 2 h). Detection ran with the optional crowd/visual signal
(`python -m signals run --source src3 --url ... --visual --analyze`). Result: 2 moments (`src3_m001` 26.3-64.8 s,
`src3_m002` 65.9-101.1 s), each with `signal_breakdown.visual` (additive key, present only when the visual signal was used)
and `analysis/<moment_id>.json`. Chat fields are zero and `chat.available=false` in the analysis files.
Like src2 this is a short smoke / edge-case fixture (no chat, music-heavy audio, band-limited ASR), not a quality fixture.

Crowd/visual detection signal (optional, off by default; src1/src2 canonical files are untouched):
- Enable with `--visual` on `detect`/`run`, or `SIG_USE_VISUAL=1`. `run --file` turns it on by default (`--no-visual` to disable).
- `visual.py` pipes one 640x360 frame every 2 s (3 s above 2 h) from `video.mp4`, runs YOLO11n (person) and frame-diff, caches
  `visual_feats.npz`, and the signal joins the audio/text channel with weight `visual_weight=0.25` (`SIG_VISUAL_WEIGHT`).
- Local files: `python -m signals run --file <mp4> --source srcN --title "..." [--analyze]`; no chat/comments, the social channel is dropped and
  the remaining weights are renormalized by the existing `combine`.
- YOLO weights are cached in `storage/ingest/_models/yolo11n.pt`. The venv torch is CPU only (`2.15.0+cpu`), so YOLO runs on CPU fp32
  (about 0.1 s per frame); it uses CUDA half precision automatically if a CUDA torch is installed. Only Whisper uses the GPU.
