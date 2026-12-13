import re

import pytest

from editor import variants as V
from editor.ass import build_ass, caption_events, clip_words, escape_ass, fmt_time, group_words
from editor.models import VariantsFile
from editor.timing import check_trim, plan_trims, to_clip_local, validate_variants


# ---- time mapping
def test_clip_local_mapping(words):
    assert to_clip_local(34.5, 26.5) == pytest.approx(8.0)
    cw = clip_words(words, 26.5, 44.5)
    drop = next(w for w in cw if w["word"] == "DROP")
    assert drop["start"] == pytest.approx(8.0)
    assert all(0 <= w["start"] < w["end"] <= 18.0 for w in cw)
    # words entirely outside the window are dropped, partial ones clamped
    assert not any(w["word"] == "Okay" for w in cw)
    assert clip_words(words, 24.2, 30)[0]["start"] == 0.0


def test_fmt_time():
    assert fmt_time(0) == "0:00:00.00"
    assert fmt_time(3725.5) == "1:02:05.50"


# ---- ASS
def test_escape():
    assert escape_ass("a{\\b1}b") == "a(/b1)b"
    assert escape_ass("x\ny") == "x\\Ny"
    assert "{" not in escape_ass("{x}")


def test_grouping_sizes(words):
    groups = group_words(clip_words(words, 20, 52))
    assert all(1 <= len(g) <= 4 for g in groups)
    assert sum(len(g) for g in groups) == len(words)


def test_ass_structure(words):
    ass = build_ass("Three seconds before everything breaks", words, 26.5, 44.5)
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert ass.count("\nStyle: ") == 3
    hook_lines = [l for l in ass.splitlines() if ",Hook," in l or ",HookSmall," in l]
    assert len(hook_lines) == 2
    caps = [l for l in ass.splitlines() if ",Caption," in l]
    assert caps and all(re.match(r"Dialogue: 0,\d+:\d\d:\d\d\.\d\d,\d+:\d\d:\d\d\.\d\d,Caption", l) for l in caps)
    # exactly one highlighted word per caption event
    assert all(l.count("&H0000E5FF&") == 1 for l in caps)
    # first DROP caption starts at clip-local 8.00
    assert any(",0:00:08.00," in l and "DROP" in l for l in caps)


def test_ass_no_speech():
    ass = build_ass("Hook only clip with no speech", [], 0, 18)
    assert not [l for l in ass.splitlines() if l.startswith("Dialogue") and ",Caption," in l]
    assert any(",Hook," in l for l in ass.splitlines())


def test_events_non_overlapping(words):
    ev = caption_events(clip_words(words, 20, 52))
    for (a0, a1, _), (b0, _, _) in zip(ev, ev[1:]):
        assert a1 <= b0 + 1e-6
    assert all(e[1] > e[0] for e in ev)


# ---- trims
def test_plan_trims_golden(moment, words):
    t = plan_trims(moment, words, duration=60.0)
    for code in "AB":
        assert not check_trim(code, *t[code], moment, 60.0), t
    assert 15 <= t["A"][1] - t["A"][0] <= 22
    assert 25 <= t["B"][1] - t["B"][0] <= 40


def test_plan_trims_short_video_and_edges(moment):
    m = dict(moment, start_sec=2.0, end_sec=20.0, peak_sec=3.0)
    t = plan_trims(m, [], duration=40.0)
    assert t["A"][0] >= 0 and t["B"][1] <= 40.0
    for code in "AB":
        assert not check_trim(code, *t[code], m, 40.0)


def test_check_trim_rejects(moment):
    assert check_trim("A", 0, 10, moment)  # too short + no peak
    assert check_trim("A", 5.0, 23.0, moment)  # starts >10 s before start_sec(20)? lo=10
    assert check_trim("B", 26.5, 58.5, moment, duration=50.0)  # beyond duration
    assert not check_trim("B", 20, 52, moment, 60.0)


def _vf(hook="Three seconds before everything breaks", **kw):
    d = {
        "moment_id": "golden_m001", "model": "m", "fallback": False,
        "variants": [
            {"variant_code": "A", "style": "fast_hook", "hook_text": hook, "trim_start_sec": 32.5,
             "trim_end_sec": 50.5, "start_on_peak": True},
            {"variant_code": "B", "style": "story_context", "hook_text": "Setup that pays off in one drop",
             "trim_start_sec": 20, "trim_end_sec": 52, "start_on_peak": False},
        ],
        "tags": {"category": "drop", "emotion": "hype", "entities": []},
    }
    d.update(kw)
    return d


