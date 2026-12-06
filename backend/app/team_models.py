"""Durable research team checkpoints; output IDs point to existing domain records."""
from datetime import datetime
from sqlalchemy import String, JSON, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, now


class ResearchWorkflow(Base):
    __tablename__ = 'research_workflows'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id'), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey('users.id'))
    request_key: Mapped[str] = mapped_column(String(80))
    inputs: Mapped[dict] = mapped_column(JSON)
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default='papers')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint('workspace_id', 'request_key', name='uq_team_request'),)


class AgentHandoff(Base):
    __tablename__ = 'agent_handoffs'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id'), index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey('research_workflows.id'), index=True)
    agent: Mapped[str] = mapped_column(String(40))
    input_ids: Mapped[list] = mapped_column(JSON)
    output_ids: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(24))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint('workflow_id', 'agent', name='uq_team_agent'),)
