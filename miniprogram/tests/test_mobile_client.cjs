'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'..');
const api=require('../utils/api');
const {createSubmission}=require('../utils/submission');
const future=()=>new Date(Date.now()+3600000).toISOString();
let requests=[];
function environment(){
  const store=new Map();requests=[];
  global.wx={
    getStorageSync:key=>store.has(key)?JSON.parse(JSON.stringify(store.get(key))):undefined,
    setStorageSync:(key,value)=>store.set(key,JSON.parse(JSON.stringify(value))),removeStorageSync:key=>store.delete(key),
    request:options=>requests.push(options),login:options=>options.success({code:'wechat-temporary-code'}),
    navigateTo:()=>{},switchTab:()=>{},pageScrollTo:()=>{},stopPullDownRefresh:()=>{}
  };
  api.initialize();return store;
}
function signed(){const store=environment();api.saveConnection('https://api.example.com',false);store.set('team.mobile.session.v1',{token:'test-device-token',origin:'https://api.example.com',expires_at:future(),user:{role:'owner'},capabilities:{write:true}});return store;}
function ok(index,value){requests[index].success({statusCode:200,data:value});}
test('formal connections require a bare HTTPS domain; tokens and paths cannot enter origins',()=>{
  environment();assert.equal(api.normalizeUrl(' HTTPS://API.EXAMPLE.COM/ '.toLowerCase(),false),'https://api.example.com');
  for(const value of ['http://api.example.com','https://example.com?token=abc','https://user:pass@example.com','https://example.com/path','https://example.com#secret','https://example.com\\evil','https://example.com:70000','http://192.168.1.2:8877'])assert.throws(()=>api.normalizeUrl(value,false));
  assert.throws(()=>api.normalizeUrl('http://127.0.0.1:8877',false));assert.equal(api.normalizeUrl('http://127.0.0.1:8877',true),'http://127.0.0.1:8877');
});
test('POST sends token only in header and preserves explicit request body',async()=>{
  signed();const body={title:'测试',client_request_id:'stable-id'};const p=api.post('/tasks',body);assert.equal(requests.length,1);assert.equal(requests[0].url,'https://api.example.com/api/mobile/v1/tasks');assert.equal(requests[0].header.Authorization,'Bearer test-device-token');assert.deepEqual(requests[0].data,body);ok(0,{id:'operation1'});assert.deepEqual(await p,{id:'operation1'});
});
test('HTTP business rejection never resolves as success',async()=>{
  signed();const p=api.post('/review',{});requests[0].success({statusCode:409,data:{error:'成果版本已经变化',code:'stale'}});await assert.rejects(p,e=>e.status===409&&e.message==='成果版本已经变化');
});
test('HTML or malformed successful replies are rejected',async()=>{
  signed();const p=api.request('/overview');requests[0].success({statusCode:200,data:'<html>bad gateway</html>'});await assert.rejects(p,/服务暂时无法完成/);
});
test('401 revokes local session and requires explicit rebind',async()=>{
  signed();const p=api.request('/overview');requests[0].success({statusCode:401,data:{error:'已撤销'}});await assert.rejects(p,e=>e.code==='AUTH_REQUIRED');assert.equal(api.session(),null);assert.equal(api.canWrite(),false);await assert.rejects(api.request('/team'),e=>e.status===401);assert.equal(requests.length,1);
});
test('expired token is not sent to the service',async()=>{
  const store=signed();const s=store.get('team.mobile.session.v1');s.expires_at='2020-01-01T00:00:00Z';store.set('team.mobile.session.v1',s);await assert.rejects(api.request('/overview'),e=>e.status===401);assert.equal(requests.length,0);assert.equal(api.session(),null);
});
test('switching server clears prior token/draft before new requests',async()=>{
  const store=signed();store.set(api.DRAFT,{payload:{title:'private draft'}});api.saveConnection('https://other.example.com',false);assert.equal(api.session(),null);assert.equal(store.has(api.DRAFT),false);await assert.rejects(api.request('/overview'),e=>e.status===401);assert.equal(requests.length,0);
});
test('late response from previous server cannot mutate the new connection',async()=>{
  signed();const p=api.request('/overview');api.saveConnection('https://other.example.com',false);ok(0,{company:{name:'old'}});await assert.rejects(p,e=>e.code==='CONNECTION_CHANGED');assert.equal(api.session(),null);
});
test('changing developer mode also invalidates the session',()=>{signed();api.saveConnection('https://api.example.com',true);assert.equal(api.session(),null);});
test('public development pairing never carries an existing token',async()=>{
  environment();api.saveConnection('http://127.0.0.1:8877',true);const p=api.bind('one-time-invite','联调设备');assert.equal(requests[0].header.Authorization,undefined);assert.equal(requests[0].url,'http://127.0.0.1:8877/api/mobile/v1/auth/pair');assert.equal(requests[0].data.invite_code,'one-time-invite');ok(0,{token:'new-device-token',expires_at:future(),user:{role:'owner'},capabilities:{write:true},company:{name:'虚构公司'}});await p;assert.equal(api.session().origin,'http://127.0.0.1:8877');
});
test('WeChat login code is exchanged through POST, never a URL',async()=>{
  environment();api.saveConnection('https://api.example.com',false);const p=api.bind('','手机');await new Promise(resolve=>setImmediate(resolve));assert.equal(requests[0].url,'https://api.example.com/api/mobile/v1/auth/wechat');assert.equal(requests[0].data.code,'wechat-temporary-code');ok(0,{token:'new',expires_at:future(),capabilities:{write:false}});await p;assert.equal(api.canWrite(),false);
});
test('late pairing reply does not store a token for a switched server',async()=>{
  environment();api.saveConnection('http://127.0.0.1:8877',true);const p=api.bind('invite','local');api.saveConnection('https://other.example.com',false);ok(0,{token:'old',expires_at:future()});await assert.rejects(p,e=>e.code==='CONNECTION_CHANGED');assert.equal(api.session(),null);
});
test('malformed pairing lifetime is rejected without saving credentials',async()=>{
  environment();api.saveConnection('http://127.0.0.1:8877',true);const p=api.bind('invite','local');ok(0,{token:'token',expires_at:'not a date'});await assert.rejects(p,e=>e.code==='INVALID_SESSION');assert.equal(api.session(),null);
});
test('logout clears local data even when revocation request fails',async()=>{
  const store=signed();store.set(api.DRAFT,{payload:{title:'pending'}});const p=api.logout();assert.equal(requests[0].url,'https://api.example.com/api/mobile/v1/logout');requests[0].fail({errMsg:'request:fail network'});assert.deepEqual(await p,{revoked:false});assert.equal(api.session(),null);assert.equal(store.has(api.DRAFT),false);
});
test('unsafe request paths cannot leak tokens to another domain or query',async()=>{
  signed();await assert.rejects(api.request('https://evil.example.com'),e=>e.code==='INVALID_PATH');await assert.rejects(api.request('/task?id=x&token=y'),e=>e.code==='INVALID_PATH');assert.equal(requests.length,0);
});
test('failed task request reuses its exact persisted ID and payload after page restart',async()=>{
  environment();let calls=[];const client={DRAFT:'draft',post:async(p,b)=>{calls.push(JSON.parse(JSON.stringify(b)));if(calls.length===1)throw Object.assign(new Error('timeout'),{code:'NETWORK_ERROR'});return {task_id:'task1'};}};
  const fields={title:'交办测试',instruction:'内部报告',owner:'sales'};const first=createSubmission(client,wx);const prepared=first.prepare(fields);await assert.rejects(first.submit(),/timeout/);assert.equal(first.get().sent,true);const restored=createSubmission(client,wx);assert.throws(()=>restored.prepare({...fields,title:'different'}),/尚未确认/);await restored.submit();assert.equal(calls.length,2);assert.deepEqual(calls[0],calls[1]);assert.equal(calls[0].client_request_id,prepared.payload.client_request_id);assert.equal(restored.get(),null);
});
test('double taps cannot submit a second concurrent assignment',async()=>{
  environment();let finish;let count=0;const client={DRAFT:'draft',post:()=>{count++;return new Promise(resolve=>finish=resolve);}};const sub=createSubmission(client,wx);sub.prepare({title:'一次'});const first=sub.submit();await assert.rejects(sub.submit(),/重复点击/);assert.equal(count,1);assert.throws(()=>sub.clear(),/等待/);finish({task_id:'task'});await first;
});
test('a definite validation rejection can be edited, while an ambiguous 409 remains pinned',async()=>{
  environment();let status=400;const client={DRAFT:'draft',post:async()=>{throw Object.assign(new Error('rejected'),{status});}};const sub=createSubmission(client,wx);sub.prepare({title:'one'});await assert.rejects(sub.submit());assert.equal(sub.get().sent,false);sub.prepare({title:'two'});status=409;await assert.rejects(sub.submit());assert.equal(sub.get().sent,true);assert.throws(()=>sub.prepare({title:'three'}),/尚未确认/);
});
test('all registered pages have real JS/WXML/JSON and bind only implemented event handlers',()=>{
  const config=JSON.parse(fs.readFileSync(path.join(root,'app.json'),'utf8'));assert.equal(config.tabBar.list.length,4);
  for(const name of config.pages){let page;const script=fs.readFileSync(path.join(root,name+'.js'),'utf8');const markup=fs.readFileSync(path.join(root,name+'.wxml'),'utf8');JSON.parse(fs.readFileSync(path.join(root,name+'.json'),'utf8'));const {createRequire}=require('node:module');vm.runInNewContext(script,{require:createRequire(path.join(root,name+'.js')),Page:config=>page=config,wx:global.wx,setTimeout,clearTimeout,console});assert.ok(page,name);for(const match of markup.matchAll(/\b(?:bind(?:tap|input|change)|catchtap)="([^"]+)"/g))assert.equal(typeof page[match[1]],'function',name+': '+match[1]);assert.ok(!/<(?:br|div|span)\b/.test(markup),'Native components only: '+name);}
});
test('project includes only public AppID and defaults to domain checks on',()=>{
  const config=JSON.parse(fs.readFileSync(path.join(root,'project.config.json'),'utf8'));assert.equal(config.appid,'wxdce8ba742025413d');assert.equal(config.setting.urlCheck,true);assert.ok(!Object.keys(config).some(k=>/secret|token/i.test(k)));assert.ok(fs.readFileSync(path.join(root,'pages/login/index.js'),'utf8').includes("baseUrl:''"));
});
test('switching company clears cached rendered business records before the next fetch',()=>{
  const store=signed();const view=require('../utils/view');const page={data:{tasks:[{title:'old company'}],contacts:[{name:'old client'}]},setData(value){Object.assign(this.data,value);}};view.start(page);const first=store.get('team.mobile.session.v1');api.clearSession();store.set('team.mobile.session.v1',{...first,company:{profile_id:'different-company'}});view.start(page);assert.deepEqual(page.data.tasks,[]);assert.deepEqual(page.data.contacts,[]);
});
test('capsule geometry reserves system navigation space and handles zero-sized legacy measurements',()=>{
  const fx=require('../utils/effects');const g=fx.geometry({windowWidth:390,windowHeight:780,statusBarHeight:47},{left:286,top:51,width:88,height:32});assert.ok(g.titleWidth+16<286);assert.ok(g.navBottom>=83);const old=fx.geometry({windowWidth:320,windowHeight:568,statusBarHeight:20},{width:0,top:0});assert.ok(old.navTop>=20);assert.ok(old.titleWidth+16<320);
});
test('task filters use actual operation and queue states without fabricating records',()=>{
 const {filterTasks}=require('../utils/view');const items=[{id:'a',status:'completed',operation_status:'awaiting_review'},{id:'b',status:'running'},{id:'c',status:'waiting_input'}];assert.deepEqual(filterTasks(items,'review').map(x=>x.id),['a']);assert.deepEqual(filterTasks(items,'running').map(x=>x.id),['b']);assert.deepEqual(filterTasks(items,'waiting').map(x=>x.id),['c']);assert.deepEqual(filterTasks(items,'delivered').map(x=>x.id),['a']);assert.equal(filterTasks(items,'all').length,3);
});
test('task search is case-insensitive and combines with the selected status',()=>{
 const {filterTasks}=require('../utils/view');const items=[{id:'a',title:'ACME briefing',role:'sales',status:'running'},{id:'b',title:'ACME report',status:'completed'}];assert.deepEqual(filterTasks(items,'running','acme').map(x=>x.id),['a']);assert.equal(filterTasks(items,'waiting','acme').length,0);assert.deepEqual(filterTasks(items,'all','sales').map(x=>x.id),['a']);
});
function effectsComponent(){
 environment();let definition;const file=path.join(root,'components/office-effects/index.js');const {createRequire}=require('node:module');vm.runInNewContext(fs.readFileSync(file,'utf8'),{require:createRequire(file),Component:d=>definition=d,wx:global.wx,setTimeout,clearTimeout,Date,console});const instance={data:JSON.parse(JSON.stringify(definition.data)),setData(v){Object.assign(this.data,v);},triggerEvent(){}};Object.entries(definition.methods).forEach(([k,v])=>instance[k]=v.bind(instance));return instance;
}
test('native back navigation respects page depth and returns to today when needed',()=>{
 const c=effectsComponent();let back=0,tab=0;wx.navigateBack=()=>back++;wx.switchTab=()=>tab++;c.data.canBack=true;c.back();assert.equal(back,1);assert.equal(tab,0);c.data.canBack=false;c.back();assert.equal(tab,1);
});
test('new device defaults to simple feedback with no canvas or draggable overlay',()=>{
 const c=effectsComponent();c.readPreference();assert.equal(c.data.enabled,false);const markup=fs.readFileSync(path.join(root,'components/office-effects/index.wxml'),'utf8');assert.ok(!markup.includes('<canvas'));assert.ok(!markup.includes('catchtouchmove'));
});
test('navigation scroll tracking only changes the border state when necessary',()=>{
 const c=effectsComponent();let updates=0;const original=c.setData;c.setData=function(value){updates++;original.call(this,value);};c.scroll(100);c.scroll(200);c.scroll(900);assert.equal(updates,1);assert.equal(c.data.scrolled,true);c.scroll(0);assert.equal(updates,2);
});
test('feedback preference persists without starting decorative timers',()=>{
 const c=effectsComponent();c.toggle();assert.equal(c.data.enabled,true);assert.equal(wx.getStorageSync('team.mobile.motion.v1'),true);c.toggle();assert.equal(c.data.enabled,false);assert.equal(wx.getStorageSync('team.mobile.motion.v1'),false);
});
test('scroll visual updates are bounded to 20fps while business page handlers remain active',()=>{
  const decorate=require('../utils/effects-page');let effectsCount=0,businessCount=0;const config=decorate({data:{},onPageScroll(){businessCount++;}});const page={selectComponent:()=>({scroll(){effectsCount++;}})};for(let i=0;i<50;i++)config.onPageScroll.call(page,{scrollTop:i});assert.equal(effectsCount,1);assert.equal(businessCount,50);
});
test('forms and acceptance stay flat and have no floating action overlay',()=>{
  for(const name of ['login','delegate','task','contacts']){const source=fs.readFileSync(path.join(root,'pages',name,'index.wxml'),'utf8');assert.ok(source.includes('floating="{{false}}"'));assert.ok(!source.includes('<roll-card'));}
  const today=fs.readFileSync(path.join(root,'pages/today/index.wxml'),'utf8');assert.ok(!today.includes('<roll-card'));assert.ok(today.includes('bindmotionchange="onVisualMode"'));
});
test('a truncated mobile report cannot be accepted even through a direct page action',async()=>{
  signed();let config;const file=path.join(root,'pages/task/index.js');const {createRequire}=require('node:module');vm.runInNewContext(fs.readFileSync(file,'utf8'),{require:createRequire(file),Page:value=>config=value,wx:global.wx,console});const page={data:{busy:false,operation:{id:'op',result_hash:'current'},task:{report_truncated:true},note:''},setData(values){Object.assign(this.data,values);}};await config.review.call(page,{currentTarget:{dataset:{action:'accept'}}});assert.match(page.data.error,/阅读全文后验收/);assert.equal(requests.length,0);
});
function nativePage(name){
  let config;const file=path.join(root,'pages',name,'index.js');const {createRequire}=require('node:module');
  vm.runInNewContext(fs.readFileSync(file,'utf8'),{require:createRequire(file),Page:value=>config=value,wx:global.wx,console});
  const page={data:JSON.parse(JSON.stringify(config.data)),setData(value){Object.assign(this.data,value);}};
  Object.entries(config).forEach(([key,value])=>{if(typeof value==='function')page[key]=value.bind(page);});return page;
}
test('privacy information is reachable from login and mine without authentication',()=>{
  environment();const routes=[];wx.navigateTo=value=>routes.push(value.url);
  for(const name of ['login','mine']){const page=nativePage(name);page.privacy();assert.ok(fs.readFileSync(path.join(root,'pages',name,'index.wxml'),'utf8').includes('bindtap="privacy"'));}
  assert.deepEqual(routes,['/pages/privacy/index','/pages/privacy/index']);assert.equal(requests.length,0);
  const config=JSON.parse(fs.readFileSync(path.join(root,'app.json'),'utf8'));assert.ok(config.pages.includes('pages/privacy/index'));
  assert.equal(config.requiredPrivateInfos,undefined);assert.equal(config.permission,undefined);
});
test('opening privacy information reads local connection only without auth requests or new storage',()=>{
  const store=environment();api.saveConnection('https://company.example.com',false);let loginCalls=0,privacyCalls=0;
  wx.login=()=>loginCalls++;wx.openPrivacyContract=()=>privacyCalls++;
  const before=JSON.stringify([...store.entries()]);const page=nativePage('privacy');page.onShow();
  assert.equal(page.data.origin,'https://company.example.com');assert.equal(loginCalls,0);assert.equal(privacyCalls,0);assert.equal(requests.length,0);assert.equal(JSON.stringify([...store.entries()]),before);
});
test('privacy page does not render an invalid or credential-bearing stored origin',()=>{
  const store=environment();store.set('team.mobile.connection.v1',{baseUrl:'https://user:secret@example.com?token=private',development:false});
  const page=nativePage('privacy');page.onShow();assert.match(page.data.origin,/地址无效/);assert.ok(!JSON.stringify(page.data).includes('secret'));assert.equal(requests.length,0);
});
test('platform privacy unavailable or failed is not reported as publication or consent',()=>{
  const store=environment();const before=JSON.stringify([...store.entries()]);const page=nativePage('privacy');page.platformPrivacy();
  assert.match(page.data.platformMessage,/无法打开/);assert.equal(page.data.opening,false);
  let calls=0;wx.openPrivacyContract=options=>{calls++;options.fail({errMsg:'internal failure'});};page.platformPrivacy();
  assert.equal(calls,1);assert.match(page.data.platformMessage,/尚不能核验/);assert.ok(!page.data.platformMessage.includes('internal failure'));assert.equal(page.data.opening,false);assert.equal(JSON.stringify([...store.entries()]),before);assert.equal(requests.length,0);
});
test('platform privacy is opened only on explicit action and creates no consent record',()=>{
  const store=environment();let finish,calls=0;wx.openPrivacyContract=options=>{calls++;finish=options.success;};
  const before=JSON.stringify([...store.entries()]);const page=nativePage('privacy');page.onShow();assert.equal(calls,0);
  page.platformPrivacy();page.platformPrivacy();assert.equal(calls,1);assert.equal(page.data.opening,true);finish();
  assert.match(page.data.platformMessage,/不代表你已授权/);assert.equal(page.data.opening,false);assert.equal(JSON.stringify([...store.entries()]),before);assert.equal(requests.length,0);
});
test('changing a service address requires a fresh trusted-address confirmation',()=>{
  environment();const page=nativePage('login');page.data.baseUrl='https://old.example.com';page.data.trusted=true;
  page.input({currentTarget:{dataset:{field:'deviceName'}},detail:{value:'新设备名称'}});assert.equal(page.data.trusted,true);
  page.input({currentTarget:{dataset:{field:'baseUrl'}},detail:{value:'https://new.example.com'}});assert.equal(page.data.trusted,false);assert.equal(requests.length,0);
});
