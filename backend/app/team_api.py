"""Checkpointed Paper → Graph → Experiment → Evaluation team.

Each transition and its queue inserts commit together. Existing workers and decision
routes remain the only execution and approval boundaries.
"""
import os
from typing import Literal, TypedDict
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from .db import get_db
from .models import Source, Entity, Job, Workspace, Membership, Activity, ExperimentPlan, ExperimentRun, ExperimentFailure, now
from .paper_models import PaperAnalysis, PaperConnectionRun, PaperConnection
from .paper_workflows import evidence_for, fingerprint, validate_citations
from .team_models import ResearchWorkflow, AgentHandoff
from .experiment_memory import inform_plan, configuration_diff, retrieve_history
from .experiment_planner import propose_clustering, TEMPLATE_ID, TEMPLATE_VERSION
from .experiment_specialists import comparison_result
from .schemas import ClusteringConfiguration
from langgraph.graph import StateGraph, START, END
from .agent_learning import record_task, safe_context, retrieve_feedback, conditions_for_paper, conditions_for_run, target_info
from .agent_accuracy import PROMPT_VERSION


class TeamIn(BaseModel):
    request_key: str = Field(min_length=1, max_length=80)
    question_id: str
    source_ids: list[str] = Field(min_length=1, max_length=8)
    dataset_mode: Literal['demo', 'csv_version'] = 'demo'
    dataset_version_id: str | None = None
    use_memory: bool = True
    require_graph_review: bool = True


def handoff(db, flow, agent, inputs, outputs, status, detail):
    row = db.scalar(select(AgentHandoff).where(AgentHandoff.workflow_id == flow.id, AgentHandoff.agent == agent))
    if not row:
        row = AgentHandoff(workspace_id=flow.workspace_id, workflow_id=flow.id,
                           agent=agent, input_ids=inputs, output_ids=outputs, status=status, detail=detail)
        db.add(row)
        db.add(Activity(workspace_id=flow.workspace_id, actor_id=flow.created_by,
            action=agent + ' handoff', detail=f'Workflow {flow.id}: {status}. Inputs: {inputs}. Outputs: {outputs}.',
            object_type='workflow', object_id=flow.id))
    else:
        if row.status != status:
            db.add(Activity(workspace_id=flow.workspace_id, actor_id=flow.created_by,
                action=agent + ' handoff ' + status, detail=f'Workflow {flow.id}. Outputs: {outputs}.',
                object_type='workflow', object_id=flow.id))
        row.status, row.output_ids, row.detail = status, outputs, detail
    flow.updated_at = now()
    db.flush()
    role={'Paper Agent':'paper','Graph Agent':'graph','Experiment Agent':'experiment','Evaluation Agent':'evaluation'}[agent]
    output_kind='analysis' if role=='paper' else 'connection' if role=='graph' else 'run' if detail.get('run_id') or detail.get('approved_configuration') else 'plan'
    if role=='evaluation':output_kind='run'
    record_task(db,flow.workspace_id,role,row.id,[{'kind':'workflow','id':flow.id,'version':PROMPT_VERSION}],
        [{'kind':output_kind,'id':key} for key in outputs if key!='demo:clustering-v1' and (role!='evaluation' or key==detail.get('run_id'))],
        status,'registered-policy' if role in ('experiment','evaluation') else os.getenv('AI_PROVIDER','demo'),
        validation={'references_checked':True,'statement_type':'locally_measured' if role=='evaluation' else 'agent_inference','scientific_truth_verified':False},
        used=detail.get('used_previous_work',[]),workflow_id=flow.id,
        warnings=detail.get('warnings',[]),run_ids=[detail['run_id']] if detail.get('run_id') else [])


def queue(db, row, kind):
    db.add(row); db.flush()
    job = Job(workspace_id=row.workspace_id, kind=kind, payload={'object_id': row.id})
    db.add(job); db.flush(); row.job_id = job.id


