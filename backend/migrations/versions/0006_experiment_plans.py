"""Persist versioned clustering plans, decisions, and idempotent queued runs."""
from alembic import op
import sqlalchemy as sa

revision = '0006_experiment_plans'
down_revision = '0005_agent_reviews'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'experiment_plans',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('question_id', sa.String(36), sa.ForeignKey('entities.id', ondelete='CASCADE'), nullable=False),
        sa.Column('template_id', sa.String(80), nullable=False, server_default='clustering'),
        sa.Column('template_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('dataset_mode', sa.String(20), nullable=False),
        sa.Column('dataset_version_id', sa.String(36), sa.ForeignKey('dataset_versions.id'), nullable=True),
        sa.Column('dataset_snapshot', sa.JSON(), nullable=False),
        sa.Column('configuration', sa.JSON(), nullable=False),
        sa.Column('planner_summary', sa.Text(), nullable=False, server_default=''),
        sa.Column('status', sa.String(24), nullable=False, server_default='proposed'),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("dataset_mode in ('demo','csv_version')", name='ck_experiment_plan_dataset_mode'),
        sa.CheckConstraint("status in ('proposed','changes_requested','rejected','approved','superseded')", name='ck_experiment_plan_status'),
        sa.CheckConstraint("revision >= 1", name='ck_experiment_plan_revision'),
        sa.CheckConstraint(
            "(dataset_mode = 'demo' AND dataset_version_id IS NULL) OR "
            "(dataset_mode = 'csv_version' AND dataset_version_id IS NOT NULL)",
            name='ck_experiment_plan_dataset_selection',
        ),
        sa.UniqueConstraint('workspace_id', 'template_id', 'question_id', 'revision', name='uq_experiment_plan_revision'),
    )
    op.create_index('ix_experiment_plans_workspace_id', 'experiment_plans', ['workspace_id'])
    op.create_index('ix_experiment_plans_question_id', 'experiment_plans', ['question_id'])

    op.create_table(
        'experiment_plan_decisions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('experiment_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('actor_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('specialist', sa.String(80), nullable=False, server_default='Researcher'),
        sa.Column('action', sa.String(24), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('outcome', sa.String(24), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action in ('edit','request_changes','reject','approve')", name='ck_experiment_plan_decision_action'),
        sa.CheckConstraint(
            "outcome in ('proposed','changes_requested','rejected','approved','queued','already_queued')",
            name='ck_experiment_plan_decision_outcome',
        ),
    )
    op.create_index('ix_experiment_plan_decisions_workspace_id', 'experiment_plan_decisions', ['workspace_id'])
    op.create_index('ix_experiment_plan_decisions_plan_id', 'experiment_plan_decisions', ['plan_id'])

    op.create_table(
        'experiment_runs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('experiment_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('approved_configuration', sa.JSON(), nullable=False),
        sa.Column('dataset_snapshot', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='queued'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status in ('queued','running','completed','failed')", name='ck_experiment_run_status'),
        sa.UniqueConstraint('plan_id', name='uq_experiment_run_plan'),
    )
    op.create_index('ix_experiment_runs_workspace_id', 'experiment_runs', ['workspace_id'])


def downgrade():
    op.drop_index('ix_experiment_runs_workspace_id', table_name='experiment_runs')
    op.drop_table('experiment_runs')
    op.drop_index('ix_experiment_plan_decisions_plan_id', table_name='experiment_plan_decisions')
    op.drop_index('ix_experiment_plan_decisions_workspace_id', table_name='experiment_plan_decisions')
    op.drop_table('experiment_plan_decisions')
    op.drop_index('ix_experiment_plans_question_id', table_name='experiment_plans')
    op.drop_index('ix_experiment_plans_workspace_id', table_name='experiment_plans')
    op.drop_table('experiment_plans')
