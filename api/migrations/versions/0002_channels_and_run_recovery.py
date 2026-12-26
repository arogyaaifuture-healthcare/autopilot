"""channels and run recovery

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A database made by create_all() from newer code already has some of this, so each change is only made if missing.
    insp = sa.inspect(op.get_bind())

    def add(table: str, column: sa.Column) -> None:
        if column.name not in {c['name'] for c in insp.get_columns(table)}:
            op.add_column(table, column)

    add('autopilot_runs', sa.Column('pending', sa.JSON(none_as_null=True), nullable=True))
    add('autopilot_runs', sa.Column('config', sa.JSON(), nullable=True))
    add('autopilot_runs', sa.Column('due_at', sa.DateTime(timezone=True), nullable=True))
    if 'ix_autopilot_runs_due_at' not in {i['name'] for i in insp.get_indexes('autopilot_runs')}:
        op.create_index('ix_autopilot_runs_due_at', 'autopilot_runs', ['due_at'])
    had_profile_channel = 'channel_id' in {c['name'] for c in insp.get_columns('channel_profiles')}
    add('channel_profiles', sa.Column('channel_id', sa.String(length=64), server_default='', nullable=False))
    # Accounts keep an empty channel_id: it is filled from the account's own token on the next analysis or reconnect.
    # Guessing it from an old analysis could label a token with the wrong channel.
    add('oauth_accounts', sa.Column('channel_id', sa.String(length=64), server_default='', nullable=False))
    add('oauth_accounts', sa.Column('channel_title', sa.String(length=200), server_default='', nullable=False))
    add('oauth_accounts', sa.Column('selected', sa.Boolean(), server_default=sa.text('false'), nullable=False))

    uniques = {u['name'] for u in insp.get_unique_constraints('oauth_accounts')}
    if 'oauth_accounts_provider_provider_user_id_key' in uniques:
        op.drop_constraint('oauth_accounts_provider_provider_user_id_key', 'oauth_accounts', type_='unique')
    if 'uq_oauth_identity_channel' not in uniques:
        op.create_unique_constraint('uq_oauth_identity_channel', 'oauth_accounts', ['provider', 'provider_user_id', 'channel_id'])

    # one analysis per channel: fill the new key from the stored analysis, then widen the primary key
    if not had_profile_channel:
        op.execute("""UPDATE channel_profiles SET channel_id = CASE WHEN data->>'platform' = 'instagram' THEN 'instagram'
                      ELSE COALESCE(data->'channel'->>'id', '') END""")
    if 'channel_id' not in insp.get_pk_constraint('channel_profiles')['constrained_columns']:
        op.drop_constraint('channel_profiles_pkey', 'channel_profiles', type_='primary')
        op.create_primary_key('channel_profiles_pkey', 'channel_profiles', ['user_id', 'channel_id'])
    # several Autopilot plans may now run for one user (one per channel)
    op.drop_index('uq_jobs_one_active', table_name='jobs')
    op.create_index('uq_jobs_one_active', 'jobs', ['user_id', 'kind'], unique=True,
                    postgresql_where=sa.text("status in ('queued','running') and kind not in ('video','autopilot_run')"))


def downgrade() -> None:
    raise NotImplementedError("Restore from a backup: accounts may now hold several channels, which the old schema cannot store.")
