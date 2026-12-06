"""Named accounts, opaque sessions, and strict membership roles."""
from alembic import op
import sqlalchemy as sa
revision='0002_sessions_roles';down_revision='0001_initial';branch_labels=None;depends_on=None
def upgrade():
 op.add_column('users',sa.Column('name',sa.String(180),nullable=False,server_default='Researcher'))
 op.execute("UPDATE users SET email=lower(trim(email))")
 op.create_table('sessions',sa.Column('token_hash',sa.String(64),primary_key=True),sa.Column('user_id',sa.String(36),sa.ForeignKey('users.id',ondelete='CASCADE'),nullable=False),sa.Column('csrf_token',sa.String(64),nullable=False),sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('last_seen_at',sa.DateTime(timezone=True),nullable=False))
 op.create_index('ix_sessions_user_id','sessions',['user_id']);op.create_index('ix_sessions_expires_at','sessions',['expires_at'])
 with op.batch_alter_table('memberships') as batch:
  batch.create_unique_constraint('uq_membership_workspace_user',['workspace_id','user_id'])
  batch.create_check_constraint('ck_membership_role',"role in ('owner','editor','viewer')")
def downgrade():
 with op.batch_alter_table('memberships') as batch:
  batch.drop_constraint('ck_membership_role',type_='check');batch.drop_constraint('uq_membership_workspace_user',type_='unique')
 op.drop_index('ix_sessions_expires_at',table_name='sessions');op.drop_index('ix_sessions_user_id',table_name='sessions');op.drop_table('sessions');op.drop_column('users','name')
