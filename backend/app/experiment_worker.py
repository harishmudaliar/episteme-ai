"""Dedicated PostgreSQL worker for approved experiment runs."""
import os
import socket
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from .db import SessionLocal
from .experiment_execution import TEMPLATES, execute_clustering_bounded
from .experiment_specialists import record_run_failure, record_variant_review, update_parent_failure_outcome
from .models import Activity, DatasetVersion, ExperimentPlan, ExperimentRun


LOG_LIMIT = 32_000
POLL_SECONDS = 1


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _append_log(run: ExperimentRun, message: str):
    line = f'{_now().isoformat()} {message}'
    run.logs = (f'{run.logs}\n{line}' if run.logs else line)[-LOG_LIMIT:]


def claim_experiment_run(db: Session, worker_id: str, lease_seconds: int) -> str | None:
    now = _now()
    claimable = or_(
        ExperimentRun.status == 'queued',
        and_(
            ExperimentRun.status == 'running',
            ExperimentRun.lease_expires_at.is_not(None),
            ExperimentRun.lease_expires_at <= now,
        ),
    )
    run = db.scalar(
        select(ExperimentRun)
        .where(claimable)
        .order_by(ExperimentRun.created_at, ExperimentRun.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if not run:
        db.rollback()
        return None
    recovered = run.status == 'running'
    run.status = 'running'
    run.worker_id = worker_id
    run.lease_expires_at = now + timedelta(seconds=lease_seconds)
    run.attempts = (run.attempts or 0) + 1
    if run.started_at is None:
        run.started_at = now
    run.error = ''
    _append_log(run, 'Recovered an expired worker lease.' if recovered else 'Claimed approved run.')
    db.add(Activity(workspace_id=run.workspace_id, action='Experiment run running', detail='CPU experiment worker claimed the approved run.', object_type='run', object_id=run.id))
    db.commit()
    return run.id


def _csv_path_for_run(run: ExperimentRun, db: Session) -> str | None:
    if run.dataset_snapshot.get('mode') == 'demo':
        return None
    version_id = run.dataset_snapshot.get('dataset_version_id') or run.dataset_snapshot.get('id')
    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.id == version_id,
            DatasetVersion.workspace_id == run.workspace_id,
            DatasetVersion.fingerprint == run.dataset_snapshot.get('fingerprint'),
        )
    )
    if not version:
        raise ValueError('The pinned CSV dataset version or its fingerprint is no longer available.')
    return version.storage_path


def _publish_run(
    db: Session,
    run_id: str,
    worker_id: str,
    result: dict[str, Any],
    plot_svg: str,
    artifact_root: Path,
) -> bool:
    run = db.scalar(
        select(ExperimentRun)
        .where(ExperimentRun.id == run_id)
        .with_for_update()
    )
    if not run or run.status != 'running' or run.worker_id != worker_id:
        db.rollback()
        return False
    artifact_relative = Path(run.workspace_id) / run.id / 'cluster-plot.svg'
    final_path = (artifact_root / artifact_relative).resolve()
    root = artifact_root.resolve()
    if root not in final_path.parents:
        raise ValueError('The generated artifact path escaped the private artifact directory.')
    final_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = final_path.with_name(f'.cluster-plot-{uuid.uuid4().hex}.tmp')
    try:
        temporary_path.write_text(plot_svg, encoding='utf-8')
        os.replace(temporary_path, final_path)
    finally:
        temporary_path.unlink(missing_ok=True)

    artifact = {
        'id': 'cluster-plot',
        'file_name': 'cluster-plot.svg',
        'media_type': 'image/svg+xml',
        'path': artifact_relative.as_posix(),
        'size_bytes': final_path.stat().st_size,
    }
    result['artifacts'] = [{key: value for key, value in artifact.items() if key != 'path'}]
    run.result = result
    run.artifacts = [artifact]
    run.status = 'succeeded'
    run.finished_at = _now()
    run.lease_expires_at = None
    run.worker_id = None
    run.error = ''
    from .agent_learning import record_task
    record_task(db,run.workspace_id,'experiment',run.id,[{'kind':'plan','id':run.plan_id}],[{'kind':'run','id':run.id}], 'succeeded','scikit-learn-cpu',validation={'metric_origin':'locally_measured','dependency_versions':result.get('dependency_versions',{}),'configuration_frozen':True},run_ids=[run.id])
    _append_log(run, 'Published result and plot artifact idempotently.')
    db.add(Activity(workspace_id=run.workspace_id, action='Experiment run succeeded', detail='Results and plot artifact are ready.', object_type='run', object_id=run.id))
    plan = db.get(ExperimentPlan, run.plan_id)
    if plan:
        update_parent_failure_outcome(db, run, plan, succeeded=True)
        record_variant_review(db, run, plan)
    db.commit()
    return True


