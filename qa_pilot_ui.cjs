/* Test the distributed ZIP itself; synthetic company only, no inference. */
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const {chromium}=require('playwright');
const {python,browserPath}=require('./qa_environment.cjs');
const root=__dirname,proof=path.join(root,'_archive/commercial-pilot-20260920');
const delay=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 fs.mkdirSync(proof,{recursive:true});
 const sandbox=fs.mkdtempSync(path.join(os.tmpdir(),'ai-pilot-package-'));
 fs.mkdirSync(path.join(sandbox,'program'),{recursive:true});
 const zip=process.env.AI_OFFICE_PILOT_ZIP||path.join(root,'../商业试点交付包/企业AI团队工作台-0.2.0-pilot.1.zip');
 const extract=cp.spawnSync(python,['-m','zipfile','-e',zip,path.join(sandbox,'program')],{windowsHide:true});
 if(extract.status!==0)throw Error('ZIP extraction failed');
 const program=path.join(sandbox,'program/企业AI团队工作台');
 const listener=net.createServer();await new Promise(r=>listener.listen(0,'127.0.0.1',r));const port=listener.address().port;await new Promise(r=>listener.close(r));
 const source=path.join(sandbox,'business'),library=path.join(sandbox,'library');fs.mkdirSync(library,{recursive:true});
 fs.writeFileSync(path.join(library,'测试资料.md'),'# 虚构企业\n仅用于试点安装验收，没有真实客户资料。');
 const errors=[],requests=[],proc=cp.spawn(python,[path.join(program,'server.py')],{cwd:program,env:{...process.env,AI_OFFICE_PORT:String(port),AI_OFFICE_DATA:path.join(sandbox,'runtime'),PYTHONIOENCODING:'utf-8'},windowsHide:true,stdio:['ignore','pipe','pipe']});
 let logs='';proc.stdout.on('data',d=>logs+=d);proc.stderr.on('data',d=>logs+=d);
 let browser;
 try{
  const base='http://127.0.0.1:'+port;
  let ready=false;for(let i=0;i<60;i++){try{ready=(await(await fetch(base+'/api/health')).json()).ok;if(ready)break}catch{}await delay(200)}
  if(!ready)throw Error('isolated package failed to start: '+logs);
  browser=await chromium.launch({executablePath:browserPath,headless:true});
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  page.on('pageerror',e=>errors.push(e.message));page.on('requestfailed',r=>requests.push(r.url()));
  await page.goto(base);await page.locator('#pilot-company-form').waitFor();
  const form=page.locator('#pilot-company-form');
  await form.locator('[name=company_name]').fill('虚构工业企业 · 安装验收');
  await form.locator('[name=admin_name]').fill('测试管理员');
  await form.locator('[name=library_root]').fill(library);await form.locator('[name=source_root]').fill(source);
  await form.locator('[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#company-brand')?.textContent==='虚构工业企业 · 安装验收');
  await page.locator('#pilot-price-form').locator('summary').count();
  const snapshot=await(await fetch(base+'/api/state')).json();
  if(snapshot.settings.enabled||snapshot.projects.length||snapshot.candidates.length||snapshot.task_stats.total||snapshot.company.status!=='ready')throw Error('fresh company isolation failed');
  if(snapshot.company.company_name!=='虚构工业企业 · 安装验收'||path.resolve(snapshot.company.source_root)!==path.resolve(source)||path.resolve(snapshot.company.library_root)!==path.resolve(library))throw Error('company source roots are not isolated');
  await page.screenshot({path:path.join(proof,'pilot-company-desktop.png'),fullPage:true});
  await page.locator('details').filter({has:page.locator('#pilot-price-form')}).locator('summary').click();
  const price=page.locator('#pilot-price-form');
  await price.locator('[name=model]').fill('fixture-model');await price.locator('[name=effective_date]').fill('2026-09-20');
  for(const key of ['input_per_million','cached_input_per_million','output_per_million'])await price.locator('[name='+key+']').fill('1');
  await price.locator('[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#content').textContent.includes('fixture-model'));
  await page.setViewportSize({width:390,height:844});await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:path.join(proof,'pilot-company-mobile.png'),fullPage:true});
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
  await page.setViewportSize({width:1440,height:1000});await page.locator('#nav [data-view=today]').click();await page.locator('text=标准试点工作视图').waitFor();
  await page.screenshot({path:path.join(proof,'pilot-standard-office.png'),fullPage:true});
  const finalSnapshot=await(await fetch(base+'/api/state')).json();
  if(finalSnapshot.company.profile_id!==snapshot.company.profile_id||finalSnapshot.projects.length||finalSnapshot.candidates.length||finalSnapshot.task_stats.total||finalSnapshot.settings.enabled)throw Error('fresh company unexpectedly acquired tasks or business data');
  if(errors.length||requests.length||overflow)throw Error(JSON.stringify({errors,requests,overflow}));
  const result={ok:true,source:'distributed ZIP',inference:'none',package_empty:true,company_init:'browser form',price_version:'browser form',local_only:true,desktop_mobile:true,overflow,errors,requests};
  fs.writeFileSync(path.join(proof,'pilot-ui.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{if(browser)await browser.close();proc.kill();await new Promise(r=>{if(proc.exitCode!==null)return r();proc.once('exit',r)});fs.writeFileSync(path.join(proof,'pilot-package-server.log'),logs);const resolved=fs.realpathSync(sandbox),temporaryRoot=fs.realpathSync(os.tmpdir());if(path.dirname(resolved)!==temporaryRoot||!path.basename(resolved).startsWith('ai-pilot-package-'))throw Error('Refusing unexpected cleanup path');fs.rmSync(resolved,{recursive:true,force:true})}
})().catch(e=>{console.error(e);process.exitCode=1});
