/* Opt-in live smoke check: creates an internal work item; may use model quota. */
const fs=require('fs'),path=require('path');
const {chromium}=require('playwright');
const {browserPath,baseUrl}=require('./qa_environment.cjs');
const out=path.join(__dirname,'_archive/team-upgrade-20260920');
(async()=>{
 if(process.env.AI_OFFICE_ALLOW_WRITE_QA!=='1')throw Error('This QA creates a task and may consume model quota. Set AI_OFFICE_ALLOW_WRITE_QA=1 only for an authorized target instance.');
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,executablePath:browserPath});
 try{
  const page=await browser.newPage({viewport:{width:1500,height:980}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(baseUrl+'/#operations');
  await page.locator('.operations-page').waitFor();
  const title='当前项目口径核对与三项内部改进';
  let snapshot=await page.evaluate(async()=>fetch('/api/state').then(r=>r.json()));
  let item=snapshot.operations.items.find(x=>x.title===title);
  let created=false;
  if(!item){
   if(!await page.locator('.op-compose').getAttribute('open')) await page.locator('.op-compose>summary').click();
   const form=page.locator('#operation-create-form');
   await form.locator('[name=title]').fill(title);
   await form.locator('[name=owner]').selectOption('project');
   await form.locator('[name=priority]').selectOption('high');
   await form.locator('[name=instruction]').fill('读取本次资料快照中的当前董事长口径，交付一份公司现行项目与团队工作核对表。逐项覆盖当前已登记的重要项目、渠道合作、已暂停事项、停售产品及现行合作政策；区分董事长登记、已核实凭据、历史材料和待补信息。与旧记录冲突时写明依据和更新时点。提出最多3项可在内部开展、能验收的改进，注明建议负责岗位、具体交付物和前提，期限无依据则待确认。本次由你独立完成，不发起同事请教，不申请新员工，不自动批准经验，不对外联系。');
   await form.locator('[name=deliverable]').fill('一份中文核对表：事项、当前状态、依据、证据边界、待补材料；附最多3项具体内部改进。');
   await form.locator('[name=acceptance]').fill('保留当前台账中的重要项目且不虚构订单；采用最新用户登记而不把签约等同凭证核实；区分对外口径批准与具体账号发布授权；不给停售产品安排销售；每项结论可追溯来源；不填写无依据期限。');
   const response=page.waitForResponse(r=>r.url().endsWith('/api/operations')&&r.request().method()==='POST');
   await form.locator('button[type=submit]').click();
   const res=await response,body=await res.json();
   if(res.status()!==201)throw new Error('Create failed: '+JSON.stringify(body));
   item=body;created=true;
   await page.locator(`[data-op-edit="${item.id}"]`).waitFor();
  }
  const views=[];
  for(const name of ['operations','team','tasks','hr','projects','ask','approvals','library','today']){
   await page.locator(`#nav button[data-view="${name}"]`).click();
   await page.locator('#content h1').waitFor();
   views.push(await page.evaluate(name=>({name,heading:document.querySelector('#content h1').textContent,overflow:document.documentElement.scrollWidth>window.innerWidth}),name));
  }
  await page.locator('#nav button[data-view="operations"]').click();
  await page.locator('.operations-page').waitFor();
  await page.locator(`[data-op-edit="${item.id}"]`).click();
  await page.locator('#operation-edit-form input[name=due_at]').waitFor();
  await page.locator('#detail-dialog [data-close]').click();
  const from=page.locator('[data-op-from-approval]').first();
  if(await from.count()){
   await from.click();await page.locator('#detail-dialog #operation-create-form').waitFor();
   await page.locator('#detail-dialog [data-close]').click();
  }
  await page.screenshot({path:path.join(out,'execution-live-desktop.png'),fullPage:false});
  await page.setViewportSize({width:430,height:930});
  const mobile=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth}));
  await page.screenshot({path:path.join(out,'execution-live-mobile.png'),fullPage:false});
  const result={created,operation_id:item.id,task_id:item.task_id,views,mobile,errors,accepted:false,checked_at:new Date().toISOString()};
  fs.writeFileSync(path.join(out,'live-ui.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
  if(errors.length||views.some(x=>x.overflow)||mobile.scroll>mobile.width)process.exitCode=1;
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
