import * as THREE from './vendor/three.module.js';

// Authored, metre-scale hospitality props. No network assets or runtime updates.
// Front faces +Z. Static parts are merged by finish to bound draw-call cost.
function material(color, roughness = .65, metalness = 0) {
  return new THREE.MeshStandardMaterial({ color, roughness, metalness });
}
function roundedBox(w, h, d, radius = .015) {
  const r = Math.min(radius, w / 4, h / 4, d / 4);
  const x = -w / 2, y = -h / 2;
  const s = new THREE.Shape();
  s.moveTo(x+r,y); s.lineTo(x+w-r,y); s.quadraticCurveTo(x+w,y,x+w,y+r);
  s.lineTo(x+w,y+h-r); s.quadraticCurveTo(x+w,y+h,x+w-r,y+h);
  s.lineTo(x+r,y+h); s.quadraticCurveTo(x,y+h,x,y+h-r);
  s.lineTo(x,y+r); s.quadraticCurveTo(x,y,x+r,y);
  const g = new THREE.ExtrudeGeometry(s, { depth:d-2*r, bevelEnabled:true,
    bevelThickness:r, bevelSize:r*.55, bevelSegments:4, steps:1, curveSegments:8 });
  g.translate(0,0,-d/2+r); return g;
}
function collector(root) {
  const buckets = new Map(), matrix = new THREE.Matrix4(), q = new THREE.Quaternion();
  function add(g, m, x=0,y=0,z=0, rotation=null) {
    q.setFromEuler(new THREE.Euler(...(rotation || [0,0,0])));
    matrix.compose(new THREE.Vector3(x,y,z),q,new THREE.Vector3(1,1,1));
    let data=g.index?g.toNonIndexed():g.clone(); data.applyMatrix4(matrix);
    if(!buckets.has(m)) buckets.set(m,[]); buckets.get(m).push(data); g.dispose();
  }
  function box(x,y,z,w,h,d,m,r=.01) { add(roundedBox(w,h,d,r),m,x,y,z); }
  function tube(points,r,m) {
    add(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points.map(p=>new THREE.Vector3(...p))),18,r,7,false),m);
  }
  function finish() {
    for(const [m,parts] of buckets) {
      const count=parts.reduce((n,g)=>n+g.attributes.position.count,0);
      const g=new THREE.BufferGeometry();
      for(const [name,size] of [['position',3],['normal',3],['uv',2]]) {
        const a=new Float32Array(count*size); let offset=0;
        for(const part of parts) {
          const attr=part.getAttribute(name);
          if(attr) a.set(attr.array,offset); offset+=part.attributes.position.count*size;
        }
        g.setAttribute(name,new THREE.BufferAttribute(a,size));
      }
      g.computeBoundingSphere();
      const mesh=new THREE.Mesh(g,m); mesh.castShadow=true; mesh.receiveShadow=true;
      mesh.name=`finish-${m.name||m.color.getHexString()}`; root.add(mesh);
      parts.forEach(g=>g.dispose());
    }
  }
  return {add,box,tube,finish};
}

