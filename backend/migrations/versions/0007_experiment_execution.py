"""Add leased execution state and private artifacts to approved runs."""
from alembic import op
import sqlalchemy as sa

revision = '0007_experiment_execution'
down_revision = '0006_experiment_plans'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('experiment_runs') as batch:
        batch.drop_constraint('ck_experiment_run_status', type_='check')
        batch.create_check_constraint(
            'ck_experiment_run_status',
            "status in ('queued','running','succeeded','failed','cancelled')",
        )
        batch.add_column(sa.Column('worker_id', sa.String(120), nullable=True))
        batch.add_column(sa.Column('lease_expires_at', sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'))
        batch.add_column(sa.Column('started_at', sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column('error', sa.Text(), nullable=False, server_default=''))
        batch.add_column(sa.Column('logs', sa.Text(), nullable=False, server_default=''))
        batch.add_column(sa.Column('result', sa.JSON(), nullable=False, server_default='{}'))
        batch.add_column(sa.Column('artifacts', sa.JSON(), nullable=False, server_default='[]'))
    op.create_index('ix_experiment_runs_status_lease', 'experiment_runs', ['status', 'lease_expires_at'])


def downgrade():
    op.drop_index('ix_experiment_runs_status_lease', table_name='experiment_runs')
    with op.batch_alter_table('experiment_runs') as batch:
        batch.drop_column('artifacts')
        batch.drop_column('result')
        batch.drop_column('logs')
        batch.drop_column('error')
        batch.drop_column('finished_at')
        batch.drop_column('started_at')
        batch.drop_column('attempts')
        batch.drop_column('lease_expires_at')
        batch.drop_column('worker_id')
        batch.drop_constraint('ck_experiment_run_status', type_='check')
        batch.create_check_constraint(
            'ck_experiment_run_status',
            "status in ('queued','running','completed','failed')",
        )
