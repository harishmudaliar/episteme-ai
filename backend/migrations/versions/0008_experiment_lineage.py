"""Add experiment variants, failure history, and specialist activations."""
from alembic import op
import sqlalchemy as sa

revision = '0008_experiment_lineage'
down_revision = '0007_experiment_execution'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('experiment_plans') as batch:
        batch.add_column(sa.Column('parent_run_id', sa.String(36), nullable=True))
        batch.create_foreign_key(
            'fk_experiment_plans_parent_run_id',
            'experiment_runs',
            ['parent_run_id'],
            ['id'],
        )
    op.create_index('ix_experiment_plans_parent_run_id', 'experiment_plans', ['parent_run_id'])

    op.create_table(
        'experiment_failures',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('failed_run_id', sa.String(36), sa.ForeignKey('experiment_runs.id'), nullable=False),
        sa.Column('failure_type', sa.String(80), nullable=False, server_default='unsupported'),
        sa.Column('error', sa.Text(), nullable=False),
        sa.Column('proposed_fix', sa.JSON(), nullable=False),
        sa.Column('fix_reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('retry_plan_id', sa.String(36), sa.ForeignKey('experiment_plans.id'), nullable=True),
        sa.Column('retry_run_id', sa.String(36), sa.ForeignKey('experiment_runs.id'), nullable=True),
        sa.Column('outcome', sa.String(24), nullable=False, server_default='unsupported'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('failed_run_id', name='uq_experiment_failure_run'),
        sa.CheckConstraint(
            "outcome in ('fix_available','unsupported','retry_proposed','retry_queued','retry_succeeded','retry_failed')",
            name='ck_experiment_failure_outcome',
        ),
    )
    op.create_index('ix_experiment_failures_workspace_id', 'experiment_failures', ['workspace_id'])
    op.create_index('ix_experiment_failures_failed_run_id', 'experiment_failures', ['failed_run_id'])

    op.create_table(
        'experiment_specialist_runs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('experiment_runs.id'), nullable=False),
        sa.Column('specialist', sa.String(40), nullable=False),
        sa.Column('activation_reason', sa.Text(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False, server_default='completed'),
        sa.Column('completion', sa.Text(), nullable=False, server_default=''),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('run_id', 'specialist', name='uq_experiment_specialist_run'),
        sa.CheckConstraint("specialist in ('Controller','Debugger','Reviewer')", name='ck_experiment_specialist_name'),
        sa.CheckConstraint("status in ('completed','failed')", name='ck_experiment_specialist_status'),
    )
    op.create_index('ix_experiment_specialist_runs_workspace_id', 'experiment_specialist_runs', ['workspace_id'])
    op.create_index('ix_experiment_specialist_runs_run_id', 'experiment_specialist_runs', ['run_id'])


def downgrade():
    op.drop_index('ix_experiment_specialist_runs_run_id', table_name='experiment_specialist_runs')
    op.drop_index('ix_experiment_specialist_runs_workspace_id', table_name='experiment_specialist_runs')
    op.drop_table('experiment_specialist_runs')
    op.drop_index('ix_experiment_failures_failed_run_id', table_name='experiment_failures')
    op.drop_index('ix_experiment_failures_workspace_id', table_name='experiment_failures')
    op.drop_table('experiment_failures')
    op.drop_index('ix_experiment_plans_parent_run_id', table_name='experiment_plans')
    with op.batch_alter_table('experiment_plans') as batch:
        batch.drop_constraint('fk_experiment_plans_parent_run_id', type_='foreignkey')
        batch.drop_column('parent_run_id')
