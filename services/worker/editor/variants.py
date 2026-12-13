"""variants.json generation: Ollama structured output with validation, retry, deterministic fallback."""
from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from typing import Any

import httpx

from . import config
from .models import CATEGORIES, EMOTIONS, HOOK_MAX_WORDS, HOOK_MIN_WORDS, STYLE_BY_CODE, Tags, Variant, VariantsFile
from .timing import plan_trims, validate_variants

log = logging.getLogger("editor.variants")

_WCH = "A-Za-z0-9ĂÂÎȘȚăâîșțŞŢşţéèà'!?,.-"
# regex-constrained string: exactly 5-8 space separated words (small models ignore the rule in prose)
HOOK = {
    "type": "string",
    "pattern": "^[%s]+( [%s]+){%d,%d}$" % (_WCH, _WCH, HOOK_MIN_WORDS - 1, HOOK_MAX_WORDS - 1),
}

LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "hook_a": HOOK,
        "hook_b": HOOK,
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "emotion": {"type": "string", "enum": list(EMOTIONS)},
        "entities": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
    },
    "required": ["hook_a", "hook_b", "category", "emotion", "entities"],
}

LANG_NAMES = {"ro": "Romanian", "en": "English", "fr": "French", "es": "Spanish", "de": "German", "it": "Italian"}

SYSTEM = (
    "You write short-form video hooks and tags for livestream/music/entertainment highlight clips. "
    "Answer ONLY with JSON matching the schema."
)


def slice_words(transcript: dict, t0: float, t1: float) -> list[dict]:
    out = []
    for seg in transcript.get("segments", []):
        for w in seg.get("words", []) or []:
            if float(w["end"]) > t0 and float(w["start"]) < t1:
                out.append(w)
    return out


def transcript_text(transcript: dict, t0: float, t1: float) -> str:
    txt = " ".join(w["word"].strip() for w in slice_words(transcript, t0, t1))
    return re.sub(r" -(?=\w)", "-", txt)  # ASR emits clitics as separate words: "s -o" -> "s-o"


def top_chat(chat: dict | list, peak: float, n: int = 25) -> list[str]:
    msgs = chat.get("messages", []) if isinstance(chat, dict) else chat
    msgs = sorted(msgs, key=lambda m: abs(float(m.get("t_sec", 0)) - peak))[:n]
    return [str(m.get("text", "")).strip()[:120] for m in msgs if str(m.get("text", "")).strip()]


FILM_POLICY = (
    "FILM MODE: this is a scene from a film. Build hooks from the 'key moment (user label)' (primary) and from real "
    "transcript lines (secondary). Prefer a short verbatim or near-verbatim quote copied from the transcript for hook_a "
    "(a punchy line, e.g. a repeated shout) and the label's event plus a quoted line for hook_b. Never build a hook from "
    "a single uncertain or odd word; every word must come from the label or the transcript. No weather, no actions or "
    "details that are not in the label or transcript. Do not use colons or guillemets; separate with a comma or a dash-free pause. "
)


