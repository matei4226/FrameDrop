import glob, json, os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from editor import config
ff = config.ffprobe_bin(); tot_o = tot_p = n = bad = 0
for pj in sorted(glob.glob(r"m:\Hackstage\storage\clips\src*\src*_m*\preview.json")):
    d = os.path.dirname(pj)
    for src, pv in json.load(open(pj)).items():
        sp, pp = os.path.join(d, src), os.path.join(d, pv)
        def info(f):
            j = json.loads(subprocess.run([ff, "-v", "error", "-show_entries", "stream=codec_name,profile,width,height,sample_rate:format=duration", "-of", "json", f], capture_output=True, text=True).stdout)
            return j
        a, b = info(sp), info(pp)
        v = next(s for s in b["streams"] if s["codec_name"] == "h264")
        head = open(pp, "rb").read(65536); fs = 0 <= head.find(b"moov") and (head.find(b"mdat") < 0 or head.find(b"moov") < head.find(b"mdat"))
        dd = abs(float(a["format"]["duration"]) - float(b["format"]["duration"]))
        ok = (v["width"], v["height"]) == (540, 960) and fs and dd <= 0.1
        n += 1; bad += not ok; tot_o += os.path.getsize(sp); tot_p += os.path.getsize(pp)
        print(pv, v["profile"], v["width"], v["height"], f"dur_diff={dd:.3f}", "faststart", fs, f"{os.path.getsize(pp)/1e6:.2f}MB", "OK" if ok else "BAD")
print("previews", n, "bad", bad, f"orig {tot_o/1e6:.1f} MB -> preview {tot_p/1e6:.1f} MB")
