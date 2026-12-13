#!/usr/bin/env python
"""Catalog quality/consistency: current (highest-version) manifests of every moment with clips.
Checks: variants_vN vs clip_manifest_vN, durations, ffprobe/faststart, hooks (Romanian, no verbatim chat,
A != B, no token repetition), entities (artist first, max 3). python quality_check.py [--snapshot-v1]"""
import hashlib, json, re, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO/"tests"/"contracts"), str(REPO/"tests"/"media"), str(REPO/"tests"/"smoke")]
import contract_validators as cv, media_check as mc
from smoke_runner import latest_only

RO_STOP = {"și","si","de","la","cu","pe","în","in","că","ca","e","nu","un","o","să","sa","mai","care","este","sunt","ce","se","din","pentru","dar","am","ai","a","îl","mă","te","eu","tu","el","ea"}
def toks(s): return re.findall(r"[\wăâîșțşţ]+", s.lower())
bad=[]; notes=[]
def chk(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
    if not ok: bad.append((name, detail))

mfs = latest_only(sorted((REPO/"storage"/"clips").glob("src*/*/clip_manifest*.json")))
ARCHIVED = {"src1_m011"}  # replaced by m012, not served
for mf in mfs:
    if mf.parent.name in ARCHIVED:
        continue
    sid, mid = mf.parent.parent.name, mf.parent.name
    m = json.loads(mf.read_text(encoding="utf-8"))
    suffix = re.search(r"(_v\d+)?\.json$", mf.name).group(1) or ""
    vf = mf.parent / f"variants{suffix}.json"
    moments = json.loads((REPO/"storage"/"ingest"/sid/"moments.json").read_text(encoding="utf-8"))
    mom = next((x for x in moments if x["moment_id"] == mid), None)
    tag = f"{mid}{suffix or '(v1)'}"
    chk(f"{tag} moment exists in current moments.json", mom is not None)
    if not vf.exists():
        chk(f"{tag} variants file", False, f"missing {vf.name}"); continue
    v = json.loads(vf.read_text(encoding="utf-8"))
    r = cv.validate_variants(v, mom); chk(f"{tag} variants contract", bool(r), "; ".join(r.errors[:2]))
    r = cv.validate_manifest(m, mf.name, mom); chk(f"{tag} manifest contract", bool(r), "; ".join(r.errors[:2]))
    vb = {x["variant_code"]: x for x in v["variants"]}
    hooks = {}
    for c in m["clips"]:
        x = vb.get(c["variant_code"]); code = c["variant_code"]
        hooks[code] = c["hook_text"]
        chk(f"{tag}/{code} hook == variants hook", x is not None and x["hook_text"] == c["hook_text"])
        chk(f"{tag}/{code} duration_sec == trim span", x is not None and abs(c["duration_sec"] - (x["trim_end_sec"]-x["trim_start_sec"])) < 0.05,
            f"manifest {c['duration_sec']} vs trim {x and round(x['trim_end_sec']-x['trim_start_sec'],2)}")
        p = mf.parent / c["mp4"]
        for k in ("ass", "thumb"):
            chk(f"{tag}/{code} {k} exists", (mf.parent / c[k]).exists())
        rr = mc.check_mp4(p, c["duration_sec"], tol=1.0); chk(f"{tag}/{code} ffprobe 1080x1920 h264/aac faststart + dur", bool(rr), "; ".join(rr.errors[:2]))
        lo, hi = cv.VARIANT_RANGES[code]; chk(f"{tag}/{code} duration in [{lo},{hi}]", lo-0.5 <= c["duration_sec"] <= hi+0.5, str(c["duration_sec"]))
        h = c["hook_text"]; t = toks(h)
        chk(f"{tag}/{code} hook 5-8 words", 5 <= len(h.split()) <= 8, repr(h))
        rep = [w for i, w in enumerate(t[1:], 1) if w == t[i-1]]
        chk(f"{tag}/{code} no immediate token repetition", not rep, repr(h))
        cnt = {w: t.count(w) for w in set(t) if len(w) > 2}
        chk(f"{tag}/{code} no token used 3+ times", max(cnt.values(), default=0) < 3, repr(h))
        ro = bool(re.search(r"[ăâîșțşţ]", h.lower())) or bool(set(t) & RO_STOP)
        try:
            lang = json.loads((REPO/"storage"/"ingest"/sid/"meta.json").read_text(encoding="utf-8")).get("language")
        except Exception:
            lang = None
        if lang in (None, "ro") and sid != "src3":  # src3 = English/Spanish song, hooks are English by design
            chk(f"{tag}/{code} hook looks Romanian", ro, repr(h))
        # verbatim chat copy
        cs = REPO/"storage"/"ingest"/sid/f"chat_slice_{mid}.json"
        if cs.exists():
            msgs = [mm["text"].strip().lower() for mm in json.loads(cs.read_text(encoding="utf-8"))["messages"]]
            hit = [mm for mm in msgs if mm and (mm == h.lower().strip() or (len(toks(mm)) >= 3 and mm in h.lower()))]
            chk(f"{tag}/{code} hook not verbatim chat message", not hit, repr(hit[:1]))
    if set(hooks) == {"A", "B"}:
        chk(f"{tag} hook A != B", hooks["A"].strip().lower() != hooks["B"].strip().lower(), repr(hooks))
    ents = v["tags"]["entities"]
    chk(f"{tag} entities <= 3", len(ents) <= 3, str(ents))
    if len(ents) > 3: notes.append(f"{tag} entities {ents}")
    if not ents: notes.append(f"{tag} no entities")
    # moment-vs-trim sanity when moments v2
print(f"\n{len(mfs)} current manifests checked; FAILS={len(bad)}")
for n, d in bad: print("  FAIL", n, d)
print("notes:", notes)
if "--snapshot-v1" in sys.argv:
    snap = {p.relative_to(REPO).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((REPO/"storage"/"clips"/"_v1").rglob("*")) if p.is_file()}
    snap.update({p.relative_to(REPO).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((REPO/"storage"/"ingest").glob("src*/*_v1*")) if p.is_file()})
    out = REPO/"storage"/"qa"/"tmp"/"v1_baseline.json"
    if out.exists():
        old = json.loads(out.read_text()); ch = [k for k in old if old[k] != snap.get(k)]
        print("v1 intact:", not ch, "changed/removed:", ch[:5], "new:", [k for k in snap if k not in old][:5])
    else:
        out.write_text(json.dumps(snap, indent=1)); print(f"v1 baseline recorded: {len(snap)} files")
sys.exit(1 if bad else 0)