def build_prompt(moment: dict, transcript: dict, chat: dict | list, meta: dict | None, artist: str | None = None,
                 extra_context: str = "") -> str:
    start, end, peak = moment["start_sec"], moment["end_sec"], moment["peak_sec"]
    title = (meta or {}).get("title", "")
    lang_code = str(transcript.get("language") or (meta or {}).get("language") or "en")
    lang = LANG_NAMES.get(lang_code, lang_code)
    return (
        f"Source title: {title}\n"
        + (f"Performing artist (confirmed): {artist}\n" if artist else "")
        + f"Moment context: {moment.get('context_summary', '')}\n"
        + (f"Analysis and viewer comments about this moment:\n{extra_context[:1500]}\n" if extra_context else "")
        + f"Peak at {peak}s (window {start}-{end}s).\n"
        f"Transcript around the moment: {transcript_text(transcript, start, end)[:1200]}\n"
        f"Live chat near the peak: {' | '.join(top_chat(chat, peak))[:1200]}\n\n"
        "Task: write two short on-screen hook lines for a vertical video clip of this moment.\n"
        "- hook_a: a punchy reaction to what just happened (fast hook).\n"
        "- hook_b: setup with stakes or contrast, before the payoff (story hook).\n"
        f"Write the hooks in {lang} (the language spoken in the stream); category/emotion values stay in English exactly as listed. "
        f"Each hook is ONE natural sentence of {HOOK_MIN_WORDS}-{HOOK_MAX_WORDS} words, readable in under 1.5 s, "
        "STRICT GROUNDING: use only facts, names and words that appear in the transcript, chat, context or artist above. "
        "Do NOT invent events, weather, props, actions or emotions (no rain, no microphone stories, nobody 'got scared'). "
        "Prefer concrete words actually said or chanted in the transcript/chat. "
        "No generic filler ('acest moment', 'moment magic', 'pur magic', 'incredibil', 'look what happened'). "
        + (FILM_POLICY if "key moment (user label)" in extra_context else "")
        + "Never copy a chat message verbatim. Use correct grammar and correct diacritics (ă â î ș ț) in Romanian.\n"
        f"category is one of {list(CATEGORIES)}; emotion is one of {list(EMOTIONS)}. "
        "entities: real artist/track/event names literally present in the inputs, else [].\n"
        'Example output (English example, yours must be in the stream language): '
        '{"hook_a": "The bass drops and everyone loses it", '
        '"hook_b": "Thirty seconds of silence before the explosion", "category": "drop", '
        '"emotion": "hype", "entities": []}'
    )


def _norm(text: str) -> str:
    """lowercase, strip accents/punctuation, collapse letter elongation ('BAAAA' -> 'ba')."""
    t = unicodedata.normalize("NFKD", str(text).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"(.)\1{2,}", r"\1", t)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def copies_chat(hook: str, chat: dict | list) -> str | None:
    """Return the offending chat message if the hook is a substring of it (or contains a >=3 word message)."""
    h = _norm(hook)
    if not h:
        return None
    msgs = chat.get("messages", []) if isinstance(chat, dict) else chat
    for m in msgs:
        raw = str(m.get("text", "")).strip()
        n = _norm(raw)
        if not n:
            continue
        if h in n or (len(n.split()) >= 3 and n in h):
            return raw
    return None


BANNED_PHRASES = (
    "moment magic", "momentul magic", "pur magic", "acest moment", "momentul perfect", "moment unic",
    "nu o sa crezi", "nu vei crede", "uite ce s a intamplat", "look what happened", "you won t believe",
    "incredibil", "de necrezut", "wow", "mind blowing",
)
# ASCII-folded Romanian forms that must carry diacritics (in -> în, si -> și, canta -> cântă ...)
_RO_UNACCENTED = {"in", "si", "cand", "canta", "creste", "multimea", "toata", "toti", "tara", "ramane", "intr", "striga"}
# neutral words allowed even if absent from the sources (function words, generic scene words)
ALLOW = {
    "this", "that", "with", "from", "when", "then", "they", "have", "what", "your", "just", "here", "there",
    "iar", "dar", "sau", "apoi", "acum", "aici", "este", "sunt", "fost", "mai", "tot", "toti", "toata", "lumea",
    "care", "pentru", "dupa", "inainte", "cand", "unde", "cine", "cum", "nici", "doar", "chiar", "foarte",
    "publicul", "multimea", "scena", "sala", "urla", "canta", "cant", "striga", "cant", "strigat", "cantat", "unison",
    "festival", "festivalul", "concert", "melodia", "piesa", "refren", "show", "live", "boom", "haos", "total",
}
MAX_UNGROUNDED = int(os.environ.get("EDITOR_MAX_UNGROUNDED", "2"))


def repeated_ratio(text: str) -> float:
    toks = _norm(text).split()
    return 0.0 if not toks else 1.0 - len(set(toks)) / len(toks)


def _collapse_repeats(words: list[dict]) -> list[dict]:
    """Drop consecutive duplicate words ('da, da, da' -> 'da')."""
    out: list[dict] = []
    for w in words:
        if out and _norm(out[-1]["word"]) == _norm(w["word"]):
            continue
        out.append(w)
    return out


def _stem(w: str) -> str:
    return w if len(w) < 6 else w[:5]


