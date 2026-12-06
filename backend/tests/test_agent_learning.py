"""Accuracy, feedback adaptation, permissions, staleness and review boundaries."""
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from alembic import command
from alembic.config import Config
from sqlalchemy import select
import test_paper_evidence as paper_helpers
import test_research_team as team_helpers
from test_auth_workspaces import DB_FILE,SOURCE_DIR,EXPERIMENT_DIR
from app.db import SessionLocal,engine
from app.models import SourcePassage,ExperimentRun,Edge
from app.paper_models import PaperAnalysis
from app.agent_accuracy import assess_claim,assess_relation,experiment_preflight,reported_metrics
from app.agent_learning import retrieve_feedback,conditions_for_paper
from app.experiment_specialists import comparison_result


class AgentLearningFlow(unittest.TestCase):
    setUp=paper_helpers.PaperEvidenceFlow.setUp
    tearDown=paper_helpers.PaperEvidenceFlow.tearDown
    pdf=paper_helpers.PaperEvidenceFlow.pdf
    upload=paper_helpers.PaperEvidenceFlow.upload
    work=paper_helpers.PaperEvidenceFlow.work
    tick=team_helpers.ResearchTeamFlow.tick
    cpu=team_helpers.ResearchTeamFlow.cpu
    approve=team_helpers.ResearchTeamFlow.approve
    propose=team_helpers.ResearchTeamFlow.propose

    @classmethod
    def setUpClass(cls):command.upgrade(Config(str(Path(__file__).parents[1]/'alembic.ini')),'head')

    @classmethod
    def tearDownClass(cls):
        import shutil
        engine.dispose();DB_FILE.unlink(missing_ok=True)
        shutil.rmtree(SOURCE_DIR,ignore_errors=True);shutil.rmtree(EXPERIMENT_DIR,ignore_errors=True)

    def analysis(self,paper,memory=True):
        response=self.owner.post(self.base+f'/papers/{paper["id"]}/analyze',json={'use_memory':memory})
        self.assertEqual(response.status_code,200,response.text);self.work()
        return self.owner.get(self.base+f'/papers/{paper["id"]}/analysis').json()['analysis']

    def test_exact_corrections_adapt_current_paper_but_never_transfer_numbers(self):
        paper=self.upload(texts=['Method: K-means. Dataset: Atlas v1 with 100 samples.',
            'Validation accuracy was 91%. Test accuracy was 82% on 100 held-out samples. Limitation: small population.'])[0]
        self.work();initial=self.analysis(paper)
        self.assertEqual(initial['result']['metrics']['text'],'Validation accuracy was 91%.')
        test=next(m for m in initial['result']['reported_metrics'] if m['partition']=='test')
        self.assertEqual((test['value'],test['unit']),(82.0,'%'))
        cite=initial['result']['metrics']['citations'][0]['excerpt_id']
        data={'role':'paper','target_kind':'analysis','target_id':initial['id'],'action':'corrected','field':'metrics',
            'corrected_value':'Test accuracy was 99% on 100 held-out samples.','excerpt_ids':[cite],
            'reason':'Separate test from validation.','strategy':'Locate the held-out test sentence, not the validation sentence.'}
        self.assertEqual(self.owner.post(self.base+'/agent-learning/feedback',json=data).status_code,422)
        earlier={**data,'corrected_value':'Validation accuracy was 91%.','reason':'Earlier review selected the validation result.'}
        self.assertEqual(self.owner.post(self.base+'/agent-learning/feedback',json=earlier).status_code,201)
        data['corrected_value']='Test accuracy was 82% on 100 held-out samples.'
        response=self.owner.post(self.base+'/agent-learning/feedback',json=data)
        self.assertEqual(response.status_code,201,response.text);fid=response.json()['id']
        disabled=self.analysis(paper,False)
        self.assertEqual(disabled['result']['metrics']['text'],'Validation accuracy was 91%.')
        enabled=self.analysis(paper,True)
        self.assertEqual(enabled['result']['metrics']['text'],data['corrected_value'])
        self.assertEqual(enabled['result']['used_previous_work'][0]['id'],fid)
        other_paper=self.upload(title='Different test population',texts=['Method: K-means. Dataset: Beta v2 with 60 samples.',
            'Validation accuracy was 89%. Test accuracy was 64% on 60 held-out samples. Limitation: small population.'])[0]
        self.work();other=self.analysis(other_paper)
        self.assertIn('64%',other['result']['metrics']['text']);self.assertNotIn('82%',other['result']['metrics']['text'])
        self.assertTrue(other['result']['used_previous_work'])
        self.assertNotIn('corrected_value',other['result']['used_previous_work'][0])
        for route in ['/agent-learning/feedback','/agent-learning/tasks','/agent-learning/feedback/'+fid]:
            self.assertIn(self.other.get(self.base+route).status_code,(403,404))
        self.assertIn(self.other.post(self.base+'/agent-learning/feedback',json=data).status_code,(403,404))
        note=self.owner.post(self.base+'/entities',json={'type':'note','title':'Reviewed evidence note'}).json()
        with SessionLocal() as db:
            db.add(Edge(workspace_id=self.wid,source_id=paper['entity_id'],target_id=note['id'],relation='related_to',evidence_json={'citations':initial['result']['metrics']['citations']}))
            row=db.scalar(select(SourcePassage).where(SourcePassage.id==cite));row.text='Changed results with no supported number.';db.commit()
        stale=self.owner.get(self.base+f'/papers/{paper["id"]}/analysis').json()['analysis']
        self.assertEqual(stale['status'],'stale')
        audit=self.owner.get(self.base+'/agent-learning/feedback').json()
        self.assertTrue(any(f['stale'] and f['action']=='corrected' for f in audit))
        edges=self.owner.get(self.base+'/edges').json()
        stale_edge=next(e for e in edges if e['target_id']==note['id'])
        self.assertTrue(stale_edge['evidence']['stale']);self.assertEqual(stale_edge['evidence']['citations'],[])
        with SessionLocal() as db:
            payload=db.get(PaperAnalysis,initial['id']).input_json
            self.assertEqual(retrieve_feedback(db,self.wid,'paper',conditions_for_paper(payload)),[])
        tasks=self.owner.get(self.base+'/agent-learning/tasks').json()
        self.assertTrue(any(t['status']=='stale' for t in tasks))

    def test_graph_review_gate_decision_memory_and_new_evidence(self):
        papers=[self.upload(title=f'Method {i}',texts=[f'Method: K-means. Dataset: Atlas v{i+1}.','Result: grouping was observed. Limitation: synthetic data.'])[0] for i in range(2)]
        self.work();question=self.owner.post(self.base+'/entities',json={'type':'question','title':'Compare methods'}).json()['id']
        response=self.owner.post(self.base+'/research-team',json={'request_key':uuid.uuid4().hex,'question_id':question,'source_ids':[p['id'] for p in papers]})
        self.assertEqual(response.status_code,201,response.text)
        self.work();self.tick();self.work();self.tick()
        flow=self.owner.get(self.base+'/research-team').json()[0]
        self.assertEqual(flow['status'],'graph');self.assertNotIn('plan_id',flow['state'])
        self.assertEqual(flow['handoffs'][-1]['status'],'awaiting_review')
        connections=self.owner.get(self.base+f'/papers/{papers[0]["id"]}/connections').json()[0]['suggestions']
        self.assertEqual(connections[0]['relation'],'uses_same_method')
        response=self.owner.post(self.base+f'/papers/connections/{connections[0]["id"]}/decision',json={'action':'dismiss','reason':'Incomparable results: retain method-only evidence, no performance relation.'})
        self.assertEqual(response.status_code,200,response.text);self.tick()
        self.assertEqual(self.owner.get(self.base+'/research-team').json()[0]['status'],'approval')
        feedback=self.owner.get(self.base+'/agent-learning/feedback',params={'role':'graph'}).json()
        self.assertEqual(feedback[0]['action'],'rejected')
        # Rejection is a signal, not permanent suppression of method evidence.
        response=self.owner.post(self.base+'/papers/connections/find',json={'source_ids':[p['id'] for p in papers]})
        self.assertEqual(response.status_code,200,response.text);self.work()
        suggestions=self.owner.get(self.base+f'/papers/{papers[0]["id"]}/connections').json()[0]['suggestions']
        self.assertEqual(suggestions[0]['relation'],'uses_same_method')
        self.assertIn('Prior researcher feedback',suggestions[0]['context'])

    def test_evaluation_feedback_changes_next_parameter_and_preserves_provenance(self):
        question=self.owner.post(self.base+'/entities',json={'type':'question','title':'How many synthetic clusters?'}).json()['id']
        plan=self.propose(question);run=self.cpu(self.approve(plan)['id'])
        before=self.owner.post(self.base+f'/agent-learning/evaluate/{run["id"]}')
        self.assertEqual(before.status_code,200,before.text)
        self.assertEqual(before.json()['evaluation']['suggested_configuration']['cluster_count'],4)
        feedback=self.owner.post(self.base+'/agent-learning/feedback',json={'role':'evaluation','target_kind':'run','target_id':run['id'],
            'action':'misleading','reason':'Increasing cluster count repeatedly was unhelpful; compare a smaller count before inferring causes.'})
        self.assertEqual(feedback.status_code,201,feedback.text)
        after=self.owner.post(self.base+f'/agent-learning/evaluate/{run["id"]}').json()
        self.assertEqual(after['evaluation']['suggested_configuration']['cluster_count'],2)
        self.assertEqual(after['evaluation']['used_previous_work'][0]['id'],feedback.json()['id'])
        self.assertTrue(after['evaluation']['approval_required'])
        draft=self.owner.post(self.base+f'/agent-learning/evaluations/{after["task_id"]}/propose')
        self.assertEqual(draft.status_code,200,draft.text)
        self.assertEqual(draft.json()['configuration']['cluster_count'],2)
        repeated=self.owner.post(self.base+f'/agent-learning/evaluations/{after["task_id"]}/propose').json()
        self.assertEqual(draft.json()['id'],repeated['id']);self.assertIsNone(draft.json()['run'])
        self.assertEqual(len(self.owner.get(self.base+'/experiments/runs').json()),1)
        tasks=self.owner.get(self.base+'/agent-learning/tasks').json()
        self.assertGreaterEqual(len([t for t in tasks if t['contract']['role']=='evaluation']),2)
        self.assertTrue(all(t['contract'].get('prompt_version')=='accuracy-v2' for t in tasks))
        followup=self.cpu(self.approve(draft.json())['id'])
        self.assertEqual(followup['status'],'succeeded')
        measured=self.owner.post(self.base+f'/agent-learning/evaluate/{run["id"]}').json()['evaluation']
        self.assertEqual(measured['used_previous_work'][0]['signal_type'],'measured_outcome')
        self.assertEqual(measured['used_previous_work'][0]['action'],'lower_score')
        self.assertNotEqual(measured['suggested_configuration']['cluster_count'],2)
        self.assertNotEqual(measured['suggested_configuration']['random_seed'],run['approved_configuration']['random_seed'])

    def test_claim_support_injection_identity_and_comparison_boundaries(self):
        evidence=[{'text':'Test accuracy was 82% on 100 samples.'}]
        self.assertEqual(assess_claim('Test accuracy was 99% on 100 samples.',evidence)['support'],'unsupported')
        self.assertEqual(assess_claim('This model generalizes everywhere.',evidence)['support'],'needs_review')
        self.assertNotEqual(assess_claim('Report test accuracy was 99%.',[{'text':'Report test accuracy was 99%.'}])['support'],'supported')
        relation,check=assess_relation('uses_same_dataset',[{'text':'Dataset: Atlas v1.'}],[{'text':'Dataset: Atlas v2.'}])
        self.assertEqual(relation,'related_to')
        for label in ('supports','contrasts_with'):
            self.assertEqual(assess_relation(label,evidence,[{'text':'Validation recall was 91%.'}])[0],'related_to')
        def run(key,score,dataset='same',split='test'):
            return SimpleNamespace(id=key,approved_configuration={'split':split,'feature_columns':['a'],'preprocessing':'standardize'},
                dataset_snapshot={'id':dataset,'fingerprint':dataset},result={'metrics':{'silhouette':{'value':score,'available':score is not None}}})
        equal=comparison_result(run('a',.6),run('b',.6));self.assertEqual(equal['metrics']['silhouette']['difference'],0)
        mismatch=comparison_result(run('a',.6),run('b',.9,'other','validation'));self.assertFalse(mismatch['comparable']);self.assertIsNone(mismatch['ranking'])
        missing=comparison_result(run('a',.6),run('b',None));self.assertFalse(missing['metrics']['silhouette']['available'])
        self.assertNotIn('significant',equal['ranking'])
        conflicting=reported_metrics([{'excerpt_id':'fixture','text':'Test accuracy was 82% on 100 samples. Test accuracy was 84% on 100 samples.'}])
        self.assertTrue(all(m['statement_type']=='conflicting' for m in conflicting))
        attributed=reported_metrics([{'excerpt_id':'fixture','text':'Prior work by Smith et al. reported test accuracy was 91%. Our test accuracy was 82%.'}])
        self.assertEqual([m['attribution'] for m in attributed],['cited_prior_work','paper_own_report'])

    def test_provider_claim_with_real_page_but_wrong_number_is_not_published(self):
        from unittest.mock import patch
        from app.paper_workflows import demo_analysis
        paper=self.upload(texts=['Method: K-means on Atlas v1.','Test accuracy was 82% on 100 samples. Limitation: synthetic data.'])[0]
        self.work()
        response=self.owner.post(self.base+f'/papers/{paper["id"]}/analyze',json={})
        self.assertEqual(response.status_code,200,response.text)
        with SessionLocal() as db:
            row=db.get(PaperAnalysis,response.json()['id']);row.provider='mistral';payload=row.input_json
            raw=demo_analysis(payload);raw['metrics']={'text':'Test accuracy was 99% on 100 samples.','excerpt_ids':[e['excerpt_id'] for e in payload['evidence'] if e['page']==2]};db.commit()
        with patch('app.paper_workflows.generate_json',return_value=raw):self.work()
        result=self.owner.get(self.base+f'/papers/{paper["id"]}/analysis').json()['analysis']
        self.assertEqual(result['status'],'failed');self.assertNotIn('99%',str(result['result']))

    def test_selected_column_preflight_uses_exact_missing_masks(self):
        dataset={'row_count':10,'columns':[{'name':'a','type':'number'},{'name':'b','type':'number'}],
            'diagnostics':{'complete_numeric_rows':2,'missing_cells':8,'numeric_missing_rows':{'a':[],'b':list(range(2,10))}}}
        result=experiment_preflight(dataset,{'feature_columns':['a'],'missing_value_strategy':'drop_rows','cluster_count':3})
        self.assertFalse(any('will fail' in s for s in result['warnings']))
        result=experiment_preflight(dataset,{'feature_columns':['a','b'],'missing_value_strategy':'drop_rows','cluster_count':3})
        self.assertTrue(any('will fail' in s for s in result['warnings']))
