import {FeedbackForm,UsedPreviousWork,LearningHistory} from './AgentLearning';
import {useEffect,useState} from 'react';
import './research-team.css';

type Props={wid:string;req:(path:string,init?:RequestInit)=>Promise<any>;sources:any[];entities:any[];canEdit:boolean;onSource:(id:string)=>void;onPlan:(id:string)=>void;onRun:(id:string)=>void};
const post=(body:any)=>({method:'POST',body:JSON.stringify(body)});

export function MemoryEvidence({context,onRun,req,wid}:{context:any;onRun?:(id:string)=>void;req?:Props["req"];wid?:string}){
 if(!context)return null;
 return <section className="team-memory" aria-label="Recommendation evidence">
  {context.stale&&<p role="alert">Stale recommendation: revalidate current evidence before approval.</p>}
  {context.preflight&&<details open><summary>Dataset preflight and metric prerequisites</summary><p>{context.preflight.metric_prerequisites}</p>{[...(context.preflight.errors||[]),...(context.preflight.warnings||[])].map((w:string,i:number)=><p key={i}>{w}</p>)}</details>}
  <UsedPreviousWork items={context.used_previous_work} req={req} wid={wid} onRun={onRun}/>
  {context.warnings?.map((w:string,i:number)=><p className="paper-caution" key={i}>{w}</p>)}
  {context.local_result&&<p>{context.local_result}</p>}
  {context.recommendation&&<p><b>History-informed recommendation:</b> {context.recommendation}</p>}
  {context.evaluation_setup&&<p><b>Evaluation:</b> {context.evaluation_setup}</p>}
  {context.paper_influence&&<p>{context.paper_influence}</p>}
  {context.paper_evidence?.length>0&&<details><summary>Selected literature evidence, missing details and limitations</summary>{context.paper_evidence.map((item:any,index:number)=><article key={index}><b>{item.category==='metrics'?'Paper results · literature-reported':item.category.replaceAll('_',' ')}</b><p>{item.text}</p>{item.citations.map((citation:any)=><blockquote key={citation.excerpt_id}><p>{citation.text}</p><small>{citation.title} · {citation.page?`Page ${citation.page}`:citation.section||'Abstract'} · Stored excerpt {citation.excerpt_id}</small></blockquote>)}</article>)}</details>}
  {context.reference_run&&<details><summary>Measured run evidence and original logs</summary><button type="button" className="button outline small" onClick={()=>onRun?.(context.reference_run.id)}>Open run {context.reference_run.id}</button><p>{context.reference_run.error}</p><pre>{JSON.stringify(context.reference_run.result,null,2)}</pre><pre>{context.reference_run.logs}</pre></details>}
  {context.diff&&Object.keys(context.diff).length>0&&<><b>Exact proposed configuration change</b><pre>{JSON.stringify(context.diff,null,2)}</pre></>}
  {context.history?.length>0&&<><h4>Relevant experiment memory</h4>{context.history.map((m:any)=><article key={m.failed_run_id}>
   <b>{m.proven?'Proven correction · linked retry succeeded':'Historical suggestion · unproven'}</b><p>{m.applies_because} {m.fix_reason}</p><p>{m.attribution}</p>
   <button type="button" className="button outline small" onClick={()=>onRun?.(m.failed_run_id)}>Failed run {m.failed_run_id}</button>{m.retry_run_id&&<button type="button" className="button outline small" onClick={()=>onRun?.(m.retry_run_id)}>Retry {m.retry_run_id}</button>}
   <p>Recorded outcome: {m.outcome}. {m.decisions?.map((d:any)=>`${d.action}: ${d.reason}`).join(' · ')}</p>
   <details><summary>Configuration diff, attempts and original logs</summary><pre>{JSON.stringify(m.diff,null,2)}</pre><pre>{JSON.stringify(m.attempts,null,2)}</pre><pre>{m.logs||m.error}</pre></details>
  </article>)}</>}
  {context.limitations?.map((text:string,i:number)=><p key={i}>{text}</p>)}
 </section>;
}

