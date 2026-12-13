"""tiktok queue: attempts/next_attempt_ts on tiktok_uploads + app_state table (additive)

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tiktok_uploads", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tiktok_uploads", sa.Column("next_attempt_ts", sa.Float(), nullable=True))
    op.create_table(
        "app_state",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
