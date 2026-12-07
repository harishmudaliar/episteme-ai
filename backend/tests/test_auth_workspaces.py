"""Auth/session and workspace authorization regression flow."""
import hashlib
import os
import shutil
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

DB_FILE = Path(tempfile.gettempdir()) / f'episteme-auth-{os.getpid()}.sqlite'
SOURCE_DIR = Path(tempfile.gettempdir()) / f'episteme-source-{os.getpid()}'
EXPERIMENT_DIR = Path(tempfile.gettempdir()) / f'episteme-experiment-{os.getpid()}'
os.environ['DATABASE_URL'] = f'sqlite:///{DB_FILE.as_posix()}'
os.environ['SOURCE_STORAGE_DIR'] = str(SOURCE_DIR)
os.environ['EXPERIMENT_STORAGE_DIR'] = str(EXPERIMENT_DIR)
os.environ.setdefault('DEMO_PASSWORD', 'TestOnlyDemoPass!9')
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from app.db import SessionLocal, engine
from app.main import app, password_hasher
from app.models import AgentReview, DatasetVersion, Edge, EdgeProposal, Entity, ExperimentPlan, ExperimentPlanDecision, ExperimentRun, Job, LoginSession, ProposalDecision, ReportSnapshot, Source, SourcePassage, User
from app.seed_demo import EMAIL as DEMO_EMAIL, LEGACY_EMAIL as LEGACY_DEMO_EMAIL, PASSWORD as DEMO_PASSWORD, main as seed_demo
from app.workflows import DemoProvider, ProviderConfigurationError
from sqlalchemy import delete, select


def _sleeping_experiment_child(connection, seconds):
    time.sleep(seconds)
    connection.send({'result': 'finished'})
    connection.close()


class AuthWorkspaceFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = Config(str(Path(__file__).parents[1] / 'alembic.ini'))
        command.upgrade(cfg, 'head')

    @classmethod
    def tearDownClass(cls):
        engine.dispose()
        DB_FILE.unlink(missing_ok=True)
        shutil.rmtree(SOURCE_DIR,ignore_errors=True);shutil.rmtree(EXPERIMENT_DIR,ignore_errors=True)

    def setUp(self):
        self.owner = TestClient(app)
        self.viewer = TestClient(app)

    def tearDown(self):
        self.owner.close(); self.viewer.close()

    def test_health_checks_database_connectivity(self):
        response = self.owner.get('/api/health')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['database'], 'connected')

    def test_health_reports_missing_database_configuration(self):
        with patch('app.db.SessionLocal', None):
            response = self.owner.get('/api/health')
        self.assertEqual(response.status_code, 503)
        self.assertIn('Database unavailable', response.json()['detail'])

    def signup(self, client, name, email, password='ResearchPass!9'):
        return client.post('/api/auth/signup', json={'name': name, 'email': email, 'password': password, 'confirm_password': password})

    def test_demo_seed_address_is_signin_compatible_and_migrates_legacy_seed(self):
        seed_demo()
        login = self.owner.post('/api/auth/signin', json={'email': DEMO_EMAIL, 'password': DEMO_PASSWORD})
        self.assertEqual(login.status_code, 200, login.text)
        self.owner.cookies.clear()

        db = SessionLocal()
        try:
            seeded = db.scalar(select(User).where(User.email == DEMO_EMAIL))
            self.assertIsNotNone(seeded)
            db.execute(delete(LoginSession).where(LoginSession.user_id == seeded.id))
            db.delete(seeded)
            db.add(User(name='Legacy Demo', email=LEGACY_DEMO_EMAIL, password_hash=password_hasher.hash('LegacyPass!9')))
            db.commit()
        finally:
            db.close()

        seed_demo()
        migrated_login = self.owner.post('/api/auth/signin', json={'email': DEMO_EMAIL, 'password': 'LegacyPass!9'})
        self.assertEqual(migrated_login.status_code, 200, migrated_login.text)

    @staticmethod
    def csrf(client):
        result = client.get('/api/auth/session')
        return result.json()['csrf_token']

    def test_expired_invalid_session_cookie_deletion_and_credentialed_cors(self):
        self.signup(self.owner, 'Cookie expiry', 'cookie-expiry@example.org')
        login=self.owner.post('/api/auth/signin',json={'email':'cookie-expiry@example.org','password':'ResearchPass!9'})
        raw=self.owner.cookies.get('episteme_session')
        with SessionLocal() as db:
            session=db.get(LoginSession,hashlib.sha256(raw.encode()).hexdigest())
            session.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1);db.commit()
        expired=self.owner.get('/api/auth/session')
        self.assertEqual(expired.status_code,401)
        self.assertIn('Max-Age=0',expired.headers.get('set-cookie',''))
        self.assertEqual(expired.headers.get('cache-control'),'no-store')
        self.owner.cookies.set('episteme_session','invalid-cookie')
        invalid=self.owner.get('/api/auth/session')
        self.assertEqual(invalid.status_code,401);self.assertIn('Max-Age=0',invalid.headers.get('set-cookie',''))
        allowed=self.owner.options('/api/auth/signin',headers={'Origin':'http://127.0.0.1:5173','Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'Content-Type,X-CSRF-Token'})
        self.assertEqual(allowed.status_code,200)
        self.assertEqual(allowed.headers.get('access-control-allow-origin'),'http://127.0.0.1:5173')
        self.assertEqual(allowed.headers.get('access-control-allow-credentials'),'true')
        denied=self.owner.options('/api/auth/signin',headers={'Origin':'https://untrusted.example','Access-Control-Request-Method':'POST'})
        self.assertNotIn('access-control-allow-origin',denied.headers)

    def test_registration_sessions_roles_isolation_expiry_and_rate_limit(self):
        created = self.signup(self.owner, '  Ada Researcher  ', '  ADA@Example.ORG  ')
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()['user']['name'], 'Ada Researcher')
        self.assertEqual(created.json()['user']['email'], 'ada@example.org')
        self.assertNotIn('set-cookie', created.headers)
        db = SessionLocal()
        try:
            stored_user = db.get(User, created.json()['user']['id'])
            self.assertTrue(stored_user.password_hash.startswith('$argon2id$'))
        finally: db.close()
        duplicate = self.signup(self.owner, 'Ada', 'ADA@example.org')
        self.assertEqual(duplicate.status_code, 409)
        mismatch = self.owner.post('/api/auth/signup', json={'name':'Ada','email':'bad@example.org','password':'ResearchPass!9','confirm_password':'DifferentPass!9'})
        self.assertEqual(mismatch.status_code, 422)
        self.assertNotIn('ResearchPass!9', mismatch.text)
        invalid = self.owner.post('/api/auth/signin', json={'email':'ADA@example.org','password':'wrong-password'})
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(invalid.json()['detail'], 'Invalid email or password.')
        login = self.owner.post('/api/auth/signin', json={'email':' ADA@EXAMPLE.ORG ','password':'ResearchPass!9'})
        self.assertEqual(login.status_code, 200)
        cookie_header = login.headers['set-cookie'].lower()
        self.assertIn('httponly', cookie_header); self.assertIn('samesite=lax', cookie_header)
        self.assertNotIn('access_token', login.json())
        raw_session_cookie = self.owner.cookies.get('episteme_session')
        self.assertTrue(raw_session_cookie)
        db = SessionLocal()
        try:
            stored_session = db.get(LoginSession, hashlib.sha256(raw_session_cookie.encode()).hexdigest())
            self.assertIsNotNone(stored_session)
            self.assertNotEqual(stored_session.token_hash, raw_session_cookie)
        finally: db.close()
        secure_client = TestClient(app, base_url='https://secure.example.org')
        try:
            secure_login = secure_client.post('/api/auth/signin', json={'email':'ada@example.org','password':'ResearchPass!9'})
            self.assertEqual(secure_login.status_code,200)
            self.assertIn('secure',secure_login.headers['set-cookie'].lower())
        finally: secure_client.close()
        self.assertEqual(self.owner.get('/api/auth/session').status_code, 200)
        self.assertEqual(self.owner.get('/api/auth/session').json()['user']['name'], 'Ada Researcher')
        csrf = self.csrf(self.owner)
        workspace = self.owner.post('/api/workspaces', json={'name':'  Secure Study  '}, headers={'X-CSRF-Token':csrf})
        self.assertEqual(workspace.status_code, 201, workspace.text)
        wid = workspace.json()['id']
        no_csrf = self.owner.post(f'/api/workspaces/{wid}/entities', json={'type':'paper','title':'Ignored'})
        self.assertEqual(no_csrf.status_code, 403)
        paper = self.owner.post(f'/api/workspaces/{wid}/entities', json={'type':'paper','title':'Evidence'}, headers={'X-CSRF-Token':csrf})
        self.assertEqual(paper.status_code, 200)
        self.assertEqual(self.signup(self.viewer, 'Grace Viewer', 'grace@example.org').status_code, 201)
        viewer_login = self.viewer.post('/api/auth/signin', json={'email':'grace@example.org','password':'ResearchPass!9'})
        self.assertEqual(viewer_login.status_code, 200)
        self.assertEqual(self.viewer.get(f'/api/workspaces/{wid}/entities').status_code, 404)
        csrf = self.csrf(self.owner)
        invited = self.owner.post(f'/api/workspaces/{wid}/members', json={'email':' GRACE@example.org ','role':'viewer'}, headers={'X-CSRF-Token':csrf})
        self.assertEqual(invited.status_code, 201, invited.text)
        self.assertEqual(self.viewer.get(f'/api/workspaces/{wid}/entities').status_code, 200)
        denied = self.viewer.post(f'/api/workspaces/{wid}/entities', json={'type':'paper','title':'Forbidden'}, headers={'X-CSRF-Token':self.csrf(self.viewer)})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.viewer.post(f'/api/workspaces/{wid}/members', json={'email':'ada@example.org','role':'editor'}, headers={'X-CSRF-Token':self.csrf(self.viewer)}).status_code, 403)
        owner_user_id = self.owner.get('/api/auth/session').json()['user']['id']
        self.assertEqual(self.owner.delete(f'/api/workspaces/{wid}/members/{owner_user_id}', headers={'X-CSRF-Token':self.csrf(self.owner)}).status_code, 409)
        self.assertEqual(self.owner.delete(f'/api/workspaces/{wid}/members/{invited.json()["id"]}', headers={'X-CSRF-Token':self.csrf(self.owner)}).status_code, 204)
        editor = self.owner.post(f'/api/workspaces/{wid}/members', json={'email':'grace@example.org','role':'editor'}, headers={'X-CSRF-Token':self.csrf(self.owner)})
        self.assertEqual(editor.status_code, 201)
        allowed = self.viewer.post(f'/api/workspaces/{wid}/entities', json={'type':'paper','title':'Editor contribution'}, headers={'X-CSRF-Token':self.csrf(self.viewer)})
        self.assertEqual(allowed.status_code, 200)
        rename_forbidden = self.viewer.patch(f'/api/workspaces/{wid}', json={'name':'No'}, headers={'X-CSRF-Token':self.csrf(self.viewer)})
        self.assertEqual(rename_forbidden.status_code, 403)
        rename_ok = self.owner.patch(f'/api/workspaces/{wid}', json={'name':'Renamed study'}, headers={'X-CSRF-Token':self.csrf(self.owner)})
        self.assertEqual(rename_ok.status_code, 200); self.assertEqual(rename_ok.json()['name'],'Renamed study')
        self.assertEqual(self.owner.post('/api/auth/signout', headers={'X-CSRF-Token':self.csrf(self.owner)}).status_code, 204)
        self.assertEqual(self.owner.get('/api/auth/session').status_code, 401)
        self.assertEqual(self.owner.get(f'/api/workspaces/{wid}/entities').status_code, 401)
        relogin = self.owner.post('/api/auth/signin', json={'email':'ada@example.org','password':'ResearchPass!9'})
        self.assertEqual(relogin.status_code, 200)
        raw_cookie = self.owner.cookies.get('episteme_session')
        token_hash = hashlib.sha256(raw_cookie.encode()).hexdigest()
        db = SessionLocal()
        try:
            session = db.get(LoginSession, token_hash)
            session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=2)
            db.commit()
        finally: db.close()
        self.assertEqual(self.owner.get('/api/auth/session').status_code, 401)
        for _ in range(8):
            response = self.owner.post('/api/auth/signin', json={'email':'missing@example.org','password':'WrongPass!9'})
            self.assertEqual(response.status_code, 401)
        limited = self.owner.post('/api/auth/signin', json={'email':'missing@example.org','password':'WrongPass!9'})
        self.assertEqual(limited.status_code, 429)


    def test_graph_positions_typed_edges_workspace_scope_and_cleanup(self):
        self.assertEqual(self.signup(self.owner,'Graph Owner','graph-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'graph-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        h={'X-CSRF-Token':self.csrf(self.owner)}
        one=self.owner.post('/api/workspaces',json={'name':'Graph One'},headers=h).json()['id']
        two=self.owner.post('/api/workspaces',json={'name':'Graph Two'},headers=h).json()['id']
        q=self.owner.post(f'/api/workspaces/{one}/entities',json={'type':'question','title':'Research question','content':'Question body','position':{'x':80,'y':100}},headers=h).json()
        n=self.owner.post(f'/api/workspaces/{one}/entities',json={'type':'note','title':'Research note','content':'Note body','position':{'x':300,'y':200}},headers=h).json()
        paper=self.owner.post(f'/api/workspaces/{one}/entities',json={'type':'paper','title':'Evidence','position':{'x':520,'y':300}},headers=h).json()
        other=TestClient(app)
        try:
            self.assertEqual(self.signup(other,'Other Owner','graph-other@example.org').status_code,201)
            self.assertEqual(other.post('/api/auth/signin',json={'email':'graph-other@example.org','password':'ResearchPass!9'}).status_code,200)
            other_h={'X-CSRF-Token':self.csrf(other)}
            outside_workspace=other.post('/api/workspaces',json={'name':'Foreign Workspace'},headers=other_h).json()['id']
            outside=other.post(f'/api/workspaces/{outside_workspace}/entities',json={'type':'note','title':'Outside'},headers=other_h).json()
        finally: other.close()
        created=self.owner.post(f'/api/workspaces/{one}/edges',json={'source_id':q['id'],'target_id':n['id'],'relation':'supports'},headers=h)
        self.assertEqual(created.status_code,200,created.text);edge=created.json()
        removable=self.owner.post(f'/api/workspaces/{one}/edges',json={'source_id':q['id'],'target_id':paper['id'],'relation':'related'},headers=h).json()
        self.assertEqual(self.owner.delete(f'/api/workspaces/{one}/edges/{removable["id"]}',headers=h).status_code,204)
        kept=self.owner.post(f'/api/workspaces/{one}/edges',json={'source_id':q['id'],'target_id':paper['id'],'relation':'cites'},headers=h).json()
        cross=self.owner.post(f'/api/workspaces/{one}/edges',json={'source_id':q['id'],'target_id':outside['id'],'relation':'related'},headers=h)
        self.assertEqual(cross.status_code,422)
        moved=self.owner.patch(f'/api/workspaces/{one}/entities/{n["id"]}',json={'position':{'x':640,'y':420}},headers=h)
        self.assertEqual(moved.status_code,200,moved.text)
        changed=self.owner.patch(f'/api/workspaces/{one}/edges/{edge["id"]}',json={'relation':'answers'},headers=h)
        self.assertEqual(changed.status_code,200,changed.text)
        persisted={item['id']:item for item in self.owner.get(f'/api/workspaces/{one}/entities').json()}
        self.assertEqual(persisted[n['id']]['position'],{'x':640.0,'y':420.0})
        self.assertEqual(persisted[n['id']]['content'],'Note body')
        self.assertEqual(next(r for r in self.owner.get(f'/api/workspaces/{one}/edges').json() if r['id']==edge['id'])['relation'],'answers')
        self.assertEqual(self.signup(self.viewer,'Graph Viewer','graph-viewer@example.org').status_code,201)
        self.assertEqual(self.viewer.post('/api/auth/signin',json={'email':'graph-viewer@example.org','password':'ResearchPass!9'}).status_code,200)
        invite=self.owner.post(f'/api/workspaces/{one}/members',json={'email':'graph-viewer@example.org','role':'viewer'},headers=h)
        self.assertEqual(invite.status_code,201,invite.text)
        vh={'X-CSRF-Token':self.csrf(self.viewer)}
        self.assertEqual(self.viewer.post(f'/api/workspaces/{one}/entities',json={'type':'note','title':'Denied'},headers=vh).status_code,403)
        self.assertEqual(self.viewer.patch(f'/api/workspaces/{one}/entities/{n["id"]}',json={'title':'Denied'},headers=vh).status_code,403)
        self.assertEqual(self.viewer.delete(f'/api/workspaces/{one}/entities/{n["id"]}',headers=vh).status_code,403)
        self.assertEqual(self.viewer.post(f'/api/workspaces/{one}/edges',json={'source_id':q['id'],'target_id':n['id'],'relation':'related'},headers=vh).status_code,403)
        self.assertEqual(self.viewer.patch(f'/api/workspaces/{one}/edges/{edge["id"]}',json={'relation':'related'},headers=vh).status_code,403)
        self.assertEqual(self.viewer.delete(f'/api/workspaces/{one}/edges/{edge["id"]}',headers=vh).status_code,403)
        self.assertEqual(self.owner.delete(f'/api/workspaces/{one}/entities/{n["id"]}',headers=h).status_code,204)
        remaining=self.owner.get(f'/api/workspaces/{one}/edges').json()
        self.assertIn(kept['id'],[r['id'] for r in remaining])
        self.assertTrue(all(r['source_id']!=n['id'] and r['target_id']!=n['id'] for r in remaining))
        self.assertEqual(self.owner.delete(f'/api/workspaces/{one}/entities/{q["id"]}',headers=h).status_code,204)
        self.assertEqual(self.owner.get(f'/api/workspaces/{one}/edges').json(),[])


    def test_source_upload_extraction_search_retry_csv_fingerprint_and_scope(self):
        import pymupdf
        from app.worker import execute
        self.assertEqual(self.signup(self.owner,'Source Owner','source-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'source-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        h={'X-CSRF-Token':self.csrf(self.owner)}
        one=self.owner.post('/api/workspaces',json={'name':'Sources One'},headers=h).json()['id']
        two=self.owner.post('/api/workspaces',json={'name':'Sources Two'},headers=h).json()['id']
        invalid=self.owner.post(f'/api/workspaces/{one}/sources',data={'source_type':'pdf','title':'Invalid'},files={'upload':('wrong.txt',b'not pdf','text/plain')},headers=h)
        self.assertEqual(invalid.status_code,415)
        def make_pdf(texts):
            doc=pymupdf.open()
            for text in texts:doc.new_page().insert_text((72,72),text)
            data=doc.tobytes();doc.close();return data
        def job_for(db,source_id):return next(j for j in db.scalars(select(Job).where(Job.workspace_id==one,Job.kind=='ingest_source')).all() if j.payload.get('source_id')==source_id and j.status=='queued')
        good=make_pdf(['Background and introduction.','The biomarker response was 42.7 percent in this experiment.'])
        paper_resp=self.owner.post(f'/api/workspaces/{one}/sources',data={'source_type':'pdf','title':'Response paper','authors':'A. Researcher','year':'2024','notes':'Manual abstract','tags':'cell, evidence'},files={'upload':('response.pdf',good,'application/pdf')},headers=h)
        self.assertEqual(paper_resp.status_code,200,paper_resp.text);paper=paper_resp.json()
        self.assertEqual(paper['status'],'queued')
        self.assertTrue(any(e['id']==paper['entity_id'] and e['type']=='paper' for e in self.owner.get(f'/api/workspaces/{one}/entities').json()))
        db=SessionLocal()
        try:execute(job_for(db,paper['id']),db)
        finally:db.close()
        search=self.owner.get(f'/api/workspaces/{one}/sources',params={'q':'biomarker'})
        self.assertEqual(search.status_code,200,search.text);self.assertEqual(search.json()[0]['matched_passages'][0]['page'],2)
        self.assertIn('42.7 percent',search.json()[0]['matched_passages'][0]['excerpt'])
        detail=self.owner.get(f'/api/workspaces/{one}/sources/{paper["id"]}').json()
        self.assertEqual(detail['status'],'ready');self.assertEqual(next(p for p in detail['passages'] if 'biomarker' in p['text'])['page'],2)
        self.assertEqual(self.owner.get(f'/api/workspaces/{two}/sources/{paper["id"]}').status_code,404)
        self.assertEqual(self.owner.get(f'/api/workspaces/{two}/sources',params={'q':'biomarker'}).json(),[])
        scanned=self.owner.post(f'/api/workspaces/{one}/sources',data={'source_type':'pdf','title':'Scanned report'},files={'upload':('scan.pdf',make_pdf(['']),'application/pdf')},headers=h).json()
        db=SessionLocal()
        try:
            job=job_for(db,scanned['id'])
            try:execute(job,db)
            except Exception as exc:
                job.status='failed';job.error=str(exc);src=db.get(Source,scanned['id']);src.status='failed';src.error=str(exc);db.commit()
        finally:db.close()
        failed=self.owner.get(f'/api/workspaces/{one}/sources/{scanned["id"]}').json()
        self.assertEqual(failed['status'],'failed');self.assertIn('scanned or unreadable',failed['error'])
        db=SessionLocal()
        try:Path(db.get(Source,scanned['id']).storage_path).write_bytes(make_pdf(['Retry now finds extracted text.']))
        finally:db.close()
        self.assertEqual(self.owner.post(f'/api/workspaces/{one}/sources/{scanned["id"]}/retry',headers=h).status_code,200)
        db=SessionLocal()
        try:execute(job_for(db,scanned['id']),db)
        finally:db.close()
        self.assertEqual(self.owner.get(f'/api/workspaces/{one}/sources/{scanned["id"]}').json()['status'],'ready')
        csv_source=self.owner.post(f'/api/workspaces/{one}/sources',data={'source_type':'csv','title':'Scores'},files={'upload':('scores.csv',b'id,score,active\n1,0.75,true\n2,1.25,false\n','text/csv')},headers=h).json()
        db=SessionLocal()
        try:execute(job_for(db,csv_source['id']),db)
        finally:db.close()
        dataset=self.owner.get(f'/api/workspaces/{one}/sources/{csv_source["id"]}').json()['dataset_version']
        self.assertEqual(dataset['row_count'],2);self.assertEqual([(c['name'],c['type']) for c in dataset['columns']],[('id','integer'),('score','number'),('active','boolean')]);self.assertEqual(len(dataset['fingerprint']),64)
        added_version=self.owner.post(f'/api/workspaces/{one}/sources/{csv_source["id"]}/versions',files={'upload':('scores-v2.csv',b'id,score,active\n3,2.5,true\n4,3.5,false\n5,4.5,true\n','text/csv')},headers=h)
        self.assertEqual(added_version.status_code,200,added_version.text);self.assertEqual(added_version.json()['version'],2)
        db=SessionLocal()
        try:execute(job_for(db,csv_source['id']),db)
        finally:db.close()
        latest=self.owner.get(f'/api/workspaces/{one}/sources/{csv_source["id"]}').json()['dataset_version']
        self.assertEqual(latest['version'],2);self.assertNotEqual(latest['fingerprint'],dataset['fingerprint'])
        db=SessionLocal()
        try:self.assertEqual(len(db.scalars(select(DatasetVersion).where(DatasetVersion.source_id==csv_source['id'])).all()),2)
        finally:db.close()
        question=self.owner.post(f'/api/workspaces/{one}/entities',json={'type':'question','title':'Question'},headers=h).json()
        template=self.owner.get(f'/api/workspaces/{one}/experiments/template')
        self.assertEqual(template.status_code,200,template.text)
        self.assertEqual(template.json()['id'],'clustering')
        datasets=self.owner.get(f'/api/workspaces/{one}/experiments/datasets').json()['datasets']
        self.assertTrue(any(item['id']==latest['id'] and item['version']==2 for item in datasets))
        proposal=self.owner.post(
            f'/api/workspaces/{one}/experiments/plans/propose',
            json={'question_id':question['id'],'dataset_mode':'csv_version','dataset_version_id':latest['id']},
            headers=h,
        )
        self.assertEqual(proposal.status_code,200,proposal.text)
        plan=proposal.json()
        self.assertEqual(plan['dataset_version_id'],latest['id'])
        self.assertEqual(plan['dataset_snapshot']['fingerprint'],latest['fingerprint'])
        self.assertEqual(plan['dataset_snapshot']['version'],2)
        self.assertEqual(plan['configuration']['feature_columns'],['id','score'])
        approved=self.owner.post(
            f'/api/workspaces/{one}/experiments/plans/{plan["id"]}/decision',
            json={'action':'approve','reason':'Reviewed the exact CSV version and settings.'},
            headers=h,
        )
        self.assertEqual(approved.status_code,200,approved.text)
        self.assertEqual(approved.json()['run']['status'],'queued')
        self.assertEqual(approved.json()['run']['dataset_snapshot']['fingerprint'],latest['fingerprint'])
        self.assertEqual(self.owner.get(f'/api/workspaces/{one}/experiments/runs').json()[0]['status'],'queued')
        db=SessionLocal()
        try:
            self.assertEqual(len(db.scalars(select(ExperimentRun).where(ExperimentRun.workspace_id==one)).all()),1)
            self.assertEqual(len(db.scalars(select(Job).where(Job.workspace_id==one,Job.kind=='experiment')).all()),0)
        finally:db.close()

    def test_clustering_plan_decisions_idempotent_queue_and_immutable_revisions(self):
        self.assertEqual(self.signup(self.owner,'Plan Owner','plan-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'plan-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        headers={'X-CSRF-Token':self.csrf(self.owner)}
        workspace=self.owner.post('/api/workspaces',json={'name':'Plan approvals'},headers=headers).json()['id']
        question=self.owner.post(
            f'/api/workspaces/{workspace}/entities',
            json={'type':'question','title':'Can numeric features be clustered?'},
            headers=headers,
        ).json()
        template=self.owner.get(f'/api/workspaces/{workspace}/experiments/template').json()
        self.assertEqual(template['version'],1)
        self.assertIn('random_seed',template['input_schema']['properties'])

        def propose():
            return self.owner.post(
                f'/api/workspaces/{workspace}/experiments/plans/propose',
                json={'question_id':question['id'],'dataset_mode':'demo'},
                headers=headers,
            )

        first=propose()
        self.assertEqual(first.status_code,200,first.text)
        plan_one=first.json()
        self.assertEqual(plan_one['configuration']['dataset_mode'],'demo')
        self.assertEqual(plan_one['dataset_snapshot']['id'],'demo:clustering-v1')
        self.assertEqual(plan_one['configuration']['random_seed'],17)
        rejected=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{plan_one["id"]}/decision',
            json={'action':'reject','reason':'The default settings do not fit this study.'},
            headers=headers,
        )
        self.assertEqual(rejected.status_code,200,rejected.text)
        self.assertEqual(rejected.json()['plan']['status'],'rejected')
        self.assertEqual(self.owner.get(f'/api/workspaces/{workspace}/experiments/runs').json(),[])
        db=SessionLocal()
        try:self.assertEqual(len(db.scalars(select(ExperimentRun).where(ExperimentRun.workspace_id==workspace)).all()),0)
        finally:db.close()

        next_plan=propose().json()
        self.assertEqual(next_plan['revision'],2)
        invalid_config=dict(next_plan['configuration'])
        invalid_config['feature_columns']=['not_a_dataset_column']
        invalid=self.owner.patch(
            f'/api/workspaces/{workspace}/experiments/plans/{next_plan["id"]}',
            json={'configuration':invalid_config,'reason':'Try an invalid feature column.'},
            headers=headers,
        )
        self.assertEqual(invalid.status_code,422,invalid.text)
        self.assertEqual(self.owner.get(f'/api/workspaces/{workspace}/experiments/runs').json(),[])

        changes=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{next_plan["id"]}/decision',
            json={'action':'request_changes','reason':'Reduce the requested cluster count.'},
            headers=headers,
        )
        self.assertEqual(changes.status_code,200,changes.text)
        self.assertEqual(changes.json()['plan']['status'],'changes_requested')
        updated_config=dict(next_plan['configuration'])
        updated_config['cluster_count']=4
        revised=self.owner.patch(
            f'/api/workspaces/{workspace}/experiments/plans/{next_plan["id"]}',
            json={'configuration':updated_config,'reason':'Use four clusters as requested.'},
            headers=headers,
        )
        self.assertEqual(revised.status_code,200,revised.text)
        plan_two=revised.json()
        self.assertEqual(plan_two['revision'],3)
        self.assertEqual(plan_two['status'],'proposed')
        self.assertEqual(plan_two['configuration']['cluster_count'],4)
        self.assertEqual(self.owner.get(f'/api/workspaces/{workspace}/experiments/runs').json(),[])

        decision_body={'action':'approve','reason':'The reviewed proposal is ready to queue.'}
        def approve():
            return self.owner.post(
                f'/api/workspaces/{workspace}/experiments/plans/{plan_two["id"]}/decision',
                json=decision_body,
                headers=headers,
            )
        with ThreadPoolExecutor(max_workers=4) as executor:
            approvals=list(executor.map(lambda _index:approve(),range(4)))
        self.assertTrue(all(result.status_code==200 for result in approvals),[result.text for result in approvals])
        run_ids={result.json()['run']['id'] for result in approvals}
        self.assertEqual(len(run_ids),1)
        self.assertTrue(all(result.json()['run']['status']=='queued' for result in approvals))
        db=SessionLocal()
        try:
            runs=db.scalars(select(ExperimentRun).where(ExperimentRun.workspace_id==workspace)).all()
            self.assertEqual(len(runs),1)
            self.assertEqual(runs[0].approved_configuration['cluster_count'],4)
            self.assertEqual(len(db.scalars(select(Job).where(Job.workspace_id==workspace,Job.kind=='experiment')).all()),0)
            approval_decisions=db.scalars(select(ExperimentPlanDecision).where(
                ExperimentPlanDecision.workspace_id==workspace,
                ExperimentPlanDecision.plan_id==plan_two['id'],
                ExperimentPlanDecision.action=='approve',
            )).all()
            self.assertEqual(len(approval_decisions),4)
        finally:db.close()

        frozen_revision=self.owner.patch(
            f'/api/workspaces/{workspace}/experiments/plans/{plan_two["id"]}',
            json={'configuration':{**plan_two['configuration'],'cluster_count':5},'reason':'Create a new cluster-count revision.'},
            headers=headers,
        )
        self.assertEqual(frozen_revision.status_code,200,frozen_revision.text)
        plan_three=frozen_revision.json()
        self.assertEqual(plan_three['revision'],4)
        self.assertEqual(plan_three['status'],'proposed')
        self.assertEqual(plan_three['configuration']['cluster_count'],5)
        self.assertEqual(self.owner.get(f'/api/workspaces/{workspace}/experiments/runs').json()[0]['approved_configuration']['cluster_count'],4)
        second_run=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{plan_three["id"]}/decision',
            json={'action':'approve','reason':'Approve the distinct new revision.'},
            headers=headers,
        )
        self.assertEqual(second_run.status_code,200,second_run.text)
        self.assertEqual(second_run.json()['run']['status'],'queued')
        self.assertEqual(len(self.owner.get(f'/api/workspaces/{workspace}/experiments/runs').json()),2)
        exported=self.owner.get(f'/api/workspaces/{workspace}/export').json()
        self.assertEqual(len(exported['experiment_runs']),2)
        self.assertEqual(len(exported['experiment_plans']),4)

    def test_approved_run_executes_real_metrics_plot_and_recovers_expired_worker(self):
        from app.experiment_worker import run_one, execute_claimed_run
        self.assertEqual(self.signup(self.owner,'Execution Owner','execution-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'execution-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        headers={'X-CSRF-Token':self.csrf(self.owner)}
        workspace=self.owner.post('/api/workspaces',json={'name':'Executed experiment'},headers=headers).json()['id']
        question=self.owner.post(
            f'/api/workspaces/{workspace}/entities',
            json={'type':'question','title':'Which groups are present?'},
            headers=headers,
        ).json()
        plan=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/propose',
            json={'question_id':question['id'],'dataset_mode':'demo'},
            headers=headers,
        ).json()
        approval=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{plan["id"]}/decision',
            json={'action':'approve','reason':'Run the reviewed demo clustering configuration.'},
            headers=headers,
        )
        self.assertEqual(approval.status_code,200,approval.text)
        run_id=approval.json()['run']['id']
        db=SessionLocal()
        try:
            run=db.get(ExperimentRun,run_id)
            run.status='running'
            run.worker_id='interrupted-worker'
            run.lease_expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)
            run.attempts=1
            db.commit()
        finally:db.close()

        db=SessionLocal()
        try:self.assertEqual(run_one(db,'recovery-worker',EXPERIMENT_DIR,60),run_id)
        finally:db.close()
        detail=self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{run_id}')
        self.assertEqual(detail.status_code,200,detail.text)
        run_data=detail.json()
        self.assertEqual(run_data['status'],'succeeded')
        self.assertEqual(run_data['attempts'],2)
        self.assertEqual(run_data['question_id'],question['id'])
        self.assertEqual(run_data['plan_id'],plan['id'])
        self.assertEqual(run_data['dataset_snapshot']['fingerprint'],'fixture-clustering-v1')
        self.assertEqual(run_data['result']['feature_columns'],['feature_1','feature_2'])
        self.assertIn('scikit_learn',run_data['result']['dependency_versions'])
        self.assertTrue(run_data['result']['started_at'])
        self.assertTrue(run_data['result']['finished_at'])
        silhouette=run_data['result']['metrics']['silhouette']
        self.assertTrue(silhouette['available'],silhouette['reason'])
        self.assertGreaterEqual(silhouette['value'],0)
        self.assertLessEqual(silhouette['value'],1)
        self.assertEqual(len(run_data['artifacts']),1)
        artifact=run_data['artifacts'][0]
        self.assertEqual(artifact['file_name'],'cluster-plot.svg')
        self.assertEqual(len(run_data['result']['artifacts']),1)
        self.assertIn('recovered an expired worker lease',run_data['logs'].lower())
        self.assertIn('published result and plot artifact idempotently',run_data['logs'].lower())
        plot=self.owner.get(artifact['url'])
        self.assertEqual(plot.status_code,200,plot.text)
        self.assertIn('image/svg+xml',plot.headers['content-type'])
        self.assertIn(b'<title>K-means clusters</title>',plot.content)

        what_if=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/runs/{run_id}/what-if',
            json={},
            headers=headers,
        )
        self.assertEqual(what_if.status_code,200,what_if.text)
        self.assertEqual(what_if.json()['parent_run_id'],run_id)
        self.assertEqual(what_if.json()['configuration'],run_data['approved_configuration'])
        self.assertEqual(what_if.json()['dataset_snapshot'],run_data['dataset_snapshot'])
        changed_configuration=dict(what_if.json()['configuration'])
        changed_configuration['cluster_count']=4
        variant_plan=self.owner.patch(
            f'/api/workspaces/{workspace}/experiments/plans/{what_if.json()["id"]}',
            json={'configuration':changed_configuration,'reason':'Compare four clusters with the completed baseline.'},
            headers=headers,
        )
        self.assertEqual(variant_plan.status_code,200,variant_plan.text)
        self.assertEqual(variant_plan.json()['parent_run_id'],run_id)
        self.assertEqual(variant_plan.json()['configuration']['cluster_count'],4)
        variant_approval=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{variant_plan.json()["id"]}/decision',
            json={'action':'approve','reason':'Approve the four-cluster variant.'},
            headers=headers,
        )
        self.assertEqual(variant_approval.status_code,200,variant_approval.text)
        variant_run=variant_approval.json()['run']
        self.assertEqual(variant_run['status'],'queued')
        db=SessionLocal()
        try:
            for queued in db.scalars(select(ExperimentRun).where(
                ExperimentRun.status=='queued',
                ExperimentRun.id!=variant_run['id'],
            )).all():
                queued.status='cancelled'
                queued.finished_at=datetime.now(timezone.utc)
            db.commit()
        finally:db.close()
        db=SessionLocal()
        try:self.assertEqual(run_one(db,'variant-worker',EXPERIMENT_DIR,60),variant_run['id'])
        finally:db.close()
        variant_detail=self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{variant_run["id"]}')
        self.assertEqual(variant_detail.status_code,200,variant_detail.text)
        self.assertEqual(variant_detail.json()['status'],'succeeded')
        self.assertEqual(variant_detail.json()['approved_configuration']['cluster_count'],4)
        variant_silhouette=variant_detail.json()['result']['metrics']['silhouette']
        self.assertTrue(variant_silhouette['available'],variant_silhouette['reason'])
        comparison=self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{variant_run["id"]}/comparison')
        self.assertEqual(comparison.status_code,200,comparison.text)
        self.assertEqual(comparison.json()['baseline_run_id'],run_id)
        self.assertEqual(comparison.json()['variant_run_id'],variant_run['id'])
        self.assertEqual(comparison.json()['changed_settings']['cluster_count'],{'baseline':3,'variant':4})
        self.assertAlmostEqual(
            comparison.json()['metrics']['silhouette']['difference'],
            variant_silhouette['value']-silhouette['value'],
            places=7,
        )
        self.assertFalse(comparison.json()['dataset_changed'])
        self.assertTrue(any(item['specialist']=='Reviewer' for item in variant_detail.json()['specialists']))
        self.assertTrue(any(item['specialist']=='Controller' for item in variant_detail.json()['specialists']))

        self.assertEqual(self.signup(self.viewer,'Unauthorized Reader','unauthorized-reader@example.org').status_code,201)
        self.assertEqual(self.viewer.post('/api/auth/signin',json={'email':'unauthorized-reader@example.org','password':'ResearchPass!9'}).status_code,200)
        self.assertEqual(self.viewer.get(f'/api/workspaces/{workspace}/experiments/runs/{run_id}').status_code,404)
        self.assertEqual(self.viewer.get(artifact['url']).status_code,404)

        next_plan=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/propose',
            json={'question_id':question['id'],'dataset_mode':'demo'},
            headers=headers,
        ).json()
        next_run=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{next_plan["id"]}/decision',
            json={'action':'approve','reason':'Prepare a run for cancellation.'},
            headers=headers,
        ).json()['run']
        db=SessionLocal()
        try:
            cancel_run=db.get(ExperimentRun,next_run['id'])
            cancel_run.status='running'
            cancel_run.worker_id='active-test-worker'
            cancel_run.lease_expires_at=datetime.now(timezone.utc)+timedelta(minutes=2)
            db.commit()
        finally:db.close()
        cancelled=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/runs/{next_run["id"]}/cancel',
            headers=headers,
        )
        self.assertEqual(cancelled.status_code,200,cancelled.text)
        self.assertEqual(cancelled.json()['status'],'cancelled')
        db=SessionLocal()
        try:self.assertFalse(execute_claimed_run(db,next_run['id'],'active-test-worker',EXPERIMENT_DIR,60))
        finally:db.close()
        self.assertEqual(self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{next_run["id"]}').json()['artifacts'],[])

    def test_experiment_worker_reports_changed_csv_fingerprint_as_failed_run(self):
        from app.worker import execute as execute_ingestion
        from app.experiment_worker import run_one
        self.assertEqual(self.signup(self.owner,'Failure Owner','failure-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'failure-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        headers={'X-CSRF-Token':self.csrf(self.owner)}
        workspace=self.owner.post('/api/workspaces',json={'name':'Failed experiment'},headers=headers).json()['id']
        uploaded=self.owner.post(
            f'/api/workspaces/{workspace}/sources',
            data={'source_type':'csv','title':'Measured values'},
            files={'upload':('values.csv',b'x,y\n0,1\n1,0\n2,3\n3,2\n4,4\n5,5\n','text/csv')},
            headers=headers,
        )
        self.assertEqual(uploaded.status_code,200,uploaded.text)
        source_id=uploaded.json()['id']
        db=SessionLocal()
        try:
            job=db.scalar(select(Job).where(Job.workspace_id==workspace,Job.kind=='ingest_source'))
            execute_ingestion(job,db)
        finally:db.close()
        source_detail=self.owner.get(f'/api/workspaces/{workspace}/sources/{source_id}').json()
        dataset=source_detail['dataset_version']
        question=self.owner.post(
            f'/api/workspaces/{workspace}/entities',
            json={'type':'question','title':'How do the measurements group?'},
            headers=headers,
        ).json()
        plan=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/propose',
            json={'question_id':question['id'],'dataset_mode':'csv_version','dataset_version_id':dataset['id']},
            headers=headers,
        )
        self.assertEqual(plan.status_code,200,plan.text)
        run=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{plan.json()["id"]}/decision',
            json={'action':'approve','reason':'Approve the pinned CSV inputs.'},
            headers=headers,
        ).json()['run']
        db=SessionLocal()
        try:
            version=db.get(DatasetVersion,dataset['id'])
            Path(version.storage_path).write_text('x,y\n0,1\n1,0\n2,3\n3,2\n4,4\n5,5\n',encoding='utf-8')
            for queued in db.scalars(select(ExperimentRun).where(
                ExperimentRun.status=='queued',
                ExperimentRun.id!=run['id'],
            )).all():
                queued.status='cancelled'
                queued.finished_at=datetime.now(timezone.utc)
            db.commit()
        finally:db.close()
        db=SessionLocal()
        try:self.assertEqual(run_one(db,'failure-worker',EXPERIMENT_DIR,60),run['id'])
        finally:db.close()
        failed=self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{run["id"]}')
        self.assertEqual(failed.status_code,200,failed.text)
        self.assertEqual(failed.json()['status'],'failed')
        self.assertIn('fingerprint no longer matches',failed.json()['error'])
        self.assertEqual(failed.json()['artifacts'],[])
        self.assertIn('Run failed:',failed.json()['logs'])

    def test_debugger_fix_creates_approved_retry_without_mutating_original_failure(self):
        from app.worker import execute as execute_ingestion
        from app.experiment_worker import run_one
        self.assertEqual(self.signup(self.owner,'Debugger Owner','debugger-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'debugger-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        headers={'X-CSRF-Token':self.csrf(self.owner)}
        workspace=self.owner.post('/api/workspaces',json={'name':'Debugger recovery'},headers=headers).json()['id']
        csv_bytes=b'x,y\n2,0\n3,1\n,2\n,3\n,4\n,5\n,6\n,7\n,8\n,9\n'
        uploaded=self.owner.post(
            f'/api/workspaces/{workspace}/sources',
            data={'source_type':'csv','title':'Sparse measurements'},
            files={'upload':('sparse.csv',csv_bytes,'text/csv')},
            headers=headers,
        )
        self.assertEqual(uploaded.status_code,200,uploaded.text)
        source_id=uploaded.json()['id']
        db=SessionLocal()
        try:
            job=db.scalar(select(Job).where(Job.workspace_id==workspace,Job.kind=='ingest_source'))
            execute_ingestion(job,db)
        finally:db.close()
        dataset=self.owner.get(f'/api/workspaces/{workspace}/sources/{source_id}').json()['dataset_version']
        self.assertEqual(dataset['columns'][0]['type'],'integer')
        question=self.owner.post(
            f'/api/workspaces/{workspace}/entities',
            json={'type':'question','title':'How should missing measurements be handled?'},
            headers=headers,
        ).json()
        proposal=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/propose',
            json={'question_id':question['id'],'dataset_mode':'csv_version','dataset_version_id':dataset['id']},
            headers=headers,
        )
        self.assertEqual(proposal.status_code,200,proposal.text)
        broken_configuration=dict(proposal.json()['configuration'])
        broken_configuration['missing_value_strategy']='drop_rows'
        broken=self.owner.patch(
            f'/api/workspaces/{workspace}/experiments/plans/{proposal.json()["id"]}',
            json={'configuration':broken_configuration,'reason':'Reproduce insufficient usable rows with drop-row handling.'},
            headers=headers,
        )
        self.assertEqual(broken.status_code,200,broken.text)
        approved=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{broken.json()["id"]}/decision',
            json={'action':'approve','reason':'Approve the reproducible failure case.'},
            headers=headers,
        )
        self.assertEqual(approved.status_code,200,approved.text)
        failed_run=approved.json()['run']
        db=SessionLocal()
        try:
            for queued in db.scalars(select(ExperimentRun).where(
                ExperimentRun.status=='queued',
                ExperimentRun.id!=failed_run['id'],
            )).all():
                queued.status='cancelled'
                queued.finished_at=datetime.now(timezone.utc)
            db.commit()
        finally:db.close()
        db=SessionLocal()
        try:self.assertEqual(run_one(db,'debugger-worker',EXPERIMENT_DIR,60),failed_run['id'])
        finally:db.close()
        original=self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{failed_run["id"]}').json()
        self.assertEqual(original['status'],'failed')
        self.assertIn('Only 2 usable rows remain',original['error'])
        original_error=original['error']
        original_logs=original['logs']
        history=original['failure_history']
        self.assertEqual(history['failure_type'],'insufficient_rows_after_drop')
        self.assertEqual(history['proposed_fix']['missing_value_strategy'],'mean_impute')
        self.assertEqual(history['proposed_fix']['cluster_count'],3)
        self.assertEqual(history['outcome'],'fix_available')
        self.assertTrue(any(item['specialist']=='Controller' and item['status']=='completed' for item in history['specialists']))
        self.assertTrue(any(item['specialist']=='Debugger' and item['completion'] for item in history['specialists']))

        retry_plan=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/runs/{failed_run["id"]}/what-if',
            json={'apply_suggested_fix':True,'reason':'Apply the Debugger recommendation.'},
            headers=headers,
        )
        self.assertEqual(retry_plan.status_code,200,retry_plan.text)
        self.assertEqual(retry_plan.json()['parent_run_id'],failed_run['id'])
        self.assertEqual(retry_plan.json()['dataset_snapshot']['fingerprint'],dataset['fingerprint'])
        self.assertEqual(retry_plan.json()['configuration'],history['proposed_fix'])
        retry_approval=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{retry_plan.json()["id"]}/decision',
            json={'action':'approve','reason':'Approve the proposed missing-value fix.'},
            headers=headers,
        )
        self.assertEqual(retry_approval.status_code,200,retry_approval.text)
        retry_run=retry_approval.json()['run']
        self.assertEqual(retry_run['status'],'queued')
        db=SessionLocal()
        try:self.assertEqual(run_one(db,'retry-worker',EXPERIMENT_DIR,60),retry_run['id'])
        finally:db.close()
        retry_detail=self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{retry_run["id"]}').json()
        self.assertEqual(retry_detail['status'],'succeeded')
        self.assertTrue(retry_detail['result']['metrics']['silhouette']['available'])
        self.assertEqual(retry_detail['approved_configuration']['missing_value_strategy'],'mean_impute')
        preserved=self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{failed_run["id"]}').json()
        self.assertEqual(preserved['status'],'failed')
        self.assertEqual(preserved['error'],original_error)
        self.assertEqual(preserved['logs'],original_logs)
        self.assertEqual(preserved['failure_history']['retry_plan_id'],retry_plan.json()['id'])
        self.assertEqual(preserved['failure_history']['retry_run_id'],retry_run['id'])
        self.assertEqual(preserved['failure_history']['outcome'],'retry_succeeded')

        repeated_proposal=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/propose',
            json={'question_id':question['id'],'dataset_mode':'csv_version','dataset_version_id':dataset['id']},
            headers=headers,
        ).json()
        repeated_configuration=dict(repeated_proposal['configuration'])
        repeated_configuration['missing_value_strategy']='drop_rows'
        repeated_plan=self.owner.patch(
            f'/api/workspaces/{workspace}/experiments/plans/{repeated_proposal["id"]}',
            json={'configuration':repeated_configuration,'reason':'Check the previously observed drop-row failure again.'},
            headers=headers,
        ).json()
        repeated_approval=self.owner.post(
            f'/api/workspaces/{workspace}/experiments/plans/{repeated_plan["id"]}/decision',
            json={'action':'approve','reason':'Approve a second reproducible failure.'},
            headers=headers,
        ).json()
        repeated_run=repeated_approval['run']
        db=SessionLocal()
        try:
            for queued in db.scalars(select(ExperimentRun).where(
                ExperimentRun.status=='queued',
                ExperimentRun.id!=repeated_run['id'],
            )).all():
                queued.status='cancelled'
                queued.finished_at=datetime.now(timezone.utc)
            db.commit()
        finally:db.close()
        db=SessionLocal()
        try:self.assertEqual(run_one(db,'repeat-failure-worker',EXPERIMENT_DIR,60),repeated_run['id'])
        finally:db.close()
        repeated_detail=self.owner.get(f'/api/workspaces/{workspace}/experiments/runs/{repeated_run["id"]}').json()
        self.assertEqual(repeated_detail['status'],'failed')
        self.assertTrue(any(
            item['failed_run_id']==failed_run['id']
            and item['outcome']=='retry_succeeded'
            for item in repeated_detail['failure_history']['earlier_fixes']
        ))

    def test_experiment_worker_enforces_wall_clock_limit(self):
        from app.experiment_execution import run_bounded_process
        started=time.monotonic()
        with self.assertRaisesRegex(TimeoutError,'runtime limit'):
            run_bounded_process(_sleeping_experiment_child,(3,),1)
        self.assertLess(time.monotonic()-started,8)

    def test_agent_review_citations_proposal_decisions_and_failure_states(self):
        self.assertEqual(self.signup(self.owner,'Agent Owner','agent-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'agent-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        headers={'X-CSRF-Token':self.csrf(self.owner)}
        workspace_id=self.owner.post('/api/workspaces',json={'name':'Agent review'},headers=headers).json()['id']
        question=self.owner.post(
            f'/api/workspaces/{workspace_id}/entities',
            json={'type':'question','title':'How does the response vary?','content':'Compare supported observations.'},
            headers=headers,
        ).json()
        sources=[]
        for index in range(3):
            paper=self.owner.post(
                f'/api/workspaces/{workspace_id}/entities',
                json={'type':'paper','title':f'Evidence paper {index+1}'},
                headers=headers,
            ).json()
            source_id=f'agent-source-{index+1}'
            excerpt_id=f'agent-excerpt-{index+1}'
            db=SessionLocal()
            try:
                db.add(Source(
                    id=source_id,
                    workspace_id=workspace_id,
                    entity_id=paper['id'],
                    kind='paper',
                    status='ready',
                ))
                db.add(SourcePassage(
                    id=excerpt_id,
                    source_id=source_id,
                    page_number=index+1,
                    ordinal=0,
                    text=f'Stored evidence text for source {index+1}.',
                ))
                db.commit()
            finally:
                db.close()
            sources.append((source_id,excerpt_id,paper['id']))
        db=SessionLocal()
        try:
            db.execute(delete(Edge).where(Edge.workspace_id==workspace_id))
            db.commit()
        finally:
            db.close()

        review_response=self.owner.post(f'/api/workspaces/{workspace_id}/agents/review',json={},headers=headers)
        self.assertEqual(review_response.status_code,200,review_response.text)
        review=review_response.json()['review']
        self.assertEqual(review['provider'],'demo')
        self.assertEqual(review['status'],'completed')
        summary=review['result']['summary']
        self.assertFalse(summary['insufficient_evidence'])
        cited={ref['excerpt_id'] for claim in summary['claims'] for ref in claim['source_references']}
        self.assertEqual(cited,{excerpt_id for _,excerpt_id,_ in sources})
        proposals=self.owner.get(f'/api/workspaces/{workspace_id}/proposals').json()
        self.assertEqual(len(proposals),3)
        self.assertEqual(self.owner.get(f'/api/workspaces/{workspace_id}/edges').json(),[])
        self.assertTrue(all(p['specialist']=='Organizer' and p['explanation'] and p['evidence_excerpt_ids'] for p in proposals))

        accepted=proposals[0]
        accepted_response=self.owner.post(
            f'/api/workspaces/{workspace_id}/proposals/{accepted["id"]}/decision',
            json={'action':'accept','reason':'The cited passage supports this source link.'},
            headers=headers,
        )
        self.assertEqual(accepted_response.status_code,200,accepted_response.text)
        self.assertEqual(accepted_response.json()['status'],'accepted')
        saved_edges=self.owner.get(f'/api/workspaces/{workspace_id}/edges').json()
        self.assertEqual(len(saved_edges),1)
        self.assertEqual(saved_edges[0]['source_id'],accepted['source_id'])
        self.assertEqual(saved_edges[0]['target_id'],accepted['target_id'])
        self.assertEqual(saved_edges[0]['relation'],accepted['relation'])

        edited=proposals[1]
        edit_response=self.owner.post(
            f'/api/workspaces/{workspace_id}/proposals/{edited["id"]}/decision',
            json={
                'action':'edit',
                'reason':'The relationship should emphasize general support.',
                'relation':'supports',
                'explanation':'The cited stored excerpt is relevant support for the question.',
            },
            headers=headers,
        )
        self.assertEqual(edit_response.status_code,200,edit_response.text)
        self.assertEqual(edit_response.json()['status'],'proposed')
        self.assertEqual(edit_response.json()['relation'],'supports')
        self.assertEqual(len(self.owner.get(f'/api/workspaces/{workspace_id}/edges').json()),1)

        dismissed=proposals[2]
        dismiss_response=self.owner.post(
            f'/api/workspaces/{workspace_id}/proposals/{dismissed["id"]}/decision',
            json={'action':'dismiss','reason':'The relationship is not sufficiently useful.'},
            headers=headers,
        )
        self.assertEqual(dismiss_response.status_code,200,dismiss_response.text)
        self.assertEqual(dismiss_response.json()['status'],'dismissed')
        self.assertEqual(self.owner.get(f'/api/workspaces/{workspace_id}/edges').json(),saved_edges)
        db=SessionLocal()
        try:
            decisions=db.scalars(select(ProposalDecision).where(ProposalDecision.workspace_id==workspace_id)).all()
            self.assertEqual({decision.action for decision in decisions},{'accept','edit','dismiss'})
            self.assertTrue(all(decision.specialist=='Researcher' and decision.reason and decision.created_at and decision.outcome for decision in decisions))
            self.assertEqual(len(db.scalars(select(EdgeProposal).where(EdgeProposal.workspace_id==workspace_id)).all()),3)
        finally:
            db.close()

        class InvalidCitationProvider(DemoProvider):
            def generate(self,task,payload,output_model):
                result=super().generate(task,payload,output_model)
                if task=='reader' and result.claims:
                    value=result.model_dump(mode='json')
                    value['claims'][0]['source_references'][0]['excerpt_id']='not-a-stored-excerpt'
                    return output_model.model_validate(value)
                return result

        with patch('app.main.get_provider',return_value=InvalidCitationProvider()):
            invalid=self.owner.post(f'/api/workspaces/{workspace_id}/agents/review',json={},headers=headers)
        self.assertEqual(invalid.status_code,422,invalid.text)
        self.assertIn('not-a-stored-excerpt',invalid.json()['detail'])

        with patch('app.main.get_provider',side_effect=ProviderConfigurationError('LIVE_PROVIDER_URL is not configured.')):
            failed=self.owner.post(f'/api/workspaces/{workspace_id}/agents/review',json={},headers=headers)
        self.assertEqual(failed.status_code,502,failed.text)
        self.assertIn('LIVE_PROVIDER_URL is not configured',failed.json()['detail'])
        statuses={item['status'] for item in self.owner.get(f'/api/workspaces/{workspace_id}/agents/reviews').json()}
        self.assertIn('invalid_output',statuses)
        self.assertIn('failed',statuses)
        exported=self.owner.get(f'/api/workspaces/{workspace_id}/export').json()
        self.assertIn('agent_reviews',exported)
        self.assertIn('edge_proposals',exported)
        self.assertEqual(len(exported['edge_proposals']),3)

        empty_workspace=self.owner.post('/api/workspaces',json={'name':'Insufficient evidence'},headers=headers).json()['id']
        empty_question=self.owner.post(
            f'/api/workspaces/{empty_workspace}/entities',
            json={'type':'question','title':'What can be concluded?'},
            headers=headers,
        )
        self.assertEqual(empty_question.status_code,200,empty_question.text)
        insufficient=self.owner.post(f'/api/workspaces/{empty_workspace}/agents/review',json={},headers=headers)
        self.assertEqual(insufficient.status_code,200,insufficient.text)
        self.assertTrue(insufficient.json()['review']['result']['summary']['insufficient_evidence'])
        self.assertIn('No ready source excerpts',insufficient.json()['review']['result']['summary']['insufficiency_reason'])


    def test_search_saved_views_and_activity_object_links(self):
        self.assertEqual(self.signup(self.owner,'Search Owner','search-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'search-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        headers={'X-CSRF-Token':self.csrf(self.owner)}
        workspace=self.owner.post('/api/workspaces',json={'name':'Search Study'},headers=headers).json()['id']
        question=self.owner.post(f'/api/workspaces/{workspace}/entities',json={'type':'question','title':'Microglia connectedness study'},headers=headers).json()
        topic=self.owner.post(f'/api/workspaces/{workspace}/entities',json={'type':'topic','title':'Neural inflammation'},headers=headers).json()
        reference=self.owner.post(f'/api/workspaces/{workspace}/sources',data={'source_type':'paper','title':'Immune cell network paper','notes':'An open research reference'},headers=headers)
        self.assertEqual(reference.status_code,200,reference.text)
        user_id=self.owner.get('/api/auth/session').json()['user']['id']
        db=SessionLocal()
        try:
            db.add(SourcePassage(source_id=reference.json()['id'],page_number=7,ordinal=0,text='Distinct microglia markers show a coordinated response.'))
            plan=ExperimentPlan(workspace_id=workspace,question_id=question['id'],revision=1,dataset_mode='demo',created_by=user_id,status='approved')
            db.add(plan);db.flush()
            run=ExperimentRun(workspace_id=workspace,plan_id=plan.id,approved_configuration={},dataset_snapshot={},status='queued')
            db.add(run);db.flush();run_id=run.id
            db.commit()
            from app.experiment_worker import claim_experiment_run
            self.assertEqual(claim_experiment_run(db,'phase08-test-worker',120),run_id)
        finally: db.close()
        exact=self.owner.get(f'/api/workspaces/{workspace}/search',params={'q':'coordinated response','page':1,'page_size':8})
        self.assertEqual(exact.status_code,200,exact.text)
        result=exact.json()['groups']['Excerpts'][0]
        self.assertEqual(result['page'],7)
        self.assertIn('coordinated response',result['snippet'])
        self.assertEqual(result['source_id'],reference.json()['id'])
        run_search=self.owner.get(f'/api/workspaces/{workspace}/search',params={'q':'Microglia','page':1,'page_size':8})
        self.assertEqual(run_search.status_code,200,run_search.text)
        self.assertEqual(run_search.json()['groups']['Runs'][0]['object_id'],run_id)
        saved=self.owner.post(f'/api/workspaces/{workspace}/graph-views',json={'name':'Neural topic','filters':{'node_types':['topic'],'focused_topic_id':topic['id']}},headers=headers)
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.owner.get(f'/api/workspaces/{workspace}/graph-views').json()[0]['filters']['focused_topic_id'],topic['id'])
        trace=next(item for item in self.owner.get(f'/api/workspaces/{workspace}/activity').json() if item['action']=='Experiment run running')
        self.assertEqual(trace['object_type'],'run')
        self.assertEqual(trace['object_id'],run_id)
        self.assertEqual(self.owner.patch(f'/api/workspaces/{workspace}/graph-views/{saved.json()["id"]}',json={'name':'Renamed'},headers=headers).json()['name'],'Renamed')
        self.assertEqual(self.owner.delete(f'/api/workspaces/{workspace}/graph-views/{saved.json()["id"]}',headers=headers).status_code,200)
        self.assertEqual(self.signup(self.viewer,'Search Stranger','search-stranger@example.org').status_code,201)
        self.assertEqual(self.viewer.post('/api/auth/signin',json={'email':'search-stranger@example.org','password':'ResearchPass!9'}).status_code,200)
        self.assertEqual(self.viewer.get(f'/api/workspaces/{workspace}/search',params={'q':'coordinated'}).status_code,404)

    def test_report_snapshots_preserve_selected_data_and_revoke_public_access(self):
        self.assertEqual(self.signup(self.owner,'Report Owner','report-owner@example.org').status_code,201)
        self.assertEqual(self.owner.post('/api/auth/signin',json={'email':'report-owner@example.org','password':'ResearchPass!9'}).status_code,200)
        headers={'X-CSRF-Token':self.csrf(self.owner)}
        workspace=self.owner.post('/api/workspaces',json={'name':'Snapshot Study'},headers=headers).json()['id']
        question=self.owner.post(
            f'/api/workspaces/{workspace}/entities',
            json={'type':'question','title':'Which features separate groups?'},
            headers=headers,
        ).json()
        note=self.owner.post(
            f'/api/workspaces/{workspace}/entities',
            json={'type':'note','title':'Research note','content':'Selected note text for the report.'},
            headers=headers,
        ).json()
        paper=self.owner.post(
            f'/api/workspaces/{workspace}/entities',
            json={'type':'paper','title':'Linked study'},
            headers=headers,
        ).json()
        relationship=self.owner.post(
            f'/api/workspaces/{workspace}/edges',
            json={'source_id':question['id'],'target_id':paper['id'],'relation':'supports'},
            headers=headers,
        )
        self.assertEqual(relationship.status_code,200,relationship.text)
        user_id=self.owner.get('/api/auth/session').json()['user']['id']
        configuration={
            'dataset_mode':'csv_version',
            'dataset_version_id':None,
            'feature_columns':['measure_a','measure_b'],
            'preprocessing':'standardize',
            'missing_value_strategy':'mean_impute',
            'method':'kmeans',
            'cluster_count':3,
            'random_seed':17,
            'evaluation_metrics':['silhouette'],
        }
        db=SessionLocal()
        try:
            source=Source(
                workspace_id=workspace,
                entity_id=paper['id'],
                kind='paper',
                status='ready',
                url='https://example.org/study',
                notes='Source-specific researcher note.',
                storage_path='private-upload-secret-path.csv',
                original_name='private-upload-secret.csv',
            )
            db.add(source);db.flush()
            version=DatasetVersion(
                workspace_id=workspace,
                source_id=source.id,
                version=1,
                fingerprint='a'*64,
                storage_path='private-upload-secret-path.csv',
                original_name='private-upload-secret.csv',
                columns=[{'name':'measure_a','type':'number'},{'name':'measure_b','type':'number'}],
                row_count=18,
            )
            db.add(version);db.flush()
            dataset_snapshot={
                'id':version.id,
                'mode':'csv_version',
                'dataset_version_id':version.id,
                'source_id':source.id,
                'title':'Linked study',
                'version':1,
                'fingerprint':version.fingerprint,
                'row_count':18,
                'columns':version.columns,
            }
            configuration['dataset_version_id']=version.id
            plan=ExperimentPlan(
                workspace_id=workspace,
                question_id=question['id'],
                revision=1,
                dataset_mode='csv_version',
                dataset_version_id=version.id,
                dataset_snapshot=dataset_snapshot,
                configuration=configuration,
                planner_summary='Saved clustering plan.',
                status='approved',
                created_by=user_id,
            )
            db.add(plan);db.flush()
            run=ExperimentRun(
                workspace_id=workspace,
                plan_id=plan.id,
                approved_configuration=configuration,
                dataset_snapshot=dataset_snapshot,
                status='succeeded',
                result={'metrics':{'silhouette':{'value':0.7123,'available':True,'reason':None}}},
                logs='private-run-log-secret',
                artifacts=[{'path':'private-artifact-path-secret.svg'}],
            )
            db.add(run)
            db.add(SourcePassage(source_id=source.id,page_number=4,ordinal=0,text='private-excerpt-secret'))
            db.flush()
            run_id=run.id
            plan_id=plan.id
            version_id=version.id
            db.commit()
        finally:
            db.close()

        options={
            'include_source_links':True,
            'include_notes':False,
            'include_relationships':True,
            'include_configurations':True,
            'include_metrics':True,
            'include_limitations':True,
        }
        invalid_options=self.owner.post(
            f'/api/workspaces/{workspace}/reports/snapshots/preview',
            json={**options,'include_logs':True},
            headers=headers,
        )
        self.assertEqual(invalid_options.status_code,422,invalid_options.text)
        preview=self.owner.post(
            f'/api/workspaces/{workspace}/reports/snapshots/preview',
            json=options,
            headers=headers,
        )
        self.assertEqual(preview.status_code,201,preview.text)
        markdown=preview.json()['markdown']
        self.assertIn('https://example.org/study',markdown)
        self.assertIn('accepted relationships',markdown.lower())
        self.assertIn('Which features separate groups?',markdown)
        self.assertIn(run_id,markdown)
        self.assertIn(plan_id,markdown)
        self.assertIn(version_id,markdown)
        self.assertIn('0.7123',markdown)
        self.assertIn('measure_a',markdown)
        self.assertNotIn('Selected note text',markdown)
        for secret in ('private-upload-secret','private-excerpt-secret','private-run-log-secret','private-artifact-path-secret'):
            self.assertNotIn(secret,markdown)
        downloaded=self.owner.get(
            f'/api/workspaces/{workspace}/reports/snapshots/{preview.json()["id"]}/download'
        )
        self.assertEqual(downloaded.status_code,200,downloaded.text)
        self.assertIn('text/markdown',downloaded.headers['content-type'])
        self.assertEqual(downloaded.text,markdown)

        selected_options={
            'include_source_links':False,
            'include_notes':True,
            'include_relationships':False,
            'include_configurations':False,
            'include_metrics':True,
            'include_limitations':False,
        }
        selected=self.owner.post(
            f'/api/workspaces/{workspace}/reports/snapshots/preview',
            json=selected_options,
            headers=headers,
        )
        self.assertEqual(selected.status_code,201,selected.text)
        selected_markdown=selected.json()['markdown']
        self.assertIn('Selected note text for the report.',selected_markdown)
        self.assertNotIn('https://example.org/study',selected_markdown)
        self.assertNotIn('Accepted relationships',selected_markdown)
        self.assertNotIn('Approved configuration',selected_markdown)
        self.assertIn(run_id,selected_markdown)
        self.assertIn(version_id,selected_markdown)
        self.assertIn('0.7123',selected_markdown)
        for secret in ('private-upload-secret','private-excerpt-secret','private-run-log-secret'):
            self.assertNotIn(secret,selected_markdown)

        self.assertEqual(self.signup(self.viewer,'Report Viewer','report-viewer@example.org').status_code,201)
        self.assertEqual(self.viewer.post('/api/auth/signin',json={'email':'report-viewer@example.org','password':'ResearchPass!9'}).status_code,200)
        invite=self.owner.post(
            f'/api/workspaces/{workspace}/members',
            json={'email':'report-viewer@example.org','role':'viewer'},
            headers=headers,
        )
        self.assertEqual(invite.status_code,201,invite.text)
        viewer_preview=self.viewer.post(
            f'/api/workspaces/{workspace}/reports/snapshots/preview',
            json=options,
            headers={'X-CSRF-Token':self.csrf(self.viewer)},
        )
        self.assertEqual(viewer_preview.status_code,201,viewer_preview.text)
        self.assertEqual(
            self.viewer.post(
                f'/api/workspaces/{workspace}/reports/snapshots/{viewer_preview.json()["id"]}/publish',
                headers={'X-CSRF-Token':self.csrf(self.viewer)},
            ).status_code,
            403,
        )
        self.assertEqual(self.viewer.get(f'/api/workspaces/{workspace}/reports/snapshots').status_code,403)

        publish=self.owner.post(
            f'/api/workspaces/{workspace}/reports/snapshots/{selected.json()["id"]}/publish',
            headers=headers,
        )
        self.assertEqual(publish.status_code,200,publish.text)
        token=publish.json()['token']
        self.assertGreaterEqual(len(token),40)
        self.assertNotIn('token_hash',publish.json())
        db=SessionLocal()
        try:
            saved=db.get(ReportSnapshot,selected.json()['id'])
            self.assertEqual(saved.state,'published')
            self.assertEqual(saved.token_hash,hashlib.sha256(token.encode()).hexdigest())
            self.assertNotEqual(saved.token_hash,token)
            immutable_markdown=saved.markdown
            saved_note=db.get(Entity,note['id'])
            saved_note.content='Changed after report publication.'
            db.commit()
        finally:
            db.close()

        anonymous=TestClient(app)
        try:
            public=anonymous.get(f'/api/shared/{token}')
            self.assertEqual(public.status_code,200,public.text)
            self.assertEqual(set(public.json()),{'title','markdown'})
            self.assertEqual(public.json()['markdown'],immutable_markdown)
            self.assertEqual(public.headers['cache-control'],'no-store')
            self.assertEqual(anonymous.get(f'/api/workspaces/{workspace}/entities').status_code,401)
            self.assertEqual(anonymous.get(f'/api/workspaces/{workspace}/export').status_code,401)
        finally:
            anonymous.close()
        revoked=self.owner.post(
            f'/api/workspaces/{workspace}/reports/snapshots/{selected.json()["id"]}/revoke',
            headers=headers,
        )
        self.assertEqual(revoked.status_code,200,revoked.text)
        self.assertEqual(revoked.json()['state'],'revoked')
        anonymous=TestClient(app)
        try:self.assertEqual(anonymous.get(f'/api/shared/{token}').status_code,404)
        finally:anonymous.close()


if __name__ == '__main__':
    unittest.main()
