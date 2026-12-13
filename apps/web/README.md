# apps/web - FrameDrop UI (Next.js 15, React 19, Tailwind v4)

Live at https://framedrop.online (Cloudflare named tunnel to `next start` on :3000).

**Design system.** True black. Three signals that each carry meaning in the data: acid chartreuse `#C8FF2E` (selected moment, peak,
primary action), infrared `#FF5B2E` (social heat: chat rate, the drop), ice `#8FD3FF` (audio: bass, spectrum, glass rim light).
Text `#ECEEE6`, muted `#8E948A`. All pairs on black are WCAG AA or better. Type: Big Shoulders (display), Geist (body), Martian Mono (data).
Liquid glass = SVG displacement refraction via `backdrop-filter: url(#fd-refract)` (Chromium) + blur, specular edge, chromatic left/right edges,
conic rim light and animated caustics. Also: film grain, scanlines, magnetic cursor, decode/scramble text.

**Cinematic hero** (`Hero.tsx`, `lib/seismo.ts`): a 5-act scroll sequence on real data from the 10 h source (per-second chat rate, bass and RMS from
`storage/ingest/src1`, baked into `public/data/seismo.json`): capture, locate (log-scale zoom into the peak), isolate (chat messages pinned, clip window
brackets), reframe (16:9 collapses to 9:16), hook (decode-typed), then it lands in the hub. CSS sticky stage inside `.hero-wrap` (no pin-spacer, no layout shift),
GSAP ScrollTrigger scrubs, Lenis smooths, one canvas draws the chart, transforms/opacity only for the DOM. `prefers-reduced-motion`: static final state.

**Why this clip** (`Analysis.tsx`): tactical dashboard per moment from `GET /api/v1/moments/{id}/analysis` (contract `docs/contracts/ANALYSIS.md`);
falls back to `src/data/analysis-mock.json` (+ `public/mock/analysis/*`) when the API answers non-200. Panels: scrubbable timeline with A/B trims synced to the video,
spectrogram + 7 heat lanes + RMS + beats/onsets + drop, chat rate vs baseline + hype + messages/comments, crowd frame with corner-bracket boxes + gauges + filmstrip,
ranked "why" list + the 4 scores.

**Admin / TikTok.** `?admin=1` (or Alt+Shift+T) prompts for the admin token (kept in `sessionStorage`). In admin mode the clip modal shows
"Send to TikTok drafts". The status chip reads `GET /api/v1/tiktok/status` (hidden if the endpoint 404s). Public pages: `/terms`, `/privacy`.

All shell commands on this machine run inside the wrapper:

```powershell
(Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned) ; (& m:\SyntAxis\.venv\Scripts\Activate.ps1) ; $env:Path = "C:\Program Files\nodejs;" + $env:Path ; cd m:\Hackstage\apps\web
```

## Build, start, restart (backend on :8000)

```powershell
npm install
npm run typecheck && npm run build     # build also runs scripts/gen-data.mjs
m:\Hackstage\start.ps1 -Public         # API + site + framedrop tunnel (idempotent)
```

Zero-downtime candidate build: `$env:NEXT_DIST=".next-new"; npm run build`, test it with `$env:NEXT_DIST=".next-new"; npx next start -p 3100`.

Environment: `BACKEND_URL` (proxy target, default `http://localhost:8000`), `NEXT_PUBLIC_API_URL` (optional; unset = same-origin proxy), `NEXT_DIST`.

## Proxy allowlist (`src/lib/proxy.ts`)

Public: `GET /api/v1/clips`, `GET /api/v1/clips/{id}`, `GET /api/v1/clips/{id}/download`, `PATCH /api/v1/clips/{id}/tags`, `POST /api/v1/clips/{id}/metrics`,
`POST /api/v1/optimizer/run`, `GET|HEAD /api/v1/files/*` (clips and analysis images), `GET /health`, `GET /api/v1/moments/{id}/analysis`,
`GET /api/v1/tiktok/status`, `GET /api/v1/tiktok/callback`.
Only with `X-Admin-Token` header or `?token=`: `GET /api/v1/tiktok/auth`, `POST /api/v1/clips/{id}/tiktok-draft` (the API validates the token).
Everything else is 403, including `POST /api/v1/sources` and `/signals`.

## Tests

```powershell
npx playwright install chromium
$env:BASE_URL="http://localhost:3000"; npx playwright test          # or https://framedrop.online
node e2e/shots.mjs                                                  # screenshots of every hero act + dashboard at 1440 and 390 -> .logs/shots
```

The download, optimizer and perf tests change backend state (`download_count`, weight version, metrics rows).
Regenerate data: `python scripts/make-seismo.py`, `node scripts/make-analysis-mock.mjs`, `node scripts/make-icons.mjs` (needs the site running for fonts).
