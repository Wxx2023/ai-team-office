const fs=require('fs'),path=require('path');
const {chromium}=require('playwright');
const {browserPath,baseUrl}=require('./qa_environment.cjs');
(async()=>{
 fs.mkdirSync(path.join(__dirname,'_archive/commercial-pilot-20260920'),{recursive:true});
 const browser=await chromium.launch({executablePath:browserPath,headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(baseUrl+'/#company');await page.locator('#pilot-company-form').waitFor();
  await page.screenshot({path:path.join(__dirname,'_archive/commercial-pilot-20260920/live-company-settings.png'),fullPage:true});
  const views=['today','operations','library','team','tasks','hr','projects','ask','approvals','company'];
  for(const view of views){await page.locator(`#nav [data-view=${view}]`).click();await page.waitForFunction(()=>document.getElementById('content').textContent.length>40)}
  await page.locator('#nav [data-view=today]').click();await page.locator('#office-3d-host canvas').waitFor({timeout:20000});
  await page.screenshot({path:path.join(__dirname,'_archive/commercial-pilot-20260920/live-office-preserved.png'),fullPage:true});
  if(errors.length)throw Error(JSON.stringify(errors));
  const result={ok:true,views:views.length,office_3d_preserved:true,page_errors:errors,write_actions:0};
  fs.writeFileSync(path.join(__dirname,'_archive/commercial-pilot-20260920/live-ui.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
