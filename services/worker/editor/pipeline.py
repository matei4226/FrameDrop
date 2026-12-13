"""Entrypoint: render_moment(...) -> clip_manifest dict."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import render
from .ass import build_ass, caption_text
from .models import ClipEntry, ClipManifest, VariantsFile
from .variants import generate_variants, slice_words

log = logging.getLogger("editor.pipeline")


def _load(path) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_moment(path, moment_id: str | None = None) -> dict:
    data = _load(path)
    if isinstance(data, dict) and "moments" in data:
        data = data["moments"]
    if isinstance(data, list):
        if moment_id:
            data = [m for m in data if m.get("moment_id") == moment_id]
        if len(data) != 1:
            raise ValueError("moments file has several moments; pass moment_id")
        return data[0]
    return data


def _version_suffix(out_dir: Path, moment_id: str, overwrite: bool) -> str:
    """'' for the first render, '_v2', '_v3'... if any output of that version exists."""
    def used(sfx: str) -> bool:
        names = [f"variants{sfx}.json", f"clip_manifest{sfx}.json"]
        for c in "AB":
            names += [f"{moment_id}_{c}{sfx}.{e}" for e in ("mp4", "ass")] + [f"{moment_id}_{c}{sfx}_thumb.jpg"]
        return any((out_dir / n).exists() for n in names)

    if overwrite or not used(""):
        return ""
    n = 2
    while used(f"_v{n}"):
        n += 1
    return f"_v{n}"


def render_moment(moment_path, transcript_path, chat_slice_path, video_path, out_dir, *,
                  moment_id: str | None = None, meta_path=None, overwrite: bool = False,
                  use_llm: bool = True, ground_truth_path=None, language: str | None = None,
                  asr_filter: bool = False, analysis_path=None, comments_path=None, hooks_override_path=None) -> dict:
    moment = load_moment(moment_path, moment_id)
    transcript = _load(transcript_path)
    if language:  # override a mis-detected ASR language (e.g. sung lyrics); source file untouched
        transcript = {**transcript, "language": language}
    chat = _load(chat_slice_path) if chat_slice_path and Path(chat_slice_path).exists() else {"messages": []}
    meta = _load(meta_path) if meta_path and Path(meta_path).exists() else None
    gt = _load(ground_truth_path) if ground_truth_path and Path(ground_truth_path).exists() else None
    video = Path(video_path).resolve()
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    mid = moment["moment_id"]
    sfx = _version_suffix(out, mid, overwrite)
    log_path = out / f"render{sfx}.log"

    duration = render.probe_duration(video)
    override = None
    if hooks_override_path:  # {"<moment_id>": {"A","B","category","emotion","entities"?}} or a flat object for one moment
        ov = _load(hooks_override_path)
        override = ov.get(moment["moment_id"], ov if "A" in ov else None)
    hook_tr, extra = None, ""
    from .asrfilter import build_extra_context, filter_transcript, key_moment_label
    if asr_filter:
        hook_tr = filter_transcript(transcript)
        extra = build_extra_context(moment, analysis_path, comments_path)
    label = key_moment_label(moment, gt)
    if label:  # user-supplied key-moment label = grounded metadata
        extra = (extra + "\n" if extra else "") + f"- key moment (user label): {label}"
    vf: VariantsFile = generate_variants(moment, transcript, chat, meta, duration, use_llm, gt,
                                         hook_transcript=hook_tr, extra_context=extra, hook_override=override)
    (out / f"variants{sfx}.json").write_text(vf.model_dump_json(indent=2), encoding="utf-8")

    all_words = slice_words(transcript, float(moment["start_sec"]) - 10, float(moment["end_sec"]) + 10)
    entries = []
    for v in vf.variants:
        base = f"{mid}_{v.variant_code}{sfx}"
        s, e = v.trim_start_sec, v.trim_end_sec
        (out / f"{base}.ass").write_text(build_ass(v.hook_text, all_words, s, e), encoding="utf-8")
        render.render_clip(video, f"{base}.ass", f"{base}.mp4", s, e, out, log_path)
        thumb_at = max(s, float(moment["peak_sec"]) - 0.0)
        render.render_thumb(video, thumb_at, f"{base}_thumb.jpg", out, log_path)
        entries.append(ClipEntry(
            variant_code=v.variant_code, hook_text=v.hook_text,
            caption_text=caption_text(all_words, s, e),
            mp4=f"{base}.mp4", ass=f"{base}.ass", thumb=f"{base}_thumb.jpg",
            duration_sec=round(e - s, 3), tags=vf.tags,
        ))
    manifest = ClipManifest(moment_id=mid, clips=entries).model_dump(mode="json")
    manifest["fallback"] = vf.fallback  # additive
    manifest["out_dir"] = str(out)  # additive; clip paths above are relative to it
    (out / f"clip_manifest{sfx}.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def latest_manifest_name(out_dir) -> str:
    """Highest clip_manifest[_vN].json in out_dir (unversioned = v1)."""
    import re
    best, name = 0, None
    for f in Path(out_dir).glob("clip_manifest*.json"):
        m = re.fullmatch(r"clip_manifest(?:_v(\d+))?\.json", f.name)
        if m and (int(m.group(1) or 1) > best):
            best, name = int(m.group(1) or 1), f.name
    if name is None:
        raise FileNotFoundError(f"no clip_manifest*.json in {out_dir}")
    return name


def pin_manifest(out_dir, manifest_name: str | None = None) -> Path:
    """Write PINNED_MANIFEST.txt (one line: the manifest file name the registry must use)."""
    name = manifest_name or latest_manifest_name(out_dir)
    if not (Path(out_dir) / name).exists():
        raise FileNotFoundError(name)
    p = Path(out_dir) / "PINNED_MANIFEST.txt"
    p.write_text(name + "\n", encoding="utf-8")
    return p
