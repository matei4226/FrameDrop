"""Assemble docs/pitch/demo_presentation.mp4 (about 50 s, 1920x1080, 30 fps) from local FrameDrop assets.

Uses the Higgsfield B-roll in docs/pitch/broll/shot{1,2,3}_*.mp4 when present (see higgsfield_storyboard.md),
otherwise real site screenshots. Run inside the project venv:  python docs/pitch/build_demo.py
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PITCH = ROOT / "docs" / "pitch"
SHOTS = ROOT / "apps" / "web" / ".logs" / "shots"
FINAL = ROOT / "storage" / "qa" / "tmp" / "final"
CLIPS = ROOT / "storage" / "clips"
OUT = PITCH / "demo_presentation.mp4"
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
W, H, FPS = 1920, 1080, 30

FIT = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x07070B,setsar=1"


def run(args):
    r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"ffmpeg failed: {' '.join(map(str, args))[:300]}\n{r.stderr[-1500:]}")


def still(img: Path, dur: float, out: Path, zoom=True):
    frames = int(dur * FPS)
    vf = FIT
    if zoom:  # slow Ken Burns push-in
        vf += f",scale={W*2}:{H*2},zoompan=z='min(zoom+0.0007,1.12)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS}"
    run(["-loop", "1", "-t", f"{dur}", "-i", str(img), "-vf", vf + ",format=yuv420p", "-r", str(FPS),
         "-frames:v", str(frames), "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-an", str(out)])


def card(dur: float, out: Path):
    run(["-f", "lavfi", "-i", f"color=c=0x07070B:s={W}x{H}:r={FPS}:d={dur}", "-vf", "format=yuv420p",
         "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-an", str(out)])


def broll(clip: Path, dur: float, out: Path):
    run(["-stream_loop", "-1", "-i", str(clip), "-t", f"{dur}", "-vf", FIT + f",fps={FPS},format=yuv420p",
         "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-an", str(out)])


def triptych(clips: list[Path], dur: float, out: Path):
    cw, ch, gap = 560, 996, 60
    x0 = (W - (3 * cw + 2 * gap)) // 2
    inputs, filt = [], [f"color=c=0x07070B:s={W}x{H}:r={FPS}:d={dur}[bg]"]
    for i, c in enumerate(clips):
        inputs += ["-ss", "0", "-t", f"{dur}", "-i", str(c)]
        filt.append(f"[{i}:v]fps={FPS},scale={cw}:{ch},setsar=1[c{i}]")
    prev = "bg"
    for i in range(3):
        nxt = f"o{i}"
        filt.append(f"[{prev}][c{i}]overlay={x0 + i * (cw + gap)}:{(H - ch) // 2}:shortest=0[{nxt}]")
        prev = nxt
    filt.append(f"[{prev}]format=yuv420p[v]")
    run([*inputs, "-filter_complex", ";".join(filt), "-map", "[v]", "-t", f"{dur}", "-c:v", "libx264",
         "-preset", "fast", "-crf", "18", "-an", str(out)])


def endcard(qr: Path, dur: float, out: Path):
    run(["-f", "lavfi", "-i", f"color=c=0x07070B:s={W}x{H}:r={FPS}:d={dur}", "-loop", "1", "-t", f"{dur}", "-i", str(qr),
         "-filter_complex", f"[1:v]scale=440:440[q];[0:v][q]overlay=W-w-200:(H-h)/2,format=yuv420p[v]",
         "-map", "[v]", "-t", f"{dur}", "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-an", str(out)])


def ass_time(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_ass(events, path: Path):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Kicker,Arial,30,&H00F755A8,&H00F755A8,&H0007070B,&H9907070B,1,0,0,0,100,100,6,0,1,0,0,7,110,110,110,1
Style: Title,Arial,74,&H00FCFAF8,&H00FCFAF8,&H00ED3A7C,&H8807070B,1,0,0,0,100,100,0,0,1,0,6,7,110,110,160,1
Style: Lower,Arial,42,&H00FCFAF8,&H00FCFAF8,&H00ED3A7C,&H9907070B,1,0,0,0,100,100,0,0,3,14,0,9,70,70,40,1
Style: Big,Arial,104,&H00FCFAF8,&H00FCFAF8,&H00ED3A7C,&H0007070B,1,0,0,0,100,100,0,0,1,0,0,7,160,160,300,1
Style: Url,Arial,64,&H00F755A8,&H00F755A8,&H0007070B,&H0007070B,1,0,0,0,100,100,2,0,1,0,0,7,160,160,560,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f"Dialogue: 0,{ass_time(a)},{ass_time(b)},{st},,0,0,0,,{{\\fad(250,250)}}{txt}" for a, b, st, txt in events]
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


def pick(*cands: Path) -> Path:
    for c in cands:
        if c.exists():
            return c
    sys.exit(f"missing asset: {cands[0]}")


def main():
    PITCH.mkdir(parents=True, exist_ok=True)
    broll_dir = PITCH / "broll"
    b = {n: next(iter(sorted(broll_dir.glob(f"shot{n}_*.mp4"))), None) if broll_dir.exists() else None for n in (1, 2, 3)}
    tmp = Path(tempfile.mkdtemp(prefix="fd_demo_"))
    segs, events, t = [], [], 0.0

    def add(path: Path, dur: float):
        nonlocal t
        segs.append(path)
        t += dur

    # 1. open (4 s)
    s = tmp / "s01.mp4"
    broll(b[1], 4, s) if b[1] else still(pick(SHOTS / "d-act0.png"), 4, s)
    events += [(t + 0.3, t + 4, "Kicker", "FRAMEDROP · HACKSTAGE 2026"),
               (t + 0.5, t + 4, "Title", "The moment the crowd lost it,\\Ncut and ranked automatically")]
    add(s, 4)
    # 2. problem (4 s)
    s = tmp / "s02.mp4"; card(4, s)
    events += [(t + 0.2, t + 4, "Kicker", "THE PROBLEM"),
               (t + 0.4, t + 4, "Title", "10 hours of livestream.\\NThe spike is over before\\Nanyone clips it.")]
    add(s, 4)
    # 3. hero scroll story (5 x 2.4 s)
    labels = ["Read every second: chat rate, bass, speech", "Locate the spike", "Real chat pinned to the moment",
              "16:9 reframed to 9:16", "Hook decoded, clip lands in the hub"]
    for i, (img, lab) in enumerate(zip(["d-act1.png", "d-act2.png", "d-act3iso.png", "d-act4b.png", "d-act5.png"], labels)):
        s = tmp / f"s03_{i}.mp4"; still(pick(SHOTS / img), 2.4, s)
        events.append((t + 0.1, t + 2.4, "Lower", lab)); add(s, 2.4)
    # 4. real clips, A variants (10 s)
    clips = [pick(CLIPS / "src1" / "src1_m012" / "src1_m012_A_v2.mp4"),
             pick(CLIPS / "src4" / "src4_m004" / "src4_m004_A_v5.mp4"),
             pick(CLIPS / "src3" / "src3_m001" / "src3_m001_A_v4.mp4")]
    s = tmp / "s04.mp4"; triptych(clips, 10, s)
    events.append((t + 0.2, t + 10, "Lower", "Real output: festival · film · music video. A = fast hook, B = story context"))
    add(s, 10)
    # 5. why dashboards (2 x 4 s)
    for i, (img, lab) in enumerate([(pick(FINAL / "why-src1-1440.png", SHOTS / "d-analysis.png"), "Why this clip: chat x11.2, bass drop, crowd boxes"),
                                    (pick(FINAL / "why-src4-1440.png", SHOTS / "d-analysis2.png"), "Spectrogram, 7 bands, BPM, YOLO crowd detection")]):
        s = tmp / f"s05_{i}.mp4"; still(img, 4, s)
        events.append((t + 0.1, t + 4, "Lower", lab)); add(s, 4)
    # 6. hub and upload (5 s, or B-roll 3)
    if b[3]:
        s = tmp / "s06.mp4"; broll(b[3], 5, s)
        events.append((t + 0.1, t + 5, "Lower", "1-click download · auto-sent to TikTok drafts")); add(s, 5)
    else:
        for i, (img, lab) in enumerate([(SHOTS / "d-hub.png", "Ranked hub · filter · 1-click download"),
                                        (SHOTS / "d-upload.png", "Paste a link · auto-sent to TikTok drafts")]):
            s = tmp / f"s06_{i}.mp4"; still(pick(img), 2.5, s)
            events.append((t + 0.1, t + 2.5, "Lower", lab)); add(s, 2.5)
    # 7. end card (7 s)
    s = tmp / "s07.mp4"; endcard(pick(PITCH / "qr_framedrop.png"), 7, s)
    events += [(t + 0.2, t + 7, "Big", "Try it live"), (t + 0.5, t + 7, "Url", "framedrop.online")]
    add(s, 7)

    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in segs), encoding="utf-8")
    joined = tmp / "joined.mp4"
    run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)])
    ass = tmp / "titles.ass"
    write_ass(events, ass)
    # festival audio bed from the src1 livestream, around the src1_m012 peak, with fades
    audio_src = ROOT / "storage" / "ingest" / "src1" / "video.mp4"
    ass_arg = ass.as_posix().replace(":", "\\:")
    total = t
    args = ["-i", str(joined)]
    if audio_src.exists():
        args += ["-ss", "19840", "-t", f"{total}", "-i", str(audio_src)]
    args += ["-vf", f"ass='{ass_arg}'", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
             "-r", str(FPS), "-movflags", "+faststart"]
    if audio_src.exists():
        args += ["-map", "0:v", "-map", "1:a", "-af", f"afade=t=in:d=1.5,afade=t=out:st={total - 2.5}:d=2.5,volume=0.8",
                 "-c:a", "aac", "-b:a", "192k", "-shortest"]
    run([*args, str(OUT)])
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"wrote {OUT} ({total:.1f} s)")


if __name__ == "__main__":
    main()