def validate_plan_evidence(db, plan):
    if (plan.research_context or {}).get('stale'):raise HTTPException(422,'Proposal is stale after reviewed evidence changed. Reanalyze and create a new revision.')
    for aid in (plan.research_context or {}).get('analysis_ids', []):
        analysis = db.scalar(select(PaperAnalysis).where(PaperAnalysis.id == aid,
            PaperAnalysis.workspace_id == plan.workspace_id, PaperAnalysis.status == 'completed'))
        if not analysis: raise HTTPException(422, 'Selected paper analysis is no longer available in this workspace.')
        try:
            validate_citations(db, [e['excerpt_id'] for e in analysis.input_json['evidence']],
                               analysis.input_json['evidence'], plan.workspace_id)
        except ValueError as exc: raise HTTPException(422, str(exc)) from None


def selected_paper_evidence(db, wid, analysis_ids):
    evidence = []
    for aid in analysis_ids:
        analysis = db.scalar(select(PaperAnalysis).where(PaperAnalysis.id == aid, PaperAnalysis.workspace_id == wid))
        if not analysis: raise ValueError('Selected paper analysis became unavailable.')
        validate_citations(db, [e['excerpt_id'] for e in analysis.input_json['evidence']], analysis.input_json['evidence'], wid)
        for category in ('method', 'dataset', 'evaluation_setup', 'metrics', 'findings', 'limitations'):
            items = analysis.result.get(category, [])
            for item in items if isinstance(items, list) else [items]:
                if item: evidence.append({'analysis_id': aid, 'source_id': analysis.source_id,
                    'category': category, 'text': item['text'], 'citations': item.get('citations', [])})
    return evidence


