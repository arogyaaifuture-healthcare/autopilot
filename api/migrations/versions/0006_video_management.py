"""weekly report and new-upload management

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

_COLUMNS = (sa.Column("video_mode", sa.String(8), nullable=False, server_default="off"),
            sa.Column("weekly_report", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("next_report_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("next_care_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("manage_error", sa.String(300), nullable=True))


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    have = {c["name"] for c in insp.get_columns("channel_assistants")}
    for col in _COLUMNS:
        if col.name not in have:
            op.add_column("channel_assistants", col.copy())
    if not insp.has_table("video_suggestions"):
        op.create_table("video_suggestions",
                        sa.Column("id", sa.String(32), primary_key=True),
                        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                        sa.Column("channel_id", sa.String(64), nullable=False),
                        sa.Column("video_id", sa.String(32), nullable=False),
                        sa.Column("old", sa.JSON(), nullable=False),
                        sa.Column("new", sa.JSON(), nullable=False),
                        sa.Column("status", sa.String(10), nullable=False),
                        sa.Column("error", sa.String(300), nullable=True),
                        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                        sa.UniqueConstraint("channel_id", "video_id"))
        op.create_index("ix_video_suggestions_user_id", "video_suggestions", ["user_id"])


def downgrade() -> None:
    op.drop_table("video_suggestions")
    for col in _COLUMNS:
        op.drop_column("channel_assistants", col.name)
