"""Chat acceptance via authenticated API, real PDF ingestion and migrated persisted data."""
import json
import os
import threading
import time
import unittest
import uuid
from datetime import timedelta
from unittest.mock import patch

# Reuse the suite's isolated database/bootstrap, not the developer's database or secrets.
from test_auth_workspaces import DB_FILE, SOURCE_DIR, EXPERIMENT_DIR
from pathlib import Path
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, delete
from app.db import SessionLocal, engine
from app.main import app
from app.models import Job, Source, SourcePassage, now
from app.chat_models import ChatMessage, Conversation
from app.research_chat import run_generation, generate_answer, assemble_context
from app.worker import execute


class ResearchChatFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        command.upgrade(Config(str(Path(__file__).parents[1] / 'alembic.ini')), 'head')

    @classmethod
    def tearDownClass(cls):
        import shutil
        engine.dispose(); DB_FILE.unlink(missing_ok=True)
        shutil.rmtree(SOURCE_DIR, ignore_errors=True); shutil.rmtree(EXPERIMENT_DIR, ignore_errors=True)

    def setUp(self):
        self.env = patch.dict(os.environ, {'AI_PROVIDER': 'demo'})
        self.env.start()
        self.owner, self.other = TestClient(app), TestClient(app)
        emails = []
        for client in (self.owner, self.other):
            email = uuid.uuid4().hex + '@example.org'; emails.append(email)
            self.assertEqual(client.post('/api/auth/signup', json={'name':'Chat researcher','email':email,
                'password':'ResearchPass!9','confirm_password':'ResearchPass!9'}).status_code, 201)
            login = client.post('/api/auth/signin', json={'email':email,'password':'ResearchPass!9'})
            client.headers['X-CSRF-Token'] = login.json()['csrf_token']
        self.wid = self.owner.post('/api/workspaces', json={'name':'Research chat acceptance'}).json()['id']
        self.owner.post(f'/api/workspaces/{self.wid}/members', json={'email':emails[1],'role':'viewer'})
        self.base = f'/api/workspaces/{self.wid}/chat'
        self.sync = patch('app.research_chat.start', lambda m: run_generation(m.id, m.generation_token))
        self.sync.start()

    def tearDown(self):
        self.sync.stop(); self.env.stop(); self.owner.close(); self.other.close()

    def create(self, **kw):
        response = self.owner.post(self.base + '/conversations', json=kw)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def send(self, c, content, **kw):
        value = {'content':content, 'request_key':uuid.uuid4().hex, 'scope':c['scope'],
                 'source_ids':c['source_ids'], 'use_memory':c['use_memory'], **kw}
        response = self.owner.post(self.base+f'/conversations/{c["id"]}/messages', json=value)
        self.assertEqual(response.status_code, 200, response.text)
        detail = self.owner.get(self.base+f'/conversations/{c["id"]}').json()
        return detail, value

    def paper(self, title, text):
        import pymupdf
        document = pymupdf.open(); document.new_page().insert_text((72,72), 'Background')
        document.new_page().insert_text((72,72), text)
        data = document.tobytes(); document.close()
        response = self.owner.post(f'/api/workspaces/{self.wid}/sources', data={'source_type':'pdf','title':title},
                                   files={'upload':('paper.pdf', data, 'application/pdf')})
        self.assertEqual(response.status_code, 200, response.text)
        source = response.json()
        with SessionLocal() as db:
            job = next(j for j in db.scalars(select(Job).where(Job.workspace_id == self.wid)) if j.payload.get('source_id') == source['id'])
            execute(job, db)
        return source

    def test_ingested_citations_followup_history_branch_and_private_isolation(self):
        paper = self.paper('Method Alpha', 'Alpha uses a paired permutation method. Accuracy is 42 percent.')
        second = self.paper('Method Beta', 'Beta uses randomized trials. Accuracy is 57 percent.')
        c = self.create(scope='selected', source_ids=[paper['id'], second['id']])
        detail, sent = self.send(c, 'Compare the methods and accuracy.')
        reply = detail['messages'][-1]
        self.assertEqual(reply['status'], 'complete', reply)
        self.assertEqual({x['source_id'] for x in reply['citations']}, {paper['id'],second['id']})
        for citation in reply['citations']:
            excerpt = self.owner.get(self.base+'/excerpts/'+citation['excerpt_id']).json()
            self.assertEqual(excerpt['title'], citation['title']); self.assertEqual(excerpt['text'][:2800], citation['text'])
        self.assertTrue(any(x['page']==2 for x in reply['citations']))
        again = self.owner.post(self.base+f'/conversations/{c["id"]}/messages',json=sent)
        self.assertEqual(again.status_code,200)
        self.assertEqual(len(self.owner.get(self.base+f'/conversations/{c["id"]}').json()['messages']),2)
        captured=[]
        def answer(payload):
            captured.append(payload); return generate_answer(payload)
        with patch('app.research_chat.generate_answer', side_effect=answer):
            followup,_ = self.send(c, 'Explain its method more simply')
        self.assertEqual(captured[0]['selected_source_ids'], c['source_ids'])
        self.assertIn('Compare the methods', captured[0]['recent_turns'][0]['content'])
        branch = self.owner.post(self.base+f'/conversations/{c["id"]}/branch',json={'message_id':detail['messages'][0]['id'],'content':'Explain only Alpha'})
        self.assertEqual(branch.status_code,201,branch.text); self.assertEqual(branch.json()['parent_id'],c['id'])
        self.assertEqual(len(self.owner.get(self.base+f'/conversations/{c["id"]}').json()['messages']),4)
        self.assertEqual(self.other.get(self.base+'/conversations').json(),[])
        for suffix in ('', '/messages/'+reply['id']+'/retry'):
            r = self.other.get(self.base+f'/conversations/{c["id"]}') if not suffix else self.other.post(self.base+f'/conversations/{c["id"]}'+suffix)
            self.assertEqual(r.status_code,404)
        foreign = self.other.post('/api/workspaces',json={'name':'Other'}).json()['id']
        self.assertEqual(self.other.get(f'/api/workspaces/{foreign}/chat/excerpts/'+reply['citations'][0]['excerpt_id']).status_code,404)
        self.assertEqual(self.other.post(f'/api/workspaces/{foreign}/chat/conversations',json={'scope':'selected','source_ids':[paper['id']]}).status_code,404)
        # Reopening through a new login/session retains the persisted conversation.
        session = self.owner.get('/api/auth/session').json()
        self.owner.post('/api/auth/signout')
        self.owner.post('/api/auth/signin',json={'email':session['user']['email'],'password':'ResearchPass!9'})
        self.assertEqual(self.owner.get(self.base+f'/conversations/{c["id"]}').status_code,200)

    def test_older_context_summary_retrieval_memory_disable_and_delete(self):
        c=self.create()
        first,_=self.send(c,'Early detail: the experiment codename is heliotrope.')
        for i in range(9): self.send(c,f'Unrelated recent question {i}')
        captured=[]
        def answer(payload): captured.append(payload); return generate_answer(payload)
        with patch('app.research_chat.generate_answer',side_effect=answer): self.send(c,'What was the heliotrope codename?')
        self.assertTrue(captured[0]['older_summary'])
        self.assertTrue(any('heliotrope' in m['content'] for m in captured[0]['relevant_earlier_turns']))
        m=self.owner.post(self.base+'/memories',json={'content':'Prefer short explanations with examples.'}).json()
        self.assertEqual(self.other.get(self.base+'/memories').json(),[])
        self.assertEqual(self.other.delete(self.base+'/memories/'+m['id']).status_code,404)
        new=self.create(); d,_=self.send(new,'Hello'); self.assertIn('Prefer short',d['messages'][-1]['content'])
        disabled=self.create(use_memory=False); d,_=self.send(disabled,'Hello'); self.assertNotIn('Prefer short',d['messages'][-1]['content'])
        self.owner.patch(self.base+'/memories/'+m['id'],json={'content':m['content'],'enabled':False})
        d,_=self.send(self.create(),'Hello'); self.assertNotIn('Prefer short',d['messages'][-1]['content'])
        self.owner.delete(self.base+'/memories/'+m['id'])
        self.assertEqual(self.owner.get(self.base+'/memories').json(),[])
        self.assertEqual(self.owner.delete(self.base+f'/conversations/{c["id"]}').status_code,204)
        with SessionLocal() as db:
            self.assertIsNone(db.get(Conversation,c['id']))
            self.assertEqual(list(db.scalars(select(ChatMessage).where(ChatMessage.conversation_id==c['id']))),[])

    def test_stop_retry_provider_failure_restart_recovery_and_invalid_citation(self):
        c=self.create()
        with patch('app.research_chat.start'):
            detail,sent=self.send(c,'Question saved exactly once')
        m=detail['messages'][-1]
        self.assertEqual(m['status'],'generating')
        stopped=self.owner.post(self.base+f'/conversations/{c["id"]}/messages/{m["id"]}/stop')
        self.assertEqual(stopped.json()['status'],'stopped')
        run_generation(m['id'], 'outdated-generation-token')
        with patch('app.research_chat.generate_answer',side_effect=ValueError('Provider unavailable. Retry later.')):
            self.owner.post(self.base+f'/conversations/{c["id"]}/messages/{m["id"]}/retry')
        detail=self.owner.get(self.base+f'/conversations/{c["id"]}').json()
        self.assertEqual(detail['messages'][-1]['status'],'failed'); self.assertEqual(len(detail['messages']),2)
        self.owner.post(self.base+f'/conversations/{c["id"]}/messages/{m["id"]}/retry')
        self.assertEqual(self.owner.get(self.base+f'/conversations/{c["id"]}').json()['messages'][-1]['status'],'complete')
        with patch('app.research_chat.start'):
            detail,_=self.send(c,'Interrupted by restart')
        m=detail['messages'][-1]
        with SessionLocal() as db:
            row=db.get(ChatMessage,m['id']);row.updated_at=now()-timedelta(seconds=110);db.commit()
        self.assertEqual(self.owner.get(self.base+f'/conversations/{c["id"]}').json()['messages'][-1]['status'],'failed')
        with patch('app.research_chat.generate_answer',return_value=('Fabricated claim [00000000-0000-0000-0000-000000000000]',[], 'mistral')):
            self.owner.post(self.base+f'/conversations/{c["id"]}/messages/{m["id"]}/retry')
        self.assertEqual(self.owner.get(self.base+f'/conversations/{c["id"]}').json()['messages'][-1]['status'],'failed')
        self.owner.patch(self.base+f'/conversations/{c["id"]}',json={**c,'title':'Renamed research','archived':True})
        self.assertEqual(self.owner.get(self.base+'/conversations?q=Renamed&archived=true').json()[0]['title'],'Renamed research')

    def test_late_provider_result_cannot_overwrite_stop_or_deleted_conversation(self):
        c=self.create()
        with patch('app.research_chat.start'):
            detail,_=self.send(c,'Stop race')
        m=detail['messages'][-1]
        with SessionLocal() as db: token=db.get(ChatMessage,m['id']).generation_token
        entered,release=threading.Event(),threading.Event()
        def delayed(payload): entered.set();release.wait(10);return ('Late response',[], 'demo')
        with patch('app.research_chat.generate_answer',side_effect=delayed):
            thread=threading.Thread(target=run_generation,args=(m['id'],token));thread.start()
            self.assertTrue(entered.wait(5))
            self.owner.post(self.base+f'/conversations/{c["id"]}/messages/{m["id"]}/stop')
            release.set();thread.join(10)
        self.assertFalse(thread.is_alive())
        result=self.owner.get(self.base+f'/conversations/{c["id"]}').json()['messages'][-1]
        self.assertEqual(result['status'],'stopped'); self.assertEqual(result['content'],'')
        c2=self.create()
        with patch('app.research_chat.start'):
            detail,_=self.send(c2,'Delete during generation')
        m2=detail['messages'][-1]
        with SessionLocal() as db: token2=db.get(ChatMessage,m2['id']).generation_token
        entered.clear();release.clear()
        with patch('app.research_chat.generate_answer',side_effect=delayed):
            thread=threading.Thread(target=run_generation,args=(m2['id'],token2));thread.start()
            self.assertTrue(entered.wait(5))
            self.assertEqual(self.owner.delete(self.base+f'/conversations/{c2["id"]}').status_code,204)
            release.set();thread.join(10)
        self.assertFalse(thread.is_alive())
        with SessionLocal() as db:self.assertIsNone(db.get(ChatMessage,m2['id']))

    def test_mistral_adapter_sends_server_secret_only_and_sanitizes_errors(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return json.dumps({'choices':[{'message':{'content':json.dumps({'answer':'General knowledge answer','citation_ids':[]})}}]}).encode()
        with patch.dict(os.environ,{'AI_PROVIDER':'mistral','AI_MODEL':'mistral-small-2603','AI_API_KEY':'test-server-secret'}):
            with patch('app.mistral.urlopen',return_value=Response()) as mock:
                answer,ids,provider=generate_answer({'question':'Hello','scope':'general'})
                request=mock.call_args.args[0]
                self.assertEqual(request.full_url,'https://api.mistral.ai/v1/chat/completions')
                self.assertEqual(request.get_header('Authorization'),'Bearer test-server-secret')
                self.assertNotIn('test-server-secret',request.data.decode())
                self.assertEqual(json.loads(request.data)['model'],'mistral-small-2603')
            with patch('app.mistral.urlopen',side_effect=RuntimeError('test-server-secret')):
                with self.assertRaises(ValueError) as error:generate_answer({'scope':'general'})
                self.assertNotIn('test-server-secret',str(error.exception))

    def test_deleted_source_is_excluded_from_earlier_context_and_citations(self):
        paper=self.paper('Private method','The confidential codename is violet quasar.')
        c=self.create(scope='workspace')
        detail,_=self.send(c,'Explain the method')
        citation=detail['messages'][-1]['citations'][0]
        # Remove the source through the graph's normal authorized deletion route.
        removed=self.owner.delete(f'/api/workspaces/{self.wid}/entities/{paper["entity_id"]}')
        self.assertEqual(removed.status_code,204,removed.text)
        self.assertEqual(self.owner.get(self.base+'/excerpts/'+citation['excerpt_id']).status_code,404)
        reopened=self.owner.get(self.base+f'/conversations/{c["id"]}').json()
        self.assertEqual(reopened['messages'][-1]['content'],'Source no longer available.')
        captured=[]
        def answer(payload):captured.append(payload);return generate_answer(payload)
        with patch('app.research_chat.generate_answer',side_effect=answer):self.send(c,'Tell me more')
        self.assertNotIn('violet quasar',json.dumps(captured[0]))


if __name__=='__main__': unittest.main()
