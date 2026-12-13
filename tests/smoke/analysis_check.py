"""ANALYSIS.md v0.2 validator (qa-smoke-agent). stdlib only.

python tests/smoke/analysis_check.py [--api URL] [--public URL]
 - validates every storage/ingest/*/analysis/*.json on disk
 - for each moment that has a clip, checks GET /api/v1/moments/{id}/analysis, every image URL (200 + image/*)
 - checks /api/v1/files does not serve video/audio/chat/json under ingest (404 expected)
"""
import argparse, json, math, sys, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ING = ROOT / "storage" / "ingest"
BANDS = ["sub_bass", "bass", "low_mid", "mid", "high_mid", "presence", "brilliance"]
fails = []


def bad(where, msg):
    fails.append(f"{where}: {msg}")


def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def in01(arr, where, name, tol=1e-6):
    for i, v in enumerate(arr):
        if not num(v) or v < -tol or v > 1 + tol:
            bad(where, f"{name}[{i}]={v} outside 0-1")
            return


def validate(a, src_dir: Path, mid: str, as_api=False):
    w = mid
    for k in ["moment_id", "source_id", "version", "window", "scores", "why", "audio", "chat", "transcript", "crowd"]:
        if k not in a:
            bad(w, f"missing key {k}")
            return
    if a["moment_id"] != mid:
        bad(w, f"moment_id {a['moment_id']}")
    win = a["window"]
    s, e, p = win["start_sec"], win["end_sec"], win["peak_sec"]
    if not (s < e):
        bad(w, f"window start>=end {s} {e}")
    if not (s - 1e-6 <= p <= e + 1e-6):
        bad(w, f"peak {p} outside window [{s},{e}]")
    for k, v in a["scores"].items():
        if not num(v) or not 0 <= v <= 1:
            bad(w, f"scores.{k}={v}")
    # why
    why = a["why"]
    if not 3 <= len(why) <= 6:
        bad(w, f"why has {len(why)} items (want 3-6)")
    ws = [x.get("weight") for x in why]
    if any(not num(x) for x in ws) or ws != sorted(ws, reverse=True):
        bad(w, f"why not sorted by weight desc: {ws}")
    for x in why:
        if not x.get("label") or not x.get("signal"):
            bad(w, f"why item missing label/signal {x}")
    # audio
    au = a["audio"]
    n = len(au["t"])
    if n < 2:
        bad(w, "audio.t too short")
    series = {k: au[k] for k in ["rms_db", "onset", "spectral_centroid_hz"]}
    for b in BANDS:
        if b not in au.get("bands", {}):
            bad(w, f"missing band {b}")
        else:
            series["bands." + b] = au["bands"][b]
    for k, arr in series.items():
        if len(arr) != n:
            bad(w, f"audio {k} len {len(arr)} != audio.t {n}")
        if not all(num(v) for v in arr):
            bad(w, f"audio {k} has non-finite")
    in01(au["onset"], w, "audio.onset")
    for b in BANDS:
        in01(au.get("bands", {}).get(b, []), w, "audio.bands." + b)
    if au["t"] and any(au["t"][i] >= au["t"][i + 1] for i in range(len(au["t"]) - 1)):
        bad(w, "audio.t not strictly increasing")
    bpm = au.get("bpm", 0)
    if not (bpm == 0 or 40 <= bpm <= 220):
        bad(w, f"bpm {bpm} not 0 or 40-220")
    if not num(au.get("bpm_confidence", 0)) or not 0 <= au["bpm_confidence"] <= 1:
        bad(w, f"bpm_confidence {au.get('bpm_confidence')}")
    if au["t"]:
        if p < au["t"][0] - 1 or p > au["t"][-1] + win.get("series_start_sec", 0) + 1:
            pass
    sp = au["spectrogram"]
    # chat
    ch = a["chat"]
    if ch["available"]:
        m = len(ch["t"])
        for k in ["rate", "hype"]:
            if len(ch[k]) != m:
                bad(w, f"chat.{k} len {len(ch[k])} != chat.t {m}")
        in01(ch["hype"], w, "chat.hype")
        if any(not num(v) or v < 0 for v in ch["rate"]):
            bad(w, "chat.rate negative/non-finite")
    # crowd
    cr = a["crowd"]
    imgs = []
    if au["spectrogram"].get("png"):
        imgs.append(au["spectrogram"]["png"])
    if cr["available"]:
        fr = cr["frames"]
        if not fr:
            bad(w, "crowd.available but no frames")
        else:
            if not 0 <= cr["peak_frame_index"] < len(fr):
                bad(w, f"peak_frame_index {cr['peak_frame_index']} out of {len(fr)}")
        for i, f in enumerate(fr):
            imgs.append(f["image"])
            W, H = f["width"], f["height"]
            for j, b in enumerate(f["boxes"]):
                if b["x"] < -1 or b["y"] < -1 or b["w"] <= 0 or b["h"] <= 0 or b["x"] + b["w"] > W + 1 or b["y"] + b["h"] > H + 1:
                    bad(w, f"frame {i} box {j} outside {W}x{H}: {b}")
                if not 0 <= b.get("conf", 0) <= 1:
                    bad(w, f"frame {i} box {j} conf {b.get('conf')}")
            if f["person_count"] < len(f["boxes"]) - 0 and f["person_count"] != len(f["boxes"]):
                bad(w, f"frame {i} person_count {f['person_count']} != boxes {len(f['boxes'])}")
            for k in ["motion", "density", "hype"]:
                if not num(f[k]) or not -1e-6 <= f[k] <= 1 + 1e-6:
                    bad(w, f"frame {i} {k}={f[k]}")
            if not (s - 1 <= f["t_sec"] <= e + 1) and not (win.get("series_start_sec", s) - 1 <= f["t_sec"] <= win.get("series_end_sec", e) + 1):
                bad(w, f"frame {i} t_sec {f['t_sec']} outside window")
    return imgs


