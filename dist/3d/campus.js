import * as THREE from './vendor/three.module.js';

// Authored, local-only environment. Display objects are illustrative, not product claims.
export function createCampus(scene, config) {
  const root = new THREE.Group(); root.name = 'enterprise-campus'; scene.add(root);
  const theme = config.template || 'materials-tech';
  const accent = new THREE.Color(config.accent || '#16a6a1');
  const materials = {
    stone: new THREE.MeshStandardMaterial({color: theme === 'enterprise' ? 0xd4d1ca : 0xd5e3e6, roughness:.82}),
    white: new THREE.MeshStandardMaterial({color:0xe8eef0,roughness:.68}),
    dark: new THREE.MeshStandardMaterial({color:0x263e4a,roughness:.7}),
    metal: new THREE.MeshStandardMaterial({color:0x8098a3,roughness:.35,metalness:.65}),
    wood: new THREE.MeshStandardMaterial({color:theme==='creative'?0xd4a387:0xc3ac88,roughness:.85}),
    accent: new THREE.MeshStandardMaterial({color:accent,roughness:.5}),
    glass: new THREE.MeshStandardMaterial({color:0x92c9d0,transparent:true,opacity:.17,roughness:.25,depthWrite:false}),
    green: new THREE.MeshStandardMaterial({color:0x417e65,roughness:.9})
  };
  const geo = new THREE.BoxGeometry(1,1,1);
  function box(x,y,z,w,h,d,m=materials.white) {
    const o = new THREE.Mesh(geo,m);o.position.set(x,y,z);o.scale.set(w,h,d);
    o.castShadow=true;o.receiveShadow=true;root.add(o);return o;
  }
  function text(label,x,y,z,w=3,h=.4,flat=false) {
    const c=document.createElement('canvas'); c.width=1024;c.height=160;
    const ctx=c.getContext('2d');ctx.fillStyle='#163946';ctx.textAlign='center';ctx.textBaseline='middle';
    ctx.font='600 50px "Microsoft YaHei", sans-serif';ctx.fillText(label,512,80,960);
    const map=new THREE.CanvasTexture(c);map.colorSpace=THREE.SRGBColorSpace;
    const o=new THREE.Mesh(new THREE.PlaneGeometry(w,h),new THREE.MeshBasicMaterial({map,transparent:true,depthWrite:false,side:THREE.DoubleSide}));
    o.position.set(x,y,z);if(flat)o.rotation.x=-Math.PI/2;root.add(o);return o;
  }
  // Open-front architectural cutaway: office, laboratory, reception and meeting wing.
  box(0,-.14,2.5,20,.28,20,materials.stone);
  box(0,-.34,2.5,20.35,.16,20.35,materials.dark);
  box(0,1.55,-7.4,20,3.1,.16);
  for(const x of [-9.8,9.8])box(x,.3,2.5,.13,.6,20,materials.white);
  box(-1.1,.008,0,9,.015,8.7,new THREE.MeshStandardMaterial({color:0xb4c9ce,roughness:1}));
  box(0,.01,7.3,9,.018,7.5,new THREE.MeshStandardMaterial({color:theme==='enterprise'?0xc6c0b5:0xb3d1d0,roughness:1}));
  box(7.3,.012,-.8,4.1,.018,11,new THREE.MeshStandardMaterial({color:0xc0d6db,roughness:.8}));
  // Floor expansion joints use one instanced draw call.
  const lines=new THREE.InstancedMesh(geo,materials.white,36);let li=0;
  const dummy=new THREE.Object3D();
  for(let x=-9;x<=9;x+=2){dummy.position.set(x,.014,2.5);dummy.scale.set(.018,.008,20);dummy.updateMatrix();lines.setMatrixAt(li++,dummy.matrix);}
  for(let z=-6.5;z<12;z+=2){dummy.position.set(0,.014,z);dummy.scale.set(20,.008,.018);dummy.updateMatrix();lines.setMatrixAt(li++,dummy.matrix);}
  lines.count=li;lines.instanceMatrix.needsUpdate=true;root.add(lines);
  // Brand wall with a deliberate inset, slat rhythm and company name.
  box(-.8,1.65,-7.25,8.5,2.25,.12,materials.white);
  box(-.8,2.77,-7.14,8.5,.055,.08,materials.accent);
  const twoLines=Boolean(config.companySecondaryName);
  text(config.companyName || 'AI TEAM OFFICE',-.8,twoLines?2.27:2.18,-7.11,7,.62);
  if(twoLines)text(config.companySecondaryName,-.8,1.83,-7.11,5.5,.48);
  text(theme==='materials-tech'?'新材料 · 研发 · 产业协同':theme==='creative'?'创意 · 内容 · 品牌协作':'企业协作 · 交付 · 决策',-.8,twoLines?1.35:1.48,-7.1,5,.34);
  for(let i=0;i<10;i++)box(-9+i*.3,1.5,-7.2,.075,2.7,.12,materials.wood);
  const departmentLabels=[];
  departmentLabels.push(text('团队工作区',-1, .045,-4.7,3,.42,true));
  departmentLabels.push(text('协作会议室',0,.05,11.2,3.3,.45,true));
  departmentLabels.push(text(theme==='materials-tech'?'材料研发实验室':'项目工作室',7.1,.05,4.8,3.4,.43,true));
  departmentLabels.push(text('商务接待 · 样品展示',-6.9,.05,10.9,4,.43,true));
  // Laboratory benches, drawers, hood, instrument and sample racks.
  for(const z of [-4,-.5,3]) {
    box(7.3,.48,z,2.8,.92,.82,materials.white);box(7.3,.97,z,3.05,.08,1.02,materials.dark);
    for(let i=0;i<3;i++){box(6.4+i*.9,.5,z+.425,.78,.73,.025,materials.stone);box(6.4+i*.9,.72,z+.45,.28,.028,.03,materials.metal);}
  }
  box(7.3,1.85,-4.27,2.85,1.65,.15,materials.white);
  box(7.3,2.62,-4,3.05,.16,1.08,materials.white);
  for(const x of [5.86,8.74])box(x,1.8,-4,.06,1.5,.98,materials.metal);
  box(7.3,1.8,-3.59,2.84,1.24,.025,materials.glass);
  text(theme==='materials-tech'?'研发验证 / RESEARCH':'项目协作 / PROJECTS',7.3,2.42,-3.43,2.7,.28);
  const flaskGeo=new THREE.CylinderGeometry(.065,.105,.28,12);
  const rackGeo=new THREE.CylinderGeometry(.035,.035,.3,8);
  for(let i=0;i<(theme==='materials-tech'?6:0);i++){
    const vial=new THREE.Mesh(i<3?flaskGeo:rackGeo,materials.accent);vial.position.set(6.3+i*.32,1.16,-.5);root.add(vial);
  }
  box(7.65,1.3,3,.85,.56,.58,materials.white);box(7.65,1.37,3.305,.56,.24,.018,materials.dark);
  box(6.45,1.03,3,.7,.035,.5,materials.metal);
  // Semi-open divider preserves visibility and leaves a walkable corridor.
  for(const z of [-5.8,-2.6,.6,3.8])box(5.2,1.2,z,.045,2.4,.045,materials.metal);
  for(const z of [-4.2,-1,2.2])box(5.2,1.35,z,.025,1.8,3.15,materials.glass);
  // Product wall: illustrative forms and categories, no fabricated performance data.
  const samples=theme==='materials-tech'?['防护涂层','防火隔热','灭火材料']:['方案展示','交付样例','客户协作'];
  for(let i=0;i<3;i++){
    const z=1+i*2.1;
    box(-7.8,.62,z,2.7,1.15,.58,materials.white);box(-7.8,1.22,z,2.85,.07,.7,materials.wood);
    for(let j=0;j<3;j++){const tile=box(-8.55+j*.75,1.53,z,.48,.55,.07,j===1?materials.accent:materials.metal);tile.rotation.x=-.18;}
    text(samples[i],-7.8,.84,z+.31,2.2,.28);
  }
  // Reception seating: upholstery, cushions and low coffee table.
  const upholstery=new THREE.MeshStandardMaterial({color:theme==='creative'?0xb98370:0x719b9e,roughness:1});
  box(-7.2,.43,8,3.3,.48,1,upholstery);box(-7.2,.92,7.58,3.3,.72,.24,upholstery);
  for(const x of [-8.78,-5.62])box(x,.74,8,.2,.64,1.02,upholstery);
  for(let i=0;i<3;i++)box(-8.22+i*1.02,.73,8, .97,.13,.78,upholstery);
  box(-7.2,.4,9.5,2,.10,.8,materials.wood);for(const x of [-8,-6.4])box(x,.18,9.5,.055,.4,.6,materials.metal);
  // Planters soften the industrial materials; each foliage clump shares geometry.
  const leafGeo=new THREE.SphereGeometry(.25,8,6), potGeo=new THREE.CylinderGeometry(.22,.17,.4,12);
  for(const [x,z] of [[-9,-6],[9,-6],[-9,12],[9,12],[4.65,4]]){
    const pot=new THREE.Mesh(potGeo,materials.white);pot.position.set(x,.2,z);root.add(pot);
    for(let j=0;j<4;j++){const leaf=new THREE.Mesh(leafGeo,materials.green);leaf.position.set(x+Math.sin(j*2)*.16,.58+j*.16,z+Math.cos(j*2)*.13);leaf.scale.set(.7,1.6,.7);root.add(leaf);}
  }
  // Merge repeated static boxes by material, keeping one draw call per material.
  const batches=new Map();
  for(const o of [...root.children])if(o.isMesh && o.geometry===geo){if(!batches.has(o.material))batches.set(o.material,[]);batches.get(o.material).push(o);}
  for(const [material,items] of batches){const batch=new THREE.InstancedMesh(geo,material,items.length);items.forEach((o,i)=>{o.updateMatrix();batch.setMatrixAt(i,o.matrix);root.remove(o);});batch.instanceMatrix.needsUpdate=true;batch.castShadow=true;batch.receiveShadow=true;root.add(batch);}
  departmentLabels.forEach(o=>o.visible=config.showDepartments!==false);
  function dispose(){root.traverse(o=>{o.geometry?.dispose();if(o.material){for(const m of Array.isArray(o.material)?o.material:[o.material]){m.map?.dispose();m.dispose();}}});root.removeFromParent();}
  return {root,dispose};
}