def grounding_vocab(moment: dict, transcript: dict, chat: dict | list, meta: dict | None, artist: str | None,
                    extra_context: str = "") -> set[str]:
    msgs = chat.get("messages", []) if isinstance(chat, dict) else chat
    parts = [
        extra_context,
        transcript_text(transcript, float(moment["start_sec"]) - 10, float(moment["end_sec"]) + 10),
        " ".join(str(m.get("text", "")) for m in msgs),
        str(moment.get("context_summary", "")),
        str((meta or {}).get("title", "")), str((meta or {}).get("channel", "")), artist or "",
    ]
    toks = _norm(" ".join(parts)).split()
    nums = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
    toks += [nums[int(t)] for t in toks if t.isdigit() and int(t) <= 10]  # '7 people' grounds 'seven'
    return {_stem(w) for w in toks} | {"=" + w for w in toks}  # '=word' entries: full forms, for the long-token check


def grounding_text(moment: dict, transcript: dict, chat: dict | list, meta: dict | None, artist: str | None,
                   extra_context: str = "") -> str:
    msgs = chat.get("messages", []) if isinstance(chat, dict) else chat
    return _norm(" ".join([
        extra_context,
        transcript_text(transcript, float(moment["start_sec"]) - 10, float(moment["end_sec"]) + 10),
        " ".join(str(m.get("text", "")) for m in msgs), str(moment.get("context_summary", "")),
        str((meta or {}).get("title", "")), str((meta or {}).get("channel", "")), artist or ""]))


def check_grounding(hook: str, vocab: set[str], lang: str = "ro", text: str = "") -> str | None:
    """Return a rejection reason, or None if the hook only uses grounded content."""
    n = _norm(hook)
    for b in BANNED_PHRASES:
        if b in n:
            return f"banned filler phrase {b!r}"
    if repeated_ratio(hook) > 0.5 and not (text and n in text):  # a verbatim repeated shout ("fugi fugi fugi") is fine
        return "too many repeated words"
    glued = re.findall(r"\b\w*[a-zăâîșț][A-ZĂÂÎȘȚ][a-zăâîșț]\w*\b", hook)
    if glued:
        return f"malformed words (missing space?): {glued}"
    toks = n.split()
    if lang == "ro":
        bare = [t for t in toks if t in _RO_UNACCENTED]
        if bare and not re.search("[ăâîșțĂÂÎȘȚşţ]", hook):
            return f"Romanian words must carry diacritics: {bare}"
    def _grounded(t: str) -> bool:
        if _stem(t) not in vocab:
            return False
        if len(t) >= 7 and ("=" + t) not in vocab:  # long word sharing only a 5-letter stem: 'barcarea' vs 'barca'
            return any(f[1:].startswith(_stem(t)) and abs(len(f) - 1 - len(t)) <= 2 for f in vocab if f[:1] == "=")
        return True

    ungrounded = [t for t in toks if len(t) >= 4 and t not in ALLOW and not _grounded(t)
                  and not re.fullmatch(r"\d+", t)]
    # long unknown tokens are usually glued/garbled words ('deexplozie'): count them double
    if sum(MAX_UNGROUNDED + 1 if len(t) >= 9 else 1 for t in ungrounded) > MAX_UNGROUNDED:
        return (f"words not found in the transcript, chat, context or metadata: {ungrounded}; "
                "only use facts and words that appear in the inputs, do not invent events, weather or props")
    return None


def _junk_entity(e: str) -> bool:
    """Chat chants / shouting are not entities: elongated letters, or long all-caps strings."""
    return (bool(re.search(r"(.)\1{2,}", e, re.I)) or (e.isupper() and len(e) > 4)
            or not e[:1].isupper() or not re.search(r"[A-Za-z]", e))  # common nouns, years


def dedupe_entities(ents: list[str]) -> list[str]:
    out: list[str] = []
    for e in ents:
        le = e.lower()
        if any(le != o.lower() and le in o.lower() for o in ents):
            continue  # a longer entity contains this one ('Xavier' in 'Xaviersobased')
        if le not in (o.lower() for o in out):
            out.append(e)
    return out


def _clean_hook(h) -> str:
    if isinstance(h, list):
        h = " ".join(str(x) for x in h)
    return " ".join(str(h).strip().strip("\"'`").split())


