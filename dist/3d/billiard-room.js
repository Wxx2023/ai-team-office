import * as THREE from './vendor/three.module.js';

// A compact, metre-scale leisure room. Animation is an illustrative shot,
// deliberately independent of business activity or employee task state.
export function createBilliardRoom() {
  const root=new THREE.Group();root.name='billiard-room';
  root.userData={kind:'leisure-scene',animation:'illustrative-pool-shot',footprint:{width:4.6,depth:6.5}};
  const mat=(color,roughness=.65,metalness=0)=>new THREE.MeshStandardMaterial({color,roughness,metalness});
  const oak=mat('#9e7752',.56),darkOak=mat('#624a35',.7),felt=mat('#345d50',.98);
  const rubber=mat('#192a25',.92),black=mat('#171b1b',.72),brass=mat('#b9a276',.36,.55);
  const cream=mat('#e9e5d9',.67),steel=mat('#6b7471',.4,.6),floor=mat('#b6b5a8',.99);
  const glass=new THREE.MeshStandardMaterial({color:'#becdc7',roughness:.14,transparent:true,opacity:.095,depthWrite:false});
  const lampMat=new THREE.MeshStandardMaterial({color:'#fff0d5',emissive:'#ffddb0',emissiveIntensity:.7,roughness:.4});
  const sharedBox=new THREE.BoxGeometry(1,1,1),batches=new Map();
  function box(x,y,z,w,h,d,m) {
    const dummy=new THREE.Object3D();dummy.position.set(x,y,z);dummy.scale.set(w,h,d);dummy.updateMatrix();
    if(!batches.has(m))batches.set(m,[]);batches.get(m).push(dummy.matrix.clone());
  }
  function mesh(g,m,x=0,y=0,z=0){const a=new THREE.Mesh(g,m);a.position.set(x,y,z);a.castShadow=true;a.receiveShadow=true;root.add(a);return a;}
  function cylinder(x,y,z,r,h,m,rt=r) {return mesh(new THREE.CylinderGeometry(rt,r,h,20),m,x,y,z);}
  function rail(x,y,z,w,h,d,m) {
    const r=.022,shape=new THREE.Shape();
    shape.moveTo(-w/2+r,-d/2);shape.lineTo(w/2-r,-d/2);shape.quadraticCurveTo(w/2,-d/2,w/2,-d/2+r);
    shape.lineTo(w/2,d/2-r);shape.quadraticCurveTo(w/2,d/2,w/2-r,d/2);
    shape.lineTo(-w/2+r,d/2);shape.quadraticCurveTo(-w/2,d/2,-w/2,d/2-r);
    shape.lineTo(-w/2,-d/2+r);shape.quadraticCurveTo(-w/2,-d/2,-w/2+r,-d/2);
    const g=new THREE.ExtrudeGeometry(shape,{depth:h-.016,bevelEnabled:true,bevelThickness:.008,bevelSize:.008,bevelSegments:3,curveSegments:6,steps:1});
    g.rotateX(-Math.PI/2);mesh(g,m,x,y-h/2+.008,z);
  }
  // Soft acoustic carpet under the table, a generous clear approach on west/north.
  box(0,.004,0,4.35,.008,6.3,floor);
  box(0,.642,0,1.49,.18,2.74,darkOak);
  rail(0,.735,0,1.55,.065,2.8,oak);
  box(0,.773,0,1.35,.016,2.57,black);
  const cloth=new THREE.Shape();cloth.moveTo(-.66,-1.25);cloth.lineTo(.66,-1.25);cloth.lineTo(.66,1.25);cloth.lineTo(-.66,1.25);cloth.closePath();
  const pockets=[[-.59,-1.175],[.59,-1.175],[-.59,0],[.59,0],[-.59,1.175],[.59,1.175]];
  for(const [x,z] of pockets){const hole=new THREE.Path();hole.absarc(x,z,.066,0,Math.PI*2,true);cloth.holes.push(hole);}
  const clothGeo=new THREE.ShapeGeometry(cloth,20);clothGeo.rotateX(-Math.PI/2);
  mesh(clothGeo,felt,0,.783,0).name='slate-cloth';
  for(const x of [-.715,.715])for(const z of [-.687,.687]) {
    rail(x,.821,z,.12,.077,1.21,oak);
    box(x>0?.653:-.653,.8,z,.03,.037,1.14,rubber);
  }
  for(const z of [-1.343,1.343]) {
    rail(0,.821,z,1.31,.077,.12,oak);
    box(0,.8,z>0?1.279:-1.279,1.11,.037,.031,rubber);
  }
  for(const [x,z] of pockets) {
    cylinder(x,.744,z,.068,.062,black);
    const ring=mesh(new THREE.TorusGeometry(.066,.009,6,20),black,x,.795,z);ring.rotation.x=Math.PI/2;
  }
  for(const x of [-.56,.56])for(const z of [-1.08,1.08]) {
    box(x,.335,z,.105,.63,.115,darkOak);box(x,.043,z,.115,.058,.125,brass);
    box(x,.592,z,.17,.12,.175,oak);
  }
  box(0,.25,0,.058,.09,2.08,darkOak);
  for(const z of [-1.08,1.08])box(0,.27,z,1.11,.085,.068,darkOak);
  // Inlaid rail diamonds provide real-world scale without floating decoration.
  for(const x of [-.718,.718])for(const z of [-.91,-.45,.45,.91]) {
    const marker=mesh(new THREE.PlaneGeometry(.019,.029),cream,x,.864,z);marker.rotation.x=-Math.PI/2;marker.rotation.z=Math.PI/4;
  }
  for(const z of [-1.343,1.343])for(const x of [-.31,0,.31])box(x,.863,z,.018,.002,.026,cream);
  // Only east and south glass boundaries; west side and north doorway remain open.
  box(2.2,1.35,.12,.019,2.7,5.85,glass);
  box(.45,1.35,3.14,3.52,2.7,.019,glass);
  for(const z of [-2.805,3.045])box(2.2,1.35,z,.035,2.7,.04,steel);
  box(2.2,2.70,.12,.034,.028,5.88,steel);box(.45,2.70,3.14,3.52,.028,.034,steel);
  box(2.2,.025,.12,.035,.046,5.88,steel);box(.45,.025,3.14,3.52,.046,.035,steel);
  // Wall rack: two hardwood rails, cue sockets and full-length tapered cues.
  box(2.025,.45,1.78,.08,.10,1.1,oak);box(2.025,1.46,1.78,.08,.09,1.1,oak);
  for(let i=0;i<5;i++) {
    const z=1.35+i*.21;
    cylinder(1.961,.943,z,.014,1.40,oak,.006);
    cylinder(1.961,.405,z,.015,.30,darkOak,.015);
    cylinder(1.961,1.65,z,.006,.013,cream);
    box(1.952,.5,z,.035,.012,.045,black);
  }
  // Simple warm pendant, mounted without a heavy opaque roof.
  for(const z of [-.72,.72])cylinder(0,2.50,z,.004,.79,steel);
  rail(0,2.10,0,.31,.105,1.91,darkOak);
  box(0,2.039,0,.25,.012,1.79,lampMat);
  // No extra shadow-casting light: renderer's room/daylight rig handles exposure.
  const sign=mesh(new THREE.PlaneGeometry(1.23,.43),cream,2.168,2.01,1.65);sign.rotation.y=-Math.PI/2;
  if(typeof document!=='undefined') {
    const canvas=document.createElement('canvas');canvas.width=768;canvas.height=256;
    const ctx=canvas.getContext('2d');
    if(ctx){ctx.fillStyle='#e9e5d9';ctx.fillRect(0,0,768,256);ctx.fillStyle='#34483c';ctx.textAlign='center';ctx.font='500 48px sans-serif';ctx.fillText('BILLIARDS',384,100);ctx.font='32px sans-serif';ctx.fillText('休息 · 交流 · 放松',384,163);
      const tex=new THREE.CanvasTexture(canvas);tex.colorSpace=THREE.SRGBColorSpace;sign.material=new THREE.MeshBasicMaterial({map:tex});}
  }
  // Visible cue anchored to scene; employee pose can align with shootingPoint.
  const shootingPoint=new THREE.Object3D();shootingPoint.name='shootingPoint';shootingPoint.position.set(-1.35,0,0);shootingPoint.rotation.y=Math.PI/2;root.add(shootingPoint);
  const cue=new THREE.Group();cue.name='animated-pool-cue';cue.position.set(-1.15,.833,0);root.add(cue);
  const cueShaft=new THREE.Mesh(new THREE.CylinderGeometry(.0055,.011,1.35,12),oak);cueShaft.rotation.z=-Math.PI/2;cue.add(cueShaft);
  const cueGrip=new THREE.Mesh(new THREE.CylinderGeometry(.011,.012,.37,12),darkOak);cueGrip.rotation.z=-Math.PI/2;cueGrip.position.x=-.49;cue.add(cueGrip);
  const ballGeometry=new THREE.SphereGeometry(.0286,20,14);
  const ballColors=['#f4f1de','#c29a36','#9b302b','#303232','#37608c','#b46a36'];
  const starts=[[-.42,0],[.08,.005],[.30,.14],[.14,.61],[-.2,-.73],[.26,-.87]];
  const balls=ballColors.map((color,i)=>{const b=mesh(ballGeometry,mat(color,.22,.025),starts[i][0],.813,starts[i][1]);b.name=i===0?'cue-ball':`pool-ball-${i}`;return b;});
  for(const [m,transforms] of batches){const batch=new THREE.InstancedMesh(sharedBox,m,transforms.length);transforms.forEach((a,i)=>batch.setMatrixAt(i,a));batch.instanceMatrix.needsUpdate=true;batch.castShadow=m!==glass;batch.receiveShadow=true;root.add(batch);}
  // Merge authored static rails, pockets, markers and rack parts by finish.
  // Keep animated balls and cue separate; box repeats are already instanced.
  const staticBatches=new Map();
  for(const obj of [...root.children]) {
    if(!obj.isMesh||obj.isInstancedMesh||balls.includes(obj))continue;
    if(!staticBatches.has(obj.material))staticBatches.set(obj.material,[]);
    staticBatches.get(obj.material).push(obj);
  }
  for(const [m,objects] of staticBatches) {
    if(objects.length<2)continue;
    const parts=objects.map(o=>{o.updateMatrix();const g=o.geometry.index?o.geometry.toNonIndexed():o.geometry.clone();g.applyMatrix4(o.matrix);return g;});
    const count=parts.reduce((n,g)=>n+g.attributes.position.count,0),g=new THREE.BufferGeometry();
    for(const [name,size] of [['position',3],['normal',3],['uv',2]]) {
      const data=new Float32Array(count*size);let offset=0;
      for(const p of parts){const attr=p.getAttribute(name);if(attr)data.set(attr.array,offset);offset+=p.attributes.position.count*size;}
      g.setAttribute(name,new THREE.BufferAttribute(data,size));
    }
    g.computeBoundingSphere();const merged=mesh(g,m);merged.name='billiard-static-finish';
    objects.forEach(o=>{root.remove(o);o.geometry.dispose();});parts.forEach(p=>p.dispose());
  }
  let activeElapsed=0,lastTime=null,wasPlaying=false;
  const lerp=(a,b,t)=>a+(b-a)*Math.max(0,Math.min(1,t));
  function path(ball,points,t){const u=Math.max(0,Math.min(points.length-1,t)),i=Math.min(points.length-2,Math.floor(u)),f=u-i;ball.position.x=lerp(points[i][0],points[i+1][0],f);ball.position.z=lerp(points[i][1],points[i+1][1],f);}
  function update(time,playing=false) {
    if(!Number.isFinite(time))return;
    if(!playing){cue.visible=false;lastTime=time;wasPlaying=false;return;}
    if(!wasPlaying){activeElapsed=0;lastTime=time;}
    activeElapsed+=Math.max(0,Math.min(.15,time-(lastTime??time)));lastTime=time;wasPlaying=true;
    const phase=activeElapsed%10;cue.visible=true;cue.rotation.z=phase<2.15?0:Math.PI/2;cue.position.set(-1.35,phase<2.15?.833:.9,phase<2.15?0:-.18);
    balls.forEach((b,i)=>{b.position.set(starts[i][0],.813,starts[i][1]);});
    // Address ball, draw back, strike; collision transfers motion into two object balls.
    if(phase<2.15)cue.position.x=-1.15-(phase<1.5?Math.sin(phase*Math.PI/1.5)*.13:Math.max(0,1-(phase-1.5)/.25)*.04);
    const s=Math.max(0,phase-1.75);
    if(s>0){path(balls[0],[[-.42,0],[.019,0],[-.08,-.14],[-.18,-.22]],s*2.2);
      path(balls[1],[[.08,.005],[.25,.10],[.55,.33],[.34,.48]],Math.max(0,s-.46)*1.35);
      path(balls[2],[[.30,.14],[.47,.55],[.47,1.18],[.46,.87]],Math.max(0,s-.95)*1.1);
      for(let i=0;i<3;i++){balls[i].rotation.x=s*(i+1)*.7;balls[i].rotation.z=-s*5/(i+1);}}
    // Hold the completed shot, then reset while cue is out of view at loop boundary.
  }
  cue.visible=false;
  function dispose(){const geometries=new Set(),materials=new Set(),textures=new Set();root.traverse(a=>{if(a.geometry)geometries.add(a.geometry);for(const m of (Array.isArray(a.material)?a.material:[a.material]).filter(Boolean)){materials.add(m);if(m.map)textures.add(m.map);}});textures.forEach(t=>t.dispose());geometries.forEach(g=>g.dispose());materials.forEach(m=>m.dispose());root.removeFromParent();}
  return {root,update,dispose,shootingPoint,cue,get elapsed(){return activeElapsed;}};
}
