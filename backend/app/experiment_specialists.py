"""Deterministic Controller, Debugger, and Reviewer activations for experiment runs."""
from datetime import datetime, timezone
from typing import Any
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ExperimentFailure, ExperimentPlan, ExperimentRun, ExperimentSpecialistRun


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _record_specialist(
    db: Session,
    run: ExperimentRun,
    specialist: str,
    reason: str,
    completion: str,
    result: dict[str, Any],
):
    record = db.scalar(select(ExperimentSpecialistRun).where(
        ExperimentSpecialistRun.run_id == run.id,
        ExperimentSpecialistRun.specialist == specialist,
    ))
    if record:
        return record
    record = ExperimentSpecialistRun(
        workspace_id=run.workspace_id,
        run_id=run.id,
        specialist=specialist,
        activation_reason=reason,
        status='completed',
        completion=completion,
        result=result,
        created_at=_now(),
        finished_at=_now(),
    )
    db.add(record)
    return record


def failure_recommendation(run: ExperimentRun) -> tuple[str, dict[str, Any], str] | None:
    configuration = dict(run.approved_configuration or {})
    error = run.error or ''
    if (
        configuration.get('missing_value_strategy') == 'drop_rows'
        and error.startswith('Only ')
        and 'usable rows remain, fewer than the requested' in error
    ):
        proposed = dict(configuration)
        proposed['missing_value_strategy'] = 'mean_impute'
        return (
            'insufficient_rows_after_drop',
            proposed,
            'Switch missing-value handling from drop rows to mean imputation; all other approved settings and the exact dataset version are preserved.',
        )
    return None


