"""Persist agent review results, edge proposals, and researcher decisions."""
from alembic import op
import sqlalchemy as sa

revision = '0005_agent_reviews'
down_revision = '0004_sources_ingestion'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'agent_reviews',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('specialist', sa.String(40), nullable=False, server_default='Controller'),
        sa.Column('provider', sa.String(80), nullable=False),
        sa.Column('status', sa.String(24), nullable=False, server_default='running'),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.Column('error', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_agent_reviews_workspace_id', 'agent_reviews', ['workspace_id'])

    op.create_table(
        'edge_proposals',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('review_id', sa.String(36), sa.ForeignKey('agent_reviews.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_id', sa.String(36), sa.ForeignKey('entities.id'), nullable=False),
        sa.Column('target_id', sa.String(36), sa.ForeignKey('entities.id'), nullable=False),
        sa.Column('relation', sa.String(120), nullable=False),
        sa.Column('explanation', sa.Text(), nullable=False),
        sa.Column('evidence_excerpt_ids', sa.JSON(), nullable=False),
        sa.Column('specialist', sa.String(40), nullable=False, server_default='Organizer'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_edge_proposals_workspace_id', 'edge_proposals', ['workspace_id'])
    op.create_index('ix_edge_proposals_review_id', 'edge_proposals', ['review_id'])

    op.create_table(
        'proposal_decisions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('proposal_id', sa.String(36), sa.ForeignKey('edge_proposals.id', ondelete='CASCADE'), nullable=False),
        sa.Column('specialist', sa.String(80), nullable=False),
        sa.Column('action', sa.String(20), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('outcome', sa.String(24), nullable=False),
        sa.Column('relation', sa.String(120), nullable=True),
        sa.Column('explanation', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action in ('accept','edit','dismiss')", name='ck_proposal_decision_action'),
        sa.CheckConstraint("outcome in ('proposed','accepted','dismissed')", name='ck_proposal_decision_outcome'),
    )
    op.create_index('ix_proposal_decisions_workspace_id', 'proposal_decisions', ['workspace_id'])
    op.create_index('ix_proposal_decisions_proposal_id', 'proposal_decisions', ['proposal_id'])


def downgrade():
    op.drop_index('ix_proposal_decisions_proposal_id', table_name='proposal_decisions')
    op.drop_index('ix_proposal_decisions_workspace_id', table_name='proposal_decisions')
    op.drop_table('proposal_decisions')
    op.drop_index('ix_edge_proposals_review_id', table_name='edge_proposals')
    op.drop_index('ix_edge_proposals_workspace_id', table_name='edge_proposals')
    op.drop_table('edge_proposals')
    op.drop_index('ix_agent_reviews_workspace_id', table_name='agent_reviews')
    op.drop_table('agent_reviews')