/** About 6 m wide, 1.18 m deep including handles, 2.58 m tall; front +Z. */
export function createPantry() {
  const root=new THREE.Group(); root.name='hospitality-pantry';
  const c=collector(root);
  const oak=material('#c8aa80',.68), oakEdge=material('#a98861',.78);
  const white=material('#ebe8df',.5), porcelain=material('#f5f2e9',.25);
  const stone=material('#d7d3c9',.5), steel=material('#adb0b0',.26,.82);
  const black=material('#262a29',.46), rubber=material('#111615',.8);
  const coffee=material('#493122',.8), glass=material('#25302d',.2,.24);
  const light=new THREE.MeshStandardMaterial({color:'#ffedcf',emissive:'#ffddb0',emissiveIntensity:.38,roughness:.35});
  for(const [name,m] of Object.entries({oak,oakEdge,white,porcelain,stone,steel,black,rubber,coffee,glass,light}))m.name=name;
  // Full-height wall joinery with shadow gaps and recessed toe kick.
  c.box(-.55,1.29,-.39,4.9,2.55,.12,oak,.007);
  c.box(-.55,.12,-.02,4.86,.19,.78,rubber,.006);
  c.box(-.55,.42,-.005,4.88,.58,.89,oakEdge,.012);
  for(let i=0;i<7;i++) {
    const x=-2.64+i*.695;
    c.box(x,.535,.46,.676,.645,.042,oak,.004);
    c.box(x,.855,.481,.65,.012,.017,rubber,.002);
    // Visible vertical oak grain, restrained tonal variation.
    for(let k=0;k<4;k++)c.box(x-.24+k*.147,.54,.483,.002,.61,.001,oakEdge,.0002);
  }
  // Counter cut around the basin: actual opening, inset bowl below rim.
  c.box(-1.43,.91,.01,3.14,.07,1.03,stone,.013);
  c.box(1.455,.91,.01,.87,.07,1.03,stone,.013);
  c.box(.58,.91,-.37,.86,.07,.27,stone,.012);
  c.box(.58,.91,.46,.86,.07,.13,stone,.01);
  c.box(.58,.775,.055,.85,.035,.6,steel,.02);
  c.box(.16,.84,.055,.024,.14,.59,steel,.01);
  c.box(1,.84,.055,.024,.14,.59,steel,.01);
  c.box(.58,.84,-.235,.84,.14,.024,steel,.01);
  c.box(.58,.84,.343,.84,.14,.024,steel,.01);
  c.add(new THREE.CylinderGeometry(.032,.032,.005,18),rubber,.58,.795,.06);
  c.tube([[.6,.955,-.31],[.6,1.18,-.31],[.6,1.27,-.19],[.6,1.25,-.04],[.6,1.18,-.02]],.022,steel);
  c.tube([[.81,.95,-.29],[.81,1.035,-.29],[.88,1.065,-.29]],.012,steel);
  // Open niche, floating upper cupboards, concealed warm task-light strip.
  for(let i=0;i<7;i++)c.box(-2.64+i*.695,2.17,-.14,.677,.68,.47,white,.009);
  c.box(-.55,1.812,-.02,4.88,.026,.47,oakEdge,.004);
  c.box(-.55,1.802,.08,4.65,.008,.018,light,.002);
  c.box(-.55,1.18,-.311,4.87,.46,.015,stone,.001);
  // Two-door refrigerator, physically scaled and separated by gasket reveals.
  c.box(2.45,1.19,-.05,1.06,2.37,1.01,steel,.035);
  c.box(2.45,.065,.01,.93,.09,.86,rubber,.01);
  c.box(2.45,1.235,.473,1.005,2.24,.04,rubber,.01);
  c.box(2.45,1.58,.515,.987,1.50,.075,white,.024);
  c.box(2.45,.452,.515,.987,.716,.075,white,.024);
  c.box(2.05,1.59,.596,.025,.60,.044,steel,.01);
  c.box(2.45,.708,.596,.64,.024,.044,steel,.01);
  c.box(2.45,1.81,.557,.18,.074,.005,glass,.004);
  for(let i=0;i<6;i++)c.box(2.09+i*.145,.09,.481,.07,.014,.006,black,.002);
  // Espresso machine: sculpted body, brew head, portafilter, steam wand and grate.
  const mx=-1.77;
  c.box(mx,1.235,.05,.64,.56,.54,steel,.04);
  c.box(mx,1.245,.323,.57,.42,.028,black,.015);
  c.box(mx,1.405,.345,.56,.11,.044,steel,.012);
  c.box(mx,1.009,.39,.6,.065,.21,steel,.012);
  for(let i=0;i<13;i++)c.box(mx-.253+i*.042,1.046,.388,.014,.005,.148,black,.001);
  c.add(new THREE.CylinderGeometry(.071,.07,.066,20),steel,mx,1.273,.368);
  c.add(new THREE.CylinderGeometry(.057,.06,.036,20),black,mx,1.226,.368);
  c.tube([[mx,1.222,.394],[mx,1.222,.49],[mx+.09,1.222,.53]],.018,black);
  c.tube([[mx+.235,1.30,.346],[mx+.30,1.25,.39],[mx+.29,1.11,.42]],.012,steel);
  for(let i=0;i<3;i++) c.add(new THREE.CylinderGeometry(.018,.018,.012,16),steel,mx-.18+i*.18,1.408,.376,[Math.PI/2,0,0]);
  c.box(mx,1.406,.377,.058,.037,.005,glass,.003);
  c.box(mx,1.519,.03,.57,.013,.42,black,.006);
  // Grinder with transparent-looking tinted hopper, stand and bean volume.
  c.box(-2.43,1.105,.015,.25,.32,.33,black,.027);
  c.add(new THREE.CylinderGeometry(.12,.077,.17,20),glass,-2.43,1.345,.00);
  c.add(new THREE.CylinderGeometry(.105,.066,.10,20),coffee,-2.43,1.35,.00);
  c.add(new THREE.CylinderGeometry(.126,.126,.019,20),black,-2.43,1.435,0);
  c.box(-2.43,1.18,.213,.067,.052,.12,steel,.006);
  function cup(x,y,z) {
    const profile=[new THREE.Vector2(.025,0),new THREE.Vector2(.036,.006),new THREE.Vector2(.043,.078),new THREE.Vector2(.039,.083),new THREE.Vector2(.035,.014)];
    c.add(new THREE.LatheGeometry(profile,20),porcelain,x,y,z);
    c.add(new THREE.TorusGeometry(.026,.006,6,14),porcelain,x+.047,y+.045,z,[0,Math.PI/2,0]);
    c.add(new THREE.CylinderGeometry(.03,.03,.002,16),coffee,x,y+.067,z);
    c.add(new THREE.CylinderGeometry(.061,.058,.008,20),porcelain,x,y-.003,z);
  }
  cup(mx,1.055,.39); cup(-.87,.952,.17);cup(-.67,.952,.04);
  c.box(-.79,.951,.11,.54,.012,.34,oakEdge,.016);
  c.add(new THREE.CylinderGeometry(.048,.041,.17,16),porcelain,1.28,1.035,-.13);
  c.box(1.28,1.126,-.13,.05,.017,.027,black,.003);
  c.box(1.31,1.137,-.13,.065,.011,.015,black,.003);
  c.box(1.6,.954,.05,.23,.018,.28,white,.006);
  c.finish(); root.userData.kind='architectural-pantry';
  root.userData.nominalBounds={width:6.01,depth:1.18,height:2.6};
  return root;
}

