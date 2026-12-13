# FrameDrop demo: Higgsfield B-roll storyboard

Status (2026-12-13): the Higgsfield CLI is signed in, with the workspace "Private" selected. The free plan has 10 credits. Video jobs return `job_minimum_basic_plan_required`, so they need at least the **Basic** plan. No credits were spent.
`docs/pitch/demo_presentation.mp4` was therefore assembled from local assets only: site screenshots, real rendered clips and festival audio.

## Ready-to-run commands (after upgrading to Basic)
Run each command inside the project wrapper:
`(Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned) ; (& m:\SyntAxis\.venv\Scripts\Activate.ps1)`

```powershell
higgsfield workspace set 237e345f-5807-43f3-94ba-461ec9053b76
# check the price first (grok_video_v15_lite at 720p = 1 credit/s)
higgsfield generate cost grok_video_v15_lite --prompt "x" --duration 5 --resolution 720p

higgsfield generate create grok_video_v15_lite --duration 5 --aspect_ratio 16:9 --resolution 720p --wait --wait-timeout 15m --json `
  --prompt "Cinematic wide shot of an electric festival crowd erupting at the music drop, hands up, confetti, deep violet and purple stage lights cutting through haze, dark atmosphere, high contrast black and purple, 16:9, no text" > docs/pitch/broll/shot1_crowd.json

higgsfield generate create grok_video_v15_lite --duration 5 --aspect_ratio 16:9 --resolution 720p --wait --wait-timeout 15m --json `
  --prompt "Sleek futuristic floating glass screens in a dark obsidian void; a wide concert video smoothly reframes into vertical 9:16 social clips, glowing purple audio waveform spikes pulse along the glass, high contrast black and purple, cinematic, no text" > docs/pitch/broll/shot2_reframe.json

higgsfield generate create grok_video_v15_lite --duration 5 --aspect_ratio 16:9 --resolution 720p --wait --wait-timeout 15m --json `
  --prompt "Dynamic viral distribution pulse: sleek dark 3D glass vertical cards multiplying and flying outward across a dark void, leaving violet energy trails, high contrast black and purple, cinematic, no text" > docs/pitch/broll/shot3_distribution.json
```
Each JSON result contains the mp4 URL. Download the three files to `docs/pitch/broll/shotN_*.mp4` and re-run the assembly script `docs/pitch/build_demo.py`. It picks up any B-roll clips it finds and inserts them as shots 1, 2 and 3.

## Storyboard (about 50 s, 1920x1080, 30 fps)
| # | Time | Visual | Title overlay |
|---|---|---|---|
| 1 | 0-4 s | B-roll shot 1, or the hero seismograph (act 0) | FRAMEDROP: the moment the crowd lost it, cut and ranked |
| 2 | 4-8 s | Problem card | Manual clipping is slow; the spike is gone before the clip is out |
| 3 | 8-20 s | Hero acts 1-5, scroll story | Read 10 h of chat and bass, locate the spike, cut 9:16 |
| 4 | 20-30 s | Three real A/B 9:16 clips side by side (festival, film, INNA) | Two variants per moment: A fast hook, B story context |
| 5 | 30-38 s | "Why this clip" dashboards (festival, film) | Spectrogram, bass drop, chat x11.8, crowd boxes |
| 6 | 38-43 s | Hub and Upload section (B-roll shot 3 if available) | 1-click download, sent straight to TikTok drafts |
| 7 | 43-50 s | End card with QR code | framedrop.online |
