"""revocable sessions

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if 'session_version' not in {c['name'] for c in insp.get_columns('users')}:
        op.add_column('users', sa.Column('session_version', sa.Integer(), server_default='0', nullable=False))
    op.alter_column('usage_counters', 'key', type_=sa.String(length=48), existing_nullable=False)


def downgrade() -> None:
    op.drop_column('users', 'session_version')
