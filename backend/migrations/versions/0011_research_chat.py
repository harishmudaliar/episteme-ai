"""Research chat and private explicit memory."""
from alembic import op
import sqlalchemy as sa

revision = '0011_research_chat'
down_revision = '0010_report_snapshots'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('chat_conversations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('title', sa.String(180), nullable=False),
        sa.Column('scope', sa.String(20), nullable=False),
        sa.Column('source_ids', sa.JSON(), nullable=False),
        sa.Column('use_memory', sa.Boolean(), nullable=False),
        sa.Column('archived', sa.Boolean(), nullable=False),
        sa.Column('parent_id', sa.String(36), nullable=True),
        sa.Column('branch_message_id', sa.String(36), nullable=True),
        sa.Column('summary', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('chat_messages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('conversation_id', sa.String(36), sa.ForeignKey('chat_conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_key', sa.String(80), nullable=False),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('scope', sa.String(20), nullable=False),
        sa.Column('source_ids', sa.JSON(), nullable=False),
        sa.Column('context_source_ids', sa.JSON(), nullable=False),
        sa.Column('citations', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('error', sa.Text(), nullable=False),
        sa.Column('provider', sa.String(40), nullable=False),
        sa.Column('generation_token', sa.String(36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('conversation_id','request_key','role',name='uq_chat_request_role'))
    op.create_table('chat_memories',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    for table, columns in [('chat_conversations', ['workspace_id','user_id']),
                           ('chat_messages', ['conversation_id']), ('chat_memories', ['workspace_id','user_id'])]:
        for column in columns:
            op.create_index(f'ix_{table}_{column}', table, [column])
    op.create_index('uq_chat_active_reply', 'chat_messages', ['conversation_id'], unique=True,
                    postgresql_where=sa.text("status = 'generating'"), sqlite_where=sa.text("status = 'generating'"))


def downgrade():
    for table in ('chat_messages', 'chat_memories', 'chat_conversations'):
        op.drop_table(table)
