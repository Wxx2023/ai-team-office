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