export default function ResearchTeam({wid,req,sources,entities,canEdit,onSource,onPlan,onRun}:Props){
 const [flows,setFlows]=useState<any[]>([]),[datasets,setDatasets]=useState<any[]>([]),[selected,setSelected]=useState<string[]>([]),[question,setQuestion]=useState(''),[dataset,setDataset]=useState('demo:clustering-v1'),[error,setError]=useState(''),[busy,setBusy]=useState(false),[useMemory,setUseMemory]=useState(true),[requireReview,setRequireReview]=useState(true),[evaluationPreview,setEvaluationPreview]=useState<any>(null);
 const base=`/workspaces/${wid}/research-team`;
 useEffect(()=>{let active=true;const refresh=async()=>{try{const [f,d]=await Promise.all([req(base),req(`/workspaces/${wid}/experiments/datasets`)]);if(active){setFlows(f);setDatasets(d.datasets||[]);setError('')}}catch(e:any){if(active)setError(e.message)}};void refresh();const timer=setInterval(()=>void refresh(),3000);return()=>{active=false;clearInterval(timer)}},[wid,req]);
 const act=async(work:()=>Promise<any>)=>{setBusy(true);setError('');try{await work();setFlows(await req(base))}catch(e:any){setError(e.message)}finally{setBusy(false)}};
 return <section className="research-team" aria-label="AI Research Agent Team"><h2>AI Research Agent Team</h2><p>Paper Agent → Graph Agent → Experiment Agent → Evaluation Agent. Decisions and CPU execution use the existing review and Runs controls.</p>
  {error&&<p role="alert" className="form-error">{error}</p>}
  {canEdit&&<form onSubmit={e=>{e.preventDefault();void act(()=>req(base,post({request_key:crypto.randomUUID(),question_id:question,use_memory:useMemory,require_graph_review:requireReview,source_ids:selected,dataset_mode:dataset==='demo:clustering-v1'?'demo':'csv_version',dataset_version_id:dataset==='demo:clustering-v1'?null:dataset})))}}>
   <label>Research question<select aria-label="Team research question" required value={question} onChange={e=>setQuestion(e.target.value)}><option value="">Choose a question</option>{entities.filter(e=>e.type==='question').map(e=><option key={e.id} value={e.id}>{e.title}</option>)}</select></label>
   <label>Versioned dataset<select aria-label="Team dataset" value={dataset} onChange={e=>setDataset(e.target.value)}>{datasets.map(d=><option key={d.id} value={d.id}>{d.title} · v{d.version}</option>)}</select></label>
   <fieldset><legend>Selected papers (up to 8)</legend>{sources.filter(s=>['paper','pdf'].includes(s.kind)).map(s=><label key={s.id}><input type="checkbox" disabled={s.status!=='ready'||(!selected.includes(s.id)&&selected.length>=8)} checked={selected.includes(s.id)} onChange={e=>setSelected(e.target.checked?[...selected,s.id]:selected.filter(id=>id!==s.id))}/>{s.title} · {s.status}</label>)}</fieldset>
   <label><input type="checkbox" checked={useMemory} onChange={e=>setUseMemory(e.target.checked)}/>Use compatible prior feedback and outcomes</label><label><input type="checkbox" checked={requireReview} onChange={e=>setRequireReview(e.target.checked)}/>Pause for graph review before drafting an experiment</label>
   <button className="button primary" disabled={busy||!question||!selected.length}>Start research workflow</button>
  </form>}
  {!flows.length&&<p>No workflows yet. Add papers with text and a research question to begin.</p>}
  {flows.map(f=><article className="team-workflow" key={f.id} id={`workflow-${f.id}`}><h3>Workflow · {f.status.replaceAll('_',' ')}</h3><small>{f.id} · {new Date(f.updated_at).toLocaleString()}</small>
   {f.state.error&&<p role="alert" className="form-error">{f.state.error}</p>}
   <div className="paper-actions">{f.inputs.source_ids.map((id:string)=><button className="button outline small" key={id} onClick={()=>onSource(id)}>Paper evidence: {sources.find(s=>s.id===id)?.title||id}</button>)}{f.state.plan_id&&<button className="button primary small" onClick={()=>onPlan(f.state.plan_id)}>Review / edit experiment plan</button>}{f.state.run_id&&<button className="button outline small" onClick={()=>onRun(f.state.run_id)}>Measured result / logs</button>}{canEdit&&!['completed','rejected'].includes(f.status)&&<button className="button outline small" disabled={busy} onClick={()=>void act(()=>req(`${base}/${f.id}/resume`,post({})))}>Resume from checkpoint</button>}</div>
   {f.handoffs.map((h:any)=><section className="team-handoff" key={h.id}><h4>{h.agent} · {h.status.replaceAll('_',' ')}</h4><small>{new Date(h.timestamp).toLocaleString()}</small><p>Inputs: {h.input_ids.join(', ')}<br/>Outputs: {h.output_ids.join(', ')}</p>
    {h.detail.metric_origin&&<p><b>{h.detail.metric_origin==='literature_reported'?'Paper results · literature-reported':'Locally measured results'}</b></p>}
    {h.detail.providers?.includes('demo')&&<p>Demo fixture output · no live model used.</p>}
    {h.agent==='Graph Agent'&&<p>Open Paper evidence → Connections to Accept, Edit or Reject suggestions. Shared methods support method links only; datasets, splits, metrics and protocols need separate comparison.</p>}
    <MemoryEvidence context={h.detail} onRun={onRun} req={req} wid={wid}/>{h.agent==='Evaluation Agent'&&canEdit&&<FeedbackForm wid={wid} req={req} role="evaluation" targetKind="evaluation" targetId={h.id}/>}
    {h.agent==='Evaluation Agent'&&<>{canEdit&&<button className="button outline small" disabled={busy} onClick={()=>void act(async()=>setEvaluationPreview(await req(`/workspaces/${wid}/agent-learning/evaluate/${h.detail.run_id}`,post({}))))}>Re-evaluate with current feedback</button>}<p><b>Suggested next step:</b> {h.detail.next_step}</p><p>Execution requires a new approval.</p>{canEdit&&<button className="button outline small" disabled={busy} onClick={()=>void act(async()=>{const plan=await req(`${base}/${f.id}/next-step`,post({}));onPlan(plan.id)})}>Review suggested next step</button>}{h.detail.comparison&&<details open><summary>Baseline comparison and evaluation differences</summary><pre>{JSON.stringify(h.detail.comparison,null,2)}</pre></details>}<details><summary>Measured result and failure logs</summary><pre>{JSON.stringify(h.detail.result,null,2)}</pre><pre>{h.detail.logs}</pre></details></>}
   </section>)}
  </article>)}
  {evaluationPreview&&<section className="team-workflow" aria-label="Adapted evaluation"><h3>Adapted evaluation recommendation</h3><p>{evaluationPreview.evaluation.next_step}</p><MemoryEvidence context={evaluationPreview.evaluation} req={req} wid={wid} onRun={onRun}/><button className="button primary" disabled={busy} onClick={()=>void act(async()=>{const plan=await req(`/workspaces/${wid}/agent-learning/evaluations/${evaluationPreview.task_id}/propose`,post({}));onPlan(plan.id)})}>Review adapted proposal</button></section>}
  <LearningHistory wid={wid} req={req}/>
 </section>;
}
