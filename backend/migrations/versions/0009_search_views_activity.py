"""Persist saved graph views and object-linked activity."""
from alembic import op
import sqlalchemy as sa

revision = '0009_search_views_activity'
down_revision = '0008_experiment_lineage'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('activity') as batch:
        batch.add_column(sa.Column('object_type', sa.String(40), nullable=True))
        batch.add_column(sa.Column('object_id', sa.String(36), nullable=True))
    op.create_table(
        'saved_graph_views',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name', sa.String(180), nullable=False),
        sa.Column('filters', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_saved_graph_views_workspace_id', 'saved_graph_views', ['workspace_id'])


def downgrade():
    op.drop_index('ix_saved_graph_views_workspace_id', table_name='saved_graph_views')
    op.drop_table('saved_graph_views')
    with op.batch_alter_table('activity') as batch:
        batch.drop_column('object_id')
        batch.drop_column('object_type')
