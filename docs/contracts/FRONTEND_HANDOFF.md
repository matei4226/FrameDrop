# Frontend handoff (apps/web) - API v0.1

Base URL (dev, same machine as the backend): `http://localhost:8000`. Interactive docs: `http://localhost:8000/docs`. OpenAPI: `docs/contracts/openapi.json`. Real sample response: `docs/contracts/sample_clips_response.json` (18 real clips; build against this file if the live API is not reachable).

## Main calls
| Purpose | Call |
|---|---|
| Hub grid (real clips only) | `GET /api/v1/clips?include_demo=false&limit=24` |
| Sort | `sort_by=rank_score\|hype_score\|downloads\|created_at` (global order; descending) |
| Filter | `tag=<tag>` (artist, category or emotion), `source_type=youtube_vod`, `status=ready` |
| Paging | `next_cursor` from the response -> `cursor=<value>` |
| One clip | `GET /api/v1/clips/{id}` |
| Preview | `<video src={clip.video_url}>` (9:16, 1080x1920 mp4), poster = `clip.thumb_url` |
| Download button | `GET /api/v1/clips/{id}/download` (streams the mp4, increments `download_count`); add `?format=json` to get a URL instead |
| Edit tags/status | `PATCH /api/v1/clips/{id}/tags` |
| Report metrics (demo) | `POST /api/v1/clips/{id}/metrics` |
| Run optimizer (demo) | `POST /api/v1/optimizer/run` body `{"simulate": true}` |
| Health | `GET /health` |

## Rules
- Clip ids are `<moment_id>_<A|B>`: A = fast hook (~18 s), B = story context (~30 s). Both belong to the same moment (`moment_id`).
- `tags` is a flat list of strings (category, emotion, then entities such as the artist).
- Errors: `{"error": {"code": "...", "message": "..."}}`.
- Response shapes are additive-only. New fields may appear; do not break on unknown fields. Tell the CTO (user) if you need a field.
- Demo rows have `is_demo: true` and placeholder media. Use `include_demo=false`.
- CORS is open (`*`) in dev.
- Hook/caption text is Romanian UTF-8. Some captions contain speech-recognition errors (known).

## Reaching the API from another machine (not set up yet)
The API currently listens on localhost only. Options (need the user's approval, outward-facing):
1. Same Wi-Fi/LAN: start uvicorn with `--host 0.0.0.0` and allow port 8000 in the Windows firewall.
2. Cloud builders such as Newly.app cannot reach localhost: use a public tunnel to the API, or build against `sample_clips_response.json` with mock data first.