def _transition(db, flow):
    from .main import experiment_dataset, validated_experiment_configuration, next_experiment_revision
    member = db.scalar(select(Membership).where(Membership.workspace_id == flow.workspace_id,
                                               Membership.user_id == flow.created_by))
    if not member or member.role not in ('owner', 'editor'):
        flow.status = 'access_changed'; return
    inputs, state, wid = flow.inputs, dict(flow.state), flow.workspace_id
    sources = list(db.scalars(select(Source).join(Entity, Entity.id == Source.entity_id).where(
        Source.workspace_id == wid, Source.id.in_(inputs['source_ids']), Entity.workspace_id == wid)))
    if len(sources) != len(inputs['source_ids']):
        flow.status = 'evidence_unavailable'; return
    if flow.status == 'papers':
        if not state.get('analysis_ids'):
            analyses = []
            question=db.scalar(select(Entity).where(Entity.id==inputs['question_id'],Entity.workspace_id==wid))
            for source in sources:
                evidence, truncated = evidence_for(db, [source],question=(question.title+' '+question.content) if question else '')
                if not evidence: raise ValueError('Each selected paper needs stored text.')
                payload = {'source_id': source.id, 'evidence': evidence, 'truncated': truncated,'mode':'full_text' if source.kind=='pdf' else 'abstract',
                    'prompt_version':PROMPT_VERSION,'use_memory':inputs.get('use_memory',True),'research_question':question.title+' '+question.content if question else ''}
                payload['feedback_ids']=[m['id'] for m in retrieve_feedback(db,wid,'paper',conditions_for_paper(payload),inputs.get('use_memory',True))]
                digest = fingerprint(payload)
                row = db.scalar(select(PaperAnalysis).where(PaperAnalysis.source_id == source.id,
                    PaperAnalysis.input_hash == digest))
                if not row:
                    # Reuse an active analysis instead of competing with the paper inspector.
                    row = db.scalar(select(PaperAnalysis).where(PaperAnalysis.source_id == source.id,
                        PaperAnalysis.status.in_(['pending', 'analyzing'])))
                if not row:
                    row = PaperAnalysis(workspace_id=wid, source_id=source.id, created_by=flow.created_by,
                        input_hash=digest, mode='full_text' if source.kind == 'pdf' else 'abstract_only',
                        input_json=payload, provider=os.getenv('AI_PROVIDER', 'demo'))
                    queue(db, row, 'paper_analysis')
                analyses.append(row)
            state['analysis_ids'] = [a.id for a in analyses]
            flow.state = state
            handoff(db, flow, 'Paper Agent', inputs['source_ids'], state['analysis_ids'], 'queued', {'metric_origin': 'literature_reported'})
            return
        analyses = list(db.scalars(select(PaperAnalysis).where(PaperAnalysis.id.in_(state['analysis_ids']), PaperAnalysis.workspace_id == wid)))
        if len(analyses) != len(state['analysis_ids']): flow.status = 'evidence_unavailable'; return
        if any(a.status == 'failed' for a in analyses):
            handoff(db, flow, 'Paper Agent', inputs['source_ids'], state['analysis_ids'], 'failed', {'errors': [a.error for a in analyses if a.error]})
            flow.status = 'needs_attention'; return
        if any(a.status != 'completed' for a in analyses): return
        evidence = []
        for analysis in analyses:
            evidence.extend(validate_citations(db, [e['excerpt_id'] for e in analysis.input_json['evidence']], analysis.input_json['evidence'], wid))
        payload = {'source_ids': inputs['source_ids'], 'anchor_node_id': None,
            'nodes': [{'id': s.entity_id, 'source_id': s.id, 'type': 'paper', 'title': db.get(Entity, s.entity_id).title} for s in sources],
            'evidence': evidence, 'paper_findings': [{'analysis_id': a.id, 'source_id': a.source_id, 'result': a.result} for a in analyses]}
        payload['use_memory']=inputs.get('use_memory',True)
        graph = PaperConnectionRun(workspace_id=wid, created_by=flow.created_by,
            input_hash=fingerprint({'workflow_id': flow.id, **payload}), source_ids=inputs['source_ids'],
            input_json=payload, provider=os.getenv('AI_PROVIDER', 'demo'))
        queue(db, graph, 'paper_connections'); state['connection_id'] = graph.id
        handoff(db, flow, 'Paper Agent', inputs['source_ids'], state['analysis_ids'], 'completed', {'metric_origin': 'literature_reported', 'providers': [a.provider for a in analyses]})
        handoff(db, flow, 'Graph Agent', state['analysis_ids'], [graph.id], 'queued', {'approval_required': True})
        flow.status = 'graph'
    elif flow.status == 'graph':
        graph = db.scalar(select(PaperConnectionRun).where(PaperConnectionRun.id == state['connection_id'], PaperConnectionRun.workspace_id == wid))
        if not graph: flow.status = 'evidence_unavailable'; return
        if graph.status == 'failed':
            handoff(db, flow, 'Graph Agent', state['analysis_ids'], [graph.id], 'failed', {'error': graph.error})
            flow.status = 'needs_attention'; return
        if graph.status != 'completed': return
        links = list(db.scalars(select(PaperConnection).where(PaperConnection.run_id == graph.id)))
        if inputs.get('require_graph_review',False) and any(p.status=='proposed' for p in links):
            handoff(db,flow,'Graph Agent',state['analysis_ids'],[p.id for p in links],'awaiting_review',{'approval_required':True,'connection_run_id':graph.id,'source_ids':inputs['source_ids']})
            return
        handoff(db, flow, 'Graph Agent', state['analysis_ids'], [p.id for p in links], 'completed',
                {'approval_required': True, 'connection_run_id': graph.id, 'source_ids': inputs['source_ids']})
        dataset = experiment_dataset(wid, inputs['dataset_mode'], inputs.get('dataset_version_id'), db)
        question = db.scalar(select(Entity).where(Entity.id == inputs['question_id'], Entity.workspace_id == wid, Entity.type == 'question'))
        if not question: flow.status = 'evidence_unavailable'; return
        config, summary = propose_clustering(question.content or question.title, dataset)
        informed, context = inform_plan(db, wid, dataset, config.model_dump(mode='json'),inputs.get('use_memory',True))
        config = ClusteringConfiguration.model_validate(informed)
        validated_experiment_configuration(wid, question.id, config, db)
        # Serialize revisions against other workflow transitions in this workspace.
        db.scalar(select(Workspace).where(Workspace.id == wid).with_for_update())
        context.update({'workflow_id': flow.id, 'analysis_ids': state['analysis_ids'], 'source_ids': inputs['source_ids'],
                        'paper_evidence': selected_paper_evidence(db, wid, state['analysis_ids']),
                        'paper_metric_origin': 'literature_reported', 'paper_influence': 'Selected findings provide literature context; this registered clustering template is not a replication of the papers.'})
        plan = ExperimentPlan(workspace_id=wid, question_id=question.id, template_id=TEMPLATE_ID,
            template_version=TEMPLATE_VERSION, revision=next_experiment_revision(wid, question.id, db),
            dataset_mode=config.dataset_mode, dataset_version_id=config.dataset_version_id, dataset_snapshot=dataset,
            configuration=config.model_dump(mode='json'), planner_summary=summary, research_context=context, created_by=flow.created_by)
        db.add(plan); db.flush(); state['plan_id'] = plan.id
        handoff(db, flow, 'Experiment Agent', [question.id, *state['analysis_ids'], dataset['id']], [plan.id], 'awaiting_approval', context)
        flow.status = 'approval'
    elif flow.status == 'approval':
        plan = db.scalar(select(ExperimentPlan).where(ExperimentPlan.id == state['plan_id'], ExperimentPlan.workspace_id == wid))
        if not plan: flow.status = 'evidence_unavailable'; return
        if plan.status == 'superseded':
            # Follow only the same question's latest revision, preserving paper provenance.
            candidates = db.scalars(select(ExperimentPlan).where(ExperimentPlan.workspace_id == wid,
                ExperimentPlan.question_id == plan.question_id, ExperimentPlan.template_id == plan.template_id,
                ExperimentPlan.revision > plan.revision).order_by(ExperimentPlan.revision.desc())).all()
            newer = next((p for p in candidates if (p.research_context or {}).get('workflow_id') == flow.id), None)
            if newer: state['plan_id'] = newer.id
            else: flow.status = 'superseded'
        elif plan.status == 'rejected':
            flow.status = 'rejected'
            handoff(db, flow, 'Experiment Agent', [plan.question_id, *state['analysis_ids']], [plan.id], 'rejected', {'queued': False})
        else:
            run = db.scalar(select(ExperimentRun).where(ExperimentRun.plan_id == plan.id, ExperimentRun.workspace_id == wid))
            if run:
                state['run_id'] = run.id
                handoff(db, flow, 'Experiment Agent', [plan.id], [run.id], run.status, {'approved_configuration': run.approved_configuration, 'dataset': run.dataset_snapshot})
                if run.status in ('succeeded', 'failed', 'cancelled'):
                    previous = db.scalar(select(ExperimentRun).join(ExperimentPlan, ExperimentPlan.id == ExperimentRun.plan_id).where(
                        ExperimentRun.workspace_id == wid, ExperimentPlan.workspace_id == wid,
                        ExperimentPlan.question_id == plan.question_id, ExperimentRun.status == 'succeeded',
                        ExperimentRun.id != run.id, ExperimentRun.created_at < run.created_at).order_by(ExperimentRun.created_at.desc()))
                    failure = db.scalar(select(ExperimentFailure).where(ExperimentFailure.failed_run_id == run.id, ExperimentFailure.workspace_id == wid))
                    suggestion = dict(failure.proposed_fix) if failure and failure.proposed_fix else dict(run.approved_configuration)
                    from .evaluation_learning import evaluation_history, suggest_next
                    used=evaluation_history(db,wid,run,inputs.get('use_memory',True))
                    next_reason=failure.fix_reason if failure else 'Inspect logs and correct inputs before creating a new approved plan.'
                    if run.status == 'succeeded':
                        suggestion,next_reason=suggest_next(run,used)
                    evaluation = {'metric_origin': 'locally_measured', 'run_id': run.id, 'result': run.result,
                        'logs': run.logs, 'error': run.error, 'configuration': run.approved_configuration, 'dataset': run.dataset_snapshot,
                        'comparison': comparison_result(previous, run) if previous and run.status == 'succeeded' else None,
                        'limitations': ['Metrics describe these inputs and evaluation conditions. A causal explanation requires controlled reruns.', 'Paper metrics are literature-reported and are not directly comparable to these internal clustering scores.'],
                        'next_step':next_reason,'used_previous_work':used,
                        'approval_required': True, 'failure_id': failure.id if failure else None,
                        'suggested_configuration': suggestion,
                        'diff': configuration_diff(run.approved_configuration, suggestion)}
                    handoff(db, flow, 'Evaluation Agent', [run.id] + ([previous.id] if previous else []), [run.id] + ([failure.id] if failure else []), 'completed', evaluation)
                    flow.status = 'completed'
    flow.state = state


