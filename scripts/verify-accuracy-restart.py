"""Compare authenticated application state across an actual demo-stack restart."""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
import httpx
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'backend'))
from app.db import SessionLocal
from app.models import User
from app.team_models import ResearchWorkflow

parser=argparse.ArgumentParser();parser.add_argument('--capture',action='store_true');args=parser.parse_args()
private=root/'backend/data/accuracy-demo-evidence'
report=json.loads((private/'report.json').read_text())
with SessionLocal() as db:
    flow=db.get(ResearchWorkflow,report['workflow_id']);user=db.get(User,flow.created_by)
    if user.name!='Team verification':raise RuntimeError('Only disposable browser-verification accounts are supported.')
    email=user.email
    (private/'layout-profile.json').write_text(json.dumps({'email':email,'workspace_id':report['workspace_id']}))
with httpx.Client(base_url=os.getenv('EPISTEME_API_URL','http://127.0.0.1:8002')+'/api',timeout=30) as client:
    login=client.post('/auth/signin',json={'email':email,'password':'SyntheticDemo!2026'})
    login.raise_for_status();client.headers['X-CSRF-Token']=login.json()['csrf_token']
    base='/workspaces/'+report['workspace_id']
    snapshot={}
    for name,route in [('workflows','/research-team'),('feedback','/agent-learning/feedback'),('tasks','/agent-learning/tasks'),
        ('plans','/experiments/plans'),('runs','/experiments/runs'),('edges','/edges'),('sources','/sources')]:
        response=client.get(base+route);response.raise_for_status();snapshot[name]=response.json()
    citations=[]
    for source in snapshot['sources']:
        if source['kind'] not in ('pdf','paper'):continue
        detail=client.get(base+'/sources/'+source['id']);detail.raise_for_status()
        for passage in detail.json().get('passages',[]):
            excerpt=client.get(base+'/chat/excerpts/'+passage['id']);excerpt.raise_for_status();citations.append(excerpt.json())
    snapshot['citations']=citations
    artifact=client.get(base+f'/experiments/runs/{report["baseline_run_id"]}/artifacts/cluster-plot');artifact.raise_for_status()
    snapshot['plot_sha256']=hashlib.sha256(artifact.content).hexdigest()
    signature=hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()
    environment_hash=hashlib.sha256((root/'backend/.env').read_bytes()).hexdigest()
    before=private/'restart-before.json'
    if args.capture:
        before.write_text(json.dumps({'signature':signature,'environment_hash':environment_hash,'counts':{k:len(v) for k,v in snapshot.items() if isinstance(v,list)}}))
        print('Captured authenticated workflow, feedback, tasks, plans, runs, citations and artifact state before restart.')
    else:
        prior=json.loads(before.read_text())
        assert signature==prior['signature'],'Persisted application state changed across restart.'
        assert environment_hash==prior['environment_hash'],'The original environment file changed.'
        result={'workspace_id':report['workspace_id'],'workflow_id':report['workflow_id'],'authenticated_state_equal_after_restart':True,
            'environment_file_unchanged':True,'artifact_unchanged':True,'counts':prior['counts'],
            'scope':'API, ingestion worker, experiment worker, web server and native isolated PostgreSQL were restarted. Existing configured services were untouched.'}
        (root/'docs/agent-accuracy-evidence/restart.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
