"""Retrieval/adaptation from reviewed feedback, never model-weight training."""
import hashlib
import json
import os
from typing import Literal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from .db import get_db
from .models import Source, SourcePassage, Entity, ExperimentPlan, ExperimentRun, Activity, now
from .paper_models import PaperAnalysis, PaperConnectionRun, PaperConnection
from .team_models import AgentHandoff, ResearchWorkflow
from .learning_models import AgentFeedback, AgentTask
from .schemas import ClusteringConfiguration
from .agent_accuracy import AgentContract, RecordRef, assess_claim, PROMPT_VERSION, normalize


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()


def extraction_field(result,name):
    parts=name.split('.')
    if len(parts)==1:return result.get(name)
    if len(parts)==2 and parts[0] in ('findings','limitations') and parts[1].isdigit():
        values=result.get(parts[0],[]);index=int(parts[1])
        if index<len(values):return values[index]
    return None


def conditions_for_paper(payload):
    evidence=payload.get('evidence',[])
    text=' '.join(e['text'] for e in evidence).lower()
    sections=[section for section in ('method','result','discussion','limitation','abstract') if section in text or any(section in e.get('section','').lower() for e in evidence)]
    return {'mode':payload.get('mode','full_text'),'sections':sections,'source_ids':list(dict.fromkeys(e['source_id'] for e in evidence))}


def conditions_for_run(run):
    config=run.approved_configuration or {}
    return {'template':(run.result or {}).get('template',{'id':'clustering','version':1}),
        'schema':run.dataset_snapshot.get('columns',[]),'fingerprint':run.dataset_snapshot.get('fingerprint'),
        'features':config.get('feature_columns',[]),'preprocessing':config.get('preprocessing'),
        'metrics':config.get('evaluation_metrics',[]),'evaluation_setup':(run.result or {}).get('evaluation_setup','internal_all_usable_rows')}


def target_info(db,wid,kind,key):
    from .paper_workflows import validate_citations
    if kind=='analysis':
        row=db.scalar(select(PaperAnalysis).where(PaperAnalysis.id==key,PaperAnalysis.workspace_id==wid))
        if not row:raise ValueError('Paper analysis is unavailable in this workspace.')
        source=db.scalar(select(Source).join(Entity,Entity.id==Source.entity_id).where(Source.id==row.source_id,Source.workspace_id==wid,Entity.workspace_id==wid))
        if not source:raise ValueError('Paper is no longer accessible.')
        validate_citations(db,[e['excerpt_id'] for e in row.input_json['evidence']],row.input_json['evidence'],wid)
        return row,conditions_for_paper(row.input_json),digest(row.input_json['evidence'])
    if kind=='connection':
        row=db.get(PaperConnection,key);run=db.get(PaperConnectionRun,row.run_id) if row else None
        if not run or run.workspace_id!=wid:raise ValueError('Connection is unavailable in this workspace.')
        for nid in (row.source_id,row.target_id):
            if not db.scalar(select(Entity.id).where(Entity.id==nid,Entity.workspace_id==wid)):raise ValueError('Graph endpoint became unavailable.')
        validate_citations(db,[c['excerpt_id'] for c in row.citations],run.input_json['evidence'],wid)
        c=conditions_for_paper(run.input_json);c['relation']=row.relation;c['node_ids']=[row.source_id,row.target_id]
        return row,c,digest(run.input_json['evidence'])
    if kind in ('run','evaluation'):
        task=db.scalar(select(AgentHandoff).where(AgentHandoff.id==key,AgentHandoff.workspace_id==wid)) if kind=='evaluation' else None
        rid=task.detail.get('run_id') if task else key if kind=='run' else None
        row=db.scalar(select(ExperimentRun).where(ExperimentRun.id==rid,ExperimentRun.workspace_id==wid))
        if not row:raise ValueError('Measured run is unavailable in this workspace.')
        if task:
            baseline=(task.detail.get('comparison') or {}).get('baseline_run_id')
            if baseline and not db.scalar(select(ExperimentRun.id).where(ExperimentRun.id==baseline,ExperimentRun.workspace_id==wid)):raise ValueError('Comparison baseline became inaccessible.')
        plan=db.scalar(select(ExperimentPlan).where(ExperimentPlan.id==row.plan_id,ExperimentPlan.workspace_id==wid))
        if not plan:raise ValueError('Run plan is no longer accessible.')
        sid=row.dataset_snapshot.get('source_id')
        if sid and not db.scalar(select(Source.id).join(Entity,Entity.id==Source.entity_id).where(Source.id==sid,Source.workspace_id==wid)):raise ValueError('Run dataset source is no longer accessible.')
        return task or row,conditions_for_run(row),digest([row.approved_configuration,row.dataset_snapshot,row.result,row.status])
    if kind=='plan':
        row=db.scalar(select(ExperimentPlan).where(ExperimentPlan.id==key,ExperimentPlan.workspace_id==wid))
        if not row:raise ValueError('Plan is unavailable.')
        from .team_api import validate_plan_evidence
        validate_plan_evidence(db,row)
        return row,{'template':{'id':row.template_id,'version':row.template_version},'schema':row.dataset_snapshot.get('columns',[]),'fingerprint':row.dataset_snapshot.get('fingerprint'),'features':row.configuration.get('feature_columns',[])},digest([row.configuration,row.dataset_snapshot])
    raise ValueError('Unknown feedback target.')