class TeamState(TypedDict):
    stage: str


def advance(db, flow):
    """Use the project's LangGraph runtime, committing one durable checkpoint per invocation."""
    if flow.status not in ('papers', 'graph', 'approval'): return
    graph = StateGraph(TeamState)
    def step(state):
        _transition(db, flow)
        return {'stage': flow.status}
    for stage in ('papers', 'graph', 'approval'):
        graph.add_node(stage, step)
        graph.add_edge(stage, END)
    graph.add_conditional_edges(START, lambda state: state['stage'],
                                {stage: stage for stage in ('papers', 'graph', 'approval')})
    graph.compile().invoke({'stage': flow.status})


def advance_pending(db):
    ids = list(db.scalars(select(ResearchWorkflow.id).where(ResearchWorkflow.status.in_(['papers', 'graph', 'approval'])).limit(50)))
    db.rollback()
    for key in ids:
        try:
            flow = db.scalar(select(ResearchWorkflow).where(ResearchWorkflow.id == key).with_for_update(skip_locked=True))
            if flow: advance(db, flow)
            db.commit()
        except Exception as exc:
            db.rollback()
            print(f'Research workflow {key} retained checkpoint after {type(exc).__name__}.', flush=True)
            if isinstance(exc, (ValueError, HTTPException)):
                failed = db.scalar(select(ResearchWorkflow).where(ResearchWorkflow.id == key).with_for_update())
                if failed:
                    failed.state = {**failed.state, 'error': str(exc.detail if isinstance(exc, HTTPException) else exc)[:1000]}
                    failed.status = 'needs_attention'
                db.commit()
            # Leave the last committed checkpoint intact; transient faults are retried next poll.


