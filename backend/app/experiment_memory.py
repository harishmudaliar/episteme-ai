"""Workspace-scoped retrieval. Only a successful, matching linked retry proves a fix."""
from sqlalchemy import select
from .models import ExperimentFailure, ExperimentPlan, ExperimentRun, ExperimentPlanDecision


def configuration_diff(before, after):
    return {key: {'before': before.get(key), 'after': after.get(key)}
            for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)}


def retrieve_history(db, wid, template, dataset, error_type=None, exclude_run=None, template_version=1, configuration=None):
    schema = dataset.get('columns', [])
    result = []
    rows = db.execute(select(ExperimentFailure, ExperimentRun, ExperimentPlan)
        .join(ExperimentRun, ExperimentRun.id == ExperimentFailure.failed_run_id)
        .join(ExperimentPlan, ExperimentPlan.id == ExperimentRun.plan_id)
        .where(ExperimentFailure.workspace_id == wid, ExperimentRun.workspace_id == wid,
               ExperimentPlan.workspace_id == wid, ExperimentPlan.template_id == template,
               ExperimentPlan.template_version == template_version)
        .order_by(ExperimentFailure.created_at.desc()).limit(200)).all()
    for failure, run, plan in rows:
        from .agent_learning import target_info
        try:target_info(db,wid,'run',run.id)
        except ValueError:continue
        if run.id == exclude_run or (error_type and failure.failure_type != error_type): continue
        if configuration and any(run.approved_configuration.get(k)!=configuration.get(k) for k in ('feature_columns','preprocessing','method','evaluation_metrics')):continue
        exact = bool(dataset.get('fingerprint') and dataset.get('fingerprint') == run.dataset_snapshot.get('fingerprint'))
        if not exact and (not schema or schema != run.dataset_snapshot.get('columns')): continue
        retry = db.scalar(select(ExperimentRun).where(ExperimentRun.id == failure.retry_run_id,
                         ExperimentRun.workspace_id == wid)) if failure.retry_run_id else None
        retry_plan = db.scalar(select(ExperimentPlan).where(ExperimentPlan.id == failure.retry_plan_id,
                              ExperimentPlan.workspace_id == wid)) if failure.retry_plan_id else None
        attempts = []
        children = db.scalars(select(ExperimentPlan).where(ExperimentPlan.workspace_id == wid,
            ExperimentPlan.parent_run_id == run.id).order_by(ExperimentPlan.created_at)).all()
        for child in children:
            child_run = db.scalar(select(ExperimentRun).where(ExperimentRun.workspace_id == wid, ExperimentRun.plan_id == child.id))
            attempts.append({'plan_id': child.id, 'decision_state': child.status,
                'configuration': child.configuration, 'run_id': child_run.id if child_run else None,
                'outcome': child_run.status if child_run else child.status})
            if (child_run and child_run.status == 'succeeded' and
                    child_run.approved_configuration == failure.proposed_fix and
                    child_run.dataset_snapshot.get('fingerprint') == run.dataset_snapshot.get('fingerprint')):
                retry, retry_plan = child_run, child
        proven = bool(retry and retry_plan and retry.plan_id == retry_plan.id and
                      retry_plan.parent_run_id == run.id and retry.status == 'succeeded' and
                      retry.approved_configuration == failure.proposed_fix and
                      retry.dataset_snapshot.get('fingerprint') == run.dataset_snapshot.get('fingerprint'))
        decisions = db.scalars(select(ExperimentPlanDecision).where(
            ExperimentPlanDecision.workspace_id == wid, ExperimentPlanDecision.plan_id == retry_plan.id)
            .order_by(ExperimentPlanDecision.created_at)).all() if retry_plan else []
        result.append({'failed_run_id': run.id, 'retry_run_id': retry.id if retry else None,
            'retry_plan_id': retry_plan.id if retry_plan else None, 'failure_type': failure.failure_type,
            'error': failure.error, 'logs': run.logs, 'original_configuration': run.approved_configuration,
            'template': {'id': plan.template_id, 'version': plan.template_version},
            'dataset': run.dataset_snapshot, 'proposed_fix': failure.proposed_fix,
            'diff': configuration_diff(run.approved_configuration, failure.proposed_fix) if failure.proposed_fix else {},
            'fix_reason': failure.fix_reason, 'proven': proven, 'outcome': failure.outcome,
            'signal_type':'successful_retry' if proven else 'historical_attempt',
            'attribution':'Several settings changed; a successful retry does not isolate which change caused recovery.' if len(configuration_diff(run.approved_configuration,failure.proposed_fix))>1 else 'This correction succeeded for the linked configuration and dataset only; it is not universally applicable.',
            'attempts': attempts, 'decisions': [{'action': d.action, 'reason': d.reason, 'outcome': d.outcome} for d in decisions],
            'applies_because': 'Same template and exact dataset fingerprint.' if exact else 'Same template and column schema; dataset observations may differ.',
            'compatibility':{'template_version':True,'dataset_fingerprint':exact,'column_schema':schema==run.dataset_snapshot.get('columns'),
                'feature_selection':configuration is None or configuration.get('feature_columns')==run.approved_configuration.get('feature_columns'),
                'preprocessing':configuration is None or configuration.get('preprocessing')==run.approved_configuration.get('preprocessing')},
            'rank': (100 if proven else 0) + (10 if exact else 0),
            'created_at': failure.created_at.isoformat()})
    return sorted(result, key=lambda item: (item['rank'], item['created_at']), reverse=True)[:8]


def inform_plan(db, wid, dataset, configuration, use_memory=True):
    history = retrieve_history(db, wid, 'clustering', dataset,configuration=configuration) if use_memory else []
    config = dict(configuration)
    changes = []
    for memory in history:
        if not memory['proven'] or len(memory['diff'])!=1: continue
        # Transfer only the validated supported recovery policy, never another dataset or feature list.
        delta = memory['diff'].get('missing_value_strategy')
        if delta and config.get('missing_value_strategy') == delta['before']:
            config['missing_value_strategy'] = delta['after']
            changes.append({'run_id': memory['failed_run_id'], 'retry_run_id': memory['retry_run_id'], 'change': delta})
            break
    proven = next((m for m in history if m['proven']), None)
    prevention = (f"Successful retry {proven['retry_run_id']} informs this recommendation: retain validated numeric features and the successful missing-value policy; review the recorded diff before changing preprocessing." if proven else 'No comparable proven correction was found; defaults remain an untested proposal for this task.')
    from .agent_accuracy import experiment_preflight
    preflight=experiment_preflight(dataset,config)
    from .agent_learning import retrieve_feedback
    feedback=retrieve_feedback(db,wid,'experiment',{'template':{'id':'clustering','version':1},'schema':dataset.get('columns',[]),'fingerprint':dataset.get('fingerprint'),'features':config.get('feature_columns',[])},use_memory)
    return config, {'history': history, 'used_previous_work':feedback,'applied_changes': changes, 'recommendation': prevention,'preflight':preflight,'memory_enabled':use_memory,
        'local_result': 'No local result is available for this proposed configuration.',
        'evaluation_setup': 'Unsupervised internal metrics on all usable rows; no train/test split. Silhouette samples at most 1,000 rows using the approved seed.',
        'limitations': ['Prior success supports a recovery suggestion, not a promise of improved scores.']}
