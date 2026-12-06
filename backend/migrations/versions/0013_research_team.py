"""Persistent agent handoffs and recommendation provenance (additive)."""
from alembic import op
import sqlalchemy as sa

revision = '0013_research_team'
down_revision = '0012_paper_evidence'
branch_labels = depends_on = None


def upgrade():
    op.add_column('experiment_plans', sa.Column('research_context', sa.JSON(), nullable=False, server_default='{}'))
    op.add_column('experiment_failures', sa.Column('memory_context', sa.JSON(), nullable=False, server_default='{}'))
    op.create_table('research_workflows',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('request_key', sa.String(80), nullable=False),
        sa.Column('inputs', sa.JSON(), nullable=False), sa.Column('state', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('workspace_id', 'request_key', name='uq_team_request'))
    op.create_table('agent_handoffs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('workflow_id', sa.String(36), sa.ForeignKey('research_workflows.id'), nullable=False),
        sa.Column('agent', sa.String(40), nullable=False),
        sa.Column('input_ids', sa.JSON(), nullable=False), sa.Column('output_ids', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(24), nullable=False), sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('workflow_id', 'agent', name='uq_team_agent'))
    for table, columns in [('research_workflows', ['workspace_id']), ('agent_handoffs', ['workspace_id', 'workflow_id'])]:
        for column in columns: op.create_index(f'ix_{table}_{column}', table, [column])


def downgrade():
    op.drop_table('agent_handoffs')
    op.drop_table('research_workflows')
    op.drop_column('experiment_failures', 'memory_context')
    op.drop_column('experiment_plans', 'research_context')
