"""Paper analysis artifacts and human-reviewed evidence connections."""
from datetime import datetime
from sqlalchemy import String, Text, DateTime, ForeignKey, JSON, UniqueConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, now


class PaperIdentity(Base):
    __tablename__='paper_identities'
    __table_args__=(UniqueConstraint('workspace_id','kind','value',name='uq_paper_identity'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id: Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True)
    source_id: Mapped[str]=mapped_column(ForeignKey('sources.id',ondelete='CASCADE'))
    kind: Mapped[str]=mapped_column(String(20))
    value: Mapped[str]=mapped_column(String(500))


class PaperAnalysis(Base):
    __tablename__ = 'paper_analyses'
    __table_args__ = (UniqueConstraint('source_id','input_hash',name='uq_paper_analysis_input'),
                     Index('uq_paper_analysis_active','source_id',unique=True,
                           postgresql_where=text("status IN ('pending','analyzing')"),
                           sqlite_where=text("status IN ('pending','analyzing')")))
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id'),index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id',ondelete='CASCADE'),index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey('users.id'))
    input_hash: Mapped[str] = mapped_column(String(64))
    job_id: Mapped[str | None] = mapped_column(String(36),nullable=True)
    mode: Mapped[str] = mapped_column(String(24))
    input_json: Mapped[dict] = mapped_column(JSON,default=dict)
    result: Mapped[dict] = mapped_column(JSON,default=dict)
    status: Mapped[str] = mapped_column(String(20),default='pending')
    provider: Mapped[str] = mapped_column(String(40))
    error: Mapped[str] = mapped_column(Text,default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class PaperPoint(Base):
    __tablename__ = 'paper_points'
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    analysis_id: Mapped[str] = mapped_column(ForeignKey('paper_analyses.id',ondelete='CASCADE'),index=True)
    title: Mapped[str] = mapped_column(String(300))
    type: Mapped[str] = mapped_column(String(40))
    explanation: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON,default=list)
    node_id: Mapped[str | None] = mapped_column(String(36),nullable=True)


class PaperConnectionRun(Base):
    __tablename__ = 'paper_connection_runs'
    __table_args__ = (UniqueConstraint('workspace_id','input_hash',name='uq_paper_connection_input'),)
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id'),index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey('users.id'))
    input_hash: Mapped[str] = mapped_column(String(64))
    job_id: Mapped[str | None] = mapped_column(String(36),nullable=True)
    source_ids: Mapped[list] = mapped_column(JSON)
    input_json: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20),default='pending')
    provider: Mapped[str] = mapped_column(String(40))
    error: Mapped[str] = mapped_column(Text,default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class PaperConnection(Base):
    __tablename__ = 'paper_connections'
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    run_id: Mapped[str] = mapped_column(ForeignKey('paper_connection_runs.id',ondelete='CASCADE'),index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey('entities.id',ondelete='CASCADE'))
    target_id: Mapped[str] = mapped_column(ForeignKey('entities.id',ondelete='CASCADE'))
    relation: Mapped[str] = mapped_column(String(40))
    explanation: Mapped[str] = mapped_column(Text)
    context: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20),default='proposed')
    decisions: Mapped[list] = mapped_column(JSON,default=list)
    edge_id: Mapped[str | None] = mapped_column(String(36),nullable=True)
