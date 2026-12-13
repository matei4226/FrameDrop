"""Live chat parsing (yt-dlp live_chat.json) and per-message hype scoring. Pure functions."""
from __future__ import annotations

import json
import re
from pathlib import Path

_AMOUNT_RE = re.compile(r"(\d[\d.,]*)")

HYPE_WORDS = {
    # EN
    "lets", "let's", "go", "gg", "pog", "poggers", "pogchamp", "omg", "wow", "insane", "crazy", "fire", "banger",
    "drop", "bass", "goat", "lol", "lmao", "lmfao", "clutch", "hype", "sheesh", "unreal", "wooo", "woo", "yes",
    "yesss", "nice", "epic", "legend", "legendary", "amazing", "incredible", "goosebumps", "chills", "w", "based",
    "cant", "no way", "holy", "damn", "goated", "peak", "cinema", "scream", "encore",
    # RO
    "nebun", "nebunie", "tare", "foc", "bomba", "bomba!", "uau", "beton", "misto", "geniu", "wooow", "hai", "super",
    "excelent", "senzational", "dat", "mortal", "sefule", "ce",
}
HYPE_PHRASES = ("let's go", "lets go", "no way", "holy shit", "oh my god", "hai ca", "ce tare", "ce bomba")
HYPE_EMOJI = set("🔥😂🤣🤯😱👏🙌🎉💥❤💯😍🥳🤩😭💀🚀⚡")


def _runs_text(runs) -> str:
    out = []
    for r in runs or []:
        if "text" in r:
            out.append(r["text"])
        elif "emoji" in r:
            e = r["emoji"]
            if e.get("isCustomEmoji"):
                sc = (e.get("shortcuts") or [""])[0]
                out.append(sc)
            else:
                out.append(e.get("emojiId", ""))
    return "".join(out)


def parse_amount(s: str | None) -> float:
    """'$5.00' -> 5.0, 'RON 10,50' -> 10.5 (currency not converted)."""
    if not s:
        return 0.0
    m = _AMOUNT_RE.search(s.replace("\xa0", " "))
    if not m:
        return 0.0
    num = m.group(1)
    if "," in num and "." in num:
        num = num.replace(",", "") if num.rfind(".") > num.rfind(",") else num.replace(".", "").replace(",", ".")
    elif "," in num:
        head, _, tail = num.rpartition(",")
        num = (head.replace(",", "") + "." + tail) if len(tail) in (1, 2) else num.replace(",", "")
    try:
        return float(num)
    except ValueError:
        return 0.0


def _badges(r: dict) -> list[str]:
    out = []
    for b in r.get("authorBadges") or []:
        br = b.get("liveChatAuthorBadgeRenderer", {})
        icon = (br.get("icon") or {}).get("iconType")
        tip = br.get("tooltip")
        if icon:
            out.append(str(icon).lower())
        elif tip:
            out.append(str(tip).lower())
    return out


def parse_chat_line(obj: dict) -> list[dict]:
    """Parse one live_chat.json object into 0..n normalized messages (t_sec may be negative; caller filters)."""
    rc = obj.get("replayChatItemAction")
    if not rc:
        return []
    ms = rc.get("videoOffsetTimeMsec")
    if ms is None:
        ms = rc.get("offsetTimeMsec")
    try:
        t_sec = int(ms) / 1000.0
    except (TypeError, ValueError):
        return []
    out = []
    for act in rc.get("actions", []):
        item = (act.get("addChatItemAction") or {}).get("item")
        if not item:
            continue
        for kind, r in item.items():
            if kind == "liveChatTextMessageRenderer":
                text, sc, amount = _runs_text((r.get("message") or {}).get("runs")), False, 0.0
            elif kind == "liveChatPaidMessageRenderer":
                text = _runs_text((r.get("message") or {}).get("runs"))
                amount = parse_amount((r.get("purchaseAmountText") or {}).get("simpleText"))
                sc = True
            elif kind == "liveChatPaidStickerRenderer":
                text, sc = "", True
                amount = parse_amount((r.get("purchaseAmountText") or {}).get("simpleText"))
            elif kind == "liveChatMembershipItemRenderer":
                text = _runs_text((r.get("headerSubtext") or {}).get("runs")) or "new member"
                sc, amount = False, 0.0
                out.append({"t_sec": t_sec, "text": text, "author": (r.get("authorName") or {}).get("simpleText", ""),
                            "is_superchat": False, "amount": 0.0, "badges": _badges(r) + ["member_join"]})
                continue
            else:
                continue
            out.append({"t_sec": t_sec, "text": text, "author": (r.get("authorName") or {}).get("simpleText", ""),
                        "is_superchat": sc, "amount": amount, "badges": _badges(r)})
    return out


