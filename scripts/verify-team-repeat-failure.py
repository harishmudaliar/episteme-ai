"""Verify normalized errors and learned recovery using the final separate CPU worker."""
import json
import sys
import time
from pathlib import Path
import httpx
from sqlalchemy import select
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'backend'))
from app.db import SessionLocal
from app.models import User
from app.team_models import ResearchWorkflow

report = json.loads((root / 'docs/research-team-evidence/report.json').read_text())
with SessionLocal() as db:
    flow = db.get(ResearchWorkflow, report['workflow_id'])
    user = db.get(User, flow.created_by)
    assert user.name == 'Team verification'
    email = user.email

with httpx.Client(base_url='http://127.0.0.1:8001/api', timeout=30) as client:
    session = client.post('/auth/signin', json={'email': email, 'password': 'SyntheticDemo!2026'})
    session.raise_for_status(); client.headers['X-CSRF-Token'] = session.json()['csrf_token']
    base = '/workspaces/' + report['workspace_id']
    draft = client.post(base + f'/experiments/runs/{report["failed_run_id"]}/what-if', json={'reason': 'Verify a later matching failure with the final worker.'})
    draft.raise_for_status(); plan = draft.json()
    approved = client.post(base + f'/experiments/plans/{plan["id"]}/decision', json={'action': 'approve', 'reason': 'Controlled repeated failure for memory verification.'})
    approved.raise_for_status(); rid = approved.json()['run']['id']
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        run = client.get(base + f'/experiments/runs/{rid}').json()
        if run['status'] == 'failed': break
        time.sleep(1)
    else: raise RuntimeError('Expected repeated supported failure.')
    memory = run['failure_history']['memory_context']
    assert '<number>' in memory['normalized_error']
    assert memory['history'][0]['proven']
    assert memory['history'][0]['retry_run_id'] == report['retry_run_id']
    assert report['retry_run_id'] in run['failure_history']['fix_reason']
    output = {'run_id': rid, 'failure_type': run['failure_history']['failure_type'],
        'normalized_error': memory['normalized_error'], 'recommended_diff': memory['diff'],
        'informed_by_successful_retry': report['retry_run_id'],
        'prior_proven_fix_ranked_first': True, 'recommendation_cites_prior_retry': True}
    (root / 'docs/research-team-evidence/repeat-failure.json').write_text(json.dumps(output, indent=2))
    print(json.dumps(output))
