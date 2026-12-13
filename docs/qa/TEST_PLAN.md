# QA test plan (qa-smoke-agent)

Run everything (inside the activation wrapper):

```powershell
cd m:\Hackstage\tests
python -m pytest -c pytest.ini -q -p no:cacheprovider *> m:\Hackstage\storage\qa\tmp\pytest.log
python m:\Hackstage\tests\smoke\smoke_runner.py --golden            # or --source src1 [--api URL] [--require-api] [--strict]
python m:\Hackstage\tests\smoke\smoke_runner.py --init-guard        # re-baseline guarded files (only after CTO approval)
```

Layout: `tests/contracts` (stdlib-only validators, independent of `packages/schemas`), `tests/media` (ffprobe + faststart box parser; finds winget ffmpeg if PATH is stale), `tests/smoke` (stage table CLI), `tests/edge`. Scratch only in `storage/qa/tmp/` (cleaned by the tests that create it). Edge tests work on COPIES.

Status: IMPL = implemented (skips until inputs exist), PLAN = not yet implemented.

| ID | Case | Expected | Status | Needs |
|---|---|---|---|---|
| E-01 | empty `chat.jsonl` | detect_moments OK, chat_z == 0, valid moments | IMPL | storage/ingest/<id> |
| E-02 | no chat file at all (chat disabled) | same; weights renormalized | IMPL | ingest |
| E-03 | empty / missing `comments.jsonl` | valid moments, no crash | IMPL | ingest |
| E-04 | silent audio (zeroed WAV copy) | no NaN/inf in signal_breakdown; valid moments | IMPL | ingest + audio_16k.wav |
| E-05 | chat t_sec negative / "abc" / 9e9 / out-of-order / garbage JSON line | no crash, valid output (bad rows skipped) | IMPL | ingest |
| E-06 | comment ts_refs out of range (-1, 1e9) | valid moments | IMPL | ingest |
| E-07 | Ollama down (`OLLAMA_HOST` closed port) | `fallback:true`, valid variants+manifest, clips pass ffprobe | IMPL | golden video + ffmpeg |
| E-08 | ffmpeg missing (`FFMPEG_BIN` bogus) | raises with clear message, no partial mp4, no manifest | IMPL | golden video |
| E-09 | rerun same out_dir | existing artifacts byte-identical afterwards (new `_vN` set allowed) | IMPL | golden video + ffmpeg |
| E-10 | Ollama returns malformed JSON / out-of-range trims | one retry then fallback; trims valid | PLAN | needs mock server fixture |
| E-11 | ASS escaping: hook with `{\an8}`, `\`, newline, commas, unicode, emoji | rendered ASS parses, text literal | PLAN | hook injection API |
| E-12 | music-heavy segment (no speech, strong bass) | moments from audio signals still valid; no ASR hit required | PLAN | music fixture |
| E-13 | very long VOD (3 h+) | memory/time bounded, resumable, RTF recorded | PLAN | long fixture / synthetic |
| E-14 | yt-dlp failure (bad URL, private video, 429) | run_ingest fails with clear error, no half-written artifacts presented as complete | PLAN | monkeypatch yt_dlp |
| E-15 | duplicate `POST /api/v1/sources` same URL | idempotent id or clear 409, no duplicate clips | PLAN | API |
| E-16 | API backward-compat: fields of `GET /api/v1/clips` never removed/renamed | snapshot of keys vs `docs/contracts/openapi.json` | PARTIAL (smoke checks 11 fields) | API |
| E-17 | `t_sec = msec/1000.0` in chat parser (replayChatItemAction `videoOffsetTimeMsec`) | 1500 ms -> 1.5, negative offsets (pre-roll) clamped/dropped | PLAN | signals chat parser fixture |
| E-18 | clip-local subtitle offsets: `clip_local = t - trim_start` | first ASS dialogue >= 0, within clip duration | PLAN | parse .ass of golden clips |
| E-19 | ownership guard | golden/* hashes unchanged | IMPL (smoke) | baseline |

Contract tests (implemented, always run): golden moment/transcript/chat_slice/meta pass; 9 broken moments, NMS overlap and IoU boundary, 15 broken variants, 10 broken manifests, 8 broken transcripts, chat/comments rows, empty chat/comments valid. Real artifacts under `storage/ingest/*` and `storage/clips/*/*` are validated automatically when present.
