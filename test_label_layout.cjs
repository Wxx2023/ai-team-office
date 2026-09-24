const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const mod=import('data:text/javascript;base64,'+fs.readFileSync(path.join(__dirname,'dist/3d/label-layout.js')).toString('base64'));
const item=(id,extra={})=>({id,x:260,y:200,width:120,height:44,z:0,...extra});

test('dense labels never overlap, selected and speakers precede idle staff',async()=>{
  const {layoutOfficeLabels}=await mod;
  const input=[item('idle'),item('working',{working:true}),item('speaker',{speaking:true}),item('selected',{selected:true})];
  const output=layoutOfficeLabels(input,{width:520,height:400},{maxVisible:3});
  assert.equal(output.find(p=>p.id==='selected').visible,true);
  assert.equal(output.find(p=>p.id==='speaker').visible,true);
  assert.equal(output.find(p=>p.id==='idle').visible,false);
  const visible=output.filter(p=>p.visible);
  for(let i=0;i<visible.length;i++)for(let j=i+1;j<visible.length;j++) {
    const a=visible[i].rect,b=visible[j].rect;
    assert.ok(!(a.l<b.r&&a.r>b.l&&a.t<b.b&&a.b>b.t));
  }
  assert.deepEqual(output,layoutOfficeLabels(input,{width:520,height:400},{maxVisible:3}));
});

test('viewport edges, hidden objects and unavailable space never produce clipped labels',async()=>{
  const {layoutOfficeLabels}=await mod;
  const input=[item('near-edge',{x:30,y:20,selected:true}),item('behind',{z:2}),item('outside',{x:-10}),item('huge',{width:1000})];
  const output=layoutOfficeLabels(input,{width:220,height:160});
  assert.equal(output.find(p=>p.id==='near-edge').visible,true);
  assert.equal(output.find(p=>p.id==='behind').visible,false);
  assert.equal(output.find(p=>p.id==='outside').visible,false);
  assert.equal(output.find(p=>p.id==='huge').visible,false);
  for(const p of output.filter(p=>p.visible))assert.ok(p.rect.l>=8&&p.rect.r<=212&&p.rect.t>=8&&p.rect.b<=152);
  assert.ok(layoutOfficeLabels(input,{width:0,height:0}).every(p=>!p.visible));
});

test('reserved overlays and crowded narrow canvases suppress lower priority labels',async()=>{
  const {layoutOfficeLabels}=await mod;
  const items=Array.from({length:20},(_,i)=>item(String(i),{x:190,y:160,selected:i===19}));
  const result=layoutOfficeLabels(items,{width:300,height:300},{maxVisible:2,reservedRects:[{l:0,r:100,t:0,b:300}]});
  assert.equal(result.find(p=>p.id==='19').visible,true);
  assert.ok(result.filter(p=>p.visible).length<=2);
  assert.ok(result.filter(p=>p.visible).every(p=>p.rect.l>=105));
});

test('persistent labels keep every role across distance, behind-camera and crowded views',async()=>{
  const {layoutOfficeLabels}=await mod;
  const input=Array.from({length:16},(_,i)=>item('role-'+i,{x:420,y:400,width:i>9?220:95,height:i>9?46:29,behind:i%3===0,z:i%3===0?2:0}));
  const result=layoutOfficeLabels(input,{width:1280,height:720},{alwaysVisible:true,reservedRects:[{l:0,r:1280,t:0,b:95},{l:24,r:820,t:95,b:245}]});
  assert.equal(result.length,16);
  assert.ok(result.every(p=>p.visible&&!p.roster));
  assert.ok(result.filter(p=>p.offscreen).length>0);
  for(let i=0;i<result.length;i++)for(let j=i+1;j<result.length;j++){
    const a=result[i].rect,b=result[j].rect;
    assert.ok(!(a.l<b.r&&a.r>b.l&&a.t<b.b&&a.b>b.t),'all names must remain separately readable');
  }
  for(const p of result)assert.ok(p.rect.l>=8&&p.rect.r<=1272&&p.rect.t>=95&&p.rect.b<=712);
  assert.deepEqual(result,layoutOfficeLabels(input,{width:1280,height:720},{alwaysVisible:true,reservedRects:[{l:0,r:1280,t:0,b:95},{l:24,r:820,t:95,b:245}]}));
});

test('persistent offscreen labels survive extreme zoom and camera plane projections',async()=>{
  const {layoutOfficeLabels}=await mod;
  const result=layoutOfficeLabels([item('left',{x:-1e9}),item('right',{x:1e9}),item('behind',{behind:true,z:2}),item('plane',{x:Infinity,y:NaN,z:Infinity})],{width:900,height:600},{alwaysVisible:true});
  assert.ok(result.every(p=>p.visible&&p.offscreen));
  assert.equal(result[0].direction,'←');assert.equal(result[1].direction,'→');
  assert.ok(result.every(p=>Number.isFinite(p.x)&&Number.isFinite(p.y)));
});

test('small or crowded view retains full roster instead of suppressing employees',async()=>{
  const {layoutOfficeLabels}=await mod;
  const input=Array.from({length:40},(_,i)=>item('employee-'+i,{width:210,height:46}));
  const result=layoutOfficeLabels(input,{width:390,height:844},{alwaysVisible:true,reservedRects:[{l:0,r:390,t:0,b:330},{l:0,r:390,t:800,b:844}]});
  assert.equal(result.length,40);
  assert.ok(result.every(p=>p.visible&&p.roster));
  assert.ok(result[0].roster.t>=330&&result[0].roster.b<=800);
});