def record_run_failure(db: Session, run: ExperimentRun):
    recommendation = failure_recommendation(run)
    error_type = ('non_numeric_feature' if 'contains a non-numeric value' in (run.error or '') else
                  'dataset_fingerprint_mismatch' if 'fingerprint' in (run.error or '').lower() else 'unsupported')
    failure_type, proposed_fix, fix_reason = recommendation or (error_type, {}, '')
    normalized_error = re.sub(r'\b\d+\b', '<number>', re.sub(r'"[^"]*"', '<column>', (run.error or '').strip().lower()))
    from .experiment_memory import retrieve_history, configuration_diff
    plan = db.get(ExperimentPlan, run.plan_id)
    history = retrieve_history(db, run.workspace_id, plan.template_id if plan else 'clustering', run.dataset_snapshot, failure_type, run.id,configuration=run.approved_configuration)
    for memory in history:
        delta = memory['diff'].get('missing_value_strategy')
        if recommendation and memory['proven'] and delta and run.approved_configuration.get('missing_value_strategy') == delta['before']:
            proposed_fix = {**run.approved_configuration, 'missing_value_strategy': delta['after']}
            fix_reason += f" Prior successful retry {memory['retry_run_id']} supports this correction."
            break
    failure = db.scalar(select(ExperimentFailure).where(ExperimentFailure.failed_run_id == run.id))
    if not failure:
        failure = ExperimentFailure(
            workspace_id=run.workspace_id,
            failed_run_id=run.id,
            failure_type=failure_type,
            error=run.error,
            proposed_fix=proposed_fix,
            fix_reason=fix_reason,
            memory_context={'normalized_error': normalized_error, 'history': history, 'diff': configuration_diff(run.approved_configuration, proposed_fix) if proposed_fix else {}, 'original_configuration': run.approved_configuration, 'dataset': run.dataset_snapshot, 'template_id': plan.template_id if plan else None, 'logs': run.logs},
            outcome='fix_available' if recommendation else 'unsupported',
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(failure)
    controller_reason = 'A run failed; the Controller checked whether this error matches a supported recovery pattern.'
    controller_completion = (
        f'Classified failure as {failure_type}; preserved the original run error and logs.'
        if recommendation else 'No supported automatic fix matches this failure; the original error and logs are preserved.'
    )
    _record_specialist(
        db,
        run,
        'Controller',
        controller_reason,
        controller_completion,
        {'failure_type': failure_type, 'debugger_activated': bool(recommendation)},
    )
    if recommendation:
        _record_specialist(
            db,
            run,
            'Debugger',
            f'The Controller classified the failure as {failure_type}; the run failed because the selected missing-value policy left too few usable rows.',
            fix_reason,
            {'proposed_configuration': proposed_fix, 'failure_type': failure_type},
        )
    plan = db.get(ExperimentPlan, run.plan_id)
    if plan:
        update_parent_failure_outcome(db, run, plan, succeeded=False)
    from .agent_learning import record_task
    record_task(db,run.workspace_id,'evaluation',run.id,[{'kind':'run','id':run.id}],
        [{'kind':'run','id':run.id}],'completed','registered-policy',
        validation={'error_type':failure_type,'normalized_error':normalized_error,'proposal':proposed_fix,
            'configuration_diff':configuration_diff(run.approved_configuration,proposed_fix) if proposed_fix else {},
            'prior_attempts':history,'approval_required':True,'review_status':'unreviewed'},run_ids=[run.id],
        warnings=['A proposed recovery is untested for this run until an approved linked retry succeeds.'])


def comparison_result(baseline: ExperimentRun, variant: ExperimentRun) -> dict[str, Any]:
    baseline_config = baseline.approved_configuration or {}
    variant_config = variant.approved_configuration or {}
    changed_settings = {
        key: {'baseline': baseline_config.get(key), 'variant': variant_config.get(key)}
        for key in sorted(set(baseline_config) | set(variant_config))
        if baseline_config.get(key) != variant_config.get(key)
    }
    baseline_dataset = baseline.dataset_snapshot or {}
    variant_dataset = variant.dataset_snapshot or {}
    dataset_changed = any(
        baseline_dataset.get(key) != variant_dataset.get(key)
        for key in ('id', 'fingerprint', 'version', 'mode')
    )
    changes = ['These are locally measured unsupervised internal metrics on usable rows, with no train/test split. Differences do not establish causation; controlled reruns with one changed parameter and repeated seeds are needed.']
    if baseline_config.get('random_seed') != variant_config.get('random_seed'):
        changes.append('Random seeds differ; initialization and silhouette sampling may differ.')
    if baseline_config.get('evaluation_metrics') != variant_config.get('evaluation_metrics'):
        changes.append('Requested metric sets differ; compare only available common metrics.')
    if dataset_changed:
        changes.append('Dataset version or fingerprint differs; score differences may reflect changed observations, not only model settings.')
    if baseline_config.get('preprocessing') != variant_config.get('preprocessing'):
        changes.append('Preprocessing differs; distances and resulting clusters may not be directly comparable.')
    if baseline_config.get('missing_value_strategy') != variant_config.get('missing_value_strategy'):
        changes.append('Missing-value handling differs; usable rows or imputed values may change the interpretation.')
    if baseline_config.get('feature_columns') != variant_config.get('feature_columns'):
        changes.append('Feature columns differ; the runs use different input dimensions.')
    baseline_metrics = (baseline.result or {}).get('metrics', {})
    variant_metrics = (variant.result or {}).get('metrics', {})
    protocol_keys=('split','evaluation_split','evaluation_protocol','metric_definitions')
    protocol_changed=any(baseline_config.get(k)!=variant_config.get(k) for k in protocol_keys) or any((baseline.result or {}).get(k)!=(variant.result or {}).get(k) for k in protocol_keys)
    if protocol_changed:changes.insert(0,'Split, evaluation protocol or metric definition differs; do not rank these results.')
    conditions_match=not dataset_changed and not protocol_changed and all(baseline_config.get(k)==variant_config.get(k) for k in ('preprocessing','feature_columns','missing_value_strategy'))
    if not conditions_match:changes.insert(0,'Incompatible evaluation conditions: descriptive values are shown, but a performance ranking is withheld.')
    metrics = {}
    for name in sorted(set(baseline_metrics) | set(variant_metrics)):
        base = baseline_metrics.get(name, {})
        current = variant_metrics.get(name, {})
        comparable = bool(base.get('available') and current.get('available'))
        metric_conditions=conditions_match and all(base.get(k)==current.get(k) for k in ('unit','definition','sample_size'))
        if comparable and not metric_conditions:changes.append(f'{name}: dataset/protocol, metric units, definition or evaluation sample differs; ranking is withheld.')
        metrics[name] = {
            'baseline': base.get('value') if base.get('available') else None,
            'variant': current.get('value') if current.get('available') else None,
            'difference': round(float(current['value']) - float(base['value']), 8) if comparable else None,
            'available': comparable,
            'comparable': comparable and metric_conditions,
            'reason': None if comparable else 'Metric is unavailable in one or both completed runs.',
        }
    return {
        'comparable':conditions_match,
        'statement_type':'locally_measured',
        'uncertainty':'No repeated-seed uncertainty estimate or statistical significance is established by this pair.',
        'ranking':('Equal silhouette under the tested conditions.' if metrics.get('silhouette',{}).get('difference')==0 else 'Variant has a higher silhouette for this tested dataset and settings only.' if metrics.get('silhouette',{}).get('difference',0)>0 else 'Variant has a lower silhouette for this tested dataset and settings only.') if metrics.get('silhouette',{}).get('comparable') else None,
        'baseline_run_id': baseline.id,
        'variant_run_id': variant.id,
        'baseline_configuration': baseline_config,
        'variant_configuration': variant_config,
        'changed_settings': changed_settings,
        'baseline_dataset': baseline_dataset,
        'variant_dataset': variant_dataset,
        'dataset_changed': dataset_changed,
        'interpretation_notes': changes,
        'metrics': metrics,
    }


def record_variant_review(db: Session, run: ExperimentRun, plan: ExperimentPlan):
    if not plan.parent_run_id:
        return
    baseline = db.get(ExperimentRun, plan.parent_run_id)
    if not baseline or baseline.status != 'succeeded' or run.status != 'succeeded':
        return
    baseline_plan = db.get(ExperimentPlan, baseline.plan_id)
    if not baseline_plan or baseline_plan.workspace_id != run.workspace_id:
        return
    result = comparison_result(baseline, run)
    from .agent_learning import record_task
    record_task(db,run.workspace_id,'evaluation',run.id,[{'kind':'run','id':baseline.id},{'kind':'run','id':run.id}],
        [{'kind':'run','id':run.id}],'completed','registered-policy',validation={'comparison':result,'metric_origin':'locally_measured'},
        run_ids=[baseline.id,run.id],warnings=['A pair of runs does not establish causation or statistical significance.'])
    reason = 'The Controller found a succeeded parent run and succeeded variant with persisted metrics; comparison is ready.'
    _record_specialist(
        db,
        run,
        'Controller',
        'A linked variant completed successfully and has a succeeded baseline.',
        'Confirmed both runs are available for comparison and activated the Reviewer.',
        {'reviewer_activated': True, 'baseline_run_id': baseline.id},
    )
    _record_specialist(
        db,
        run,
        'Reviewer',
        reason,
        f'Compared {sum(1 for metric in result["metrics"].values() if metric["available"])} metric(s); surfaced changed settings and interpretation cautions.',
        result,
    )


def update_parent_failure_outcome(db: Session, run: ExperimentRun, plan: ExperimentPlan, succeeded: bool):
    if not plan.parent_run_id:
        return
    failure = db.scalar(select(ExperimentFailure).where(
        ExperimentFailure.failed_run_id == plan.parent_run_id,
        ExperimentFailure.workspace_id == run.workspace_id,
    ))
    if not failure:
        return
    failure.retry_run_id = run.id
    failure.outcome = 'retry_succeeded' if succeeded else 'retry_failed'
    failure.updated_at = _now()