def public(db, flow):
    steps = db.scalars(select(AgentHandoff).where(AgentHandoff.workflow_id == flow.id, AgentHandoff.workspace_id == flow.workspace_id).order_by(AgentHandoff.created_at)).all()
    stale=False
    for aid in flow.state.get('analysis_ids',[]):
        try:target_info(db,flow.workspace_id,'analysis',aid)
        except ValueError:stale=True
    plan=db.get(ExperimentPlan,flow.state.get('plan_id')) if flow.state.get('plan_id') else None
    if plan and (plan.workspace_id!=flow.workspace_id or (plan.research_context or {}).get('stale')):stale=True
    return {'id': flow.id, 'status': 'stale' if stale else flow.status, 'inputs': flow.inputs, 'state': {**flow.state,**({'error':'Dependent evidence changed or was corrected. Re-run extraction and create a new proposal.'} if stale else {})},
        'created_at': flow.created_at.isoformat(), 'updated_at': flow.updated_at.isoformat(),
        'handoffs': [{'id': h.id, 'workflow_id': h.workflow_id, 'agent': h.agent, 'input_ids': h.input_ids,
                      'output_ids': h.output_ids, 'status': h.status, 'timestamp': h.created_at.isoformat(), 'detail': safe_context(db,flow.workspace_id,h.detail)} for h in steps]}


