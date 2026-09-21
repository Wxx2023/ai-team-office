const {chromium}=require('playwright');
const {browserPath,baseUrl}=require('./qa_environment.cjs');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const out=path.join(__dirname,'_proof/scene-20260921');
(async()=>{
 const browser=await chromium.launch({executablePath:browserPath,headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[],posts=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(r.method()==='POST')posts.push(r.url())});
 const state=await (await page.request.get(baseUrl+'/api/state')).json();
 state.company={...state.company,profile_id:'scene-ui-qa',company_name:'场景界面验收企业'};state.organization.active=null;
 await page.route('**/api/state',r=>r.fulfill({json:state}));
 await page.addInitScript(()=>{localStorage.setItem('ai-office:scene:v1:scene-ui-qa',localStorage.getItem('ai-office:scene:v1:scene-ui-qa')||JSON.stringify({quality:'low',reducedMotion:true}));});
 await page.goto(baseUrl+'/#today');
 await page.waitForFunction(()=>typeof office3d!=='undefined'&&office3d?.diagnostics().built,{},{timeout:60000});
 await page.locator('.office-section').screenshot({path:path.join(out,'integrated-office.png')});
 await page.getByText('场景设置',{exact:true}).click();
 await page.locator('[name=companyName]').fill('QA 企业品牌');
 // Rendering the real view again must not destroy the unsaved form.
 await page.evaluate(()=>render());assert.equal(await page.locator('[name=companyName]').inputValue(),'QA 企业品牌');
 await page.locator('[name=template]').selectOption('creative');
 await page.getByRole('button',{name:'保存场景',exact:true}).click();
 await page.getByText('场景设置',{exact:true}).click();
 await page.getByRole('button',{name:'预览会议室',exact:true}).click();
 await page.waitForFunction(()=>office3d.diagnostics().units.every(u=>u.destination==='meeting'&&u.phase==='seated'));
 await page.locator('.office-section').screenshot({path:path.join(out,'integrated-meeting.png')});
 await page.locator('[data-office-role="product"]').click();
 assert.match(await page.locator('#office-inspector-host').innerText(),/产品/);
 await page.getByRole('button',{name:'退出预览',exact:true}).click();
 await page.waitForFunction(()=>office3d.diagnostics().units.every(u=>u.destination==='office'));
 await page.reload();await page.waitForFunction(()=>office3d?.diagnostics().built,{},{timeout:60000});
 await page.getByText('场景设置',{exact:true}).click();assert.equal(await page.locator('[name=companyName]').inputValue(),'QA 企业品牌');assert.equal(await page.locator('[name=template]').inputValue(),'creative');
 await page.setViewportSize({width:430,height:900});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'mobile horizontal overflow');
 await page.locator('.office-section').screenshot({path:path.join(out,'integrated-mobile.png')});
 await page.goto(baseUrl+'/office3d.html');await page.locator('#loading').waitFor({state:'detached',timeout:60000});
 await page.getByRole('button',{name:'预览开会',exact:true}).click();assert.equal(await page.locator('canvas').getAttribute('data-scene'),'meeting');await page.getByRole('button',{name:'结束预览',exact:true}).click();
 await page.getByText('场景设置',{exact:true}).click();assert.equal(await page.locator('[name=companyName]').inputValue(),'QA 企业品牌');
 await page.setViewportSize({width:844,height:390});await page.getByRole('button',{name:'保存场景',exact:true}).scrollIntoViewIfNeeded();
 const box=await page.getByRole('button',{name:'保存场景',exact:true}).boundingBox();assert.ok(box.y+box.height<=390);
 await page.setViewportSize({width:1440,height:1000});await page.getByText('场景设置',{exact:true}).click();
 await page.getByRole('button',{name:'研发室',exact:true}).click();await page.screenshot({path:path.join(out,'creative-lab.png')});
 assert.equal(posts.length,0,'UI preview must never write business data');assert.equal(errors.length,0,errors.join('\n'));
 const result={controls:'passed',draft_survives_render:true,preview_and_return:true,employee_selection:true,persistence_and_fullscreen:true,mobile_no_overflow:true,landscape_save_reachable:true,posts,errors};
 fs.writeFileSync(path.join(out,'ui-qa.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));
 }finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
