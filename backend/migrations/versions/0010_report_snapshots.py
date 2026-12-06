"""Persist immutable Markdown report snapshots and share state."""
from alembic import op
import sqlalchemy as sa

revision = '0010_report_snapshots'
down_revision = '0009_search_views_activity'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'report_snapshots',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('title', sa.String(240), nullable=False),
        sa.Column('options', sa.JSON(), nullable=False),
        sa.Column('markdown', sa.Text(), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("state in ('draft','published','revoked')", name='ck_report_snapshot_state'),
        sa.UniqueConstraint('token_hash', name='uq_report_snapshot_token_hash'),
    )
    op.create_index('ix_report_snapshots_workspace_id', 'report_snapshots', ['workspace_id'])


def downgrade():
    op.drop_index('ix_report_snapshots_workspace_id', table_name='report_snapshots')
    op.drop_table('report_snapshots')
