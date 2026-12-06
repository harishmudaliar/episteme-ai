"""Real API, migrated database, ingestion worker and bounded CPU execution."""
import uuid
import unittest
from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy import select
import test_paper_evidence as paper_helpers
from test_auth_workspaces import DB_FILE, SOURCE_DIR, EXPERIMENT_DIR
from app.db import SessionLocal, engine
from app.models import ExperimentRun, ExperimentPlan, Job, SourcePassage
from app.paper_models import PaperAnalysis
from app.team_api import advance_pending
from app.experiment_worker import claim_experiment_run, execute_claimed_run


class ResearchTeamFlow(unittest.TestCase):
    setUp = paper_helpers.PaperEvidenceFlow.setUp
    tearDown = paper_helpers.PaperEvidenceFlow.tearDown
    pdf = paper_helpers.PaperEvidenceFlow.pdf
    upload = paper_helpers.PaperEvidenceFlow.upload
    work = paper_helpers.PaperEvidenceFlow.work

    @classmethod
    def setUpClass(cls): command.upgrade(Config(str(Path(__file__).parents[1] / 'alembic.ini')), 'head')

    @classmethod
    def tearDownClass(cls):
        import shutil
        engine.dispose(); DB_FILE.unlink(missing_ok=True)
        shutil.rmtree(SOURCE_DIR, ignore_errors=True); shutil.rmtree(EXPERIMENT_DIR, ignore_errors=True)

    def tick(self):
        with SessionLocal() as db: advance_pending(db)

    def cpu(self, run_id):
        with SessionLocal() as db:
            # Claim this test's run without consuming other test fixtures.
            run = db.get(ExperimentRun, run_id)
            run.status = 'running'; run.worker_id = 'team-test'; db.commit()
            self.assertTrue(execute_claimed_run(db, run_id, 'team-test', EXPERIMENT_DIR, 60))
        return self.owner.get(self.base + f'/experiments/runs/{run_id}').json()

    def propose(self, question, dataset='demo', version=None):
        response = self.owner.post(self.base + '/experiments/plans/propose', json={
            'question_id': question, 'dataset_mode': dataset, 'dataset_version_id': version})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def approve(self, plan):
        response = self.owner.post(self.base + f'/experiments/plans/{plan["id"]}/decision',
            json={'action': 'approve', 'reason': 'Reviewed the exact CPU configuration.'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['run']

    def test_four_agents_approval_memory_retry_and_isolation(self):
        papers = [self.upload(title=f'Paper {i}', texts=[
            'Method: K-means on a synthetic dataset of 120 samples.',
            f'Evaluation: all rows, no test split. Metric: silhouette. Result: {0.7+i/100}. Limitation: synthetic data.'
        ])[0] for i in range(3)]
        self.work()
        question = self.owner.post(self.base + '/entities', json={'type': 'question', 'title': 'How many clusters?'}).json()['id']
        request = {'request_key': uuid.uuid4().hex, 'require_graph_review': False, 'question_id': question,
                   'source_ids': [p['id'] for p in papers], 'dataset_mode': 'demo'}
        start = self.owner.post(self.base + '/research-team', json=request)
        self.assertEqual(start.status_code, 201, start.text)
        fid = start.json()['id']
        self.assertEqual(self.owner.post(self.base + '/research-team', json=request).json()['id'], fid)
        self.work(); self.tick(); self.work(); self.tick()
        flow = self.owner.get(self.base + '/research-team').json()[0]
        self.assertEqual(flow['status'], 'approval', flow)
        self.assertEqual([h['agent'] for h in flow['handoffs']], ['Paper Agent', 'Graph Agent', 'Experiment Agent'])
        for aid in flow['state']['analysis_ids']:
            with SessionLocal() as db:
                result = db.get(PaperAnalysis, aid).result
                self.assertEqual(result['metric_origin'], 'literature_reported')
                self.assertEqual(result['method']['citations'][0]['page'], 1)
                self.assertEqual(result['metrics']['citations'][0]['page'], 2)
        connections = self.owner.get(self.base + f'/papers/{papers[0]["id"]}/connections').json()[0]['suggestions']
        self.assertGreaterEqual(len(connections), 2)
        self.assertEqual(connections[0]['relation'], 'uses_same_method')
        before_edges = len(self.owner.get(self.base + '/edges').json())
        for proposal, action in zip(connections, ['accept', 'dismiss']):
            r = self.owner.post(self.base + f'/papers/connections/{proposal["id"]}/decision', json={'action': action, 'reason': 'Reviewed both paper excerpts.'})
            self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(self.owner.get(self.base + '/edges').json()), before_edges + 1)
        plan = next(p for p in self.owner.get(self.base + '/experiments/plans').json() if p['id'] == flow['state']['plan_id'])
        self.assertIn('No local result', plan['research_context']['local_result'])
        run = self.approve(plan); self.assertEqual(self.approve(plan)['id'], run['id'])
        with SessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(ExperimentRun).where(ExperimentRun.plan_id == plan['id'])))), 1)
        detail = self.cpu(run['id']); self.assertEqual(detail['status'], 'succeeded', detail)
        self.tick()
        final = self.owner.get(self.base + '/research-team').json()[0]
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['handoffs'][-1]['agent'], 'Evaluation Agent')
        step = self.owner.post(self.base + f'/research-team/{fid}/next-step').json()
        repeated_step = self.owner.post(self.base + f'/research-team/{fid}/next-step').json()
        self.assertEqual(step['id'], repeated_step['id'])
        self.assertEqual(step['configuration']['cluster_count'], 4)
        self.assertIsNone(step['run'])
        self.assertEqual(self.owner.post(self.base + f'/experiments/plans/{step["id"]}/decision',
            json={'action': 'reject', 'reason': 'Do not execute suggested next step.'}).status_code, 200)
        self.assertTrue(detail['result']['metrics']['silhouette']['available'])
        self.assertTrue(detail['artifacts'])
        # CSV leaves only two complete rows under drop_rows, but mean imputation succeeds.
        csv = b'a,b\n0,10\n1,11\n2,\n3,\n4,\n5,\n6,\n7,\n8,\n9,\n'
        source = self.owner.post(self.base + '/sources', data={'source_type': 'csv', 'title': 'Sparse synthetic'},
            files={'upload': ('sparse.csv', csv, 'text/csv')})
        self.assertEqual(source.status_code, 200, source.text); self.work()
        datasets = self.owner.get(self.base + '/experiments/datasets').json()['datasets']
        dataset = next(d for d in datasets if d['mode'] == 'csv_version')
        draft = self.propose(question, 'csv_version', dataset['id'])
        broken = {**draft['configuration'], 'missing_value_strategy': 'drop_rows'}
        revised = self.owner.patch(self.base + f'/experiments/plans/{draft["id"]}', json={'configuration': broken, 'reason': 'Reproducible supported failure.'}).json()
        failed = self.cpu(self.approve(revised)['id'])
        self.assertEqual(failed['status'], 'failed', failed)
        memory = failed['failure_history']['memory_context']
        self.assertEqual(memory['diff'], {'missing_value_strategy': {'before': 'drop_rows', 'after': 'mean_impute'}})
        self.assertIn('<number>', memory['normalized_error'])
        retry = self.owner.post(self.base + f'/experiments/runs/{failed["id"]}/what-if', json={'apply_suggested_fix': True}).json()
        retried = self.cpu(self.approve(retry)['id']); self.assertEqual(retried['status'], 'succeeded', retried)
        saved = self.owner.get(self.base + f'/experiments/runs/{failed["id"]}').json()
        self.assertEqual(saved['logs'], failed['logs'])
        self.assertEqual(saved['failure_history']['outcome'], 'retry_succeeded')
        later = self.propose(question, 'csv_version', dataset['id'])
        history = later['research_context']['history']
        self.assertTrue(history[0]['proven']); self.assertEqual(history[0]['retry_run_id'], retried['id'])
        self.assertIn(retried['id'], later['research_context']['recommendation'])
        rejected = self.owner.post(self.base + f'/experiments/plans/{later["id"]}/decision', json={'action': 'reject', 'reason': 'Keep as historical recommendation.'})
        self.assertEqual(rejected.status_code, 200)
        with SessionLocal() as db: self.assertIsNone(db.scalar(select(ExperimentRun).where(ExperimentRun.plan_id == later['id'])))
        # A rejected later attempt must remain in history without erasing proven success.
        rejected_retry = self.owner.post(self.base + f'/experiments/runs/{failed["id"]}/what-if', json={'apply_suggested_fix': True}).json()
        self.assertEqual(self.owner.post(self.base + f'/experiments/plans/{rejected_retry["id"]}/decision',
            json={'action': 'reject', 'reason': 'Preserve this unexecuted attempt.'}).status_code, 200)
        recalled = self.owner.get(self.base + '/research-team/memory', params={'dataset_mode': 'csv_version', 'dataset_version_id': dataset['id']}).json()
        self.assertTrue(recalled[0]['proven'])
        self.assertEqual(recalled[0]['retry_run_id'], retried['id'])
        self.assertTrue(any(a['outcome'] == 'rejected' for a in recalled[0]['attempts']))
        self.assertEqual(self.owner.get(self.base + '/research-team/memory').json(), [])
        for path in ['/research-team', '/research-team/memory', f'/experiments/runs/{retried["id"]}']:
            self.assertIn(self.other.get(self.base + path).status_code, (403, 404))
        self.assertIn(self.other.post(self.base + f'/research-team/{fid}/resume').status_code, (403, 404))
        variant = self.owner.post(self.base + f'/experiments/runs/{retried["id"]}/what-if', json={'reason': 'Compare controlled runs.'}).json()
        variant_run = self.cpu(self.approve(variant)['id'])
        comparison = self.owner.get(self.base + f'/experiments/runs/{variant_run["id"]}/comparison').json()
        self.assertEqual(comparison['baseline_run_id'], retried['id'])
        self.assertIn('no train/test split', ' '.join(comparison['interpretation_notes']))

    def test_revalidate_paper_evidence_at_approval(self):
        paper = self.upload()[0]; self.work()
        question = self.owner.post(self.base + '/entities', json={'type': 'question', 'title': 'Compare groups'}).json()['id']
        self.owner.post(self.base + '/research-team', json={'request_key': uuid.uuid4().hex, 'require_graph_review': False, 'question_id': question, 'source_ids': [paper['id']]})
        self.work(); self.tick(); self.work(); self.tick()
        flow = self.owner.get(self.base + '/research-team').json()[0]
        with SessionLocal() as db:
            passage = db.scalar(select(SourcePassage).where(SourcePassage.source_id == paper['id']))
            passage.text = 'Changed evidence'; db.commit()
        response = self.owner.post(self.base + f'/experiments/plans/{flow["state"]["plan_id"]}/decision', json={'action': 'approve', 'reason': 'Stale evidence should fail.'})
        self.assertEqual(response.status_code, 422, response.text)
