// Verify the desktop client against the same account/database used by web acceptance.
import {_electron,expect} from '@playwright/test';
import {readFile,mkdir,writeFile} from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
const account=JSON.parse(await readFile(process.env.EPISTEME_ACCOUNT_FILE||'backend/data/team-demo-evidence/web-demo/account.json','utf8'));
const evidence=process.env.EPISTEME_EVIDENCE_DIR||'backend/data/team-demo-evidence/electron-development';
await mkdir(evidence,{recursive:true});
const executablePath=process.env.EPISTEME_ELECTRON_EXE;
const env={...process.env};delete env.ELECTRON_RUN_AS_NODE;
const profile='--user-data-dir='+path.resolve(evidence,'profile-'+Date.now());
const app=await _electron.launch({...(executablePath?{executablePath}:{}),args:executablePath?[profile]:[path.resolve('.'),profile],env});
const page=await app.firstWindow();page.setDefaultTimeout(30000);
await page.waitForURL(/^http:/);
const origin=new URL(page.url()).origin,context=app.context();
const report={client:executablePath?'installed Electron':'development Electron',origin,checks:[],errors:[]};
page.on('pageerror',e=>report.errors.push(e.message));
const check=t=>{report.checks.push(t);console.log(t)};
const poll=async(get,predicate)=>{const end=Date.now()+90000;while(Date.now()<end){const v=await get();if(predicate(v))return v;await new Promise(r=>setTimeout(r,1000))}throw new Error('Worker timed out')};
try{
 await page.goto(origin+'/sign-in');
 const restored=await context.request.get(origin+'/api/auth/session');
 if(restored.status()!==200){
 await expect(page.getByRole('heading',{name:'Sign in to your workspace'})).toBeVisible({timeout:30000});
  await page.getByLabel('Email',{exact:true}).fill(account.email);
  await page.getByLabel('Password',{exact:true}).fill(account.password);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.waitForURL(/\/workspaces/);
 }else check('Desktop session survived the prior app restart.');
 await page.goto(origin+`/workspace/${account.wid}`);
 await expect(page.locator('body')).toContainText(account.workspaceName);
 const session=await (await context.request.get(origin+'/api/auth/session')).json();
 const api=async(url,method='GET',data)=>{const r=await context.request.fetch(origin+'/api'+url,{method,data,headers:{'X-CSRF-Token':session.csrf_token}});assert.ok(r.ok(),`${url}: ${r.status()}`);return r.json()};
 const base=`/workspaces/${account.wid}`;
 await page.getByRole('button',{name:'Sources',exact:true}).click();
 await expect(page.locator('.source-card').filter({hasText:'Synthetic acceptance paper'})).toBeVisible();
 await page.getByRole('button',{name:'Research Chat',exact:true}).click();
 await page.locator('.chat-title').first().click();await expect(page.locator('.chat-message')).toHaveCount(4);
 check('Signed into the web account and reopened its exact workspace, PDF and four saved chat messages.');
 await page.getByRole('button',{name:'Sources',exact:true}).click();
 await page.getByRole('button',{name:'Add paper',exact:true}).click();
 const title=`Desktop PDF ${Date.now()}`;
 const fixture=path.resolve(evidence,`paper-${Date.now()}.pdf`);
 // A new byte fingerprint avoids correctly deduplicating the earlier desktop upload.
 execFileSync('python',['-c',"import pymupdf,sys; d=pymupdf.open(); d.new_page().insert_text((72,72),sys.argv[2]+'. Method: K-means on synthetic data.'); d.new_page().insert_text((72,72),'Limitations: synthetic observations only.'); d.save(sys.argv[1]); d.close()",fixture,title]);
 await page.locator('#paper-file').setInputFiles(fixture);
 await page.locator('#paper-title').fill(title);
 await page.locator('form.paper-add').getByRole('button',{name:'Add paper',exact:true}).click();
 await poll(()=>api(base+'/sources'),v=>v.some(s=>s.title===title&&s.status==='ready'));
 await page.reload();await page.getByRole('button',{name:'Sources',exact:true}).click();
 await expect(page.locator('.source-card').filter({hasText:title})).toBeVisible();
 check('Desktop PDF upload, worker extraction and refresh persistence passed.');
 const question=await api(base+'/entities','POST',{type:'question',title:'How does k-means group synthetic observations?'});
 await page.reload();await page.getByRole('button',{name:'Runs',exact:true}).click();
 await page.getByLabel('Proposal research question').selectOption(question.id);
 const datasets=await api(base+'/experiments/datasets');
 await page.getByLabel('Proposal dataset').selectOption(datasets.datasets.find(d=>d.mode==='demo').id);
 const proposalResponse=page.waitForResponse(r=>r.url().endsWith('/experiments/plans/propose')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Generate proposal',exact:true}).click();
 const plan=await (await proposalResponse).json();
 await expect(page.getByLabel('Selected plan revision')).toHaveValue(plan.id);
 await page.getByLabel('Plan decision reason').fill('Approve this measured synthetic desktop acceptance run.');
 await page.getByRole('button',{name:'Approve and run',exact:true}).click();
 const runs=await poll(()=>api(base+'/experiments/runs'),v=>v.some(r=>r.plan_id===plan.id&&r.status==='succeeded'));
 const run=runs.find(r=>r.plan_id===plan.id);report.run_id=run.id;report.metrics=run.result.metrics;
 await page.getByRole('button',{name:`View results for ${run.id}`}).click();
 await expect(page.getByRole('article',{name:'Run result details'})).toBeVisible();
 check('Approved experiment in desktop UI; shared worker returned measured metrics and displayed results.');
 await page.getByRole('button',{name:'Export Markdown report',exact:true}).click();
 await page.getByRole('button',{name:'Generate server preview',exact:true}).click();
 await expect(page.getByRole('region',{name:'Report preview'})).toBeVisible();
 // Electron downloads use its native session rather than Playwright's browser download event.
 // Choose the disposable test save path at that boundary; the actual renderer export is unchanged.
 await app.evaluate(({BrowserWindow},destination)=>{
  globalThis.acceptanceDownload=null;
  BrowserWindow.getAllWindows()[0].webContents.session.once('will-download',(_event,item)=>{
   item.setSavePath(destination);
   item.once('done',(_event,state)=>{globalThis.acceptanceDownload=state});
  });
 },path.resolve(evidence,'report.md'));
 await page.getByRole('button',{name:'Download Markdown',exact:true}).click();
 await poll(()=>app.evaluate(()=>globalThis.acceptanceDownload),v=>v==='completed');
 assert.ok((await readFile(evidence+'/report.md','utf8')).includes(run.id));
 await page.screenshot({path:evidence+'/verified.png',fullPage:true});
 check('Desktop Markdown export opened and contains the measured run ID.');
 assert.deepEqual(report.errors,[]);report.status='passed';
}catch(e){report.status='failed';report.failure=e.message;await page.screenshot({path:evidence+'/failure.png',fullPage:true}).catch(()=>{});throw e}
finally{await writeFile(evidence+'/checks.json',JSON.stringify(report,null,2));await app.close()}
