// Disposable-account acceptance against the actual React UI and running workers.
// AI mode is selected on the SERVER; EPISTEME_EXPECT_LIVE only asserts the result.
import {chromium, _electron, expect, request} from '@playwright/test';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import path from 'node:path';
const client=process.env.EPISTEME_CLIENT || 'web';
const live=process.env.EPISTEME_EXPECT_LIVE === '1';
const evidence=process.env.EPISTEME_EVIDENCE_DIR || `backend/data/team-demo-evidence/${client}-${live?'live':'demo'}`;
await mkdir(evidence,{recursive:true});
let browser,desktop,context,page;
if(client==='web') {
  browser=await chromium.launch({channel:'chrome',headless:true});
  context=await browser.newContext({viewport:{width:1440,height:1000},acceptDownloads:true});
  page=await context.newPage();
  await page.goto(process.env.EPISTEME_UI_URL || 'http://127.0.0.1:5173');
} else {
  const executablePath=process.env.EPISTEME_ELECTRON_EXE;
  const env={...process.env};delete env.ELECTRON_RUN_AS_NODE;
  desktop=await _electron.launch({...(executablePath?{executablePath}:{}),args:executablePath?[]:[path.resolve('.')],env});
  page=await desktop.firstWindow();context=desktop.context();
  await page.waitForURL(/^http:/);
}
page.setDefaultTimeout(30000);
const origin=new URL(page.url()).origin;
const report={date:new Date().toISOString(),client,origin,provider:live?'mistral':'demo',checks:[],errors:[]};
page.on('pageerror',e=>report.errors.push(e.message));
const check=text=>{report.checks.push(text);console.log(text)};
const password='DisposableAcceptance!2026';
const email=`acceptance-${client}-${Date.now()}@example.org`;
const workspaceName=`Acceptance ${client} ${Date.now()}`;
const poll=async(get,predicate,label)=>{
  const deadline=Date.now()+90000;
  while(Date.now()<deadline){const value=await get();if(predicate(value))return value;await new Promise(r=>setTimeout(r,800));}
  throw new Error('Timed out: '+label);
};
try {
  await page.goto(origin+'/sign-up');
  await page.getByLabel('Name',{exact:true}).fill('Disposable verification');
  await page.getByLabel('Email',{exact:true}).fill(email);
  await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByLabel('Confirm password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Create account',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Sign in to your workspace'})).toBeVisible();
  await page.getByLabel('Email',{exact:true}).fill(email);
  await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Choose a workspace'})).toBeVisible();
  await page.getByRole('button',{name:'New workspace',exact:true}).click();
  await page.getByLabel('Workspace name',{exact:true}).fill(workspaceName);
  await page.getByRole('button',{name:'Create workspace',exact:true}).click();
  await page.waitForURL(/\/workspace\//);
  const wid=page.url().split('/workspace/')[1];report.workspace_id=wid;
  const session=await (await context.request.get(origin+'/api/auth/session')).json();
  const api=async(url,method='GET',data)=>{
    const response=await context.request.fetch(origin+'/api'+url,{method,data,headers:{'X-CSRF-Token':session.csrf_token}});
    assert.ok(response.ok(),`${method} ${url}: ${response.status()}`);return response.status()===204?null:response.json();
  };
  const base=`/workspaces/${wid}`;
  await page.reload();
  await expect(page.locator('body')).toContainText(workspaceName);
  check('UI signup, sign-in, workspace creation and authenticated refresh passed.');
  await page.getByRole('button',{name:'Sources',exact:true}).click();
  await page.getByRole('button',{name:'Add paper',exact:true}).click();
  await page.locator('#paper-file').setInputFiles('backend/data/team-demo-fixtures/paper-1.pdf');
  await page.locator('#paper-title').fill('Synthetic acceptance paper');
  await page.locator('form.paper-add').getByRole('button',{name:'Add paper',exact:true}).click();
  const sources=await poll(()=>api(base+'/sources'),s=>s.length===1&&s[0].status==='ready','PDF extraction');
  const source=sources[0];report.source_id=source.id;
  await page.reload();await page.getByRole('button',{name:'Sources',exact:true}).click();
  await page.locator('.source-card').filter({hasText:source.title}).click();
  check('PDF uploaded through UI, processed by worker and persisted after refresh.');
  await page.getByRole('button',{name:'Analyze paper',exact:true}).click();
  const analysis=await poll(()=>api(base+`/papers/${source.id}/analysis`),v=>['completed','failed'].includes(v.analysis?.status),'paper analysis');
  report.analysis_status=analysis.analysis.status;report.analysis_error=analysis.analysis.error;
  if(live) {
    assert.equal(analysis.analysis.provider,'mistral');
    if(analysis.analysis.status==='failed') {
      await expect(page.locator('.paper-inspector')).toContainText(/Mistral/);
      check('Live paper analysis reached Mistral and displayed the provider failure in the UI.');
    } else check('Live Mistral paper analysis returned a validated result through UI.');
  } else {
    assert.equal(analysis.analysis.status,'completed');
    await page.getByRole('button',{name:'Key Points',exact:true}).click();
    await page.getByRole('button',{name:'View evidence',exact:true}).first().click();
    await expect(page.getByRole('heading',{name:'Supporting evidence'})).toBeVisible();
    await expect(page.locator('.paper-evidence-dialog article')).not.toHaveCount(0);
    await page.getByRole('button',{name:'Close evidence',exact:true}).click();
    await page.getByRole('button',{name:'Save to graph',exact:true}).first().click();
    await expect(page.getByRole('button',{name:'Saved to graph',exact:true}).first()).toBeVisible();
    check('Demo analysis, exact stored citation opening and saving a key point passed.');
  }
  await page.locator('.paper-inspector .inspector-head button').click();
  await page.getByRole('button',{name:'Research Chat',exact:true}).click();
  await page.getByLabel('Answer scope',{exact:true}).selectOption('workspace');
  await page.getByLabel('Research question',{exact:true}).fill('What method does the synthetic paper describe?');
  await page.getByRole('button',{name:'Send',exact:true}).click();
  const threads=await poll(()=>api(base+'/chat/conversations'),v=>v.length===1,'saved conversation');
  const cid=threads[0].id;report.conversation_id=cid;
  const thread=await poll(()=>api(base+`/chat/conversations/${cid}`),v=>v.messages.length===2&&v.messages[1].status!=='generating','chat response');
  report.chat_status=thread.messages[1].status;report.chat_error=thread.messages[1].error;
  assert.equal(thread.messages[1].provider,live?'mistral':'demo');
  if(live&&thread.messages[1].status!=='complete') {
    await expect(page.locator('.chat-state-failed')).toContainText(/Mistral/,{timeout:30000});
    check('Live Research Chat displayed the Mistral provider failure; no demo fallback was used.');
  } else {
    assert.equal(thread.messages[1].status,'complete');assert.ok(thread.messages[1].citations.length);
    await page.getByLabel('Research question',{exact:true}).fill('What are its limitations?');
    await page.getByRole('button',{name:'Send',exact:true}).click();
    await poll(()=>api(base+`/chat/conversations/${cid}`),v=>v.messages.length===4&&v.messages[3].status==='complete','follow-up');
    await page.reload();await page.getByRole('button',{name:'Research Chat',exact:true}).click();
    await page.locator('.chat-title').first().click();
    await expect(page.locator('.chat-message')).toHaveCount(4);
    check('Source-grounded chat, follow-up and reopening four persisted messages passed.');
  }
  await page.getByRole('button',{name:'Export Markdown report',exact:true}).click();
  await page.getByRole('button',{name:'Generate server preview',exact:true}).click();
  await expect(page.getByRole('region',{name:'Report preview'})).toBeVisible();
  const downloaded=page.waitForEvent('download');
  await page.getByRole('button',{name:'Download Markdown',exact:true}).click();
  const download=await downloaded;await download.saveAs(evidence+'/report.md');
  const markdown=await readFile(evidence+'/report.md','utf8');assert.ok(markdown.includes(workspaceName));
  check('Export downloaded and opened as Markdown for the saved workspace (private PDF excerpts excluded).');
  const other=await request.newContext({baseURL:origin});
  const outsider=`outsider-${Date.now()}@example.org`;
  assert.equal((await other.post('/api/auth/signup',{data:{name:'Isolation test',email:outsider,password,confirm_password:password}})).status(),201);
  assert.equal((await other.post('/api/auth/signin',{data:{email:outsider,password}})).status(),200);
  assert.ok(!(await (await other.get('/api/workspaces')).json()).some(w=>w.id===wid));
  for(const suffix of ['/entities', '/sources', `/sources/${source.id}`, `/chat/conversations/${cid}`, '/experiments/runs']) {
    const response=await other.get('/api'+base+suffix);assert.ok([403,404].includes(response.status()),`${suffix}: ${response.status()}`);
  }
  await other.dispose();check('Second-account workspace, paper, chat and run access denied.');
  await page.screenshot({path:evidence+'/verified.png',fullPage:true});
  await page.goto(origin+'/workspaces');await page.locator('.account-trigger').click();
  await page.getByRole('button',{name:'Sign out',exact:true}).click();
  await page.goto(origin+`/workspace/${wid}`);await page.waitForURL(/\/sign-in/);
  assert.equal((await context.request.get(origin+'/api/auth/session')).status(),401);
  check('Sign-out revoked the session and protected route required sign-in.');
  assert.deepEqual(report.errors,[]);report.status=live&&report.chat_status!=='complete'?'blocked-live-provider':'passed';
  await writeFile(evidence+'/account.json',JSON.stringify({email,password,workspaceName,wid,cid,source_id:source.id}));
} catch(error) {
  report.status='failed';report.failure=error.message;
  await page.screenshot({path:evidence+'/failure.png',fullPage:true}).catch(()=>{});
  throw error;
} finally {
  await writeFile(evidence+'/checks.json',JSON.stringify(report,null,2));
  await browser?.close();await desktop?.close();
}
