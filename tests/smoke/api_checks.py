#!/usr/bin/env python
"""Read-only API checks (plus ONE download call on one clip, counts reported before/after).
python api_checks.py [--api URL] [--no-download]"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests" / "contracts"))
sys.path.insert(0, str(REPO / "tests" / "media"))
import media_check as mc  # noqa: E402

FIELDS = ["id", "moment_id", "variant_code", "hook_text", "tags", "status", "rank_score", "hype_score",
          "thumb_url", "video_url", "download_count"]
rows = []


def rec(name, ok, detail=""):
    rows.append((name, "PASS" if ok else "FAIL", detail))


BASE = ""


def get(url, method="GET"):
    if url.startswith("/"):
        url = BASE + url
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "qa-smoke/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def jget(url):
    s, h, b = get(url)
    try:
        return s, json.loads(b)
    except Exception:  # noqa: BLE001
        return s, b[:200]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--public", action="store_true", help="also run public-proxy allowlist checks (403s, tiktok/status, /terms, /privacy)")
    a = ap.parse_args()
    global BASE
    api = a.api.rstrip("/")
    BASE = api
    s, d = jget(f"{api}/api/v1/clips?limit=100")
    items = d["items"]
    rec("list clips 200 + envelope", s == 200 and {"items", "next_cursor", "total"} <= set(d), f"total={d['total']}")
    miss = [(i["id"], [k for k in FIELDS if k not in i]) for i in items if any(k not in i for k in FIELDS)]
    rec("all items have 11 required fields", not miss, str(miss[:2]) or f"{len(items)} items")
    flags = [bool(i.get("is_demo")) for i in items]
    first_demo = flags.index(True) if True in flags else len(flags)
    rec("real clips listed before demo", not any(flags[:first_demo]) and not any(not f for f in flags[first_demo:]),
        f"real={flags.count(False)} demo={flags.count(True)}, first demo at index {first_demo}")
    real = [i for i in items if not i.get("is_demo")]
    rec("30 real clips src1-4 (is_demo=false), all status ready", sum(1 for i in real if i["moment_id"].split("_")[0] in ("src1", "src2", "src3", "src4")) == 30 and all(i["status"] == "ready" for i in real), f"found {len(real)} real (src4+ are additive)")
    for i in real:
        ts, th, _ = get(i["thumb_url"], "GET")
        vs, vh, vb = get(i["video_url"], "GET")
        ct_t, ct_v = th.get("content-type", ""), vh.get("content-type", "")
        rec(f"{i['id']} thumb 200 image/jpeg", ts == 200 and ct_t.startswith("image/jpeg"), f"{ts} {ct_t}")
        rec(f"{i['id']} video 200 video/mp4", vs == 200 and ct_v.startswith("video/mp4"), f"{vs} {ct_v} {len(vb)}B")
    ffp = mc.find_ffprobe()
    pub_root = REPO / "storage" / "published"
    for i in real:
        rel = i["video_url"].split("/api/v1/files/", 1)[1]
        p = pub_root / rel
        if not p.exists():
            rec(f"published file {i['id']}", False, f"missing {p}")
            continue
        lo, hi = {"A": (15, 22), "B": (25, 40)}[i["variant_code"]]
        r = mc.check_mp4(p, i["duration_sec"], tol=1.0) if ffp else None
        ok = bool(r) and lo - 0.5 <= i["duration_sec"] <= hi + 0.5
        rec(f"published ffprobe+dur {i['id']}", ok,
            f"{p.name} dur_sec={i['duration_sec']} " + ("ok" if ok else "; ".join(r.errors if r else ["no ffprobe"])))
        hr = get(i["video_url"], "HEAD")[0]
        rec(f"HEAD video {i['id']}", hr == 200, str(hr))
    # tag filter
    s, d2 = jget(f"{api}/api/v1/clips?tag=drop&limit=100")
    ids = [i for i in d2["items"]] if s == 200 else []
    rec("tag=drop filter", s == 200 and ids and all("drop" in i["tags"] for i in ids), f"{s} n={len(ids)}")
    s, d2 = jget(f"{api}/api/v1/clips?tag=zz_nonexistent_tag")
    rec("tag=nonexistent -> empty", s == 200 and d2["items"] == [] and d2["total"] == 0, f"{s} total={d2.get('total') if isinstance(d2, dict) else d2}")
    s, d2 = jget(f"{api}/api/v1/clips?sort_by=downloads&limit=100")
    for sb in ("downloads", "rank_score", "hype_score", "created_at"):
        s, d2 = jget(f"{api}/api/v1/clips?sort_by={sb}&limit=100")
        key = {"downloads": "download_count"}.get(sb, sb)
        v = [i[key] for i in d2["items"]] if s == 200 else []
        rec(f"sort_by={sb} globally desc", s == 200 and v == sorted(v, reverse=True), f"{s} first={v[:6]}")
    s, d2 = jget(f"{api}/api/v1/clips?include_demo=false&limit=100")
    rec("include_demo=false -> only real (>=30)", s == 200 and d2["total"] >= 30 and not any(i["is_demo"] for i in d2["items"]), f"total={d2.get('total')}")
    s, d2 = jget(f"{api}/api/v1/clips?status=archived&limit=100")
    ids = sorted(i["id"] for i in d2["items"]) if s == 200 else []
    exp = {"src1_m011_A", "src1_m011_B"}
    rec("status=archived -> only v1_ history + src1_m011 A/B (12 now)", len(ids) >= 8 and all(x.startswith("v1_") or x in exp for x in ids) and exp <= set(ids), str(ids))
    s, d2 = jget(f"{api}/api/v1/clips?limit=100")
    ids_def = [i["id"] for i in d2["items"]]
    rec("default list excludes archived", not any(x.startswith("v1_") for x in ids_def), f"total={d2['total']}")
    s, d2 = jget(f"{api}/api/v1/clips?source_type=youtube_vod&limit=100")
    rec("source_type filter", s == 200, f"{s} total={d2.get('total') if isinstance(d2, dict) else d2}")
    # pagination
    s, p1 = jget(f"{api}/api/v1/clips?limit=2")
    if s == 200 and p1.get("next_cursor"):
        s2, p2 = jget(f"{api}/api/v1/clips?limit=2&cursor={p1['next_cursor']}")
        overlap = {i["id"] for i in p1["items"]} & {i["id"] for i in p2["items"]}
        rec("cursor pagination", s2 == 200 and not overlap and p2["items"], f"page2={[i['id'] for i in p2['items']]}")
    # error shapes
    for name, url in [("404 unknown clip", f"{api}/api/v1/clips/nope_x_A"),
                      ("404 unknown source", f"{api}/api/v1/sources/nope"),
                      ("404 unknown route", f"{api}/api/v1/does_not_exist"),
                      ("422 bad sort_by", f"{api}/api/v1/clips?sort_by=bogus")]:
        s, b = jget(url)
        ok = isinstance(b, dict) and isinstance(b.get("error"), dict) and {"code", "message"} <= set(b["error"])
        rec(f"{name} shape {{error:{{code,message}}}}", s in ((404, 400, 422, 403) if a.public else (404, 400, 422)) and ok, f"{s} {json.dumps(b)[:110]}")
    # download: once, on one real clip
    if not a.no_download and real:
        cid = real[0]["id"]
        before = jget(f"{api}/api/v1/clips?limit=100")[1]["items"]
        b0 = next(i["download_count"] for i in before if i["id"] == cid)
        s, h, body = get(f"{api}/api/v1/clips/{cid}/download")
        after = jget(f"{api}/api/v1/clips?limit=100")[1]["items"]
        b1 = next(i["download_count"] for i in after if i["id"] == cid)
        rec(f"download {cid} 200 mp4 + count +1", s == 200 and h.get("content-type", "").startswith("video/mp4")
            and b1 == b0 + 1, f"{s} {h.get('content-type')} {len(body)}B count {b0}->{b1}")
    if a.public:
        def status_of(url, method="GET", data=None):
            req = urllib.request.Request(url, method=method, data=data, headers={"User-Agent": "qa-smoke/1.0", **({"Content-Type": "application/json"} if data else {})})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.status, r.read(20000)
            except urllib.error.HTTPError as e:
                return e.code, e.read(20000)
        # invalid bodies / nonexistent ids on purpose: even if the proxy let them through nothing would be created
        for name, url, m, d, want in [
                ("POST /sources blocked", f"{api}/api/v1/sources", "POST", b"{}", 403),
                ("POST /sources/x/signals blocked", f"{api}/api/v1/sources/qa_nope/signals", "POST", b"{}", 403),
                ("GET tiktok/auth tokenless blocked", f"{api}/api/v1/tiktok/auth", "GET", None, 403),
                ("POST tiktok-draft tokenless blocked", f"{api}/api/v1/clips/qa_nope_A/tiktok-draft", "POST", b"{}", 403),
                ("GET tiktok/status", f"{api}/api/v1/tiktok/status", "GET", None, 200),
                ("GET /terms", f"{api}/terms", "GET", None, 200),
                ("GET /privacy", f"{api}/privacy", "GET", None, 200)]:
            st, body = status_of(url, m, d)
            rec(f"public {name} == {want}", st == want, f"{st} {body[:80]!r}")
        st, body = status_of(f"{api}/api/v1/tiktok/status")
        try:
            j = json.loads(body)
            rec("tiktok/status has no secrets", not any(k in json.dumps(j).lower() for k in ("secret", "access_token", "refresh_token", "client_key")), json.dumps(j)[:120])
            s_ = json.dumps(j).lower()
            rec("tiktok/status trimmed (no account name / clip ids / errors)", "display_name" not in s_ and "clip_id" not in s_ and "publish_id" not in s_ and "spam_risk" not in s_, s_[:120])
        except Exception as ex:  # noqa: BLE001
            rec("tiktok/status json", False, str(ex))
    w = max(len(r[0]) for r in rows)
    for n, st, dd in rows:
        print(f"{n.ljust(w)}  {st}  {dd}")
    return 1 if any(r[1] == "FAIL" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())




