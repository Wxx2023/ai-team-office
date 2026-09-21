// Browser-only scene fixtures: never create tasks, meetings, staff or receipts on the server.
const {chromium}=require('playwright');
const {browserPath,baseUrl}=require('./qa_environment.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const out=path.join(__dirname,'_proof/scene-20260921');fs.mkdirSync(out,{recursive:true});
(async()=>{
 const browser=await chromium.launch({executablePath:browserPath,headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:1200,height:850}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/scene-test',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;background:#e4edf0;font:14px sans-serif}#host{height:100vh;position:relative}.ws-labels{position:absolute;inset:0;pointer-events:none}.ws-label{position:absolute;background:#18374a;color:white;border-radius:8px;padding:5px;font:12px sans-serif}.ws-label b,.ws-label span{display:block}#fixture{position:fixed;top:12px;left:12px;z-index:3}</style></head><body><div id="fixture">场景验收 · 模拟会议状态，不创建业务会议</div><div id="host"><div id="labels" class="ws-labels"></div></div></body></html>'}));
 await page.goto(baseUrl+'/scene-test');
 await page.evaluate(async()=>{
   const {createOffice}=await import('/3d/office3d.js');
   const ids=['chief','sales','agency','finance','hr','product','media','project','research'];
   const names=['AI幕僚长','销售客户','招商代理','财务经营','AI人事','产品技术','新媒体','项目督办','情报研究'];
   window.fixture={company:{profile_id:'scene-qa-fixture',company_name:'新材料科技 · 场景验收'},roles:ids.map((id,i)=>({id,name:names[i]})),tasks:[],organization:{active:null},settings:{enabled:true},engine:{},online:true};
   const {saveSceneConfig}=await import('/3d/scene-config.js');saveSceneConfig(fixture,{quality:'low'});
   window.testOffice=createOffice({host:document.getElementById('host'),labels:document.getElementById('labels'),state:fixture});
 });
 await page.waitForFunction(()=>testOffice.diagnostics().built,{},{timeout:60000});
 const diag=()=>page.evaluate(()=>testOffice.diagnostics());
 const initial=await diag();console.log("INITIAL",JSON.stringify({calls:initial.drawCalls,triangles:initial.triangles}));
 await page.screenshot({path:path.join(out,'office.png')});
 function bonesCorrect(d){for(const u of d.units){const b=u.bones;for(const side of ['Left','Right']){const hip=b[side+'UpLeg'],knee=b[side+'Leg'],foot=b[side+'Foot'];const f=u.forward||[0,0,1];assert.ok((knee[0]-hip[0])*f[0]+(knee[2]-hip[2])*f[2]>.15,`${u.id} ${side}: knee must face forwards`);assert.ok(foot[1]>=-.01,`${u.id} ${side}: ankle cannot sink below floor`);assert.ok(foot[1]<knee[1]-.15,`${u.id} ${side}: ankle below knee`);}}}
 bonesCorrect(initial);
 await page.evaluate(()=>{fixture={...fixture,scene_preview:true};testOffice.update(fixture)});
 await page.waitForFunction(()=>testOffice.diagnostics().units.some(u=>u.phase==='walking'),{},{timeout:15000});
 await page.waitForTimeout(2500);
 await page.screenshot({path:path.join(out,'arrival-walking.png')});
 await page.waitForTimeout(2000);
 await page.screenshot({path:path.join(out,'arrival-walking-2.png')});
 await page.waitForFunction(()=>testOffice.diagnostics().units.every(u=>u.phase==='seated'&&u.destination==='meeting'),{},{timeout:240000}).catch(async e=>{console.log("TIMEOUT",JSON.stringify(await diag()));throw e});
 const meeting=await diag();bonesCorrect(meeting);assert.deepEqual(meeting.units.map(u=>u.desk),initial.units.map(u=>u.desk));
 await page.screenshot({path:path.join(out,'meeting.png')});
 await page.evaluate(()=>{fixture={...fixture,scene_preview:false};testOffice.update(fixture)});
 await page.waitForFunction(()=>testOffice.diagnostics().units.some(u=>u.phase==='walking'),{},{timeout:15000});
 await page.waitForTimeout(2500);
 await page.screenshot({path:path.join(out,'return-walking.png')});
 await page.waitForFunction(()=>testOffice.diagnostics().units.every(u=>u.phase==='seated'&&u.destination==='office'),{},{timeout:240000}).catch(async e=>{console.log("TIMEOUT",JSON.stringify(await diag()));throw e});
 const returned=await diag();bonesCorrect(returned);
 returned.units.forEach((u,i)=>{assert.ok(Math.abs(u.position[0]-initial.units[i].position[0])<.001);assert.ok(Math.abs(u.position[2]-initial.units[i].position[2])<.001)});
 // Partial participant list and active-task truthfulness, without any model call.
 await page.evaluate(async()=>{const {saveSceneConfig}=await import('/3d/scene-config.js');saveSceneConfig(fixture,{reducedMotion:true});testOffice.configure();fixture={...fixture,organization:{active:{id:'meeting-fixture',participants:[{role:'product',id:'report-fixture',status:'running'}]}},tasks:[{id:'report-fixture',parent_id:'meeting-fixture',role:'product',status:'running',title:'测试汇报'}]};testOffice.update(fixture)});
 const partial=await diag();assert.deepEqual(partial.units.filter(u=>u.destination==='meeting').map(u=>u.id).sort(),['chief','product']);assert.equal(partial.units.find(u=>u.id==='product').speaking,true);
 await page.setViewportSize({width:430,height:900});await page.screenshot({path:path.join(out,'mobile.png')});
 const summary={initial,meeting,returned,partial,errors};fs.writeFileSync(path.join(out,'motion-qa.json'),JSON.stringify(summary,null,2));
 assert.equal(errors.length,0,errors.join('\n'));
 console.log(JSON.stringify({motion:'passed',legs:'forward and ankles below knees',return:'all original seats',participant_filter:'passed',render:{drawCalls:meeting.drawCalls,triangles:meeting.triangles,memory:meeting.memory},errors},null,2));
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