def retrieve_feedback(db,wid,role,conditions,enabled=True):
    if not enabled:return []
    result=[];budget=0
    for row in db.scalars(select(AgentFeedback).where(AgentFeedback.workspace_id==wid,AgentFeedback.role==role).order_by(AgentFeedback.created_at.desc()).limit(150)):
        try:_,current,version=target_info(db,wid,row.target_kind,row.target_id)
        except ValueError:continue
        content=row.content
        if version!=content.get('version'):continue
        old=content['conditions'];shared=bool(set(old.get('source_ids',[]))&set(conditions.get('source_ids',[])))
        if role=='paper':compatible=shared or (old.get('mode')==conditions.get('mode') and bool(set(old.get('sections',[]))&set(conditions.get('sections',[]))))
        elif role=='graph':compatible=shared or (bool(old.get('methods')) and bool(set(old['methods'])&set(conditions.get('methods',[]))))
        else:compatible=(old.get('template')==conditions.get('template') and bool(old.get('features')) and old.get('features')==conditions.get('features') and (old.get('fingerprint')==conditions.get('fingerprint') or bool(old.get('schema')) and old.get('schema')==conditions.get('schema')))
        if role=='evaluation':compatible=compatible and old.get('metrics')==conditions.get('metrics') and old.get('preprocessing')==conditions.get('preprocessing') and old.get('evaluation_setup')==conditions.get('evaluation_setup')
        if not compatible:continue
        item={'id':row.id,'role':role,'target_kind':row.target_kind,'target_id':row.target_id,'action':row.action,
            'signal_type':row.signal_type,'review_status':'reviewed','reason':content['reason'],
            'field':content.get('field'),'strategy':content.get('strategy','Recheck current evidence.'),
            'outcome':row.action,'applies_because':'Same source/version.' if shared else 'Compatible document layout or run conditions; current evidence must be revalidated.',
            'limitations':'Researcher feedback is a decision, not verified scientific truth.',
            'conditions':old,'created_at':row.created_at.isoformat(),'rank':(20 if shared else 5)+(20 if old.get('fingerprint') and old.get('fingerprint')==conditions.get('fingerprint') else 0)+(5 if row.action in ('corrected','misleading') else 0)}
        # Corrections are exact-source only. Cross-paper reminders never supply values.
        if shared and role=='paper':item.update({'corrected_value':content.get('corrected_value'),'citations':content.get('citations',[])})
        size=len(json.dumps(item))
        if budget+size>16000:continue
        budget+=size;result.append(item)
    return sorted(result,key=lambda r:(r['rank'],r['created_at']),reverse=True)[:8]


