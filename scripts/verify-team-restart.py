"""After restarting demo API/worker, resume an earlier fixture workflow awaiting approval.

Only works with the disposable accounts created by research-team.e2e.mjs.
Does not change another researcher account or any database credentials.
"""
import json
import sys
import time
from pathlib import Path
import httpx
from sqlalchemy import select
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.db import SessionLocal
from app.team_models import ResearchWorkflow
from app.models import User

with SessionLocal() as db:
    row = db.execute(select(ResearchWorkflow, User).join(User, User.id == ResearchWorkflow.created_by)
        .where(ResearchWorkflow.status == 'approval', User.name == 'Team verification')
        .order_by(ResearchWorkflow.created_at).limit(1)).first()
    if not row: raise RuntimeError('No earlier fixture workflow awaiting approval exists.')
    flow, user = row
    fid, wid, pid, email = flow.id, flow.workspace_id, flow.state['plan_id'], user.email

with httpx.Client(base_url='http://127.0.0.1:8001/api', timeout=30) as client:
    response = client.post('/auth/signin', json={'email': email, 'password': 'SyntheticDemo!2026'})
    response.raise_for_status(); client.headers['X-CSRF-Token'] = response.json()['csrf_token']
    base = f'/workspaces/{wid}'
    existing = next(f for f in client.get(base + '/research-team').json() if f['id'] == fid)
    assert len(existing['handoffs']) == 3
    decision = client.post(base + f'/experiments/plans/{pid}/decision', json={'action': 'approve', 'reason': 'Verify persisted approval checkpoint after service restart.'})
    decision.raise_for_status(); run_id = decision.json()['run']['id']
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        result = next(f for f in client.get(base + '/research-team').json() if f['id'] == fid)
        if result['status'] == 'completed': break
        time.sleep(1)
    else: raise RuntimeError('Persisted workflow did not complete after restart.')
    assert len(result['handoffs']) == 4
    assert result['state']['run_id'] == run_id
    # The concrete evaluation suggestion is an idempotent draft, with no execution.
    suggestion = client.post(base + f'/research-team/{fid}/next-step')
    suggestion.raise_for_status(); plan = suggestion.json()
    repeated = client.post(base + f'/research-team/{fid}/next-step').json()
    assert repeated['id'] == plan['id'] and plan['run'] is None
    assert plan['research_context']['diff']['cluster_count']['after'] == 4
    rejected = client.post(base + f'/experiments/plans/{plan["id"]}/decision', json={'action': 'reject', 'reason': 'Review only; no next execution.'})
    rejected.raise_for_status()
    report = {'workflow_id': fid, 'run_id': run_id, 'handoffs': len(result['handoffs']),
              'resumed_after_api_and_worker_restart': True, 'suggestion_plan_id': plan['id'],
              'next_step_idempotent': True, 'rejected_next_step_queued_no_run': True}
    path = Path(__file__).resolve().parents[1] / 'backend/data/team-demo-evidence/restart.json'
    path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report))
