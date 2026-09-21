const {chromium}=require('playwright');
const {browserPath,baseUrl}=require('./qa_environment.cjs');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const out=path.join(__dirname,'_proof/human-20260921');fs.mkdirSync(out,{recursive:true});
(async()=>{
 const browser=await chromium.launch({executablePath:browserPath,headless:true});
 try {
  const page=await browser.newPage({viewport:{width:1440,height:960}}),errors=[],failed=[],writes=[],consoleErrors=[];
  const actual=await page.request.get(baseUrl+'/office3d.html');const csp=actual.headers()['content-security-policy'];assert.ok(csp?.includes("connect-src 'self'"),'Use actual production CSP');
  page.on('console',m=>{if(m.type()==='error')consoleErrors.push(m.text())});
  page.on('pageerror',e=>errors.push(e.message));page.on('response',r=>{if(r.status()>=400)failed.push([r.status(),r.url()])});page.on('request',r=>{if(r.method()!=='GET')writes.push(r.url())});
  await page.route('**/human-qa',r=>r.fulfill({contentType:'text/html',headers:{'Content-Security-Policy':csp},body:'<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;font:14px sans-serif}#host{height:100vh;position:relative}.ws-labels{position:absolute;inset:0;pointer-events:none}.ws-label{position:absolute;background:#18374acc;color:white;padding:5px;border-radius:6px}.ws-label b,.ws-label span{display:block}</style></head><body><div id="host"><div id="labels" class="ws-labels"></div></div></body></html>'}));
  await page.goto(baseUrl+'/human-qa');
  await page.evaluate(async()=>{
   const {createOffice}=await import('/3d/office3d.js');const {saveSceneConfig}=await import('/3d/scene-config.js');
   const ids=['chief','sales','agency','finance','hr','product','media','project','research'],names=['AI幕僚长','销售客户','招商代理','财务经营','AI人事','产品技术','新媒体','项目督办','情报研究'];
   window.fixture={company:{profile_id:'human-qa',company_name:'AI团队 · 商务人物验收'},roles:ids.map((id,i)=>({id,name:names[i]})),tasks:[],organization:{active:null},settings:{enabled:true},online:true};
   saveSceneConfig(fixture,{quality:'low',reducedMotion:false});window.office=createOffice({host:document.getElementById('host'),labels:document.getElementById('labels'),state:fixture});
  });
  await page.waitForFunction(()=>office.diagnostics().built,null,{timeout:120000});
  const diag=()=>page.evaluate(()=>office.diagnostics());
  const initial=await diag();assert.equal(initial.units.length,9);assert.ok(initial.units.every(u=>u.humanAvatar));assert.equal(new Set(initial.units.map(u=>u.character)).size,2);
  function checkLegs(d){for(const u of d.units)for(const side of ['Left','Right']){
   const h=u.bones[side+'UpLeg'],k=u.bones[side+'Leg'],f=u.bones[side+'Foot'];
   assert.ok((k[0]-h[0])*u.forward[0]+(k[2]-h[2])*u.forward[2]>.2,u.id+' forward knee');
   assert.ok(f[1]>=0 && f[1]<k[1]-.2,u.id+' grounded lower leg');
  }}checkLegs(initial);
  function checkHands(d){for(const u of d.units)for(const side of ['Left','Right']){
   const h=u.bones[side+'Hand'];assert.ok(h[1]>.79&&h[1]<.85,u.id+' wrist above keyboard');
   assert.ok(Math.abs(h[2]-u.desk[2]+.32)<.035,u.id+' wrist reaches near edge');
  }}checkHands(initial);
  await page.evaluate(()=>office.view('office'));await page.waitForTimeout(500);await page.screenshot({path:path.join(out,'office.png')});
  await page.evaluate(()=>office.view('detail'));await page.waitForTimeout(500);await page.screenshot({path:path.join(out,'workstation-close.png')});
  await page.evaluate(()=>office.select('hr'));await page.waitForTimeout(500);
  const focused=await diag(),head=focused.units.find(u=>u.id==='hr').bones.Head;
  assert.equal(focused.selected,'hr');assert.equal(focused.detailView,true);
  assert.ok(Math.hypot(...focused.camera.target.map((x,i)=>x-head[i]))<.2,'near view must frame selected employee');
  await page.screenshot({path:path.join(out,'selected-employee.png')});
  await page.evaluate(()=>{office.select('chief');office.view('office')});
  if(!process.env.QA_STILL_ONLY){
   await page.evaluate(()=>{fixture.scene_preview=true;office.update(fixture)});
   await page.waitForFunction(()=>office.diagnostics().units.some(u=>u.phase==='walking'),null,{timeout:30000});
   await page.waitForTimeout(2200);const walking=await diag();await page.screenshot({path:path.join(out,'walking.png')});
   await page.waitForFunction(()=>office.diagnostics().units.every(u=>u.phase==='seated'&&u.destination==='meeting'),null,{timeout:240000});
   const meeting=await diag();checkLegs(meeting);assert.deepEqual(meeting.units.map(u=>u.desk),initial.units.map(u=>u.desk));
   await page.screenshot({path:path.join(out,'meeting.png')});
   await page.evaluate(()=>{fixture.scene_preview=false;office.update(fixture)});
   await page.waitForFunction(()=>office.diagnostics().units.every(u=>u.phase==='seated'&&u.destination==='office'),null,{timeout:240000});
   const returned=await diag();checkLegs(returned);checkHands(returned);returned.units.forEach((u,i)=>assert.ok(Math.hypot(u.position[0]-initial.units[i].position[0],u.position[2]-initial.units[i].position[2])<.001));
   fs.writeFileSync(path.join(out,'motion.json'),JSON.stringify({initial,walking,meeting,returned},null,2));
  }
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({initial,errors,failed,writes,consoleErrors,csp},null,2));
  assert.deepEqual(consoleErrors,[],'Console texture/CSP failures must fail QA');assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);assert.deepEqual(writes,[]);
  console.log(JSON.stringify({passed:true,characters:initial.units.map(u=>u.character),calls:initial.drawCalls,triangles:initial.triangles,errors,failed,writes,consoleErrors,csp}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
