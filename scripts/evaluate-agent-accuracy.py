"""Fixed synthetic rubric. Expected answers never enter agent prompts or memory."""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'backend'))
from app.paper_workflows import demo_analysis, demo_connections
from app.experiment_specialists import comparison_result
from app.experiment_planner import propose_clustering
parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);args=parser.parse_args()
inputs=json.loads((root/'backend/evaluation/inputs.json').read_text())
expected=json.loads((root/'backend/evaluation/expected.json').read_text())
observed={};paper=inputs['paper'];analysis=demo_analysis(paper)
try:
    from app.agent_accuracy import assess_claim, experiment_preflight
except ImportError:
    assess_claim=experiment_preflight=None
for key,claim in [('paper_supported_number',paper['supported_claim']),('paper_unsupported_number',paper['unsupported_claim'])]:
    # Baseline's existing validator checked only that the excerpt existed.
    observed[key]=assess_claim(claim,paper['evidence'])['support']=='supported' if assess_claim else bool(paper['evidence'])
metrics=analysis.get('reported_metrics',[])
test=next((m for m in metrics if m.get('partition')=='test'),{})
observed['paper_test_partition']=[test.get('partition'),test.get('value'),test.get('unit')]
observed['paper_missing_baselines']=analysis.get('baselines',{}).get('text')
for key,values in [('graph_method_alias',inputs['graph']['aliases']),('graph_dataset_identity',inputs['graph']['dataset']),('graph_dataset_version_mismatch',inputs['graph']['versions'])]:
    payload={'nodes':[{'id':f'n{i}','source_id':f's{i}','type':'paper'} for i in range(2)],'evidence':[{'excerpt_id':f'e{i}','source_id':f's{i}','text':text} for i,text in enumerate(values)]}
    result=demo_connections(payload)['connections'];observed[key]=result[0]['relation'] if result else None
d=inputs['experiment']['dataset'];c=inputs['experiment']['configuration']
observed['experiment_sparse_preflight']=bool(experiment_preflight(d,c)['warnings']) if experiment_preflight else False
try:propose_clustering('',{**d,'columns':[{'name':'text','type':'string'}]});observed['experiment_text_feature_rejected']=False
except ValueError:observed['experiment_text_feature_rejected']=True
def run(key,value,available=True,dataset='d1'):
    return SimpleNamespace(id=key,approved_configuration={'cluster_count':3,'random_seed':17,'feature_columns':['a'],'preprocessing':'standardize','evaluation_metrics':['silhouette']},dataset_snapshot={'id':dataset,'fingerprint':dataset,'version':1,'mode':'demo'},result={'metrics':{'silhouette':{'value':value,'available':available}}})
a=run('a',inputs['evaluation']['baseline']);b=run('b',inputs['evaluation']['variant'])
observed['evaluation_controlled_delta']=comparison_result(a,b)['metrics']['silhouette']['difference']
observed['evaluation_incompatible_ranking']=comparison_result(a,run('c',0.9,dataset='other')).get('comparable',True)
observed['evaluation_missing_metric']=comparison_result(a,run('d',None,False))['metrics']['silhouette']['available']
results=[]
for key,value in expected.items():
    actual=observed[key];passed=abs(actual-value)<1e-8 if isinstance(value,float) and isinstance(actual,(float,int)) else actual==value
    results.append({'case':key,'role':key.split('_')[0],'expected':value,'observed':actual,'passed':passed})
report={'scope':'Deterministic synthetic rubric; no live model quality claim. Reference-support checks are conservative, not a general entailment oracle.','cases':results,'by_role':{role:{'passed':sum(r['passed'] for r in results if r['role']==role),'total':sum(r['role']==role for r in results)} for role in ('paper','graph','experiment','evaluation')}}
path=root/args.output;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,indent=2))
print(json.dumps(report['by_role']))
