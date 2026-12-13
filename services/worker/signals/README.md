# signals (ingest + signal extraction + moment detection)

Owner: signal-ingest-agent. Package root: `services/worker/signals/` (import name `signals`, so put `services/worker` on `PYTHONPATH`).
Contract: `docs/IMPLEMENTATION_PLAN.md` sections 4.1/4.2, `docs/contracts/PIPELINE.md`, golden samples in `docs/contracts/golden/`.
All times are float seconds on the source VOD timeline.

## Entrypoints
```python
from signals.pipeline import run_ingest, detect_moments
run_ingest(url, source_id, out_dir)      # yt-dlp + ffmpeg: meta.json, video.mp4, live_chat.json, chat.jsonl,
                                         # comments.jsonl, audio_16k.wav. Cached/idempotent. Returns summary dict.
detect_moments(source_id, out_dir)       # audio features + ASR + signals + scoring + NMS:
                                         # transcript.json, signals.json, moments.json, chat_slice_<moment_id>.json
```
`out_dir` is the per-source directory itself (convention: `storage/ingest/<source_id>/`).

CLI (run from `services/worker`, inside the venv):
```
python -m signals ingest --source src1          # known fixtures: src1=arenz7bRflw, src2=MSBs8UrKWO8
python -m signals detect --source src1
python -m signals run --source src9 --url https://www.youtube.com/watch?v=XXXXXXXXXXX --out storage/ingest/src9
python -m pytest signals/tests -q               # unit tests (synthetic data)
```

## Output files (`storage/ingest/<source_id>/`)
`meta.json`, `video.mp4` (<=720p), `audio_16k.wav` (mono 16 kHz), `live_chat.json` (raw), `chat.jsonl`
(`t_sec,text,author,is_superchat,amount,badges`), `comments.jsonl` (`comment_id,text,author,like_count,parent,ts_refs`),
`transcript.json` (`language, segments[{start,end,text,words[{word,start,end,prob}]}], covered[[s,e]]`),
`signals.json` (`fields`, `rows` = per-second `[t_sec, chat_z, hype, questions, boost, rms_z, bass, crowd, asr_density,
key_line, social_score, audio_text_score, score]`, all in [0,1]), `moments.json`, `chat_slice_<moment_id>.json`
(`{moment_id, messages:[{t_sec,text,author,is_superchat,amount}]}`, top 25 around the peak).
Internal caches: `dl/`, `asr_chunks/` (resumable ASR), `audio_feats.npz`, `logs/`, `*.done` markers.

Additive fields vs plan: `meta.json` has `language, live_status, has_live_chat, comment_count`; moments carry `tags: []`.

## Config (env, all optional)
`FFMPEG_BIN`, `FFPROBE_BIN` (else PATH, else winget location), `WHISPER_MODEL` (small), `WHISPER_DEVICE` (auto|cuda|cpu;
auto = cuda int8_float16, fallback cpu int8), `WHISPER_LANGUAGE`, `ASR_CHUNK_SEC` (600), `MAX_COMMENTS` (3000),
`ASR_MODE` = `full` (default) | `candidates` (ASR only around non-ASR score peaks, +-30 s margin; for very long VODs) | `off`.
Scoring knobs: `SIG_<NAME>` for each key in `signals.scoring.DEFAULT_CFG` (e.g. `SIG_W_SOCIAL=0.6`, `SIG_PRE_PAD=15`).

GPU note: on Windows faster-whisper needs CUDA 12 cuBLAS/cuDNN DLLs; `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`
(discovered automatically by `signals.asr`). Do not run ASR concurrently with other GPU jobs (4 GB VRAM).

## Method (short)
1 s grid. chat_z = rolling median/MAD z of 5 s smoothed msg rate (eps 0.2), scaled to [0,1]; hype = lexical (caps, `!`, elongation,
emoji, RO/EN lexicon); boost = super-chat/member/moderator weight. Comments: `mm:ss`/`h:mm:ss` refs -> density. Audio: chunked STFT,
rms dBFS z, 20-150 Hz band z, crowd burst = flatness + HF ratio sustained >= 2 s and loud. ASR: key_line (rate + `!` + caps), asr_density.
score = renormalized 0.5*social + 0.5*audio_text (missing signals dropped), smoothed 20 s; peaks = local maxima over
max(mean+std, p95, floor) with 30 s spacing; window = peak -18/+22 s snapped to Whisper phrase edges (+-6 s); greedy NMS (IoU > 0.4).
`hype_score` = peak score relative to the source's p99.5 (floor 0.5). Visual/crowd-vision signals are deferred (not implemented).
