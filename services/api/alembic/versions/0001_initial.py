"""initial schema

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "media_sources",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="youtube_vod"),
        sa.Column("url", sa.Text()),
        sa.Column("title", sa.Text()),
        sa.Column("channel", sa.Text()),
        sa.Column("duration_sec", sa.Float()),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("error", sa.Text()),
        sa.Column("meta", sa.JSON()),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", TS),
    )
    op.create_index("ix_media_sources_source_type", "media_sources", ["source_type"])
    op.create_index("ix_media_sources_url", "media_sources", ["url"])
    op.create_index("ix_media_sources_status", "media_sources", ["status"])

    op.create_table(
        "signal_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("media_sources.id"), nullable=False),
        sa.Column("signal_type", sa.String(32), nullable=False),
        sa.Column("timestamp_sec", sa.Float(), nullable=False),
        sa.Column("intensity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("payload", sa.JSON()),
        sa.Column("created_at", TS),
    )
    op.create_index("ix_signal_events_source_id", "signal_events", ["source_id"])
    op.create_index("ix_signal_events_signal_type", "signal_events", ["signal_type"])
    op.create_index("ix_signal_events_timestamp_sec", "signal_events", ["timestamp_sec"])
    op.create_index("ix_signal_events_src_type_ts", "signal_events", ["source_id", "signal_type", "timestamp_sec"])

    op.create_table(
        "moments",
        sa.Column("id", sa.String(96), primary_key=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("media_sources.id"), nullable=False),
        sa.Column("start_sec", sa.Float(), nullable=False),
        sa.Column("end_sec", sa.Float(), nullable=False),
        sa.Column("peak_sec", sa.Float(), nullable=False),
        sa.Column("hype_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("signal_breakdown", sa.JSON()),
        sa.Column("context_summary", sa.Text()),
        sa.Column("tags", sa.JSON()),
        sa.Column("created_at", TS),
    )
    op.create_index("ix_moments_source_id", "moments", ["source_id"])

    op.create_table(
        "ugc_clips",
        sa.Column("id", sa.String(110), primary_key=True),
        sa.Column("moment_id", sa.String(96), sa.ForeignKey("moments.id"), nullable=False),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("media_sources.id"), nullable=False),
        sa.Column("variant_code", sa.String(8), nullable=False),
        sa.Column("hook_text", sa.Text()),
        sa.Column("caption_text", sa.Text()),
        sa.Column("tags", sa.JSON()),
        sa.Column("tag_meta", sa.JSON()),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("rank_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("hype_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("features", sa.JSON()),
        sa.Column("video_key", sa.Text()),
        sa.Column("thumb_key", sa.Text()),
        sa.Column("ass_key", sa.Text()),
        sa.Column("duration_sec", sa.Float()),
        sa.Column("width", sa.Integer(), nullable=False, server_default="1080"),
        sa.Column("height", sa.Integer(), nullable=False, server_default="1920"),
        sa.Column("download_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", TS),
        sa.Column("updated_at", TS),
    )
    for c in ("moment_id", "source_id", "status", "rank_score", "hype_score", "download_count", "created_at"):
        op.create_index(f"ix_ugc_clips_{c}", "ugc_clips", [c])

    op.create_table(
        "clip_metrics_timeseries",
        sa.Column("clip_id", sa.String(110), sa.ForeignKey("ugc_clips.id"), primary_key=True),
        sa.Column("recorded_at", TS, primary_key=True),
        sa.Column("views", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("avg_watch_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("shares", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("likes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("comments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("downloads", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "optimizer_weights",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("version", sa.Integer(), nullable=False, unique=True),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", TS),
    )
    op.create_index("ix_optimizer_weights_version", "optimizer_weights", ["version"])
    op.create_index("ix_optimizer_weights_is_active", "optimizer_weights", ["is_active"])

    op.create_table(
        "download_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("clip_id", sa.String(110), sa.ForeignKey("ugc_clips.id"), nullable=False),
        sa.Column("created_at", TS),
        sa.Column("client", sa.String(128)),
    )
    op.create_index("ix_download_events_clip_id", "download_events", ["clip_id"])
    op.create_index("ix_download_events_created_at", "download_events", ["created_at"])

    # Timescale hypertable for metrics (best effort; plain table if extension missing).
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            DO $$ BEGIN
              CREATE EXTENSION IF NOT EXISTS timescaledb;
              PERFORM create_hypertable('clip_metrics_timeseries', 'recorded_at', if_not_exists => TRUE, migrate_data => TRUE);
            EXCEPTION WHEN OTHERS THEN
              RAISE NOTICE 'timescaledb hypertable skipped: %', SQLERRM;
            END $$;
            """
        )
