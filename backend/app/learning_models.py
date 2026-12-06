"""Shared task provenance and workspace feedback, separate from private chat memory."""
from datetime import datetime
from sqlalchemy import String, JSON, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, now


class AgentTask(Base):
    __tablename__='agent_tasks'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True)
    workflow_id:Mapped[str|None]=mapped_column(ForeignKey('research_workflows.id'),nullable=True,index=True)
    role:Mapped[str]=mapped_column(String(24))
    record_id:Mapped[str]=mapped_column(String(36))
    contract:Mapped[dict]=mapped_column(JSON,default=dict)
    status:Mapped[str]=mapped_column(String(24))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    __table_args__=(UniqueConstraint('workspace_id','role','record_id',name='uq_agent_task_record'),)


class AgentFeedback(Base):
    __tablename__='agent_feedback'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True)
    role:Mapped[str]=mapped_column(String(24),index=True)
    target_kind:Mapped[str]=mapped_column(String(24))
    target_id:Mapped[str]=mapped_column(String(36))
    reviewer_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
    action:Mapped[str]=mapped_column(String(24))
    signal_type:Mapped[str]=mapped_column(String(32),default='researcher_decision')
    content:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
