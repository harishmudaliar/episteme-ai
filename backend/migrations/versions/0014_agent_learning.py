"""Typed task provenance, reviewed feedback and dataset diagnostics."""
from alembic import op
import sqlalchemy as sa
revision='0014_agent_learning'
down_revision='0013_research_team'
branch_labels=depends_on=None


def upgrade():
    with op.batch_alter_table('edges') as batch:
        batch.drop_constraint('ck_edge_relation_type',type_='check')
        batch.create_check_constraint('ck_edge_relation_type',"relation in ('related','grounded_by','evaluated_on','suggests','tested_by','produced','supports','uses','cites','answers','derived_from','contradicts','implements','measures','contrasts_with','uses_same_method','uses_same_dataset','extends','related_to')")
    op.add_column('dataset_versions',sa.Column('diagnostics',sa.JSON(),nullable=False,server_default='{}'))
    op.create_table('agent_tasks',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id'),nullable=False),
        sa.Column('workflow_id',sa.String(36),sa.ForeignKey('research_workflows.id'),nullable=True),
        sa.Column('role',sa.String(24),nullable=False),sa.Column('record_id',sa.String(36),nullable=False),
        sa.Column('contract',sa.JSON(),nullable=False),sa.Column('status',sa.String(24),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('workspace_id','role','record_id',name='uq_agent_task_record'))
    op.create_table('agent_feedback',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id'),nullable=False),
        sa.Column('role',sa.String(24),nullable=False),sa.Column('target_kind',sa.String(24),nullable=False),
        sa.Column('target_id',sa.String(36),nullable=False),sa.Column('reviewer_id',sa.String(36),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('action',sa.String(24),nullable=False),sa.Column('signal_type',sa.String(32),nullable=False),
        sa.Column('content',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    for table,columns in [('agent_tasks',['workspace_id','workflow_id']),('agent_feedback',['workspace_id','role'])]:
        for column in columns:op.create_index(f'ix_{table}_{column}',table,[column])


def downgrade():
    op.drop_table('agent_feedback');op.drop_table('agent_tasks');op.drop_column('dataset_versions','diagnostics')