function leafGeometry() {
  // Curved lanceolate leaf with raised midrib; coherent 3-D silhouette.
  const pos=[],uv=[],idx=[],steps=10;
  for(let i=0;i<=steps;i++) {
    const t=i/steps,w=Math.pow(Math.sin(Math.PI*t),.85)*.19;
    for(const side of [-1,0,1]) {
      pos.push(w*side,t,Math.sin(Math.PI*t)*.09-(Math.abs(side)*.045*Math.sin(Math.PI*t)));
      uv.push((side+1)/2,t);
    }
  }
  for(let i=0;i<steps;i++)for(let j=0;j<2;j++){const a=i*3+j;idx.push(a,a+3,a+1,a+1,a+3,a+4);}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
  g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));g.setIndex(idx);g.computeVertexNormals();return g;
}

/** Natural indoor ficus, ceramic pot and branching canopy. Height includes pot. */
export function createPlant(height=1.7) {
  const root=new THREE.Group();root.name='ficus-ceramic-planter';const c=collector(root);
  const ceramic=material('#ddd9cd',.82),soil=material('#342d22',1),bark=material('#74634e',.94);
  const green=new THREE.MeshStandardMaterial({color:'#b8c4a0',roughness:.82,side:THREE.DoubleSide});
  const potProfile=[new THREE.Vector2(.15,0),new THREE.Vector2(.17,.015),new THREE.Vector2(.222,.39),new THREE.Vector2(.217,.415),new THREE.Vector2(.201,.415),new THREE.Vector2(.193,.37)];
  c.add(new THREE.LatheGeometry(potProfile,28),ceramic);
  c.add(new THREE.CylinderGeometry(.201,.201,.015,24),soil,0,.387,0);
  const stems=[[[0,.38,0],[.035,.68,.018],[-.015,1.03,.016],[.018,1.46,0],[.03,1.67,.01]]];
  const leaves=[];
  for(let b=0;b<12;b++) {
    const az=b*2.39996,base=.62+b*.071;
    const radius=.24+Math.sin(b*.81)*.08;
    const end=new THREE.Vector3(Math.cos(az)*radius,base+.22,Math.sin(az)*radius);
    const start=new THREE.Vector3(.02,base,0);
    const middle=start.clone().lerp(end,.52);middle.y+=.065;
    stems.push([start.toArray(),middle.toArray(),end.toArray()]);
    for(let k=0;k<6;k++) {
      const t=.25+k*.15,anchor=start.clone().lerp(end,t);anchor.y+=Math.sin(t*Math.PI)*.055;
      const angle=az+(k%2?1:-1)*.72;
      const direction=new THREE.Vector3(Math.cos(angle)*.8,.2+(k%3)*.17,Math.sin(angle)*.8).normalize();
      leaves.push({anchor,direction,length:.18+(b+k)%4*.021,roll:(b*.31+k*.72)});
    }
  }
  stems.forEach((points,i)=>c.tube(points,i===0?.018:.0055,bark));
  c.finish();
  const mesh=new THREE.InstancedMesh(leafGeometry(),green,leaves.length);
  const helper=new THREE.Object3D(),up=new THREE.Vector3(0,1,0),roll=new THREE.Quaternion();
  leaves.forEach((leaf,i)=>{
    helper.position.copy(leaf.anchor);helper.quaternion.setFromUnitVectors(up,leaf.direction);
    roll.setFromAxisAngle(up,leaf.roll);helper.quaternion.multiply(roll);
    helper.scale.set(leaf.length,leaf.length,leaf.length);
    helper.updateMatrix();mesh.setMatrixAt(i,helper.matrix);
    mesh.setColorAt(i,new THREE.Color().setHSL(.23+(i%4)*.008,.21+(i%3)*.045,.25+(i%5)*.028));
  });
  mesh.instanceMatrix.needsUpdate=true;mesh.castShadow=true;mesh.receiveShadow=true;
  mesh.name='curved-ficus-leaves';root.add(mesh);root.scale.setScalar(height/1.73);
  root.userData.kind='architectural-plant';return root;
}