def save_feedback(db,wid,user_id,role,kind,key,action,reason,field=None,corrected_value=None,citations=None,strategy='Recheck current evidence.'):
    row,conditions,version=target_info(db,wid,kind,key)
    old=None;verified=[]
    if role=='paper' and action=='corrected':
        current=extraction_field(row.result,field or '')
        if kind!='analysis' or not current or field.split('.')[0] not in ('summary','objective','method','dataset','population','sample_size','preprocessing','evaluation_setup','split','baselines','metric_definitions','metrics','findings','limitations'):
            raise ValueError('Choose a supported paper field to correct.')
        old=current.get('text')
        from .paper_workflows import validate_citations
        verified=validate_citations(db,citations or [],row.input_json['evidence'],wid)
        check=assess_claim(corrected_value or '',verified)
        if check['support']!='supported':raise ValueError('Correction must quote current supporting evidence exactly; unsupported or ambiguous values cannot replace a paper-reported field.')
    if kind=='connection':
        text=' '.join(c['text'] for c in row.citations)
        conditions['methods']=[method for method in ('kmeans','random forest','logistic regression') if method in normalize(text)]
    feedback=AgentFeedback(workspace_id=wid,role=role,target_kind=kind,target_id=key,reviewer_id=user_id,
        action=action,content={'conditions':conditions,'version':version,'reason':reason,'field':field,
        'old_value':old,'corrected_value':corrected_value,'citations':verified,'strategy':strategy})
    db.add(feedback);db.flush()
    if role=='paper' and action=='corrected':
        for plan in db.scalars(select(ExperimentPlan).where(ExperimentPlan.workspace_id==wid)):
            if key in (plan.research_context or {}).get('analysis_ids',[]):
                plan.research_context={**plan.research_context,'stale':True,'stale_reason':'A researcher corrected a selected paper finding. Reanalyze and propose a new plan.'}
    db.add(Activity(workspace_id=wid,actor_id=user_id,action=f'{role.title()} Agent feedback saved',
        detail=f'{action}: {reason}. Researcher decision, not scientific verification.',object_type='agent_feedback',object_id=feedback.id))
    return feedback


def record_task(db,wid,role,key,inputs,outputs,status,provider,validation=None,used=None,workflow_id=None,warnings=None,excerpt_ids=None,run_ids=None):
    for ref in inputs+outputs:
        if not reference_available(db,wid,ref['kind'],ref['id']):raise ValueError('Agent task referenced an inaccessible workspace record.')
    row=db.scalar(select(AgentTask).where(AgentTask.workspace_id==wid,AgentTask.role==role,AgentTask.record_id==key))
    previous_status=row.status if row else None
    if not row:
        row=AgentTask(workspace_id=wid,workflow_id=workflow_id,role=role,record_id=key,status=status);db.add(row);db.flush()
    if status=='failed' and row.contract:
        inputs=inputs or row.contract.get('inputs',[])
        excerpt_ids=excerpt_ids or row.contract.get('excerpt_ids',[])
    envelope=AgentContract(workspace_id=wid,workflow_id=workflow_id,task_id=row.id,role=role,
        inputs=[RecordRef(**r) for r in inputs],outputs=[RecordRef(**r) for r in outputs],execution_status=status,
        provider=provider,model=os.getenv('AI_MODEL','mistral-small-2603') if provider=='mistral' else 'deterministic-policy' if provider!='demo' else 'fixture',
        validation=validation or {},memory_ids=[r['id'] for r in used or []],warnings=warnings or [],excerpt_ids=excerpt_ids or [],run_ids=run_ids or [])
    envelope.missing_evidence=(validation or {}).get('missing_evidence',[])
    envelope.assumptions=['Reference validation does not independently establish scientific truth.']
    row.contract=envelope.model_dump(mode='json');row.status=status;row.updated_at=now()
    if previous_status!=status:
        destination=outputs[0] if outputs else next((r for r in inputs if r['kind'] in ('source','run','plan')),None)
        if destination and destination['kind'] not in ('run','plan'):
            destination=next((r for r in inputs if r['kind']=='source'),None)
        db.add(Activity(workspace_id=wid,action=f'{role.title()} Agent task {status}',
            detail=f'Task {row.id}; provider {provider}; input IDs {[r["id"] for r in inputs]}; output IDs {[r["id"] for r in outputs]}.',
            object_type='workflow' if workflow_id else destination['kind'] if destination else None,
            object_id=workflow_id or (destination['id'] if destination else None)))
    return row