def test_variants_model_and_hook_rules(moment):
    vf = VariantsFile.model_validate(_vf())
    validate_variants(vf, moment, 60.0)
    with pytest.raises(ValueError):
        VariantsFile.model_validate(_vf(hook="Too short"))
    with pytest.raises(ValueError):
        VariantsFile.model_validate(_vf(hook="one two three four five six seven eight nine"))
    bad = _vf(tags={"category": "nope", "emotion": "hype", "entities": []})
    with pytest.raises(ValueError):
        VariantsFile.model_validate(bad)


# ---- fallback / LLM paths
def test_fallback_when_ollama_down(moment, transcript, chat, monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:9")  # closed port
    vf = V.generate_variants(moment, transcript, chat, None, 60.0)
    assert vf.fallback is True
    validate_variants(vf, moment, 60.0)
    assert vf.tags.category == "drop"
    for v in vf.variants:
        assert 5 <= len(v.hook_text.split()) <= 8


def test_fallback_invalid_llm_output_then_valid(moment, transcript, chat, monkeypatch):
    calls = []

    def fake(prompt, model, host, timeout=0):
        calls.append(1)
        if len(calls) == 1:
            return {"hook_a": "bad", "hook_b": ["bad"], "category": "drop", "emotion": "hype", "entities": []}
        return {"hook_a": ["Three","two","one","drop","it","now"], "hook_b": "Are you ready for this drop",
                "category": "drop", "emotion": "hype", "entities": ["Drop", "Zzz"]}

    monkeypatch.setattr(V, "call_ollama", fake)
    vf = V.generate_variants(moment, transcript, chat, None, 60.0)
    assert len(calls) == 2 and vf.fallback is False and vf.tags.entities == ["Drop"]


def test_fallback_after_two_invalid(moment, transcript, chat, monkeypatch):
    monkeypatch.setattr(V, "call_ollama", lambda *a, **k: {"hook_a": "x", "hook_b": "y", "category": "drop",
                                                           "emotion": "hype", "entities": []})
    assert V.generate_variants(moment, transcript, chat, None, 60.0).fallback is True


def test_fallback_empty_transcript(moment, monkeypatch):
    vf = V.generate_variants(moment, {"segments": []}, {"messages": []}, None, 60.0, use_llm=False)
    assert vf.fallback and vf.variants[0].hook_text != vf.variants[1].hook_text


def test_fallback_hooks_are_sentences(moment, transcript):
    vf = V.generate_variants(moment, transcript, {"messages": []}, None, 60.0, use_llm=False)
    assert vf.variants[0].hook_text == "Three, two, one, DROP IT!"
    assert vf.variants[1].hook_text.startswith("Okay everybody")


def test_versioning_never_overwrites(tmp_path):
    from editor.pipeline import _version_suffix
    assert _version_suffix(tmp_path, "m1", False) == ""
    (tmp_path / "m1_A.mp4").write_bytes(b"x")
    assert _version_suffix(tmp_path, "m1", False) == "_v2"
    assert _version_suffix(tmp_path, "m1", True) == ""
    (tmp_path / "m1_B_v2.ass").write_text("x")
    assert _version_suffix(tmp_path, "m1", False) == "_v3"


# ---- chat copy, artist, config
def test_copies_chat(chat):
    assert V.copies_chat("THE DROPPPP", chat)  # same text, elongation collapsed
    assert V.copies_chat("insane energy", chat)
    assert V.copies_chat("HERE WE GO!!! tonight", chat)  # contains a >=3 word message
    assert V.copies_chat("Ready for this insane crowd drop", chat) is None


def test_chat_copy_rejected_then_retry(moment, transcript, chat, monkeypatch):
    calls = []

    def fake(prompt, model, host, timeout=None):
        calls.append(prompt)
        hook = "THE DROPPPP" if len(calls) == 1 else None
        return {"hook_a": "HERE WE GO right now", "hook_b": "Are you ready for this drop",
                "category": "drop", "emotion": "hype", "entities": []} if len(calls) == 1 else {
            "hook_a": "Ready for this insane crowd drop", "hook_b": "Are you ready for this drop",
            "category": "drop", "emotion": "hype", "entities": []}

    monkeypatch.setattr(V, "call_ollama", fake)
    vf = V.generate_variants(moment, transcript, chat, None, 60.0)
    assert len(calls) == 2 and not vf.fallback and "copies chat" in calls[1]


def test_artist_first_entity(moment, transcript, chat):
    gt = {"golden": {"sets": [{"artist": "Alex Velea", "start_sec": 30, "end_sec": 40},
                              {"artist": "IDK (unidentified)", "start_sec": 0, "end_sec": 100}]}}
    assert V.artist_for(moment, gt) == "Alex Velea"
    assert V.artist_for(dict(moment, peak_sec=50), gt) is None
    assert V.artist_for(moment, None) is None
    vf = V.generate_variants(moment, transcript, chat, None, 60.0, use_llm=False, ground_truth=gt)
    assert vf.tags.entities[0] == "Alex Velea"


def test_default_model_and_env(monkeypatch):
    from editor import config
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    assert config.ollama_model() == "qwen3.5:9b"
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:3b")
    assert config.ollama_model() == "qwen2.5:3b"
    assert config.ollama_timeout() >= 600 and config.ollama_keep_alive() == "30m"


# ---- grounding
def _vocab(moment, transcript, chat, meta=None, artist=None):
    return V.grounding_vocab(moment, transcript, chat, meta, artist)


def test_grounding_rejects_invented_and_filler(moment, transcript, chat):
    voc = _vocab(moment, transcript, chat)
    assert V.check_grounding("Three, two, one, DROP IT!", voc, "en") is None
    assert "banned" in V.check_grounding("Acest moment a fost pur magic", voc, "ro")
    why = V.check_grounding("Xavier explodeaza pe scena in ploaie torentiala", voc, "en")
    assert why and "ploaie" in why


def test_grounding_romanian_diacritics():
    voc = {"canta", "scena", "publi"}
    assert "diacritics" in V.check_grounding("Publicul canta in unison pe scena", voc, "ro")
    assert V.check_grounding("Publicul cântă în unison pe scena", voc, "ro") is None


def test_dedupe_entities():
    assert V.dedupe_entities(["Xaviersobased", "Xavier"]) == ["Xaviersobased"]
    assert V.dedupe_entities(["Albert NBN / Beto", "Beto", "Beto"]) == ["Albert NBN / Beto"]


def test_ungrounded_llm_hook_retries_then_falls_back(moment, transcript, chat, monkeypatch):
    bad = {"hook_a": "Cantaretul sare in ploaie torentiala acum", "hook_b": "Publicul s-a speriat total acum",
           "category": "drop", "emotion": "hype", "entities": ["Invented Name"]}
    calls = []
    monkeypatch.setattr(V, "call_ollama", lambda p, *a, **k: calls.append(p) or bad)
    vf = V.generate_variants(moment, transcript, chat, None, 60.0)
    assert len(calls) == 2 and "rejected" in calls[1] and vf.fallback is True
    assert "Invented Name" not in vf.tags.entities


def test_glued_tokens_and_junk_entities():
    assert "malformed" in V.check_grounding("Sper să ne pierdem înainte deNetflix", {"sper"}, "ro")
    assert V._junk_entity("NICUUUULEEE") and V._junk_entity("BINE BAAA") and not V._junk_entity("Vanilla")


def test_template_fallback_romanian_no_transcript(moment):
    m = dict(moment, source_id="x")
    vf = V.generate_variants(m, {"language": "ro", "segments": []}, {"messages": []}, {"channel": "BEACH, PLEASE! Festival"},
                             60.0, use_llm=False, ground_truth={"x": {"sets": [{"artist": "Minelli", "start_sec": 0, "end_sec": 60}]}})
    assert vf.fallback and vf.tags.entities == ["Minelli"]
    assert vf.variants[0].hook_text.startswith("Minelli") and "Chat spike" not in vf.variants[1].hook_text


def test_glued_lowercase_and_entity_filters():
    voc = {"sper", "pierd", "padur", "inain"}
    assert V.check_grounding("Sper să ne pierdem înainte deexplozie", voc, "ro")
    assert V._junk_entity("2026") and V._junk_entity("opera") and not V._junk_entity("Albert NBN / Beto")


def test_fallback_never_crashes_on_long_artist(moment):
    m = dict(moment, source_id="x")
    gt = {"x": {"sets": [{"artist": "Albert NBN / Beto", "start_sec": 0, "end_sec": 60}]}}
    vf = V.generate_variants(m, {"language": "ro", "segments": []}, {"messages": []}, None, 60.0, use_llm=False, ground_truth=gt)
    assert all(5 <= len(v.hook_text.split()) <= 8 for v in vf.variants) and vf.tags.entities == ["Albert NBN / Beto"]


def test_fallback_skips_profanity_and_foreign_lyrics(moment):
    ws = lambda t0, txt, pr=0.9: [{"word": w, "start": t0 + i * 0.3, "end": t0 + i * 0.3 + 0.25, "prob": pr} for i, w in enumerate(txt.split())]
    tr = {"language": "ro", "segments": [{"words": ws(34.6, "Where did that shit drop go crazy?") + ws(38.0, "Okay this is crazy right now you.") + ws(41.0, "Publicul strigă numele lui Nicu!")}]}
    m = dict(moment, source_id="x")
    vf = V.generate_variants(m, tr, {"messages": []}, None, 60.0, use_llm=False)
    assert vf.variants[0].hook_text == "Publicul strigă numele lui Nicu!"


def test_repeated_tokens_rejected_and_collapsed(moment):
    assert V.repeated_ratio("da, da, da, da, da, da") > 0.5
    assert "repeated" in V.check_grounding("da da da da da da", {"da"}, "ro")
    ws = [{"word": "da,", "start": 34 + i * 0.2, "end": 34.15 + i * 0.2, "prob": 0.9} for i in range(8)]
    vf = V.generate_variants(dict(moment, source_id="x"), {"language": "ro", "segments": [{"words": ws}]},
                             {"messages": []}, None, 60.0, use_llm=False)
    assert all("da, da" not in v.hook_text for v in vf.variants)
    assert vf.variants[0].hook_text != vf.variants[1].hook_text


def test_entity_rules_cap_and_min_two_mentions(moment, transcript):
    chat = {"messages": [{"t_sec": 34, "text": "Zeta Zeta rocks"}, {"t_sec": 35, "text": "Alpha wow"}]}
    tr = {"language": "en", "segments": [{"words": [{"word": "Zeta", "start": 33, "end": 33.4},
                                                       {"word": "Beta", "start": 34, "end": 34.4},
                                                       {"word": "Beta", "start": 35, "end": 35.4}]}]}
    raw = {"hook_a": "Three two one drop it now", "hook_b": "Are you ready for this drop", "category": "drop",
           "emotion": "hype", "entities": ["Zeta", "Alpha", "Beta", "Gamma", "Delta"]}
    from editor.timing import plan_trims
    g = (V.grounding_vocab(moment, tr, chat, None, "Art"), V.grounding_text(moment, tr, chat, None, "Art"), "en")
    vf = V.assemble(moment, raw, plan_trims(moment, [], 60.0), "m", False, 60.0, None, "Art", g)
    assert vf.tags.entities[0] == "Art" and "Alpha" not in vf.tags.entities and "Gamma" not in vf.tags.entities
    assert len(vf.tags.entities) <= 3


def test_default_ungrounded_is_two():
    assert V.MAX_UNGROUNDED == 2


def test_pin_manifest(tmp_path):
    from editor.pipeline import latest_manifest_name, pin_manifest
    for n in ("clip_manifest.json", "clip_manifest_v2.json", "clip_manifest_v10.json"):
        (tmp_path / n).write_text("{}")
    assert latest_manifest_name(tmp_path) == "clip_manifest_v10.json"
    pin_manifest(tmp_path, "clip_manifest_v2.json")
    assert (tmp_path / "PINNED_MANIFEST.txt").read_text() == "clip_manifest_v2.json\n"


def test_current_manifest_honors_pin(tmp_path):
    from editor.previews import current_manifest_name
    for n in ("clip_manifest.json", "clip_manifest_v5.json", "clip_manifest_v4.json"):
        (tmp_path / n).write_text("{}")
    assert current_manifest_name(tmp_path) == "clip_manifest_v5.json"
    (tmp_path / "PINNED_MANIFEST.txt").write_text("clip_manifest_v4.json\n")
    assert current_manifest_name(tmp_path) == "clip_manifest_v4.json"
