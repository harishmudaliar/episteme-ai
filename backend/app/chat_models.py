"""Private research conversations; deliberately separate from agent research_memory."""
from datetime import datetime
from sqlalchemy import String, Text, DateTime, ForeignKey, JSON, Boolean, UniqueConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, now


class Conversation(Base):
    __tablename__ = 'chat_conversations'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id'), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    title: Mapped[str] = mapped_column(String(180), default='New chat')
    scope: Mapped[str] = mapped_column(String(20), default='general')
    source_ids: Mapped[list] = mapped_column(JSON, default=list)
    use_memory: Mapped[bool] = mapped_column(Boolean, default=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    branch_message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    summary: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ChatMessage(Base):
    __tablename__ = 'chat_messages'
    __table_args__ = (UniqueConstraint('conversation_id', 'request_key', 'role', name='uq_chat_request_role'),
                     Index('uq_chat_active_reply', 'conversation_id', unique=True,
                           postgresql_where=text("status = 'generating'"), sqlite_where=text("status = 'generating'")))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey('chat_conversations.id', ondelete='CASCADE'), index=True)
    request_key: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text, default='')
    scope: Mapped[str] = mapped_column(String(20))
    source_ids: Mapped[list] = mapped_column(JSON, default=list)
    context_source_ids: Mapped[list] = mapped_column(JSON, default=list)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default='complete')
    error: Mapped[str] = mapped_column(Text, default='')
    provider: Mapped[str] = mapped_column(String(40), default='')
    generation_token: Mapped[str] = mapped_column(String(36), default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WorkspaceMemory(Base):
    __tablename__ = 'chat_memories'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id'), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    content: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
