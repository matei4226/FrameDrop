"""One-off: build the hero seismograph dataset from real ingest artifacts (read-only).
Outputs public/data/seismo.json (per-second uint8 lanes, base64) and src/data/hero.json (moment markers + chat flags)."""
import base64, json, math, re, sys
from pathlib import Path
import numpy as np

root = Path(__file__).resolve().parents[3]
web = Path(__file__).resolve().parents[1]
src = root / "storage/ingest/src1"
z = np.load(src / "audio_feats.npz", allow_pickle=True)
rms, low = z["rms_db"].astype(float), z["low_db"].astype(float)
n = len(rms)
chat = np.zeros(n)
msgs = []
for line in (src / "chat.jsonl").open(encoding="utf8"):
    m = json.loads(line)
    t = int(m["t_sec"])
    if 0 <= t < n:
        chat[t] += 1
    msgs.append((m["t_sec"], m["text"], m["author"]))

def smooth(a, k):
    return np.convolve(a, np.ones(k) / k, mode="same")

def q8(a, lo, hi):
    return np.clip((a - lo) / (hi - lo), 0, 1) * 255

chat_s = smooth(chat, 3)
rms_s = smooth(rms, 3)
low_s = smooth(low, 3)
lanes = {
    "chat": q8(chat_s, 0, np.percentile(chat_s, 99.9)),
    "rms": q8(rms_s, np.percentile(rms_s, 1), np.percentile(rms_s, 99.9)),
    "bass": q8(low_s, np.percentile(low_s, 1), np.percentile(low_s, 99.9)),
}
enc = {k: base64.b64encode(v.astype(np.uint8).tobytes()).decode() for k, v in lanes.items()}
out = {"n": n, "chat_max": float(np.percentile(chat_s, 99.9)), "lanes": enc}
(web / "public/data/seismo.json").write_text(json.dumps(out), encoding="utf8")

moments = json.loads((src / "moments.json").read_text(encoding="utf8"))
clips = json.loads((root / "docs/contracts/sample_clips_response.json").read_text(encoding="utf8"))["items"]
with_clip = {c["moment_id"] for c in clips if not c["is_demo"] and c["source"]["id"] == "src1"}
mk = [{"id": m["moment_id"], "peak": m["peak_sec"], "hype": m["hype_score"], "clip": m["moment_id"] in with_clip} for m in moments]
best = max((m for m in moments if m["moment_id"] in with_clip), key=lambda m: chat_s[int(m["peak_sec"])])
pk = best["peak_sec"]
cand = [(t, x, a) for t, x, a in msgs if abs(t - pk) <= 14 and 2 <= len(x) <= 26 and re.search(r"[A-Za-z]", x)]
cand.sort(key=lambda r: r[0])
seen, flags = set(), []
for t, x, a in cand:
    key = x.lower()
    if key in seen:
        continue
    seen.add(key)
    flags.append({"dt": round(t - pk, 1), "text": x, "author": a})
step = max(1, len(flags) // 14)
flags = flags[::step][:14]
hero = {"n": n, "moment": best["moment_id"], "peak": pk, "chat_total": len(msgs), "markers": mk, "flags": flags,
        "peak_chat": float(chat_s[int(pk)]), "peak_db": float(rms_s[int(pk)])}
(web / "src/data/hero.json").write_text(json.dumps(hero, ensure_ascii=False, indent=1), encoding="utf8")
print("n", n, "chat", len(msgs), "best", best["moment_id"], pk, "flags", len(flags), "bytes", len(json.dumps(out)))
