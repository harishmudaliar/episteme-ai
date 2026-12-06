import uuid
from datetime import datetime,timezone
from sqlalchemy import String,Text,DateTime,ForeignKey,JSON,UniqueConstraint,CheckConstraint,Float,Integer
from sqlalchemy.orm import Mapped,mapped_column
from .db import Base
def uid(): return str(uuid.uuid4())
def now(): return datetime.now(timezone.utc)
class User(Base):
    __tablename__='users'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); name:Mapped[str]=mapped_column(String(180),default='Researcher'); email:Mapped[str]=mapped_column(String(320),unique=True,index=True); password_hash:Mapped[str]=mapped_column(String(256)); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Workspace(Base):
    __tablename__='workspaces'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); name:Mapped[str]=mapped_column(String(180)); owner_id:Mapped[str]=mapped_column(ForeignKey('users.id'),index=True); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Membership(Base):
    __tablename__='memberships'; __table_args__=(UniqueConstraint('workspace_id','user_id',name='uq_membership_workspace_user'),CheckConstraint("role in ('owner','editor','viewer')",name='ck_membership_role')); id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); user_id:Mapped[str]=mapped_column(ForeignKey('users.id'),index=True); role:Mapped[str]=mapped_column(String(20),default='owner')
class LoginSession(Base):
    __tablename__='sessions'; token_hash:Mapped[str]=mapped_column(String(64),primary_key=True); user_id:Mapped[str]=mapped_column(ForeignKey('users.id',ondelete='CASCADE'),index=True); csrf_token:Mapped[str]=mapped_column(String(64)); expires_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),index=True); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now); last_seen_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Entity(Base):
    __tablename__='entities'; __table_args__=(CheckConstraint("type in ('question','note','topic','method','paper','dataset','webpage','code','suggestion','run','result')",name='ck_entity_graph_node_type'),); id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); type:Mapped[str]=mapped_column(String(32)); title:Mapped[str]=mapped_column(String(500)); content:Mapped[str]=mapped_column(Text,default=''); metadata_json:Mapped[dict]=mapped_column('metadata',JSON,default=dict); position_x:Mapped[float|None]=mapped_column(Float,nullable=True); position_y:Mapped[float|None]=mapped_column(Float,nullable=True); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Edge(Base):
    __tablename__='edges'; __table_args__=(CheckConstraint("relation in ('related','grounded_by','evaluated_on','suggests','tested_by','produced','supports','uses','cites','answers','derived_from','contradicts','implements','measures','contrasts_with','uses_same_method','uses_same_dataset','extends','related_to')",name='ck_edge_relation_type'),); id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); source_id:Mapped[str]=mapped_column(ForeignKey('entities.id')); target_id:Mapped[str]=mapped_column(ForeignKey('entities.id')); relation:Mapped[str]=mapped_column(String(120),default='related')
    evidence_json:Mapped[dict]=mapped_column(JSON,default=dict)
class Job(Base):
    __tablename__='jobs'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); kind:Mapped[str]=mapped_column(String(32)); payload:Mapped[dict]=mapped_column(JSON,default=dict); status:Mapped[str]=mapped_column(String(20),default='queued'); result:Mapped[dict]=mapped_column(JSON,default=dict); error:Mapped[str]=mapped_column(Text,default=''); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now); finished_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
class Activity(Base):
    __tablename__='activity'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); actor_id:Mapped[str|None]=mapped_column(ForeignKey('users.id'),nullable=True); action:Mapped[str]=mapped_column(String(180)); detail:Mapped[str]=mapped_column(Text,default=''); object_type:Mapped[str|None]=mapped_column(String(40),nullable=True); object_id:Mapped[str|None]=mapped_column(String(36),nullable=True); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class SavedGraphView(Base):
    __tablename__='saved_graph_views'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); created_by:Mapped[str]=mapped_column(ForeignKey('users.id')); name:Mapped[str]=mapped_column(String(180)); filters:Mapped[dict]=mapped_column(JSON,default=dict); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now); updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Memory(Base):
    __tablename__='research_memory'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); job_id:Mapped[str|None]=mapped_column(ForeignKey('jobs.id'),nullable=True); kind:Mapped[str]=mapped_column(String(60)); content:Mapped[dict]=mapped_column(JSON,default=dict); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Source(Base):
    __tablename__='sources'; __table_args__=(UniqueConstraint('entity_id',name='uq_source_entity'),CheckConstraint("kind in ('pdf','paper','webpage','repository','csv')",name='ck_source_kind'),CheckConstraint("status in ('queued','processing','ready','failed')",name='ck_source_status')); id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); entity_id:Mapped[str]=mapped_column(ForeignKey('entities.id',ondelete='CASCADE'),index=True); kind:Mapped[str]=mapped_column(String(24)); status:Mapped[str]=mapped_column(String(20),default='queued'); url:Mapped[str]=mapped_column(Text,default=''); doi:Mapped[str]=mapped_column(String(500),default=''); authors:Mapped[str]=mapped_column(Text,default=''); year:Mapped[str]=mapped_column(String(20),default=''); venue:Mapped[str]=mapped_column(String(500),default=''); notes:Mapped[str]=mapped_column(Text,default=''); tags:Mapped[list]=mapped_column(JSON,default=list); original_name:Mapped[str]=mapped_column(String(500),default=''); storage_path:Mapped[str]=mapped_column(Text,default=''); mime_type:Mapped[str]=mapped_column(String(160),default=''); fingerprint:Mapped[str]=mapped_column(String(64),default=''); error:Mapped[str]=mapped_column(Text,default=''); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now); updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    abstract:Mapped[str]=mapped_column(Text,default='')
    metadata_origin:Mapped[str]=mapped_column(String(30),default='manual')
    ingestion_progress:Mapped[int]=mapped_column(Integer,default=0)
