"""Paper-to-graph acceptance using migrated persistence and authenticated normal routes."""
import os
import uuid
import unittest
from pathlib import Path
from unittest.mock import patch
from test_auth_workspaces import DB_FILE, SOURCE_DIR, EXPERIMENT_DIR
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.db import engine, SessionLocal
from app.main import app
from app.models import Source, SourcePassage, Entity, Edge, Job
from app.paper_models import PaperAnalysis, PaperPoint, PaperConnectionRun
from app.paper_workflows import demo_analysis
from app.worker import execute


class PaperEvidenceFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):command.upgrade(Config(str(Path(__file__).parents[1]/'alembic.ini')),'head')

    @classmethod
    def tearDownClass(cls):
        import shutil
        engine.dispose();DB_FILE.unlink(missing_ok=True)
        shutil.rmtree(SOURCE_DIR,ignore_errors=True);shutil.rmtree(EXPERIMENT_DIR,ignore_errors=True)

    def setUp(self):
        self.env=patch.dict(os.environ,{'AI_PROVIDER':'demo'});self.env.start()
        self.owner=TestClient(app);self.other=TestClient(app)
        self.emails=[]
        for client in (self.owner,self.other):
            email=uuid.uuid4().hex+'@example.org';self.emails.append(email)
            signup=client.post('/api/auth/signup',json={'name':'Paper researcher','email':email,'password':'ResearchPass!9','confirm_password':'ResearchPass!9'})
            self.assertEqual(signup.status_code,201)
            login=client.post('/api/auth/signin',json={'email':email,'password':'ResearchPass!9'})
            client.headers['X-CSRF-Token']=login.json()['csrf_token']
        self.wid=self.owner.post('/api/workspaces',json={'name':'Paper evidence acceptance'}).json()['id']
        self.base=f'/api/workspaces/{self.wid}'

    def tearDown(self):self.owner.close();self.other.close();self.env.stop()

    def pdf(self,texts):
        import pymupdf
        doc=pymupdf.open()
        for text in texts:doc.new_page().insert_text((72,72),text)
        data=doc.tobytes();doc.close();return data

    def upload(self,title='Paper Alpha',texts=None,doi=''):
        data=self.pdf(texts or ['Objective: investigate group separation.','Method: uses paired permutations on a dataset of 120 samples.\nResult: accuracy is 42 percent. Limitation: a small sample.'])
        result=self.owner.post(self.base+'/sources',data={'source_type':'pdf','title':title,'doi':doi},files={'upload':('paper.pdf',data,'application/pdf')})
        self.assertEqual(result.status_code,200,result.text)
        return result.json(),data

    def work(self,kind=None):
        with SessionLocal() as db:
            jobs=list(db.scalars(select(Job).where(Job.workspace_id==self.wid,Job.status=='queued').order_by(Job.created_at)))
            for job in jobs:
                if kind and job.kind!=kind:continue
                try:execute(job,db)
                except ValueError as exc:
                    db.rollback();job=db.get(Job,job.id);job.status='failed';job.error=str(exc)
                    source=db.get(Source,job.payload['source_id']);source.status='failed';source.error=str(exc);db.commit()

    def analyze(self,paper,ids=None):
        response=self.owner.post(self.base+f'/papers/{paper["id"]}/analyze',json={'excerpt_ids':ids or []})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def latest(self,paper):return self.owner.get(self.base+f'/papers/{paper["id"]}/analysis').json()['analysis']

    def test_upload_deduplication_analysis_exact_pages_selected_points_and_persistence(self):
        paper,data=self.upload();self.work()
        duplicate=self.owner.post(self.base+'/sources',data={'source_type':'pdf','title':'Duplicate name'},files={'upload':('copy.pdf',data,'application/pdf')})
        self.assertTrue(duplicate.json()['duplicate']);self.assertEqual(duplicate.json()['id'],paper['id'])
        before=self.owner.get(self.base+'/entities').json();self.assertEqual(len(before),1)
        first=self.analyze(paper);again=self.analyze(paper)
        self.assertEqual(first['id'],again['id']);self.assertEqual(first['status'],'pending')
        with SessionLocal() as db:
            jobs=[j for j in db.scalars(select(Job).where(Job.workspace_id==self.wid,Job.kind=='paper_analysis'))]
            self.assertEqual(len(jobs),1)
        self.work();analysis=self.latest(paper)
        self.assertEqual(analysis['status'],'completed',analysis)
        self.assertEqual(analysis['mode'],'full_text');self.assertEqual(analysis['provider'],'demo')
        self.assertEqual(self.analyze(paper)['id'],first['id'])
        self.assertEqual(len(self.owner.get(self.base+'/entities').json()),1)
        point=next(p for p in analysis['key_points'] if any(c['page']==2 for c in p['citations']))
        for citation in point['citations']:
            excerpt=self.owner.get(self.base+'/chat/excerpts/'+citation['excerpt_id']).json()
            self.assertEqual(excerpt['source_id'],paper['id']);self.assertEqual(excerpt['page'],2)
            self.assertEqual(excerpt['text'],citation['text'])
        save=self.owner.post(self.base+f'/papers/analyses/{analysis["id"]}/points/{point["id"]}/save')
        self.assertEqual(save.status_code,200,save.text)
        again=self.owner.post(self.base+f'/papers/analyses/{analysis["id"]}/points/{point["id"]}/save')
        self.assertTrue(again.json()['already_saved']);self.assertEqual(again.json()['node_id'],save.json()['node_id'])
        node=next(n for n in self.owner.get(self.base+'/entities').json() if n['id']==save.json()['node_id'])
        self.assertEqual(node['metadata']['paper_point_id'],point['id'])
        edges=self.owner.get(self.base+'/edges').json();self.assertEqual(len(edges),1)
        self.assertEqual(edges[0]['target_id'],paper['entity_id']);self.assertTrue(edges[0]['evidence']['citations'])
        edit=self.owner.patch(self.base+'/entities/'+node['id'],json={'title':'Edited key point','content':'Researcher refinement'})
        self.assertEqual(edit.status_code,200)
        self.assertEqual(self.latest(paper)['id'],analysis['id'])

    def test_crossref_metadata_only_abstract_and_scanned_pdf_replacement(self):
        metadata={'doi':'10.1234/example','title':'Crossref title','authors':'A. Author','year':'2025','venue':'Test venue',
                  'url':'https://doi.org/10.1234/example','abstract':'','metadata_origin':'crossref','availability':'metadata_only','full_text_available':False}
        with patch('app.paper_api.lookup_doi',return_value=metadata):
            lookup=self.owner.get(self.base+'/papers/lookup',params={'identifier':'10.1234/example'})
            self.assertEqual(lookup.json()['title'],'Crossref title');self.assertFalse(lookup.json()['full_text_available'])
            paper=self.owner.post(self.base+'/papers',json={'mode':'reference','doi':'10.1234/example'}).json()
        self.assertEqual(paper['text_availability'],'metadata_only')
        blocked=self.owner.post(self.base+f'/papers/{paper["id"]}/analyze',json={})
        self.assertEqual(blocked.status_code,422)
        duplicate=self.owner.post(self.base+'/papers',json={'mode':'manual','title':'Same DOI','doi':'HTTPS://DOI.ORG/10.1234/EXAMPLE'}).json()
        self.assertTrue(duplicate['duplicate']);self.assertEqual(duplicate['id'],paper['id'])
        abstract=self.owner.post(self.base+f'/papers/{paper["id"]}/abstract',json={'text':'Objective: evaluate a method. Result: accuracy 42 percent. Limitation: small dataset.'})
        self.assertEqual(abstract.status_code,200,abstract.text)
        self.analyze(paper);self.work();analysis=self.latest(paper)
        self.assertEqual(analysis['mode'],'abstract');self.assertIsNone(analysis['result']['summary']['citations'][0]['page'])
        self.assertEqual(analysis['result']['summary']['citations'][0]['section'],'Abstract')
        scan,_=self.upload('Scanned paper',['']);self.work()
        source=self.owner.get(self.base+'/sources/'+scan['id']).json();self.assertEqual(source['status'],'failed')
        self.assertIn('No text',source['error'])
        replacement=self.owner.post(self.base+f'/papers/{scan["id"]}/pdf',files={'upload':('readable.pdf',self.pdf(['Readable replacement method and results.']),'application/pdf')})
        self.assertEqual(replacement.status_code,200,replacement.text);self.work()
        source=self.owner.get(self.base+'/sources/'+scan['id']).json()
        self.assertEqual(source['status'],'ready');self.assertEqual(source['entity_id'],scan['entity_id']);self.assertEqual(source['ingestion_progress'],100)

    def test_analysis_provider_failure_citation_rejection_retry_and_workspace_isolation(self):
        a,_=self.upload();b,_=self.upload('Foreign evidence',['Foreign evidence not in the selected paper.']);self.work()
        with SessionLocal() as db:foreign=db.scalar(select(SourcePassage).where(SourcePassage.source_id==b['id'])).id
        self.assertEqual(self.owner.post(self.base+f'/papers/{a["id"]}/analyze',json={'excerpt_ids':[foreign]}).status_code,404)
        with patch.dict(os.environ,{'AI_PROVIDER':'mistral'}):row=self.analyze(a)
        def malicious(system,payload,schema):
            result=demo_analysis(payload);result['summary']['excerpt_ids']=[foreign];return result
        with patch('app.paper_workflows.generate_json',side_effect=malicious):self.work('paper_analysis')
        failed=self.latest(a);self.assertEqual(failed['status'],'failed');self.assertIn('outside',failed['error'])
        with patch.dict(os.environ,{'AI_PROVIDER':'mistral'}):self.analyze(a)
        with patch('app.paper_workflows.generate_json',side_effect=ValueError('Mistral returned HTTP 402. Check credits.')):self.work('paper_analysis')
        self.assertIn('402',self.latest(a)['error'])
        self.analyze(a);self.work();self.assertEqual(self.latest(a)['status'],'completed')
        self.assertEqual(self.other.get(self.base+f'/papers/{a["id"]}/analysis').status_code,404)
        other_wid=self.other.post('/api/workspaces',json={'name':'Other private workspace'}).json()['id']
        self.assertEqual(self.other.post(f'/api/workspaces/{other_wid}/papers/{a["id"]}/analyze',json={}).status_code,404)
        self.owner.post(self.base+'/members',json={'email':self.emails[1],'role':'viewer'})
        self.assertEqual(self.other.get(self.base+f'/papers/{a["id"]}/analysis').status_code,200)
        self.assertEqual(self.other.post(self.base+f'/papers/{a["id"]}/analyze',json={}).status_code,403)

    def test_connection_review_persists_evidence_and_never_adds_unreviewed_edges(self):
        papers=[self.upload('Paper '+str(i),[f'Paper {i}: method uses a dataset; result {i+40} percent.'])[0] for i in range(3)];self.work()
        ids=[p['id'] for p in papers]
        response=self.owner.post(self.base+'/papers/connections/find',json={'source_ids':ids});self.assertEqual(response.status_code,200,response.text)
        duplicate=self.owner.post(self.base+'/papers/connections/find',json={'source_ids':ids});self.assertEqual(response.json()['id'],duplicate.json()['id'])
        self.work('paper_connections')
        runs=self.owner.get(self.base+f'/papers/{ids[0]}/connections').json()
        self.assertEqual(runs[0]['status'],'completed',runs)
        proposals=runs[0]['suggestions'];self.assertGreaterEqual(len(proposals),2)
        self.assertEqual(self.owner.get(self.base+'/edges').json(),[])
        first,second=proposals[:2]
        edited=self.owner.post(self.base+f'/papers/connections/{first["id"]}/decision',json={'action':'edit','relation':'uses_same_method','explanation':'Researcher checked the methods in both excerpts.','reason':'Reviewed both methods'})
        self.assertEqual(edited.status_code,200);self.assertEqual(self.owner.get(self.base+'/edges').json(),[])
        accepted=self.owner.post(self.base+f'/papers/connections/{first["id"]}/decision',json={'action':'accept','reason':'Confirmed the evidence'})
        self.assertEqual(accepted.status_code,200,accepted.text)
        again=self.owner.post(self.base+f'/papers/connections/{first["id"]}/decision',json={'action':'accept','reason':'Repeated click'})
        self.assertEqual(again.json()['edge_id'],accepted.json()['edge_id'])
        dismissed=self.owner.post(self.base+f'/papers/connections/{second["id"]}/decision',json={'action':'dismiss','reason':'Insufficient comparable context'})
        self.assertEqual(dismissed.json()['status'],'dismissed')
        edges=self.owner.get(self.base+'/edges').json();self.assertEqual(len(edges),1)
        self.assertEqual(edges[0]['relation'],'uses_same_method');self.assertEqual(len(edges[0]['evidence']['citations']),2)
        reopened=self.owner.get(self.base+f'/papers/{ids[0]}/connections').json()
        states={p['id']:p['status'] for p in reopened[0]['suggestions']}
        self.assertEqual(states[first['id']],'accepted');self.assertEqual(states[second['id']],'dismissed')


if __name__=='__main__':unittest.main()
