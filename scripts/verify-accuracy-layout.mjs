import {chromium,expect} from '@playwright/test';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const data=JSON.parse(await readFile('backend/data/accuracy-demo-evidence/layout-profile.json','utf8'));
const browser=await chromium.launch({channel:'chrome',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
const errors=[];page.on('pageerror',e=>errors.push(e.message));
try{
 await page.goto('http://127.0.0.1:5174/sign-in');
 await page.getByLabel('Email',{exact:true}).fill(data.email);await page.getByLabel('Password',{exact:true}).fill('SyntheticDemo!2026');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByRole('heading',{name:'Choose a workspace'})).toBeVisible();
 await page.goto(`http://127.0.0.1:5174/workspace/${data.workspace_id}`);
 await page.getByRole('button',{name:'Research Team',exact:true}).click();
 const history=page.locator('.team-workflow').filter({has:page.getByRole('heading',{name:'Agent collaboration and learning',exact:true})});
 await expect(history.getByText('Loading feedback and task provenance...')).toBeHidden({timeout:15000});
 await expect(history.locator('summary').filter({hasText:/Reviewed feedback \([1-9]/})).toBeVisible();
 await history.locator('summary').filter({hasText:'Typed agent tasks and validation'}).click();
 await history.locator('summary').filter({hasText:'Evidence, handoff and validation contract'}).first().click();
 await history.screenshot({path:'docs/agent-accuracy-evidence/task-contracts.png'});
 await page.setViewportSize({width:390,height:844});
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await history.screenshot({path:'docs/agent-accuracy-evidence/mobile-contracts.png'});
 assert.deepEqual(errors,[]);
 const report={desktop_contract_panel:true,mobile_expanded_contract_no_horizontal_overflow:true,javascript_errors:errors.length};
 await writeFile('docs/agent-accuracy-evidence/layout.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report));
}finally{await browser.close()}
