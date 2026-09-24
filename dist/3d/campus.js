import * as THREE from './vendor/three.module.js';
import {createArchitecturalMaterials} from './architectural-materials.js';
import {createPantry,createPlant} from './realistic-props.js';

// Authored, local-only environment. Display objects are illustrative, not product claims.
export function createCampus(scene, config) {
  const root = new THREE.Group(); root.name = 'enterprise-campus'; scene.add(root);
  const theme = config.template || 'materials-tech';
  const accent = new THREE.Color(config.accent || '#16a6a1');
  const kit=createArchitecturalMaterials();
  const materials={stone:kit.stone,white:kit.plaster,dark:kit.dark,metal:kit.metal,wood:kit.oak,
    accent:new THREE.MeshStandardMaterial({color:accent,roughness:.65}),glass:kit.glass};
  const geo = new THREE.BoxGeometry(1,1,1);
  function box(x,y,z,w,h,d,m=materials.white) {
    const o = new THREE.Mesh(geo,m);o.position.set(x,y,z);o.scale.set(w,h,d);
    o.castShadow=m!==materials.glass;o.receiveShadow=true;root.add(o);return o;
  }
  function text(label,x,y,z,w=3,h=.4,flat=false) {
    const c=document.createElement('canvas'); c.width=1024;c.height=160;
    const ctx=c.getContext('2d');ctx.fillStyle='#163946';ctx.textAlign='center';ctx.textBaseline='middle';
    ctx.font='600 50px "Microsoft YaHei", sans-serif';ctx.fillText(label,512,80,960);
    const map=new THREE.CanvasTexture(c);map.colorSpace=THREE.SRGBColorSpace;
    const o=new THREE.Mesh(new THREE.PlaneGeometry(w,h),new THREE.MeshBasicMaterial({map,transparent:true,depthWrite:false,side:THREE.DoubleSide}));
    o.position.set(x,y,z);if(flat)o.rotation.x=-Math.PI/2;root.add(o);return o;
  }
  // Human-scale, fully enclosed at eye level, automatically cut away from above.
  box(0,-.14,2.5,20,.28,20,materials.stone);
  box(0,-.005,2.5,19.7,.018,19.7,kit.floor);
  box(0,1.7,-7.4,20,3.4,.16);
  box(0,.025,7.3,8.8,.024,7.4,kit.rug);
  box(7.3,.014,-.8,4.1,.018,11,materials.stone);
  // Brand wall with a deliberate inset, slat rhythm and company name.
  box(1,1.65,-7.25,6.8,2.25,.12,materials.white);
  box(1,2.77,-7.14,6.8,.025,.08,materials.wood);
  const twoLines=Boolean(config.companySecondaryName);
  text(config.companyName || 'AI TEAM OFFICE',1,twoLines?2.27:2.18,-7.11,5.8,.48);
  if(twoLines)text(config.companySecondaryName,1,1.83,-7.11,4.8,.4);
  text(theme==='materials-tech'?'新材料 · 研发 · 产业协同':theme==='creative'?'创意 · 内容 · 品牌协作':'企业协作 · 交付 · 决策',1,twoLines?1.35:1.48,-7.1,5,.34);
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
  const upholstery=kit.fabric;
  function softBox(x,y,z,w,h,d,m=upholstery){
    const r=Math.min(.045,h/4),shape=new THREE.Shape();shape.moveTo(-w/2,-h/2);shape.lineTo(w/2,-h/2);shape.lineTo(w/2,h/2);shape.lineTo(-w/2,h/2);shape.closePath();
    const geometry=new THREE.ExtrudeGeometry(shape,{depth:d-2*r,bevelEnabled:true,bevelThickness:r,bevelSize:r,bevelSegments:3,steps:1});geometry.translate(0,0,-d/2+r);
    const o=new THREE.Mesh(geometry,m);o.position.set(x,y,z);o.castShadow=o.receiveShadow=true;root.add(o);return o;
  }
  softBox(-7.2,.27,8,3.3,.28,1,upholstery);softBox(-7.2,.79,7.58,3.3,.72,.24,upholstery);
  for(const x of [-8.78,-5.62])softBox(x,.58,8,.2,.56,1.02,upholstery);
  for(let i=0;i<3;i++)softBox(-8.22+i*1.02,.47,8, .97,.13,.78,upholstery);
  box(-7.2,.4,9.5,2,.10,.8,materials.wood);for(const x of [-8,-6.4])box(x,.18,9.5,.055,.4,.6,materials.metal);
  for(const x of [-8.25,-6.15]){const cushion=softBox(x,.73,7.88,.46,.42,.16);cushion.rotation.set(-.2,0,x< -7?.15:-.15);}
  // Slender aluminium glazing with realistic sill and reveal dimensions.
  for(const x of [-9.85,9.85]){
    box(x,.07,2.5,.12,.14,20,materials.metal);
    box(x,3.32,2.5,.18,.16,20,materials.white);
    for(let z=-7.3;z<=12.5;z+=2.8)box(x,1.7,z,.055,3.3,.055,materials.metal);
    box(x,1.75,2.5,.016,3.1,19.6,materials.glass);
  }
  const ceiling=new THREE.Group();ceiling.name='interior-ceiling';root.add(ceiling);
  const ceilingPanel=new THREE.Mesh(new THREE.BoxGeometry(20,.08,20),materials.white);ceilingPanel.position.set(0,3.45,2.5);ceiling.add(ceilingPanel);
  for(const x of [-6,0,6]){
    const strip=new THREE.Mesh(new THREE.BoxGeometry(.065,.016,15),kit.light);strip.position.set(x,3.399,2.5);ceiling.add(strip);
    const track=new THREE.Mesh(new THREE.BoxGeometry(.11,.03,15.06),materials.metal);track.position.set(x,3.421,2.5);ceiling.add(track);
  }
  const pantry=createPantry();pantry.name='coffee-pantry';pantry.position.set(-6.15,0,-6.65);root.add(pantry);
  text('COFFEE  /  BREAK',-6.35,2.9,-7.12,3,.28);
  for(const [x,z,h] of [[-9,0,2],[-9,6.7,1.8],[4.7,-6.4,1.9],[-5.25,11.5,1.45]]){
    const plant=createPlant(h);plant.position.set(x,0,z);root.add(plant);
  }
  box(-12,-.12,2.5,3.8,.2,23,materials.stone);box(12,-.12,2.5,3.8,.2,23,materials.stone);
  for(const side of [-1,1])for(const z of [-5,1,7,12]){const tree=createPlant(3.6);tree.position.set(side*12.5,-.2,z);root.add(tree);}
  box(0,.07,-7.27,20,.14,.035,materials.metal);
  const slats=new THREE.InstancedMesh(geo,materials.wood,26),slatPose=new THREE.Object3D();
  for(let i=0;i<26;i++){slatPose.position.set(-4.1+i*.32,3.17,7.3);slatPose.scale.set(.12,.14,4.6);slatPose.updateMatrix();slats.setMatrixAt(i,slatPose.matrix);}slats.instanceMatrix.needsUpdate=true;slats.castShadow=true;slats.receiveShadow=true;ceiling.add(slats);
  const pendant=new THREE.Mesh(new THREE.BoxGeometry(3.6,.055,.12),kit.light);pendant.position.set(0,2.65,7.3);ceiling.add(pendant);
  for(const x of [-1.5,1.5])ceiling.attach(box(x,2.91,7.3,.012,.48,.012,materials.dark));
  // Merge repeated static boxes by material, keeping one draw call per material.
  const batches=new Map();
  for(const o of [...root.children])if(o.isMesh && o.geometry===geo){if(!batches.has(o.material))batches.set(o.material,[]);batches.get(o.material).push(o);}
  for(const [material,items] of batches){const batch=new THREE.InstancedMesh(geo,material,items.length);items.forEach((o,i)=>{o.updateMatrix();batch.setMatrixAt(i,o.matrix);root.remove(o);});batch.instanceMatrix.needsUpdate=true;batch.castShadow=material!==materials.glass;batch.receiveShadow=true;root.add(batch);}
  departmentLabels.forEach(o=>o.visible=config.showDepartments!==false);
  function dispose(){root.traverse(o=>{o.geometry?.dispose();if(o.material){for(const m of Array.isArray(o.material)?o.material:[o.material]){m.map?.dispose();m.dispose();}}});root.removeFromParent();}
  return {root,dispose,update(camera){ceiling.visible=camera.position.y<3.35;departmentLabels.forEach(o=>o.visible=config.showDepartments!==false&&camera.position.y>5);}};
}