class SourcePassage(Base):
    __tablename__='source_passages'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); source_id:Mapped[str]=mapped_column(ForeignKey('sources.id',ondelete='CASCADE'),index=True); page_number:Mapped[int]=mapped_column(Integer); ordinal:Mapped[int]=mapped_column(Integer); text:Mapped[str]=mapped_column(Text)
    section:Mapped[str]=mapped_column(String(120),default='')
class DatasetVersion(Base):
    __tablename__='dataset_versions'; __table_args__=(UniqueConstraint('source_id','version',name='uq_dataset_source_version'),UniqueConstraint('source_id','fingerprint',name='uq_dataset_fingerprint')); id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); source_id:Mapped[str]=mapped_column(ForeignKey('sources.id',ondelete='CASCADE'),index=True); version:Mapped[int]=mapped_column(Integer); fingerprint:Mapped[str]=mapped_column(String(64)); storage_path:Mapped[str]=mapped_column(Text,default=''); original_name:Mapped[str]=mapped_column(String(500),default=''); columns:Mapped[list]=mapped_column(JSON,default=list); preview:Mapped[list]=mapped_column(JSON,default=list); row_count:Mapped[int]=mapped_column(Integer,default=0); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    diagnostics:Mapped[dict]=mapped_column(JSON,default=dict)
class AgentReview(Base):
    __tablename__='agent_reviews'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); specialist:Mapped[str]=mapped_column(String(40),default='Controller'); provider:Mapped[str]=mapped_column(String(80)); status:Mapped[str]=mapped_column(String(24),default='running'); result:Mapped[dict]=mapped_column(JSON,default=dict); error:Mapped[str]=mapped_column(Text,default=''); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now); finished_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