def reference_available(db,wid,kind,key):
    if kind=='dataset' and key=='demo:clustering-v1':return True
    if kind=='excerpt':
        return bool(db.scalar(select(SourcePassage.id).join(Source).join(Entity,Entity.id==Source.entity_id).where(SourcePassage.id==key,Source.workspace_id==wid,Entity.workspace_id==wid)))
    if kind=='connection':
        run=db.scalar(select(PaperConnectionRun).where(PaperConnectionRun.id==key,PaperConnectionRun.workspace_id==wid))
        if run:
            from .paper_workflows import validate_citations
            try:validate_citations(db,[e['excerpt_id'] for e in run.input_json['evidence']],run.input_json['evidence'],wid);return True
            except ValueError:return False
        try:target_info(db,wid,'connection',key);return True
        except ValueError:return False
    if kind in ('analysis','run'):
        try:target_info(db,wid,kind,key);return True
        except ValueError:return False
    from .models import DatasetVersion
    model={'source':Source,'node':Entity,'analysis':PaperAnalysis,'plan':ExperimentPlan,'run':ExperimentRun,
           'feedback':AgentFeedback,'dataset':DatasetVersion,'workflow':ResearchWorkflow}.get(kind)
    return bool(model and db.scalar(select(model.id).where(model.id==key,model.workspace_id==wid)))


def safe_context(db,wid,context):
    """Redact stale/deleted provenance at display time; preserve database audit snapshots."""
    result=dict(context or {});stale=False
    refs=result.get('analysis_ids',[])
    for aid in refs:
        try:target_info(db,wid,'analysis',aid)
        except ValueError:stale=True
    valid_paper=[]
    for item in result.get('paper_evidence',[]):
        valid=True
        for cite in item.get('citations',[]):
            row=db.execute(select(SourcePassage,Source).join(Source).join(Entity,Entity.id==Source.entity_id).where(
                SourcePassage.id==cite.get('excerpt_id'),Source.id==cite.get('source_id'),Source.workspace_id==wid)).first()
            if not row or row[0].text!=cite.get('text') or (None if row[0].section=='Abstract' else row[0].page_number)!=cite.get('page'):valid=False
        if valid:valid_paper.append(item)
        else:stale=True
    result['paper_evidence']=valid_paper
    history=[]
    for memory in result.get('history',[]):
        try:
            target_info(db,wid,'run',memory['failed_run_id'])
            if memory.get('retry_run_id'):target_info(db,wid,'run',memory['retry_run_id'])
            history.append(memory)
        except (ValueError,KeyError):stale=True
    if 'history' in result:result['history']=history
    for field in ('used_previous_work','previous_feedback'):
        rows=[]
        for item in result.get(field,[]):
            if item.get('signal_type')=='measured_outcome':
                try:target_info(db,wid,'run',item['target_id']);rows.append(item)
                except ValueError:stale=True
                continue
            row=db.scalar(select(AgentFeedback).where(AgentFeedback.id==item.get('id'),AgentFeedback.workspace_id==wid))
            if not row:stale=True;continue
            try:_,_,version=target_info(db,wid,row.target_kind,row.target_id)
            except ValueError:stale=True;continue
            if version!=row.content.get('version'):stale=True;continue
            rows.append(item)
        if field in result:result[field]=rows
    reference=result.get('reference_run')
    if reference:
        try:target_info(db,wid,'run',reference['id'])
        except ValueError:result.pop('reference_run',None);stale=True
    if result.get('run_id'):
        try:target_info(db,wid,'run',result['run_id'])
        except ValueError:return {'stale':True,'warnings':['Underlying run is inaccessible; historical details are redacted.']}
    if stale:
        result['stale']=True;result['warnings']=[*result.get('warnings',[]),'Underlying evidence changed or became inaccessible. Revalidate before using this recommendation.']
        result.pop('recommendation',None)
    return result