def call_ollama(prompt: str, model: str, host: str, timeout: float | None = None) -> dict[str, Any]:
    body = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        "stream": False,
        "think": False,
        "format": LLM_SCHEMA,
        "options": {"temperature": 0.2, "num_ctx": 4096},
        "keep_alive": config.ollama_keep_alive(),
    }
    r = httpx.post(f"{host}/api/chat", json=body, timeout=timeout or config.ollama_timeout())
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"])


def assemble(moment: dict, raw: dict, trims: dict, model: str, fallback: bool, duration: float | None,
             chat: dict | list | None = None, artist: str | None = None,
             grounding: tuple[set[str], str, str] | None = None) -> VariantsFile:
    peak = float(moment["peak_sec"])
    variants = []
    for code, hook in (("A", raw["hook_a"]), ("B", raw["hook_b"])):
        s, e = trims[code]
        variants.append(
            Variant(
                variant_code=code, style=STYLE_BY_CODE[code], hook_text=_clean_hook(hook),
                trim_start_sec=s, trim_end_sec=e,
                start_on_peak=(code == "A" and peak - s <= 3.0),
            )
        )
    placeholders = {"artist", "track", "scene", "track/scene", "track_or_scene", "event", "event_name", "unknown", "none"}
    ents = [str(x).strip() for x in raw.get("entities", [])
            if str(x).strip() and str(x).strip().lower() not in placeholders]
    if grounding is not None:  # keep only entities that literally appear in the inputs
        ents = [e for e in ents if _norm(e) and _norm(e) in grounding[1] and not _junk_entity(e)]
    if grounding is not None:  # a non-artist entity must be mentioned at least twice in transcript/chat
        ents = [e for e in ents if len(re.findall(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(_norm(e)), grounding[1])) >= 2]
    if artist:  # ground truth artist goes first
        ents = [artist] + [e for e in ents if e.lower() != artist.lower()]
    ents = dedupe_entities(ents)[:3]
    vf = VariantsFile(
        moment_id=moment["moment_id"], model=model, fallback=fallback, variants=variants,
        tags=Tags(category=raw["category"], emotion=raw["emotion"], entities=ents),
    )
    validate_variants(vf, moment, duration)
    if chat is not None and not fallback:
        for v in vf.variants:
            hit = copies_chat(v.hook_text, chat)
            if hit:
                raise ValueError(f"hook {v.hook_text!r} copies chat message {hit!r}; write an original line")
    if grounding is not None and not fallback:
        for v in vf.variants:
            why = check_grounding(v.hook_text, grounding[0], grounding[2], grounding[1])
            if why:
                raise ValueError(f"hook {v.hook_text!r} rejected: {why}")
    return vf


# ---------------------------------------------------------------- fallback

_CAT_KW = [
    ("drop", r"\b(drop|bass)\b"), ("crowd_roar", r"\b(crowd|roar)\b"), ("punchline", r"\b(punchline|joke)\b"),
    ("plot_twist", r"\b(twist|reveal)\b"), ("chorus_peak", r"\b(chorus|sing|singalong)\b"),
    ("backstage_moment", r"\b(backstage)\b"),
]
_EMO_KW = [("funny", r"\b(lol|lmao|haha|funny|joke)\b"), ("shock", r"\b(shock|wtf|omg|what)\b"),
           ("wholesome", r"\b(aww|wholesome|love)\b"), ("intense", r"\b(intense|insane)\b")]
_FALLBACK_HOOKS = ("Wait for the moment everything changes", "Nobody expected how this ends")


def _fit_words(words: list[str]) -> str | None:
    words = [w for w in words if re.search(r"\w", w)]
    if len(words) < HOOK_MIN_WORDS:
        return None
    return " ".join(words[:HOOK_MAX_WORDS]).rstrip(",;:-")


_STOP = {"the", "a", "an", "at", "of", "to", "and", "or", "in", "on", "for", "with", "is", "this", "that",
         "si", "și", "de", "la", "in", "în", "cu", "sa", "să", "ca", "că", "pe", "un", "o", "cum"}


