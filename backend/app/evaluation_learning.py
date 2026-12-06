"""Evaluation policy adapted by compatible review and measured follow-up outcomes."""
from sqlalchemy import select
from .models import ExperimentPlan, ExperimentRun
from .agent_learning import retrieve_feedback, conditions_for_run, target_info
from .experiment_specialists import comparison_result


def evaluation_history(db,wid,run,enabled=True):
    if not enabled:return []
    current=conditions_for_run(run)
    result=retrieve_feedback(db,wid,'evaluation',current)
    rows=db.execute(select(ExperimentRun,ExperimentPlan).join(ExperimentPlan,ExperimentPlan.id==ExperimentRun.plan_id).where(
        ExperimentRun.workspace_id==wid,ExperimentPlan.workspace_id==wid,ExperimentPlan.parent_run_id.is_not(None),
        ExperimentRun.status.in_(['succeeded','failed'])).order_by(ExperimentRun.created_at.desc()).limit(150)).all()
    for followup,plan in rows:
        if not (plan.research_context or {}).get('evaluation_run_id'):continue
        parent=db.scalar(select(ExperimentRun).where(ExperimentRun.id==plan.parent_run_id,ExperimentRun.workspace_id==wid))
        if not parent or parent.status!='succeeded':continue
        old=conditions_for_run(parent)
        if any(old.get(k)!=current.get(k) for k in ('template','features','preprocessing','metrics','evaluation_setup')):continue
        if old.get('fingerprint')!=current.get('fingerprint'):continue
        try:target_info(db,wid,'run',parent.id);target_info(db,wid,'run',followup.id)
        except ValueError:continue
        comparison=comparison_result(parent,followup) if followup.status=='succeeded' else None
        metric=(comparison or {}).get('metrics',{}).get('silhouette',{})
        delta=metric.get('difference') if metric.get('comparable') else None
        outcome='failed_followup' if followup.status=='failed' else 'inconclusive' if delta is None or delta==0 else 'higher_score' if delta>0 else 'lower_score'
        result.append({'id':followup.id,'role':'evaluation','target_kind':'run','target_id':followup.id,
            'signal_type':'measured_outcome','action':outcome,'outcome':outcome,
            'conditions':old,'configuration':followup.approved_configuration,'baseline_run_id':parent.id,
            'reason':f'Follow-up {followup.id}: {outcome}; silhouette difference {delta}.',
            'applies_because':'Same dataset fingerprint, features, preprocessing, metric and protocol.',
            'limitations':'Observed outcome under these conditions only; no causal or generalization claim.',
            'rank':40,'created_at':followup.created_at.isoformat()})
    return sorted(result,key=lambda x:(x.get('rank',0),x['created_at']),reverse=True)[:8]


def suggest_next(run,history):
    config=dict(run.approved_configuration)
    count=config['cluster_count'];upper=min(20,run.dataset_snapshot.get('row_count',20))
    default=count+1 if count<upper else max(2,count-1)
    reviewed_negative=any(m['action'] in ('unhelpful','misleading','rejected') and m.get('signal_type')=='researcher_decision' for m in history)
    avoided={m.get('configuration',{}).get('cluster_count') for m in history if m['action'] in ('failed_followup','lower_score')}
    if reviewed_negative:avoided.add(default)
    successful=[m.get('configuration',{}).get('cluster_count') for m in history if m['action']=='higher_score']
    signal_names=[]
    if any(m.get('signal_type')=='researcher_decision' for m in history):signal_names.append('researcher feedback')
    if any(m.get('signal_type')=='measured_outcome' for m in history):signal_names.append('measured follow-up outcomes')
    basis=' and '.join(signal_names) or 'prior compatible records'
    preferred=count-1 if reviewed_negative and count>2 else default
    candidates=[*successful,preferred,count-1,default]
    candidate=next((k for k in candidates if isinstance(k,int) and 2<=k<=upper and k!=count and abs(k-count)==1 and k not in avoided),None)
    if candidate is None:
        config['random_seed']=(config['random_seed']+1)%4294967296
        reason=f'Compatible {basis} reduced the priority of the available one-step cluster counts. Collect a controlled repeat with one different seed; uncertainty remains unmeasured.'
    else:
        config['cluster_count']=candidate
        reason='Test one cluster-count parameter while holding dataset, preprocessing and seed fixed.' if not history else f'Compatible {basis} prioritize k={candidate}; avoid repeating a lower-scoring or failed count. This remains an untested recommendation for the new run.'
    return config,reason
