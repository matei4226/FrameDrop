"""Pydantic v2 contract models (plan section 4). ADDITIVE-ONLY: add optional fields, never rename/remove."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["drop", "crowd_roar", "punchline", "backstage_moment", "plot_twist", "chorus_peak"]
Emotion = Literal["hype", "shock", "funny", "intense", "wholesome"]
ClipStatus = Literal["queued", "processing", "ready", "published", "archived"]
SourceStatus = Literal["queued", "processing", "ready", "failed"]
SortBy = Literal["rank_score", "hype_score", "downloads", "created_at"]


class _Base(BaseModel):
    # Extra keys tolerated so additive fields from newer producers do not break older consumers.
    model_config = ConfigDict(extra="allow")


# ---------------------------------------------------------------- ingest artifacts
class Chapter(_Base):
    title: str = ""
    start_sec: float = 0.0
    end_sec: Optional[float] = None


class Meta(_Base):
    source_id: str
    video_id: str
    url: str
    title: str
    channel: str = ""
    duration_sec: float
    uploaded_at: Optional[str] = None
    chapters: list[Chapter] = Field(default_factory=list)


class ChatMessage(_Base):
    t_sec: float
    text: str
    author: str = ""
    is_superchat: bool = False
    amount: float = 0.0
    badges: list[str] = Field(default_factory=list)


class ChatSlice(_Base):
    moment_id: str
    messages: list[ChatMessage] = Field(default_factory=list)


class Comment(_Base):
    comment_id: str
    text: str
    author: str = ""
    like_count: int = 0
    parent: Optional[str] = None
    ts_refs: list[float] = Field(default_factory=list)


class Word(_Base):
    word: str
    start: float
    end: float
    prob: Optional[float] = None


class Segment(_Base):
    start: float
    end: float
    text: str
    words: list[Word] = Field(default_factory=list)


class Transcript(_Base):
    language: Optional[str] = None
    segments: list[Segment] = Field(default_factory=list)


class SignalBreakdown(_Base):
    chat_z: float = 0.0
    hype: float = 0.0
    boost: float = 0.0
    audio_rms_z: float = 0.0
    bass_score: float = 0.0
    crowd_burst: float = 0.0
    asr_hit: float = 0.0
    comment_ts_refs: int = 0


class Moment(_Base):
    moment_id: str
    source_id: str
    start_sec: float
    end_sec: float
    peak_sec: float
    hype_score: float
    signal_breakdown: SignalBreakdown = Field(default_factory=SignalBreakdown)
    context_summary: str = ""
    tags: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- editor artifacts
class Variant(_Base):
    variant_code: Literal["A", "B"]
    style: Literal["fast_hook", "story_context"]
    hook_text: str
    trim_start_sec: float
    trim_end_sec: float
    start_on_peak: bool = False


class VariantTags(_Base):
    category: Category
    emotion: Emotion
    entities: list[str] = Field(default_factory=list)


class VariantsFile(_Base):
    moment_id: str
    model: str
    fallback: bool = False
    variants: list[Variant]
    tags: VariantTags


class ClipManifestItem(_Base):
    variant_code: str
    hook_text: str
    caption_text: str = ""
    mp4: str
    ass: Optional[str] = None
    thumb: Optional[str] = None
    duration_sec: float
    width: int = 1080
    height: int = 1920
    # contract allows tags as list or the variants tag object; kept permissive
    tags: Any = Field(default_factory=list)


class ClipManifest(_Base):
    moment_id: str
    clips: list[ClipManifestItem]


# ---------------------------------------------------------------- API models
class SourceCreate(_Base):
    url: Optional[str] = None
    source_id: Optional[str] = Field(None, description="Already-ingested source id (skip download)")
    title: Optional[str] = None
    source_type: str = "youtube_vod"


class SourceOut(_Base):
    id: str
    status: str
    source_type: str = "youtube_vod"
    url: Optional[str] = None
    title: Optional[str] = None
    channel: Optional[str] = None
    duration_sec: Optional[float] = None
    error: Optional[str] = None
    created_at: Optional[datetime] = None
    is_demo: bool = False
    stages: Optional[list["SourceStage"]] = None  # added 0.2.1: derived pipeline progress


class SourceStage(_Base):
    name: Literal["ingest", "detect", "analyze", "render", "register"]
    status: Literal["pending", "running", "done", "failed"]


class SignalIn(_Base):
    signal_type: str
    timestamp_sec: float
    intensity: float = 0.0
    payload: dict[str, Any] = Field(default_factory=dict)


class SignalBatch(_Base):
    signals: list[SignalIn]


class SignalBatchOut(_Base):
    source_id: str
    inserted: int


class SourceSummary(_Base):
    id: str
    title: Optional[str] = None
    channel: Optional[str] = None
    url: Optional[str] = None
    source_type: str = "youtube_vod"
    duration_sec: Optional[float] = None


class ClipOut(_Base):
    id: str
    moment_id: str
    variant_code: str
    hook_text: str = ""
    caption_text: str = ""
    tags: list[str] = Field(default_factory=list)
    status: str
    rank_score: float = 0.0
    hype_score: float = 0.0
    thumb_url: Optional[str] = None
    video_url: Optional[str] = None
    download_count: int = 0
    duration_sec: Optional[float] = None
    width: int = 1080
    height: int = 1920
    created_at: Optional[datetime] = None
    start_sec: Optional[float] = None
    end_sec: Optional[float] = None
    peak_sec: Optional[float] = None
    context_summary: Optional[str] = None
    is_demo: bool = False
    preview_url: Optional[str] = None  # added 0.1.1
    signal_breakdown: Optional[dict[str, Any]] = None  # added 0.1.1
    analysis_url: Optional[str] = None  # added 0.2.0: GET /api/v1/moments/{id}/analysis, null until analysis exists
    source: SourceSummary


class ClipList(_Base):
    items: list[ClipOut]
    next_cursor: Optional[str] = None
    total: Optional[int] = None


class TagsPatch(_Base):
    tags: Optional[list[str]] = Field(None, description="Replace (default) or add depending on mode")
    mode: Literal["replace", "add"] = "replace"
    status: Optional[ClipStatus] = None
    hook_text: Optional[str] = None


class MetricsIn(_Base):
    views: int = 0
    avg_watch_pct: float = 0.0
    shares: int = 0
    likes: int = 0
    comments: int = 0
    downloads: int = 0
    recorded_at: Optional[datetime] = None


class MetricsOut(_Base):
    clip_id: str
    recorded_at: datetime
    views: int
    avg_watch_pct: float
    shares: int
    likes: int
    comments: int
    downloads: int


class DownloadOut(_Base):
    clip_id: str
    url: str
    download_count: int


class OptimizerRunIn(_Base):
    simulate: bool = False
    step: float = 0.2
    min_weight: float = 0.02
    max_weight: float = 0.6
    include_demo: bool = True  # added 0.1.1: filter rank_changes


class RankChange(_Base):
    clip_id: str
    old_rank: Optional[int] = None
    new_rank: int
    old_score: float
    new_score: float


class OptimizerRunOut(_Base):
    version: int
    previous_version: Optional[int] = None
    weights: dict[str, float]
    previous_weights: dict[str, float] = Field(default_factory=dict)
    clips_scored: int
    samples_used: int
    rank_changes: list[RankChange] = Field(default_factory=list)


class ErrorBody(_Base):
    code: str
    message: str


class ErrorResponse(_Base):
    error: ErrorBody


class Health(_Base):
    status: str = "ok"
    version: str = "0.1.0"
    storage_backend: Optional[str] = None
    database: Optional[str] = None


# ---------------------------------------------------------------- 0.2.0: moment analysis (ANALYSIS.md section 1)
class AnalysisWindow(_Base):
    start_sec: float = 0.0
    end_sec: float = 0.0
    peak_sec: float = 0.0
    context_pad_sec: float = 30


class AnalysisScores(_Base):
    social: float = 0.0
    audio: float = 0.0
    text: float = 0.0
    visual: float = 0.0
    total: float = 0.0


class AnalysisReason(_Base):
    signal: str
    label: str = ""
    value: Optional[float] = None
    weight: float = 0.0
    t_sec: Optional[float] = None


class AnalysisSpectrogram(_Base):
    png: Optional[str] = None  # URL after API rewrite (relative path in the file on disk)
    mel_bins: int = 96
    t0: float = 0.0
    t1: float = 0.0
    fmin: float = 20
    fmax: float = 16000


class AnalysisAudio(_Base):
    hop_sec: float = 0.25
    t: list[float] = Field(default_factory=list)
    rms_db: list[float] = Field(default_factory=list)
    onset: list[float] = Field(default_factory=list)
    spectral_centroid_hz: list[float] = Field(default_factory=list)
    bands: dict[str, list[float]] = Field(default_factory=dict)
    band_edges_hz: dict[str, list[float]] = Field(default_factory=dict)
    spectrogram: Optional[AnalysisSpectrogram] = None
    bpm: Optional[float] = None
    bpm_confidence: Optional[float] = None
    beats: list[float] = Field(default_factory=list)
    drop_sec: Optional[float] = None
    loudness_peak_db: Optional[float] = None
    key: Optional[str] = None


class AnalysisChatMessage(_Base):
    t_sec: float = 0.0
    text: str = ""
    author: str = ""
    score: float = 0.0


class AnalysisComment(_Base):
    text: str = ""
    ts_ref_sec: Optional[float] = None
    like_count: int = 0


class AnalysisChat(_Base):
    available: bool = False
    bin_sec: float = 1.0
    t: list[float] = Field(default_factory=list)
    rate: list[float] = Field(default_factory=list)
    baseline_rate: float = 0.0
    peak_rate: float = 0.0
    hype: list[float] = Field(default_factory=list)
    top_messages: list[AnalysisChatMessage] = Field(default_factory=list)
    comments: list[AnalysisComment] = Field(default_factory=list)


class AnalysisTranscriptSegment(_Base):
    start: float = 0.0
    end: float = 0.0
    text: str = ""


class CrowdBox(_Base):
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0
    conf: float = 0.0
    label: str = "person"


class CrowdFrame(_Base):
    t_sec: float = 0.0
    image: Optional[str] = None  # URL after API rewrite
    width: int = 0
    height: int = 0
    boxes: list[CrowdBox] = Field(default_factory=list)
    person_count: int = 0
    motion: float = 0.0
    density: float = 0.0
    hype: float = 0.0


class AnalysisCrowd(_Base):
    available: bool = False
    model: Optional[str] = None
    sample_every_sec: float = 1.0
    frames: list[CrowdFrame] = Field(default_factory=list)
    peak_frame_index: Optional[int] = None


class MomentAnalysis(_Base):
    moment_id: str
    source_id: str
    version: int = 1
    window: AnalysisWindow = Field(default_factory=AnalysisWindow)
    scores: AnalysisScores = Field(default_factory=AnalysisScores)
    why: list[AnalysisReason] = Field(default_factory=list)
    audio: Optional[AnalysisAudio] = None
    chat: Optional[AnalysisChat] = None
    transcript: list[AnalysisTranscriptSegment] = Field(default_factory=list)
    crowd: Optional[AnalysisCrowd] = None


# ---------------------------------------------------------------- 0.2.0: TikTok drafts (ANALYSIS.md section 3)
class TikTokAccount(_Base):
    display_name: Optional[str] = None


class TikTokUploadOut(_Base):
    id: int
    clip_id: str
    publish_id: Optional[str] = None
    attempts: int = 0  # added 0.2.2
    status: str  # queued | paused_pending_cap | uploading | PROCESSING_UPLOAD | SEND_TO_USER_INBOX | PUBLISH_COMPLETE | failed ...
    error: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class TikTokQueue(_Base):
    queued: int = 0
    paused: int = 0      # rows waiting on the pending-draft cap (status paused_pending_cap)
    uploading: int = 0
    done: int = 0
    failed: int = 0


class TikTokStatus(_Base):
    configured: bool = False
    connected: bool = False
    account: Optional[TikTokAccount] = None
    auto_draft: bool = False
    last_uploads: Optional[list[TikTokUploadOut]] = None  # admin only (absent publicly) since 0.2.3
    queue: Optional[TikTokQueue] = None  # added 0.2.2
    paused: bool = False  # added 0.2.2: queue paused by the pending-draft cap
    pause_reason: Optional[str] = None
    backoff_until: Optional[datetime] = None  # rate-limit back-off end


# ---------------------------------------------------------------- 0.2.1: public link submissions
class SubmissionCreate(_Base):
    url: str = Field(..., description="https YouTube video link (youtube.com, m.youtube.com, youtu.be)")
    note: Optional[str] = Field(None, description="Optional free text, max 500 chars")


class SubmissionOut(_Base):
    id: str
    status: str  # pending_review | approved | rejected | processing | done | failed
    source_id: Optional[str] = None
    created_at: Optional[datetime] = None
    error: Optional[str] = None
    url: Optional[str] = None   # admin list only
    note: Optional[str] = None  # admin list only


class TikTokDraftOut(_Base):
    clip_id: str
    upload_id: int
    status: str


__all__ = [n for n in dir() if n[0].isupper() and n not in {"BaseModel", "ConfigDict", "Field", "Any", "Literal", "Optional"} and n != "Field"] + ["Category", "Emotion"]