def _sentences(transcript: dict, t0: float, t1: float) -> list[tuple[float, float, list[str]]]:
    out, cur = [], []
    for w in _collapse_repeats(slice_words(transcript, t0, t1)):
        cur.append(w)
        if re.search(r"[.!?]$", w["word"].strip()):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [(float(c[0]["start"]), float(c[-1]["end"]), [x["word"].strip() for x in c],
             sum(float(x.get("prob", 1.0)) for x in c) / len(c)) for c in out]


_PROFANITY = re.compile(r"\b(fuck\w*|shit\w*|bitch\w*|dick|pula|pizd\w*|muie|futut\w*|cacat)\b", re.I)
_EN_WORDS = {"the", "this", "that", "you", "what", "did", "are", "was", "with", "your", "okay", "like", "feel"}


def _usable_sentence(x, lang: str) -> bool:
    """Skip profanity, low-confidence ASR and wrong-language (e.g. sung English lyrics in a Romanian stream)."""
    text = " ".join(x[2])
    if repeated_ratio(text) > 0.5 or _PROFANITY.search(text) or (len(x) > 3 and x[3] < 0.6):
        return False
    if lang == "ro" and sum(w.lower().strip(",.!?'") in _EN_WORDS for w in x[2]) >= 2:
        return False
    return True


def _trunc(words: list[str]) -> str | None:
    words = [w for w in words if re.search(r"\w", w)][:HOOK_MAX_WORDS]
    if repeated_ratio(" ".join(words)) > 0.5:
        return None
    while len(words) > HOOK_MIN_WORDS and words[-1].lower().strip(",;:.!?") in _STOP:
        words.pop()
    return _fit_words(words)


def _template_hooks(lang: str, artist: str | None, meta: dict | None) -> tuple[str, str]:
    """Neutral, fact-free hooks used when the transcript window has no usable sentence."""
    channel = str((meta or {}).get("channel") or "").strip()
    if artist:  # 'Albert NBN / Beto' -> 'Beto': keep the hooks within 5-8 words
        artist = artist.split("/")[-1].strip()
    who = artist or channel
    if lang == "ro":
        if artist:
            return f"{artist} în direct pe scenă", f"Publicul vibrează cu {artist}, în direct"
        if channel:
            return f"Direct de la {channel}", f"Atmosferă de festival, în direct de la {channel}"
        return "Atmosferă de festival în direct", "Publicul vibrează, în direct pe scenă"
    if who:
        return f"Live on stage with {who}", f"The crowd goes wild with {who}"
    return "Live from the festival stage tonight", "The crowd reacts live on stage"


def _pick_hooks(transcript: dict, start: float, end: float, peak: float, ctx: str,
                lang: str = "en", artist: str | None = None, meta: dict | None = None) -> tuple[str, str]:
    sents = [x for x in _sentences(transcript, start, end) if _usable_sentence(x, lang)]
    ok = [x for x in sents if HOOK_MIN_WORDS <= len(x[2]) <= HOOK_MAX_WORDS]
    # A: short and punchy, the sentence at/after the peak (shortest wins ties on proximity)
    near = sorted(ok, key=lambda x: (abs(x[0] - peak) if x[1] < peak else max(0.0, x[0] - peak)))
    a = min(near[:3], key=lambda x: len(x[2])) if near else None
    # B: more context, a different and longer sentence (prefer one leading up to the peak)
    rest = [x for x in ok if x is not a and len(x[2]) > (len(a[2]) if a else 0)]
    b = next((x for x in reversed(rest) if a is None or x[1] <= a[0] + 0.01), None) or (rest[-1] if rest else None)
    hook_a = " ".join(a[2]).rstrip(",;:") if a else None
    hook_b = " ".join(b[2]).rstrip(",;:") if b else None
    if not hook_a:
        hook_a = _trunc([w for x in sents if x[1] >= peak for w in x[2]])
    if not hook_b:
        hook_b = _trunc([w for x in sents if x[1] < peak for w in x[2]][-HOOK_MAX_WORDS:])
    t_a, t_b = _template_hooks(lang, artist, meta)
    hook_a = hook_a or t_a
    if not hook_b or hook_b == hook_a:
        hook_b = t_b if t_b != hook_a else t_a + "!"
    ok = lambda h: HOOK_MIN_WORDS <= len(h.split()) <= HOOK_MAX_WORDS
    if not ok(hook_a):
        hook_a = "Atmosferă de festival în direct" if lang == "ro" else "Live from the festival stage tonight"
    if not ok(hook_b) or hook_b == hook_a:
        hook_b = "Publicul vibrează, în direct pe scenă" if lang == "ro" else "The crowd reacts live on stage"
    return hook_a, hook_b


