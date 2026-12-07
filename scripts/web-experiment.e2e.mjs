// Real browser/worker experiment check. Account file contains disposable test credentials only.
import {chromium,expect} from '@playwright/test';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const folder=process.env.EPISTEME_EVIDENCE_DIR||'backend/data/team-demo-evidence/deployment-local-live';
const account=JSON.parse(await readFile(folder+'/account.json','utf8'));
const origin=process.env.EPISTEME_UI_URL||'http://127.0.0.1:4173';
const browser=await chromium.launch({channel:'chrome',headless:true});
const context=await browser.newContext({viewport:{width:1440,height:1000}});
const page=await context.newPage();
const report={checks:[],errors:[]};page.on('pageerror',e=>report.errors.push(e.message));
try{
 await page.goto(origin+'/sign-in');
 await page.getByLabel('Email',{exact:true}).fill(account.email);
 await page.getByLabel('Password',{exact:true}).fill(account.password);
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.waitForURL(/\/workspaces/);
 await page.goto(origin+`/workspace/${account.wid}`);
 const session=await (await context.request.get(origin+'/api/auth/session')).json();
 const base=`/workspaces/${account.wid}`;
 const api=async(route,method='GET',data)=>{const r=await context.request.fetch(origin+'/api'+route,{method,data,headers:{'X-CSRF-Token':session.csrf_token}});assert.ok(r.ok(),`${route}: ${r.status()}`);return r.json()};
 const question=await api(base+'/entities','POST',{type:'question',title:'How does K-means group synthetic observations?'});
 await page.reload();await page.getByRole('button',{name:'Runs',exact:true}).click();
 await page.getByLabel('Proposal research question').selectOption(question.id);
 const datasets=await api(base+'/experiments/datasets');
 await page.getByLabel('Proposal dataset').selectOption(datasets.datasets.find(d=>d.mode==='demo').id);
 const pending=page.waitForResponse(r=>r.url().endsWith('/experiments/plans/propose')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Generate proposal',exact:true}).click();
 const plan=await (await pending).json();
 await expect(page.getByLabel('Selected plan revision')).toHaveValue(plan.id);
 await page.getByLabel('Plan decision reason').fill('Approve measured CPU verification on the synthetic registered dataset.');
 await page.getByRole('button',{name:'Approve and run',exact:true}).click();
 let run;
 for(let i=0;i<90;i++){
  const runs=await api(base+'/experiments/runs');run=runs.find(r=>r.plan_id===plan.id);
  if(run?.status==='succeeded')break;
  assert.notEqual(run?.status,'failed',run?.error);await new Promise(r=>setTimeout(r,1000));
 }
 assert.equal(run?.status,'succeeded');
 await page.getByRole('button',{name:`View results for ${run.id}`}).click();
 await expect(page.getByRole('article',{name:'Run result details'})).toBeVisible();
 await page.reload();await page.getByRole('button',{name:'Runs',exact:true}).click();
 await expect(page.getByRole('button',{name:`View results for ${run.id}`})).toBeVisible();
 report.status='passed';report.run_id=run.id;report.metrics=run.result.metrics;
 report.checks.push('Browser-generated proposal and explicit approval returned a measured worker result that persisted after refresh.');
 assert.deepEqual(report.errors,[]);console.log(JSON.stringify(report));
}catch(e){report.status='failed';report.failure=e.message;throw e}
finally{await writeFile(folder+'/experiment.json',JSON.stringify(report,null,2));await browser.close()}