class EdgeProposal(Base):
    __tablename__='edge_proposals'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); review_id:Mapped[str]=mapped_column(ForeignKey('agent_reviews.id',ondelete='CASCADE'),index=True); source_id:Mapped[str]=mapped_column(ForeignKey('entities.id')); target_id:Mapped[str]=mapped_column(ForeignKey('entities.id')); relation:Mapped[str]=mapped_column(String(120)); explanation:Mapped[str]=mapped_column(Text); evidence_excerpt_ids:Mapped[list]=mapped_column(JSON,default=list); specialist:Mapped[str]=mapped_column(String(40),default='Organizer'); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class ProposalDecision(Base):
    __tablename__='proposal_decisions'; id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid); workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True); proposal_id:Mapped[str]=mapped_column(ForeignKey('edge_proposals.id',ondelete='CASCADE'),index=True); specialist:Mapped[str]=mapped_column(String(80)); action:Mapped[str]=mapped_column(String(20)); reason:Mapped[str]=mapped_column(Text); outcome:Mapped[str]=mapped_column(String(24)); relation:Mapped[str|None]=mapped_column(String(120),nullable=True); explanation:Mapped[str|None]=mapped_column(Text,nullable=True); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class ExperimentPlan(Base):
    __tablename__='experiment_plans'
    __table_args__=(
        UniqueConstraint('workspace_id','template_id','question_id','revision',name='uq_experiment_plan_revision'),
        CheckConstraint("dataset_mode in ('demo','csv_version')",name='ck_experiment_plan_dataset_mode'),
        CheckConstraint("status in ('proposed','changes_requested','rejected','approved','superseded')",name='ck_experiment_plan_status'),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True)
    question_id:Mapped[str]=mapped_column(ForeignKey('entities.id',ondelete='CASCADE'),index=True)
    template_id:Mapped[str]=mapped_column(String(80),default='clustering')
    template_version:Mapped[int]=mapped_column(Integer,default=1)
    revision:Mapped[int]=mapped_column(Integer)
    dataset_mode:Mapped[str]=mapped_column(String(20))
    dataset_version_id:Mapped[str|None]=mapped_column(ForeignKey('dataset_versions.id'),nullable=True)
    dataset_snapshot:Mapped[dict]=mapped_column(JSON,default=dict)
    configuration:Mapped[dict]=mapped_column(JSON,default=dict)
    parent_run_id:Mapped[str|None]=mapped_column(ForeignKey('experiment_runs.id'),nullable=True,index=True)
    research_context:Mapped[dict]=mapped_column(JSON,default=dict)
    planner_summary:Mapped[str]=mapped_column(Text,default='')
    status:Mapped[str]=mapped_column(String(24),default='proposed')
    created_by:Mapped[str]=mapped_column(ForeignKey('users.id'))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ExperimentPlanDecision(Base):
    __tablename__='experiment_plan_decisions'
    __table_args__=(
        CheckConstraint("action in ('edit','request_changes','reject','approve')",name='ck_experiment_plan_decision_action'),
        CheckConstraint("outcome in ('proposed','changes_requested','rejected','approved','queued','already_queued')",name='ck_experiment_plan_decision_outcome'),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True)
    plan_id:Mapped[str]=mapped_column(ForeignKey('experiment_plans.id',ondelete='CASCADE'),index=True)
    actor_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
    specialist:Mapped[str]=mapped_column(String(80),default='Researcher')
    action:Mapped[str]=mapped_column(String(24))
    reason:Mapped[str]=mapped_column(Text)
    outcome:Mapped[str]=mapped_column(String(24))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ExperimentRun(Base):
    __tablename__='experiment_runs'
    __table_args__=(
        UniqueConstraint('plan_id',name='uq_experiment_run_plan'),
        CheckConstraint("status in ('queued','running','succeeded','failed','cancelled')",name='ck_experiment_run_status'),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True)
    plan_id:Mapped[str]=mapped_column(ForeignKey('experiment_plans.id',ondelete='CASCADE'))
    approved_configuration:Mapped[dict]=mapped_column(JSON,default=dict)
    dataset_snapshot:Mapped[dict]=mapped_column(JSON,default=dict)
    status:Mapped[str]=mapped_column(String(20),default='queued')
    worker_id:Mapped[str|None]=mapped_column(String(120),nullable=True)
    lease_expires_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    started_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    finished_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    error:Mapped[str]=mapped_column(Text,default='')
    logs:Mapped[str]=mapped_column(Text,default='')
    result:Mapped[dict]=mapped_column(JSON,default=dict)
    artifacts:Mapped[list]=mapped_column(JSON,default=list)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ExperimentFailure(Base):
    __tablename__='experiment_failures'
    __table_args__=(
        UniqueConstraint('failed_run_id',name='uq_experiment_failure_run'),
        CheckConstraint("outcome in ('fix_available','unsupported','retry_proposed','retry_queued','retry_succeeded','retry_failed')",name='ck_experiment_failure_outcome'),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True)
    failed_run_id:Mapped[str]=mapped_column(ForeignKey('experiment_runs.id'),index=True)
    memory_context:Mapped[dict]=mapped_column(JSON,default=dict)
    failure_type:Mapped[str]=mapped_column(String(80),default='unsupported')
    error:Mapped[str]=mapped_column(Text)
    proposed_fix:Mapped[dict]=mapped_column(JSON,default=dict)
    fix_reason:Mapped[str]=mapped_column(Text,default='')
    retry_plan_id:Mapped[str|None]=mapped_column(ForeignKey('experiment_plans.id'),nullable=True)
    retry_run_id:Mapped[str|None]=mapped_column(ForeignKey('experiment_runs.id'),nullable=True)
    outcome:Mapped[str]=mapped_column(String(24),default='unsupported')
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ExperimentSpecialistRun(Base):
    __tablename__='experiment_specialist_runs'
    __table_args__=(
        UniqueConstraint('run_id','specialist',name='uq_experiment_specialist_run'),
        CheckConstraint("specialist in ('Controller','Debugger','Reviewer')",name='ck_experiment_specialist_name'),
        CheckConstraint("status in ('completed','failed')",name='ck_experiment_specialist_status'),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id'),index=True)
    run_id:Mapped[str]=mapped_column(ForeignKey('experiment_runs.id'),index=True)
    specialist:Mapped[str]=mapped_column(String(40))
    activation_reason:Mapped[str]=mapped_column(Text)
    status:Mapped[str]=mapped_column(String(16),default='completed')
    completion:Mapped[str]=mapped_column(Text,default='')
    result:Mapped[dict]=mapped_column(JSON,default=dict)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    finished_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class ReportSnapshot(Base):
    __tablename__='report_snapshots'
    __table_args__=(
        UniqueConstraint('token_hash',name='uq_report_snapshot_token_hash'),
        CheckConstraint("state in ('draft','published','revoked')",name='ck_report_snapshot_state'),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    workspace_id:Mapped[str]=mapped_column(ForeignKey('workspaces.id',ondelete='CASCADE'),index=True)
    created_by:Mapped[str]=mapped_column(ForeignKey('users.id'))
    title:Mapped[str]=mapped_column(String(240))
    options:Mapped[dict]=mapped_column(JSON,default=dict)
    markdown:Mapped[str]=mapped_column(Text)
    state:Mapped[str]=mapped_column(String(16),default='draft')
    token_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    published_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    revoked_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