def fallback_raw(moment: dict, transcript: dict, chat: dict | list, meta: dict | None,
                 artist: str | None = None) -> dict:
    peak = float(moment["peak_sec"])
    start, end = float(moment["start_sec"]), float(moment["end_sec"])
    ctx = str(moment.get("context_summary", ""))
    chat_txt = " ".join(top_chat(chat, peak)).lower()
    blob = f"{ctx} {chat_txt}".lower()

    sb = moment.get("signal_breakdown") or {}
    cat = next((c for c, p in _CAT_KW if re.search(p, blob)), None)
    if cat is None:
        cat = "drop" if sb.get("bass_score", 0) >= sb.get("crowd_burst", 0) else "crowd_roar"
    emo = next((e for e, p in _EMO_KW if re.search(p, blob)), "hype")

    lang = str(transcript.get("language") or (meta or {}).get("language") or "en")
    hook_a, hook_b = _pick_hooks(transcript, start, end, peak, ctx, lang, artist, meta)
    entities: list[str] = []  # artist (if known) is added by assemble()
    return {"hook_a": hook_a, "hook_b": hook_b, "category": cat, "emotion": emo, "entities": entities}


def artist_for(moment: dict, ground_truth: dict | None) -> str | None:
    """Artist whose set contains the moment peak (docs/contracts/ground_truth.json), else None."""
    if not ground_truth:
        return None
    sets = (ground_truth.get(moment.get("source_id", "")) or {}).get("sets", [])
    peak = float(moment["peak_sec"])
    for st in sets:
        if st["start_sec"] <= peak <= st["end_sec"] and "unidentified" not in st["artist"].lower():
            return st["artist"]
    return None


def generate_variants(moment: dict, transcript: dict, chat: dict | list, meta: dict | None = None,
                      duration: float | None = None, use_llm: bool = True,
                      ground_truth: dict | None = None, hook_transcript: dict | None = None,
                      extra_context: str = "", hook_override: dict | None = None) -> VariantsFile:
    """`hook_transcript` (e.g. ASR-filtered) feeds prompt/grounding/fallback only; trims use the full transcript."""
    model, host = config.ollama_model(), config.ollama_host()
    words = slice_words(transcript, float(moment["start_sec"]) - 10, float(moment["end_sec"]) + 10)
    trims = plan_trims(moment, words, duration)
    artist = artist_for(moment, ground_truth)
    lang = str(transcript.get("language") or (meta or {}).get("language") or "en")
    if hook_override:  # curated hooks (hooks_override.json): no LLM, no grounding filter, still length/trim validated
        raw = {"hook_a": hook_override["A"], "hook_b": hook_override["B"],
               "category": hook_override["category"], "emotion": hook_override["emotion"],
               "entities": hook_override.get("entities", [])}
        vf = assemble(moment, raw, trims, model, False, duration, None, artist, None)
        vf.hook_source = "curated"
        return vf
    transcript = hook_transcript if hook_transcript is not None else transcript
    grounding = (grounding_vocab(moment, transcript, chat, meta, artist, extra_context),
                 grounding_text(moment, transcript, chat, meta, artist, extra_context), lang)
    if use_llm:
        prompt = build_prompt(moment, transcript, chat, meta, artist, extra_context)
        note = ""
        for attempt in (1, 2):  # one retry
            try:
                raw = call_ollama(prompt + note, model, host)
                return assemble(moment, raw, trims, model, False, duration, chat, artist, grounding)
            except Exception as exc:  # network, JSON, pydantic, trim validation
                log.warning("ollama attempt %d failed: %s", attempt, str(exc)[:300])
                note = f"\n\nYour previous answer was rejected ({str(exc)[:350]}). Fix it: hooks need 5-8 words, must not repeat chat messages, and may only use facts from the inputs."
    raw = fallback_raw(moment, transcript, chat, meta, artist)
    return assemble(moment, raw, trims, "fallback-template", True, duration, None, artist, grounding)
