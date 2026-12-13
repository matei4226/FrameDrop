"""Local pydantic models mirroring IMPLEMENTATION_PLAN sections 4.3 / 4.4.

packages/schemas will ship the official ones later; do not import them here.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

CATEGORIES = ("drop", "crowd_roar", "punchline", "backstage_moment", "plot_twist", "chorus_peak")
EMOTIONS = ("hype", "shock", "funny", "intense", "wholesome")
STYLE_BY_CODE = {"A": "fast_hook", "B": "story_context"}
LENGTH_RANGE = {"A": (15.0, 22.0), "B": (25.0, 40.0)}
MAX_EXTEND_SEC = 10.0
HOOK_MIN_WORDS, HOOK_MAX_WORDS = 5, 8


def count_words(text: str) -> int:
    return len(text.split())


class Tags(BaseModel):
    category: Literal["drop", "crowd_roar", "punchline", "backstage_moment", "plot_twist", "chorus_peak"]
    emotion: Literal["hype", "shock", "funny", "intense", "wholesome"]
    entities: list[str] = Field(default_factory=list)


class Variant(BaseModel):
    variant_code: Literal["A", "B"]
    style: Literal["fast_hook", "story_context"]
    hook_text: str
    trim_start_sec: float
    trim_end_sec: float
    start_on_peak: bool

    @field_validator("hook_text")
    @classmethod
    def _hook(cls, v: str) -> str:
        v = " ".join(v.split())
        n = count_words(v)
        if not HOOK_MIN_WORDS <= n <= HOOK_MAX_WORDS:
            raise ValueError(f"hook_text must have {HOOK_MIN_WORDS}-{HOOK_MAX_WORDS} words, got {n}: {v!r}")
        return v


class VariantsFile(BaseModel):
    moment_id: str
    model: str
    fallback: bool = False
    hook_source: Literal["llm", "fallback", "curated"] | None = None  # additive; "curated" = human-written hooks
    variants: list[Variant]
    tags: Tags

    @field_validator("variants")
    @classmethod
    def _codes(cls, v: list[Variant]) -> list[Variant]:
        if [x.variant_code for x in v] != ["A", "B"]:
            raise ValueError("variants must be exactly [A, B]")
        for x in v:
            if STYLE_BY_CODE[x.variant_code] != x.style:
                raise ValueError(f"variant {x.variant_code} must have style {STYLE_BY_CODE[x.variant_code]}")
        return v


class ClipEntry(BaseModel):
    variant_code: str
    hook_text: str
    caption_text: str
    mp4: str
    ass: str
    thumb: str
    duration_sec: float
    width: int = 1080
    height: int = 1920
    tags: Tags


class ClipManifest(BaseModel):
    moment_id: str
    clips: list[ClipEntry]
