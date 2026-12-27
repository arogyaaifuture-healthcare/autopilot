"""monthly usage counters

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    if sa.inspect(op.get_bind()).has_table('usage_counters'):   # already made by create_all()
        return
    op.create_table('usage_counters',
                    sa.Column('key', sa.String(length=40), nullable=False),
                    sa.Column('month', sa.String(length=7), nullable=False),
                    sa.Column('amount', sa.BigInteger(), nullable=False),
                    sa.PrimaryKeyConstraint('key', 'month'))


def downgrade() -> None:
    op.drop_table('usage_counters')
