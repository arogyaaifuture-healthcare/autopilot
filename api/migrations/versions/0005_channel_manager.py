"""channel manager: assistant settings, comment queue, email drafts awaiting approval

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())          # each step only if missing: create_all() may have made some already
    if 'meta' not in {c['name'] for c in insp.get_columns('email_logs')}:
        op.add_column('email_logs', sa.Column('meta', sa.JSON(), nullable=True))
    if not insp.has_table('channel_assistants'):
        op.create_table('channel_assistants',
                        sa.Column('user_id', sa.String(length=32), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
                        sa.Column('channel_id', sa.String(length=64), primary_key=True),
                        sa.Column('enabled', sa.Boolean(), nullable=False),
                        sa.Column('modes', sa.JSON(), nullable=False),
                        sa.Column('voice', sa.Text(), nullable=False),
                        sa.Column('daily_limit', sa.Integer(), nullable=False),
                        sa.Column('watch_from', sa.DateTime(timezone=True), nullable=False),
                        sa.Column('next_poll_at', sa.DateTime(timezone=True), nullable=True),
                        sa.Column('last_error', sa.String(length=300), nullable=True),
                        sa.Column('audit', sa.JSON(), nullable=True))
        op.create_index('ix_channel_assistants_next_poll_at', 'channel_assistants', ['next_poll_at'])
    if not insp.has_table('comment_items'):
        op.create_table('comment_items',
                        sa.Column('id', sa.String(length=32), primary_key=True),
                        sa.Column('user_id', sa.String(length=32), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
                        sa.Column('channel_id', sa.String(length=64), nullable=False),
                        sa.Column('comment_id', sa.String(length=128), nullable=False),
                        sa.Column('video_id', sa.String(length=32), nullable=False),
                        sa.Column('author', sa.String(length=200), nullable=False),
                        sa.Column('text', sa.Text(), nullable=False),
                        sa.Column('category', sa.String(length=12), nullable=False),
                        sa.Column('action', sa.String(length=8), nullable=False),
                        sa.Column('reply_text', sa.Text(), nullable=False),
                        sa.Column('status', sa.String(length=10), nullable=False),
                        sa.Column('error', sa.String(length=300), nullable=True),
                        sa.Column('acted_at', sa.DateTime(timezone=True), nullable=True),
                        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
                        sa.UniqueConstraint('channel_id', 'comment_id'))
        op.create_index('ix_comment_items_user_id', 'comment_items', ['user_id'])


def downgrade() -> None:
    op.drop_table('comment_items')
    op.drop_table('channel_assistants')
    op.drop_column('email_logs', 'meta')
