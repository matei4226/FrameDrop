from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MediaSource(Base):
    __tablename__ = "media_sources"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_type: Mapped[str] = mapped_column(String(32), default="youtube_vod", index=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    channel: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SignalEvent(Base):
    __tablename__ = "signal_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("media_sources.id"), index=True)
    signal_type: Mapped[str] = mapped_column(String(32), index=True)
    timestamp_sec: Mapped[float] = mapped_column(Float, index=True)
    intensity: Mapped[float] = mapped_column(Float, default=0.0)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Moment(Base):
    __tablename__ = "moments"
    id: Mapped[str] = mapped_column(String(96), primary_key=True)  # == moment_id
    source_id: Mapped[str] = mapped_column(ForeignKey("media_sources.id"), index=True)
    start_sec: Mapped[float] = mapped_column(Float)
    end_sec: Mapped[float] = mapped_column(Float)
    peak_sec: Mapped[float] = mapped_column(Float)
    hype_score: Mapped[float] = mapped_column(Float, default=0.0)
    signal_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    context_summary: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UgcClip(Base):
    __tablename__ = "ugc_clips"
    id: Mapped[str] = mapped_column(String(110), primary_key=True)  # <moment_id>_<variant_code>
    moment_id: Mapped[str] = mapped_column(ForeignKey("moments.id"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("media_sources.id"), index=True)
    variant_code: Mapped[str] = mapped_column(String(8))
    hook_text: Mapped[str] = mapped_column(Text, default="")
    caption_text: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    tag_meta: Mapped[dict] = mapped_column(JSON, default=dict)  # category/emotion/entities
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    rank_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    hype_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    video_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumb_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    ass_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    preview_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int] = mapped_column(Integer, default=1080)
    height: Mapped[int] = mapped_column(Integer, default=1920)
    download_count: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    source: Mapped[MediaSource] = relationship(lazy="joined")
    moment: Mapped[Moment] = relationship(lazy="joined")


class ClipMetric(Base):
    __tablename__ = "clip_metrics_timeseries"
    clip_id: Mapped[str] = mapped_column(ForeignKey("ugc_clips.id"), primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True, default=utcnow)
    views: Mapped[int] = mapped_column(Integer, default=0)
    avg_watch_pct: Mapped[float] = mapped_column(Float, default=0.0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    downloads: Mapped[int] = mapped_column(Integer, default=0)


class OptimizerWeights(Base):
    __tablename__ = "optimizer_weights"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    weights: Mapped[dict] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DownloadEvent(Base):
    __tablename__ = "download_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clip_id: Mapped[str] = mapped_column(ForeignKey("ugc_clips.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    client: Mapped[str | None] = mapped_column(String(128), nullable=True)


class TikTokUpload(Base):
    """One TikTok draft (inbox) upload attempt for a clip. No secrets stored here."""
    __tablename__ = "tiktok_uploads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clip_id: Mapped[str] = mapped_column(ForeignKey("ugc_clips.id"), index=True)
    publish_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(48), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_ts: Mapped[float | None] = mapped_column(Float, nullable=True)  # epoch seconds; queue not before
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AppState(Base):
    """Small persistent key/value state (e.g. the TikTok queue pause flag). No secrets."""
    __tablename__ = "app_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Submission(Base):
    """Public link submission awaiting admin review. ip_hash is a salted HMAC; raw IPs are never stored."""
    __tablename__ = "submissions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="pending_review", index=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("media_sources.id"), nullable=True)
    ip_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


Index("ix_signal_events_src_type_ts", SignalEvent.source_id, SignalEvent.signal_type, SignalEvent.timestamp_sec)