def safe_edge_evidence(db,wid,evidence):
    if not evidence or not evidence.get('citations'):return evidence
    checked=safe_context(db,wid,{'paper_evidence':[{'citations':evidence['citations']}]})
    if checked.get('stale'):
        return {'stale':True,'citations':[],'explanation':'Supporting evidence changed or became inaccessible. This historical researcher-approved link needs review.',
                'signal_type':'researcher_decision','scientific_truth_verified':False}
    return {**evidence,'signal_type':'researcher_decision','scientific_truth_verified':False}


class FeedbackIn(BaseModel):
    role:Literal['paper','graph','experiment','evaluation']
    target_kind:Literal['analysis','connection','plan','run','evaluation']
    target_id:str
    action:Literal['accepted','corrected','rejected','useful','unhelpful','misleading','note']
    reason:str=Field(min_length=1,max_length=2000)
    field:str|None=None
    corrected_value:str|None=Field(default=None,max_length=4000)
    excerpt_ids:list[str]=Field(default_factory=list,max_length=12)
    strategy:str=Field(default='Recheck current evidence.',max_length=1000)


def install_learning(app,current,access):
    base='/api/workspaces/{wid}/agent-learning'
    @app.post(base+'/feedback',status_code=201)
    def feedback(wid:str,data:FeedbackIn,user=Depends(current),db=Depends(get_db)):
        access(wid,user,db,write=True)
        allowed={'paper':('analysis',),'graph':('connection',),'experiment':('plan','run'),'evaluation':('evaluation','run')}
        if data.target_kind not in allowed[data.role]:raise HTTPException(422,'Feedback role does not match target type.')
        if not data.reason.strip():raise HTTPException(422,'Add a review rationale.')
        try:row=save_feedback(db,wid,user.id,data.role,data.target_kind,data.target_id,data.action,data.reason.strip(),data.field,data.corrected_value,data.excerpt_ids,data.strategy)
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
        db.commit();return {'id':row.id,'signal_type':row.signal_type,'message':'Saved as researcher feedback; current evidence will be checked on reuse.'}

    @app.get(base+'/feedback')
    def history(wid:str,role:str|None=None,user=Depends(current),db=Depends(get_db)):
        access(wid,user,db);stmt=select(AgentFeedback).where(AgentFeedback.workspace_id==wid)
        if role:stmt=stmt.where(AgentFeedback.role==role)
        result=[]
        for row in db.scalars(stmt.order_by(AgentFeedback.created_at.desc()).limit(150)):
            try:_,_,version=target_info(db,wid,row.target_kind,row.target_id)
            except ValueError:
                result.append({'id':row.id,'role':row.role,'target_kind':row.target_kind,'target_id':None,'action':row.action,
                    'signal_type':row.signal_type,'content':{'reason':'Original evidence became inaccessible or changed. Feedback is retained for audit and excluded from retrieval.'},
                    'stale':True,'created_at':row.created_at.isoformat()})
                continue
            result.append({'id':row.id,'role':row.role,'target_kind':row.target_kind,'target_id':row.target_id,'action':row.action,
                'signal_type':row.signal_type,'content':row.content,'stale':version!=row.content.get('version'),'created_at':row.created_at.isoformat()})
        return result

    @app.get(base+'/feedback/{fid}')
    def original(wid:str,fid:str,user=Depends(current),db=Depends(get_db)):
        access(wid,user,db)
        row=db.scalar(select(AgentFeedback).where(AgentFeedback.id==fid,AgentFeedback.workspace_id==wid))
        if not row:raise HTTPException(404,'Feedback record not found.')
        try:_,_,version=target_info(db,wid,row.target_kind,row.target_id)
        except ValueError:raise HTTPException(404,'Original record is no longer accessible.') from None
        return {'id':row.id,'role':row.role,'signal_type':row.signal_type,'action':row.action,'target_kind':row.target_kind,'target_id':row.target_id,'content':row.content,'stale':version!=row.content.get('version')}

    @app.get(base+'/tasks')
    def tasks(wid:str,user=Depends(current),db=Depends(get_db)):
        access(wid,user,db)
        result=[]
        for r in db.scalars(select(AgentTask).where(AgentTask.workspace_id==wid).order_by(AgentTask.updated_at.desc()).limit(100)):
            contract=dict(r.contract)
            valid=all(reference_available(db,wid,ref['kind'],ref['id']) for ref in contract.get('inputs',[])+contract.get('outputs',[]))
            valid=valid and all(reference_available(db,wid,'run',key) for key in contract.get('run_ids',[])) and all(reference_available(db,wid,'excerpt',key) for key in contract.get('excerpt_ids',[]))
            for key in contract.get('memory_ids',[]):
                memory=db.scalar(select(AgentFeedback).where(AgentFeedback.id==key,AgentFeedback.workspace_id==wid))
                try:
                    if memory:target_info(db,wid,memory.target_kind,memory.target_id)
                    else:target_info(db,wid,'run',key)
                except ValueError:valid=False
            if not valid:contract={'task_id':r.id,'role':r.role,'execution_status':'stale','warnings':['Referenced records became inaccessible; details are redacted.']}
            result.append({'id':r.id,'status':r.status if valid else 'stale','contract':contract,'created_at':r.created_at.isoformat(),'updated_at':r.updated_at.isoformat()})
        return result

    @app.post(base+'/preflight')
    def preflight(wid:str,data:ClusteringConfiguration,user=Depends(current),db=Depends(get_db)):
        from .main import experiment_dataset
        from .agent_accuracy import experiment_preflight
        access(wid,user,db)
        dataset=experiment_dataset(wid,data.dataset_mode,data.dataset_version_id,db)
        return experiment_preflight(dataset,data.model_dump(mode='json'))

    @app.post(base+'/evaluate/{run_id}')
    def evaluate(wid:str,run_id:str,user=Depends(current),db=Depends(get_db)):
        from .evaluation_learning import evaluation_history,suggest_next
        from .experiment_specialists import comparison_result
        from .experiment_memory import configuration_diff
        from .models import uid
        access(wid,user,db,write=True)
        try:run,conditions,version=target_info(db,wid,'run',run_id)
        except ValueError as exc:raise HTTPException(404,str(exc)) from None
        if run.status!='succeeded':raise HTTPException(409,'A measured succeeded run is required; review failed-run recovery from Runs.')
        history=evaluation_history(db,wid,run)
        config,reason=suggest_next(run,history)
        plan=db.get(ExperimentPlan,run.plan_id)
        previous=db.scalar(select(ExperimentRun).join(ExperimentPlan,ExperimentPlan.id==ExperimentRun.plan_id).where(
            ExperimentRun.workspace_id==wid,ExperimentPlan.workspace_id==wid,ExperimentPlan.question_id==plan.question_id,
            ExperimentRun.status=='succeeded',ExperimentRun.created_at<run.created_at).order_by(ExperimentRun.created_at.desc()))
        result={'run_id':run.id,'statement_type':'locally_measured','comparison':comparison_result(previous,run) if previous else None,
            'next_step':reason,'suggested_configuration':config,'diff':configuration_diff(run.approved_configuration,config),
            'used_previous_work':history,'review_status':'unreviewed','approval_required':True,
            'warnings':['Untested recommendation; a single score does not establish causation, significance or generalization.']}
        task=record_task(db,wid,'evaluation',uid(),[{'kind':'run','id':run.id,'version':version}],
            [{'kind':'run','id':run.id,'version':version}],'completed','registered-policy',
            validation={'evaluation':result,'reference_valid':True},used=history,run_ids=[run.id]+([previous.id] if previous else []))
        db.add(Activity(workspace_id=wid,actor_id=user.id,action='Evaluation Agent stage completed',detail=reason,object_type='run',object_id=run.id))
        db.commit();return {'task_id':task.id,'evaluation':result}

    @app.post(base+'/evaluations/{task_id}/propose')
    def propose_evaluation(wid:str,task_id:str,user=Depends(current),db=Depends(get_db)):
        from .main import validated_experiment_configuration,next_experiment_revision,experiment_plan_public
        from .team_api import validate_plan_evidence
        from .experiment_memory import configuration_diff
        from .agent_accuracy import experiment_preflight
        access(wid,user,db,write=True)
        task=db.scalar(select(AgentTask).where(AgentTask.id==task_id,AgentTask.workspace_id==wid,AgentTask.role=='evaluation').with_for_update())
        if not task:raise HTTPException(404,'Evaluation task not found.')
        validation=dict(task.contract.get('validation',{}));evaluation=validation.get('evaluation')
        if not evaluation:raise HTTPException(409,'This task has no standalone evaluation proposal.')
        if validation.get('proposal_plan_id'):
            plan=db.scalar(select(ExperimentPlan).where(ExperimentPlan.id==validation['proposal_plan_id'],ExperimentPlan.workspace_id==wid))
            if plan:return experiment_plan_public(plan,db)
        try:run,_,version=target_info(db,wid,'run',evaluation['run_id'])
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
        if version!=task.contract['inputs'][0]['version']:raise HTTPException(409,'Measured input changed. Re-evaluate before drafting a proposal.')
        parent=db.get(ExperimentPlan,run.plan_id);validate_plan_evidence(db,parent)
        config=ClusteringConfiguration.model_validate(evaluation['suggested_configuration'])
        _,dataset=validated_experiment_configuration(wid,parent.question_id,config,db)
        from .models import Workspace
        db.scalar(select(Workspace).where(Workspace.id==wid).with_for_update())
        context={**(parent.research_context or {}),'evaluation_run_id':run.id,'used_previous_work':evaluation.get('used_previous_work',[]),
            'diff':configuration_diff(run.approved_configuration,config.model_dump(mode='json')),
            'preflight':experiment_preflight(dataset,config.model_dump(mode='json')),
            'reference_run':{'id':run.id,'result':run.result,'logs':run.logs,'error':run.error},
            'local_result':'No local result is available for this proposed configuration.'}
        plan=ExperimentPlan(workspace_id=wid,question_id=parent.question_id,template_id=parent.template_id,template_version=parent.template_version,
            revision=next_experiment_revision(wid,parent.question_id,db),dataset_mode=config.dataset_mode,dataset_version_id=config.dataset_version_id,
            dataset_snapshot=dataset,configuration=config.model_dump(mode='json'),parent_run_id=run.id,
            planner_summary=evaluation['next_step'],research_context=context,created_by=user.id)
        db.add(plan);db.flush();validation['proposal_plan_id']=plan.id;task.contract={**task.contract,'validation':validation}
        db.add(Activity(workspace_id=wid,actor_id=user.id,action='Adapted evaluation proposal drafted',detail=evaluation['next_step'],object_type='plan',object_id=plan.id))
        db.commit();return experiment_plan_public(plan,db)