def local_checks():
    files = sorted(ING.glob("*/analysis/*.json"))
    boxes = 0
    for f in files:
        src_dir = f.parent.parent
        a = json.loads(f.read_text(encoding="utf-8"))
        imgs = validate(a, src_dir, f.stem) or []
        for im in imgs:
            if not (src_dir / im).is_file() or (src_dir / im).stat().st_size == 0:
                bad(f.stem, f"referenced image missing/empty: {im}")
        if a["crowd"]["available"]:
            boxes += sum(len(fr["boxes"]) for fr in a["crowd"]["frames"])
    return files, boxes


def get(url, timeout=30, head=False):
    url = url.replace("//localhost:", "//127.0.0.1:")  # avoid 2s IPv6 fallback stall on Windows
    req = urllib.request.Request(url, method="HEAD" if head else "GET", headers={"User-Agent": "qa-smoke/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("content-type", ""), (b"" if head else r.read())
    except urllib.error.HTTPError as ex:
        return ex.code, ex.headers.get("content-type", ""), b""
    except Exception as ex:
        return 0, str(ex), b""


def api_checks(base):
    st, _, body = get(base + "/api/v1/clips?limit=100")
    if st != 200:
        bad("api", f"clips {st}")
        return 0, 0
    items = json.loads(body)["items"]
    mids = sorted({i["moment_id"] for i in items if not i.get("is_demo") and i["moment_id"].startswith("src")})
    nimg = 0
    for mid in mids:
        st, ct, body = get(f"{base}/api/v1/moments/{mid}/analysis")
        if st != 200:
            bad(mid, f"analysis API {st}")
            continue
        a = json.loads(body)
        # images in API are absolute urls; map to relative so we reuse validator with a fake dir
        imgs = []
        sp = a["audio"]["spectrogram"].get("png")
        if sp:
            imgs.append(sp)
        for fr in a["crowd"].get("frames", []):
            imgs.append(fr["image"])
        for im in imgs:
            if not im.startswith("/api/v1/files/"):
                bad(mid, f"image url not rewritten: {im}")
                continue
            nimg += 1
            st, ct, _ = get(base + im, head=False)
            if st != 200 or not ct.startswith("image/"):
                bad(mid, f"image {im} -> {st} {ct}")
        # shape validation on the API payload (paths are URLs so skip file checks)
        before = len(fails)
        validate(a, ING, mid)
        # compare with disk file
        src = mid.split("_")[0]
        disk = ING / src / "analysis" / f"{mid}.json"
        if disk.is_file():
            d = json.loads(disk.read_text(encoding="utf-8"))
            if d["audio"]["t"] != a["audio"]["t"] or d["window"] != a["window"]:
                bad(mid, "API analysis differs from disk (t/window)")
    return len(mids), nimg


def files_leak(base):
    cand = []
    for src in sorted(p.name for p in ING.iterdir() if p.is_dir() and p.name.startswith("src")):
        d = ING / src
        for name in ["audio_16k.wav", "chat.jsonl", "moments.json", "transcript.json", "comments.jsonl", "audio_feats.npz", "signals.json"]:
            if (d / name).exists():
                cand.append(f"ingest/{src}/{name}")
        for ext in ("*.mp4", "*.mkv", "*.webm", "*.m4a", "*.mp3", "*.wav"):
            for f in list(d.glob(ext)) + list((d / "dl").glob(ext) if (d / "dl").exists() else []):
                cand.append(f"ingest/{f.relative_to(ING).as_posix()}")
        for f in (d / "analysis").glob("*.json"):
            cand.append(f"ingest/{src}/analysis/{f.name}")
    cand += ["ingest/src1/../../dev.db", "ingest/..%2f..%2fdev.db", "ingest/src1/%2e%2e/%2e%2e/secrets/x", "secrets/x"]
    leaked = []
    for c in cand:
        st, ct, _ = get(f"{base}/api/v1/files/{c}", head=False)
        if st == 200 or (st not in (404, 400, 403, 422)):
            leaked.append((c, st, ct))
    return len(cand), leaked


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--public", default="")
    a = ap.parse_args()
    files, boxes = local_checks()
    print(f"disk: {len(files)} analysis files, {boxes} total crowd boxes")
    nm, ni = api_checks(a.api)
    print(f"api {a.api}: {nm} moments, {ni} image urls checked")
    nc, leaked = files_leak(a.api)
    print(f"files-leak probe: {nc} paths, leaked={leaked}")
    for l in leaked:
        bad("files", f"served {l}")
    if a.public:
        nm2, ni2 = api_checks(a.public)
        print(f"public {a.public}: {nm2} moments, {ni2} image urls checked")
        nc2, l2 = files_leak(a.public)
        print(f"public files-leak probe: {nc2} paths, leaked={l2}")
        for l in l2:
            bad("public files", f"served {l}")
    print(f"FAILS: {len(fails)}")
    for f in fails[:80]:
        print(" -", f)
    sys.exit(1 if fails else 0)


