# Contract v0.2: Moment analysis ("why was this clipped") + TikTok drafts + local files

Owner: cto-lead. Additive only. Date 2026-12-13.

**Scope change from the user (2026-12-13):** the visual / crowd signal is no longer deferred. Crowd detection is now in scope, for visualization and scoring of moments. It overrides the "deferred" line in `.claude/CLAUDE.md`.

## 1. Per-moment analysis file (signal-ingest-agent writes)
Path: `storage/ingest/<src>/analysis/<moment_id>.json`, with images under `storage/ingest/<src>/analysis/<moment_id>/`. All times are seconds on the source timeline; every path is relative to `storage/ingest/<src>/`.

```json
{
  "moment_id": "src1_m004", "source_id": "src1", "version": 1,
  "window": {"start_sec": 0.0, "end_sec": 0.0, "peak_sec": 0.0, "context_pad_sec": 30},
  "scores": {"social": 0.0, "audio": 0.0, "text": 0.0, "visual": 0.0, "total": 0.0},
  "why": [
    {"signal": "chat_spike", "label": "Chat x4.2 vs 5-min baseline", "value": 4.2, "weight": 0.35, "t_sec": 0.0}
  ],
  "audio": {
    "hop_sec": 0.25, "t": [],
    "rms_db": [], "onset": [], "spectral_centroid_hz": [],
    "bands": {"sub_bass": [], "bass": [], "low_mid": [], "mid": [], "high_mid": [], "presence": [], "brilliance": []},
    "band_edges_hz": {"sub_bass": [20, 60], "bass": [60, 250], "low_mid": [250, 500], "mid": [500, 2000], "high_mid": [2000, 4000], "presence": [4000, 6000], "brilliance": [6000, 16000]},
    "spectrogram": {"png": "analysis/<moment_id>/spectrogram.png", "mel_bins": 96, "t0": 0.0, "t1": 0.0, "fmin": 20, "fmax": 16000},
    "bpm": 0.0, "bpm_confidence": 0.0, "beats": [], "drop_sec": 0.0, "loudness_peak_db": 0.0, "key": null
  },
  "chat": {
    "available": true, "bin_sec": 1.0, "t": [], "rate": [], "baseline_rate": 0.0, "peak_rate": 0.0,
    "hype": [],
    "top_messages": [{"t_sec": 0.0, "text": "", "author": "", "score": 0.0}],
    "comments": [{"text": "", "ts_ref_sec": 0.0, "like_count": 0}]
  },
  "transcript": [{"start": 0.0, "end": 0.0, "text": ""}],
  "crowd": {
    "available": true, "model": "yolo11n", "sample_every_sec": 1.0,
    "frames": [{"t_sec": 0.0, "image": "analysis/<moment_id>/f_0001.jpg", "width": 1280, "height": 720,
                "boxes": [{"x": 0, "y": 0, "w": 0, "h": 0, "conf": 0.0, "label": "person"}],
                "person_count": 0, "motion": 0.0, "density": 0.0, "hype": 0.0}],
    "peak_frame_index": 0
  }
}
```
- Arrays in `audio` share `t`. Arrays in `chat` share `t`. All 0–1 values are normalized per moment, unless the name says `_db` or `_hz`.
- The window spans the moment plus `context_pad_sec` on each side, so graphs show the build-up.
- `why` is a plain-language list of the 3–6 strongest reasons, ordered by weight. It is deterministic and needs no LLM.
- `crowd.available` is false when there is no usable video, for example audio only. Boxes are in pixels of the stored frame image.

## 2. API (api-scoring-agent)
- `GET /api/v1/moments/{moment_id}/analysis` returns the JSON above, with every relative image path rewritten to an absolute `/api/v1/files/...` URL. Returns 404 when no analysis exists.
- Each clip item gains an optional `analysis_url` field.
- `GET /api/v1/files/...` must serve the analysis images.

## 3. TikTok drafts (api-scoring-agent)
TikTok is reached only through the official Content Posting API, "upload to inbox / drafts" (scope `video.upload`, `FILE_UPLOAD`). Browser automation of tiktok.com is not used.
- Config in the environment: `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REDIRECT_URI` (default `https://framedrop.online/api/v1/tiktok/callback`), `TIKTOK_AUTO_DRAFT` (0/1), `ADMIN_TOKEN`.
- `GET /api/v1/tiktok/status` returns `{configured, connected, account, auto_draft, last_uploads[]}`. It is public and never includes secrets.
- `GET /api/v1/tiktok/auth?token=<ADMIN_TOKEN>` redirects to TikTok OAuth (state plus PKCE where required). `GET /api/v1/tiktok/callback` stores tokens in the DB or a gitignored file and supports refresh.
- `POST /api/v1/clips/{id}/tiktok-draft` requires the `X-Admin-Token` header. It uploads the full 1080x1920 mp4 to the authorized account's drafts and records the `publish_id` and status.
- Auto mode: when `TIKTOK_AUTO_DRAFT=1`, every newly registered clip is queued for draft upload after registration.
- Public exposure rule: the website proxy forwards `tiktok/status` and `tiktok/callback` publicly. `tiktok/auth` and `tiktok-draft` are forwarded only when the request carries the admin token. Without credentials, every TikTok endpoint reports `configured:false` cleanly.

## 4. Local media files (signal-ingest-agent)
`python -m signals run --file <path.mp4> --source <srcN> --title "..."` ingests a local file with no chat or comments, using only audio, transcript and crowd signals. This covers the movie mp4 the user will provide.

## Sources
- src1: Beach, Please! Live (arenz7bRflw)
- src2: BuzzHouse Trailer (MSBs8UrKWO8)
- src3: Global Records (E3uarNEXeBc), new
- src4: the movie (local mp4), later
