"""Manual verification: ffprobe + faststart on all mp4s, hooks table."""
import re, glob, json, subprocess, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from editor import config, variants as V
sys.stdout.reconfigure(encoding="utf-8")
C = r"m:\Hackstage\storage\clips"
bad = n = 0
def current_ver(d):
    import re as _re
    vs = [int(m.group(1)) for x in glob.glob(d + r"\clip_manifest_v*.json") if (m := _re.search(r"_v(\d+)\.json$", x))]
    return max(vs) if vs else 1
mdirs = sorted(glob.glob(C + r"\src*\src*_m*"))
cur = {d: current_ver(d) for d in mdirs if os.path.isdir(d)}
def sfx(d): return "" if cur[d] == 1 else f"_v{cur[d]}"
files = [f for d in cur for f in sorted(glob.glob(d + rf"\*_[AB]{sfx(d)}.mp4"))]
for f in files:
    n += 1
    j = json.loads(subprocess.run([config.ffprobe_bin(), "-v", "error", "-show_entries", "stream=codec_name,width,height,sample_rate:format=duration", "-of", "json", f], capture_output=True, text=True).stdout)
    v = next(s for s in j["streams"] if s["codec_name"] == "h264"); a = next(s for s in j["streams"] if s["codec_name"] == "aac")
    head = open(f, "rb").read(65536); moov = head.find(b"moov"); mdat = head.find(b"mdat")
    fs = moov >= 0 and (mdat < 0 or moov < mdat)
    ok = (v["width"], v["height"]) == (1080, 1920) and a["sample_rate"] == "48000" and fs
    dur = float(j["format"]["duration"]); lo, hi = (15, 22) if re.search(r"_A(_v\d+)?\.mp4$", f) else (25, 40)
    ok = ok and lo <= dur <= hi
    bad += not ok
    print(os.path.basename(f), v["width"], v["height"], round(float(j["format"]["duration"]), 1), "aac", a["sample_rate"], "faststart", fs, "OK" if ok else "BAD")
print("files", n, "bad", bad)
import re
for p in [d + rf"\variants{sfx(d)}.json" for d in cur]:
    d = json.load(open(p, encoding="utf-8")); a, b = d["variants"]
    mid = d["moment_id"]; s = mid.split("_")[0]
    chat = json.load(open(rf"m:\Hackstage\storage\ingest\{s}\chat_slice_{mid}.json", encoding="utf-8"))
    cp = [V.copies_chat(x["hook_text"], chat) for x in (a, b)]
    lg = open(sorted(glob.glob(rf"m:\Hackstage\storage\clips\{s}\{mid}.run_*.log"))[-1], encoding="utf-8", errors="replace").read()
    print(mid, "retries:", len(re.findall("ollama attempt", lg)), [m[:200] for m in re.findall(r"attempt \d failed: (.*)", lg)])
    print("  ", "fb=", d["fallback"], d["model"], "|A:", a["hook_text"], f'({a["trim_start_sec"]}-{a["trim_end_sec"]})', "|B:", b["hook_text"], f'({b["trim_start_sec"]}-{b["trim_end_sec"]})', "|", d["tags"], "| chatcopy:", cp)