def install_team(app, current, access):
    base = '/api/workspaces/{wid}/research-team'

    @app.post(base, status_code=201)
    def start(wid: str, data: TeamIn, user=Depends(current), db=Depends(get_db)):
        from .main import experiment_dataset
        access(wid, user, db, write=True)
        db.scalar(select(Workspace).where(Workspace.id == wid).with_for_update())
        existing = db.scalar(select(ResearchWorkflow).where(ResearchWorkflow.workspace_id == wid, ResearchWorkflow.request_key == data.request_key))
        if existing:
            if existing.inputs != {**data.model_dump(exclude={'request_key'}), 'source_ids': list(dict.fromkeys(data.source_ids))}:
                raise HTTPException(409, 'Request key already belongs to different workflow inputs.')
            return public(db, existing)
        ids = list(dict.fromkeys(data.source_ids))
        sources = list(db.scalars(select(Source).join(Entity, Entity.id == Source.entity_id).where(Source.workspace_id == wid,
            Entity.workspace_id == wid, Source.id.in_(ids), Source.kind.in_(['paper', 'pdf']), Source.status == 'ready')))
        if len(sources) != len(ids): raise HTTPException(422, 'Select ready papers from this workspace.')
        if not db.scalar(select(Entity.id).where(Entity.id == data.question_id, Entity.workspace_id == wid, Entity.type == 'question')):
            raise HTTPException(422, 'Choose a workspace research question.')
        dataset = experiment_dataset(wid, data.dataset_mode, data.dataset_version_id, db)
        try: propose_clustering('', dataset)
        except ValueError as exc: raise HTTPException(422, str(exc)) from None
        for source in sources:
            if not evidence_for(db, [source])[0]: raise HTTPException(422, 'Each selected paper needs stored text.')
        flow = ResearchWorkflow(workspace_id=wid, created_by=user.id, request_key=data.request_key,
            inputs={**data.model_dump(exclude={'request_key'}), 'source_ids': ids}, state={})
        db.add(flow); db.flush(); advance(db, flow); db.commit()
        return public(db, flow)

    @app.get(base)
    def listing(wid: str, user=Depends(current), db=Depends(get_db)):
        access(wid, user, db)
        return [public(db, f) for f in db.scalars(select(ResearchWorkflow).where(ResearchWorkflow.workspace_id == wid).order_by(ResearchWorkflow.created_at.desc()).limit(100))]

    @app.get(base + '/memory')
    def memory(wid: str, dataset_mode: Literal['demo', 'csv_version'] = 'demo', dataset_version_id: str | None = None,
               error_type: str | None = None, user=Depends(current), db=Depends(get_db)):
        from .main import experiment_dataset
        from .experiment_memory import retrieve_history
        access(wid, user, db)
        dataset = experiment_dataset(wid, dataset_mode, dataset_version_id, db)
        return retrieve_history(db, wid, 'clustering', dataset, error_type)

    @app.post(base + '/{fid}/resume')
    def resume(wid: str, fid: str, user=Depends(current), db=Depends(get_db)):
        access(wid, user, db, write=True)
        flow = db.scalar(select(ResearchWorkflow).where(ResearchWorkflow.id == fid, ResearchWorkflow.workspace_id == wid).with_for_update())
        if not flow: raise HTTPException(404, 'Workflow not found.')
        if flow.status == 'needs_attention':
            state = dict(flow.state)
            state.pop('error', None)
            flow.state = state
            if state.get('connection_id'):
                rows = list(db.scalars(select(PaperConnectionRun).where(PaperConnectionRun.id == state['connection_id'], PaperConnectionRun.workspace_id == wid)))
                kind, flow.status = 'paper_connections', 'graph'
            else:
                rows = list(db.scalars(select(PaperAnalysis).where(PaperAnalysis.id.in_(state.get('analysis_ids', [])), PaperAnalysis.workspace_id == wid)))
                kind, flow.status = 'paper_analysis', 'papers'
            for row in rows:
                if row.status == 'failed':
                    row.status, row.error = 'pending', ''
                    queue(db, row, kind)
        try: advance(db, flow)
        except ValueError as exc: raise HTTPException(422, str(exc)) from None
        db.commit(); return public(db, flow)

    @app.post(base + '/{fid}/next-step')
    def next_step(wid: str, fid: str, user=Depends(current), db=Depends(get_db)):
        from .main import validated_experiment_configuration, next_experiment_revision, experiment_plan_public
        access(wid, user, db, write=True)
        flow = db.scalar(select(ResearchWorkflow).where(ResearchWorkflow.id == fid, ResearchWorkflow.workspace_id == wid).with_for_update())
        if not flow: raise HTTPException(404, 'Workflow not found.')
        state = dict(flow.state)
        if state.get('next_step_plan_id'):
            existing = db.scalar(select(ExperimentPlan).where(ExperimentPlan.id == state['next_step_plan_id'], ExperimentPlan.workspace_id == wid))
            if existing: return experiment_plan_public(existing, db)
        review = db.scalar(select(AgentHandoff).where(AgentHandoff.workflow_id == fid,
            AgentHandoff.workspace_id == wid, AgentHandoff.agent == 'Evaluation Agent'))
        run = db.scalar(select(ExperimentRun).where(ExperimentRun.id == state.get('run_id'), ExperimentRun.workspace_id == wid))
        parent = db.get(ExperimentPlan, run.plan_id) if run else None
        if not review or not run or not parent or parent.workspace_id != wid:
            raise HTTPException(409, 'Wait for persisted measured results and evaluation.')
        config = ClusteringConfiguration.model_validate(review.detail['suggested_configuration'])
        if not configuration_diff(run.approved_configuration, config.model_dump(mode='json')):
            raise HTTPException(409, 'No supported executable correction is available; inspect logs and edit a new plan in Runs.')
        question, dataset = validated_experiment_configuration(wid, parent.question_id, config, db)
        validate_plan_evidence(db, parent)
        db.scalar(select(Workspace).where(Workspace.id == wid).with_for_update())
        history = retrieve_history(db, wid, parent.template_id, dataset)
        context = {**(parent.research_context or {}), 'history': history, 'evaluation_run_id': run.id,
            'reference_run': {'id': run.id, 'metric_origin': 'locally_measured', 'status': run.status,
                              'result': run.result, 'error': run.error, 'logs': run.logs, 'dataset': run.dataset_snapshot},
            'diff': configuration_diff(run.approved_configuration, config.model_dump(mode='json')),
            'local_result': 'No local result is available for this proposed configuration.'}
        plan = ExperimentPlan(workspace_id=wid, question_id=question.id, template_id=parent.template_id,
            template_version=parent.template_version, revision=next_experiment_revision(wid, question.id, db),
            dataset_mode=config.dataset_mode, dataset_version_id=config.dataset_version_id,
            dataset_snapshot=dataset, configuration=config.model_dump(mode='json'), parent_run_id=run.id,
            planner_summary=review.detail['next_step'], research_context=context, created_by=user.id)
        db.add(plan); db.flush(); state['next_step_plan_id'] = plan.id; flow.state = state
        failure = db.scalar(select(ExperimentFailure).where(ExperimentFailure.failed_run_id == run.id, ExperimentFailure.workspace_id == wid))
        if failure:
            failure.retry_plan_id, failure.outcome, failure.updated_at = plan.id, 'retry_proposed', now()
        db.add(Activity(workspace_id=wid, actor_id=user.id, action='Evaluation next step proposed',
            detail=f'Workflow {fid}; based on measured run {run.id}. Approval required.', object_type='plan', object_id=plan.id))
        db.commit(); return experiment_plan_public(plan, db)
