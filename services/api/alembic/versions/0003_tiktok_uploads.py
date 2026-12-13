"""add tiktok_uploads table (additive)

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tiktok_uploads",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("clip_id", sa.String(110), sa.ForeignKey("ugc_clips.id"), nullable=False),
        sa.Column("publish_id", sa.String(128), nullable=True),
        sa.Column("status", sa.String(48), nullable=False, server_default="queued"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tiktok_uploads_clip_id", "tiktok_uploads", ["clip_id"])
    op.create_index("ix_tiktok_uploads_status", "tiktok_uploads", ["status"])