def parse_live_chat(path: Path, duration: float | None = None) -> list[dict]:
    """Read live_chat.json (jsonl). Negative offsets (pre-stream) are dropped; sorted by t_sec."""
    msgs: list[dict] = []
    try:
        fh = open(path, encoding="utf-8")
    except OSError:
        return []
    with fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            for m in parse_chat_line(obj):
                if m["t_sec"] < 0 or (duration and m["t_sec"] > duration + 1):
                    continue
                msgs.append(m)
    msgs.sort(key=lambda m: m["t_sec"])
    return msgs


def message_hype(text: str) -> float:
    """Lexical hype of one message in [0,1]: caps ratio, !/?, elongation, emoji, RO/EN lexicon."""
    if not text:
        return 0.0
    letters = [c for c in text if c.isalpha()]
    upper = (sum(c.isupper() for c in letters) / len(letters)) if len(letters) >= 4 else 0.0
    excl = min(text.count("!"), 5) / 5.0
    elong = 1.0 if re.search(r"(\w)\1{2,}", text) else 0.0
    emo = min(sum(c in HYPE_EMOJI for c in text), 3) / 3.0
    low = text.lower()
    toks = set(re.findall(r"[\w']+", low))
    hits = len(toks & HYPE_WORDS) + sum(p in low for p in HYPE_PHRASES)
    lex = min(hits, 3) / 3.0
    return float(min(1.0, 0.25 * upper + 0.15 * excl + 0.15 * elong + 0.2 * emo + 0.25 * lex))


def dedupe_key(text: str) -> str:
    """Normalized form for near-duplicate detection: lowercase, letters/digits only, runs collapsed to 2."""
    t = re.sub(r"[^\w]+", "", (text or "").lower())
    return re.sub(r"(.)\1{2,}", r"\1\1", t)


def spam_score(text: str) -> float:
    """0..1: how spam-like a message is (repeated characters, very short, emote-only). 'WWWWW' -> 1.0."""
    t = re.sub(r"\s+", "", text or "")
    if not t:
        return 1.0
    low = t.lower()
    uniq = len(set(low)) / len(low)
    words = re.findall(r"\w+", text.lower())
    s = 0.0
    if len(low) >= 4 and uniq <= 0.4:
        s = 1.0
    elif len(low) <= 3:
        s = 0.7
    elif len(set(words)) <= 1 and len(low) < 8:
        s = 0.6
    return s


def is_informative(text: str) -> bool:
    """Usable as a human-readable 'top message' in a summary."""
    if spam_score(text) >= 0.5:
        return False
    words = re.findall(r"\w+", text or "")
    return len(words) >= 2 or len(text or "") >= 10


def message_boost(m: dict) -> float:
    """Weight multiplier source for super-chats / members / moderators."""
    w = 0.0
    if m.get("is_superchat"):
        w += 3.0 + min(float(m.get("amount") or 0.0), 100.0) / 10.0
    badges = " ".join(m.get("badges") or [])
    if "member" in badges:
        w += 1.0
    if "moderator" in badges:
        w += 0.5
    return w