def execute_claimed_run(
    db: Session,
    run_id: str,
    worker_id: str,
    artifact_root: Path,
    timeout_seconds: int,
) -> bool:
    run = db.scalar(select(ExperimentRun).where(ExperimentRun.id == run_id))
    if not run or run.status != 'running' or run.worker_id != worker_id:
        return False
    plan = db.scalar(
        select(ExperimentPlan).where(
            ExperimentPlan.id == run.plan_id,
            ExperimentPlan.workspace_id == run.workspace_id,
        )
    )
    if not plan or plan.status != 'approved':
        return _fail_run(db, run_id, worker_id, 'Approved plan is unavailable; refusing to execute this run.')
    template = (plan.template_id, plan.template_version)
    if template not in TEMPLATES or TEMPLATES[template] != 'kmeans':
        return _fail_run(db, run_id, worker_id, 'This run references an unregistered experiment template version.')
    try:
        dataset_path = _csv_path_for_run(run, db)
        _append_log(run, f'Executing registered template {plan.template_id} v{plan.template_version}.')
        db.commit()
        computed = execute_clustering_bounded(
            run.approved_configuration,
            run.dataset_snapshot,
            dataset_path,
            timeout_seconds,
        )
        plot_svg = computed.pop('plot_svg')
        return _publish_run(db, run_id, worker_id, computed, plot_svg, artifact_root)
    except Exception as exc:
        db.rollback()
        return _fail_run(db, run_id, worker_id, str(exc))


def _fail_run(db: Session, run_id: str, worker_id: str, message: str) -> bool:
    run = db.scalar(select(ExperimentRun).where(ExperimentRun.id == run_id).with_for_update())
    if not run or run.status != 'running' or run.worker_id != worker_id:
        db.rollback()
        return False
    run.status = 'failed'
    run.error = message[:2000]
    db.add(Activity(workspace_id=run.workspace_id, action='Experiment run failed', detail=run.error[:1000], object_type='run', object_id=run.id))
    run.finished_at = _now()
    run.lease_expires_at = None
    run.worker_id = None
    _append_log(run, f'Run failed: {run.error}')
    record_run_failure(db, run)
    from .agent_learning import record_task
    record_task(db,run.workspace_id,'experiment',run.id,[{'kind':'plan','id':run.plan_id}],[{'kind':'run','id':run.id}],'failed','scikit-learn-cpu',validation={'error':run.error,'configuration_frozen':True},run_ids=[run.id])
    db.commit()
    return True


def run_one(
    db: Session,
    worker_id: str,
    artifact_root: Path,
    timeout_seconds: int,
) -> str | None:
    run_id = claim_experiment_run(db, worker_id, timeout_seconds + 60)
    if run_id:
        execute_claimed_run(db, run_id, worker_id, artifact_root, timeout_seconds)
    return run_id


def main():
    timeout_seconds = int(os.getenv('EXPERIMENT_MAX_RUNTIME_SECONDS', '120'))
    if not 1 <= timeout_seconds <= 900:
        raise ValueError('EXPERIMENT_MAX_RUNTIME_SECONDS must be between 1 and 900.')
    artifact_root = Path(os.getenv('EXPERIMENT_STORAGE_DIR', './data/experiments'))
    worker_id = f'{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:12]}'
    print(f'Experiment worker {worker_id} started; max runtime is {timeout_seconds}s.', flush=True)
    while True:
        db = SessionLocal()
        try:
            run_id = run_one(db, worker_id, artifact_root, timeout_seconds)
            if not run_id:
                time.sleep(POLL_SECONDS)
        except Exception as exc:
            db.rollback()
            print(f'Experiment worker poll failed: {exc}', flush=True)
            time.sleep(3)
        finally:
            db.close()


if __name__ == '__main__':
    main()
