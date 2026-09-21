/* 可配置 AI 办公园区：真实任务状态驱动屏幕、参会名单与发言。
   固定办公桌/座椅，员工独立执行起身 → 通道行走 → 入座 → 会后返回。
   scene_preview 仅切换本地展示，不创建会议或修改任务。
   createOffice({host, labels, state, selected, onSelect}) */
import * as THREE from './vendor/three.module.js';
import { GLTFLoader } from './vendor/GLTFLoader.js';
import { clone as skeletonClone } from './vendor/SkeletonUtils.js';
import { OrbitControls } from './vendor/OrbitControls.js';
import { batchStaticFurniture } from './static-furniture.js';
import { createCampus } from './campus.js';
import { resolveSceneConfig } from './scene-config.js';
import { poseHumanSeated, animateHumanSeated } from './human-rig.js';
import { layoutOfficeLabels } from './label-layout.js';

const HEIGHT = 3.5, ROOM = 13;
const DESK_W = 1.7, DESK_D = 0.85, DESK_H = 0.75;
const COLS = [-2.45, 0, 2.45], ROWS = [-2.05, 0, 2.05];
const LAYOUT = {
  sales: [COLS[0], ROWS[0]], agency: [COLS[1], ROWS[0]], finance: [COLS[2], ROWS[0]],
  hr: [COLS[0], ROWS[1]], chief: [COLS[1], ROWS[1]], product: [COLS[2], ROWS[1]],
  media: [COLS[0], ROWS[2]], project: [COLS[1], ROWS[2]], research: [COLS[2], ROWS[2]]
};
const ROLE_COLOR = { chief: 0x4fd6c8, sales: 0x5aa9ff, agency: 0xe0b45f, hr: 0xa98cf0, project: 0x5fd39a, finance: 0xe0904f, media: 0xf0799f, product: 0x4fc9e0, research: 0x8fa8c8 };
const STATUS_TEXT = { working: '正在处理', handoff: '等待交接', queued: '排队中', waiting: '等待补充', paused: '已暂停', offline: '连接中断', idle: '待命' };
const STATUS_COLOR = { working: '#4fd6c8', handoff: '#e0b45f', queued: '#5aa9ff', waiting: '#e0a95a', paused: '#54708a', offline: '#54708a', idle: '#54708a' };
/* 通道环线：绕开全部工位，供待命员工走动 */
const WALK_LOOP = [[-4.9, 3.9], [4.9, 3.9], [5.4, 0], [4.9, -4.0], [-4.9, -4.0], [-5.4, 0]];
const WALK_SPEED = 1.45;

const mat = (color, rough = 0.85, metal = 0.05) => new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal });
const bone = (root, name) => { let h = null; root.traverse(o => { if (!h && o.isBone && o.name.endsWith(name)) h = o; }); return h; };

/* ---------------- 坐姿与家具 ---------------- */
/* 只改骨骼旋转；root 的位置偏移单独算，便于走完路回来时重复套用 */
function poseSeatedBones(root) {
  if(root.userData.humanAvatar){poseHumanSeated(root);return;}
  const set = (n, x, y, z) => { const b = bone(root, n); if (b) b.rotation.set(x, y, z); };
  set('Hips', 0.05, 0, 0);
  set('Spine', 0.07, 0, 0); set('Spine1', 0.05, 0, 0); set('Spine2', 0.04, 0, 0);
  set('Neck', -0.06, 0, 0); set('Head', -0.04, 0, 0);
  // Xbot 面向局部 +Z；髋部负 X 抬膝向前，膝部正 X 让小腿向下。
  // 办公与会议共用此姿势，走动或示意结束也从这里恢复。
  set('LeftUpLeg', -1.5, 0.04, 0); set('RightUpLeg', -1.5, -0.04, 0);
  set('LeftLeg', 1.42, 0, 0); set('RightLeg', 1.42, 0, 0);
  set('LeftFoot', 0.2, 0, 0); set('RightFoot', 0.2, 0, 0);
  set('LeftArm', 0.32, 0, -0.72); set('RightArm', 0.32, 0, 0.72);
  set('LeftForeArm', 0, -0.85, 0.1); set('RightForeArm', 0, 0.85, -0.1);
  set('LeftShoulder', 0, 0, -0.06); set('RightShoulder', 0, 0, 0.06);
}
function seatedOffsetY(root) {
  root.updateMatrixWorld(true);
  if(root.userData.humanAvatar){
    // Foot soles, not a guessed hip height, define floor contact for each body.
    return -new THREE.Box3().setFromObject(root,true).min.y;
  }
  const hips = bone(root, 'Hips');
  if (!hips) return 0;
  const v = new THREE.Vector3();
  hips.getWorldPosition(v);
  return -(v.y - 0.6);          // 髋骨中心高于坐垫，让脚掌落地而不是穿过地面
}

function makeChair() {
  const g = new THREE.Group();
  const frame = mat(0x2a3f56, 0.5, 0.6);
  const fabric = mat(0x2b4059, 0.95, 0.02);
  const seat = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.07, 0.48), fabric);
  seat.position.set(0, 0.46, 0); seat.castShadow = seat.receiveShadow = true; g.add(seat);
  const back = new THREE.Mesh(new THREE.BoxGeometry(0.48, 0.56, 0.07), fabric);
  back.position.set(0, 0.78, -0.22); back.castShadow = true; g.add(back);
  const post = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.42, 12), frame);
  post.position.set(0, 0.24, 0); post.castShadow = true; g.add(post);
  const base = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.05, 12), frame);
  base.position.set(0, 0.04, 0); g.add(base);
  for (let i = 0; i < 5; i++) {
    const a = (i / 5) * Math.PI * 2;
    const arm = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.035, 0.05), frame);
    arm.position.set(Math.cos(a) * 0.17, 0.05, Math.sin(a) * 0.17);
    arm.rotation.y = -a; g.add(arm);
    const wheel = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.028, 0.03, 10), mat(0x16283a, 0.7, 0.2));
    wheel.rotation.z = Math.PI / 2;
    wheel.position.set(Math.cos(a) * 0.33, 0.028, Math.sin(a) * 0.33); g.add(wheel);
  }
  for (const sx of [-1, 1]) {
    const arm = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.06, 0.34), frame);
    arm.position.set(sx * 0.28, 0.62, -0.02); g.add(arm);
  }
  return g;
}

function makeDesk() {
  const g = new THREE.Group();
  g.name = 'office-desk';
  // Seated employee is on -Z, looking along +Z. Keep input devices on that edge.
  g.userData.ergonomics = { seat: [0, 0.6, -0.72], keyboard: [0, DESK_H + 0.035, -0.24], spacebarZ: -0.292, mouseX: -0.34 };
  const top = new THREE.Mesh(new THREE.BoxGeometry(DESK_W, 0.05, DESK_D), mat(0xd5c2a0, 0.72, 0.08));
  top.position.set(0, DESK_H, 0); top.castShadow = top.receiveShadow = true; g.add(top);
  const legMat = mat(0x1a2b3c, 0.5, 0.5);
  for (const sx of [-1, 1]) {
    const leg = new THREE.Mesh(new THREE.BoxGeometry(0.07, DESK_H, DESK_D - 0.12), legMat);
    leg.position.set(sx * (DESK_W / 2 - 0.09), DESK_H / 2, 0); leg.castShadow = true; g.add(leg);
  }
  const rail = new THREE.Mesh(new THREE.BoxGeometry(DESK_W - 0.3, 0.05, 0.05), legMat);
  rail.position.set(0, 0.16, 0); g.add(rail);
  const kb = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.02, 0.15), mat(0x152435, 0.6, 0.2));
  kb.name = 'keyboard-body';
  kb.position.set(0, DESK_H + 0.035, -0.24); g.add(kb);
  const keyMat = mat(0x607184, 0.78, 0.04);
  const keyGeo = new THREE.BoxGeometry(0.027, 0.008, 0.023);
  for (let row = 0; row < 3; row++) for (let col = 0; col < 12; col++) {
    const key = new THREE.Mesh(keyGeo, keyMat);
    key.position.set(-0.18 + col * 0.032, DESK_H + 0.05, -0.198 - row * 0.029); g.add(key);
  }
  const spacebar = new THREE.Mesh(new THREE.BoxGeometry(0.19, 0.008, 0.022), keyMat);
  spacebar.name = 'keyboard-spacebar';
  spacebar.position.set(0, DESK_H + 0.05, -0.292); g.add(spacebar);
  const mouse = new THREE.Mesh(new THREE.SphereGeometry(1, 12, 8), mat(0x25394c, 0.66, 0.06));
  mouse.name = 'mouse'; mouse.scale.set(0.036, 0.021, 0.052);
  mouse.position.set(-0.34, DESK_H + 0.042, -0.24); g.add(mouse);
  const wheel = new THREE.Mesh(new THREE.BoxGeometry(0.009, 0.008, 0.025), keyMat);
  wheel.position.set(-0.34, DESK_H + 0.064, -0.222); g.add(wheel);
  const mug = new THREE.Mesh(new THREE.CylinderGeometry(0.038, 0.032, 0.1, 14), mat(0xbfd4e6, 0.6, 0.05));
  mug.position.set(0.62, DESK_H + 0.075, 0.2); mug.castShadow = true; g.add(mug);
  const paper = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.012, 0.32), mat(0xc8d8e8, 0.9, 0.02));
  paper.position.set(-0.66, DESK_H + 0.032, 0.16); paper.rotation.y = 0.22; g.add(paper);
  const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.055, 0.1, 12), mat(0x2a4a56, 0.8, 0.05));
  pot.position.set(-0.68, DESK_H + 0.075, -0.22); g.add(pot);
  const leafMat = mat(0x2f7a5f, 0.75, 0.02);
  for (let i = 0; i < 5; i++) {
    const a = (i / 5) * Math.PI * 2;
    const leaf = new THREE.Mesh(new THREE.ConeGeometry(0.035, 0.22, 6), leafMat);
    leaf.position.set(-0.68 + Math.cos(a) * 0.04, DESK_H + 0.2, -0.22 + Math.sin(a) * 0.04);
    leaf.rotation.set(Math.cos(a) * 0.42, 0, -Math.sin(a) * 0.42); g.add(leaf);
  }
  return g;
}

function makeMonitor(shared = null) {
  const g = new THREE.Group();
  g.name = 'office-monitor';
  g.userData.ergonomics = { screenNormal: [0, 0, -1], screen: [0, DESK_H + 0.42, 0.138] };
  const shell = mat(0x152435, 0.55, 0.35);
  const stand = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.02, 0.14), shell);
  stand.position.set(0, DESK_H + 0.035, 0.16); g.add(stand);
  const col = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.2, 0.05), shell);
  col.position.set(0, DESK_H + 0.13, 0.16); g.add(col);
  const bezel = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.38, 0.035), shell);
  bezel.position.set(0, DESK_H + 0.42, 0.16); bezel.castShadow = true; g.add(bezel);
  const canvas = shared?.canvas || document.createElement('canvas');
  if (!shared) { canvas.width = 512; canvas.height = 320; }
  const tex = shared?.tex || new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const screenMat = shared?.screenMat || new THREE.MeshStandardMaterial({ map: tex, emissive: 0xffffff, emissiveMap: tex, emissiveIntensity: 1.1, roughness: 0.35, metalness: 0 });
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.57, 0.33), screenMat);
  screen.name = 'employee-facing-screen';
  screen.position.set(0, DESK_H + 0.42, 0.138);
  screen.rotation.y = Math.PI; g.add(screen);
  return { group: g, canvas, tex, screenMat };
}

function drawScreen(u, st) {
  const c = u.canvas, g = c.getContext('2d');
  const accent = STATUS_COLOR[st.mode] || '#54708a';
  g.fillStyle = '#08131e'; g.fillRect(0, 0, c.width, c.height);
  g.fillStyle = accent; g.globalAlpha = st.mode === 'idle' ? 0.35 : 0.95;
  g.fillRect(0, 0, c.width, 46); g.globalAlpha = 1;
  g.fillStyle = '#04121a'; g.font = 'bold 30px "Microsoft YaHei",sans-serif';
  g.fillText(st.name || '', 18, 34);
  g.font = '22px "Microsoft YaHei",sans-serif'; g.textAlign = 'right';
  g.fillText(STATUS_TEXT[st.mode] || st.label || '', c.width - 18, 34); g.textAlign = 'left';
  g.font = '20px "Microsoft YaHei",sans-serif'; g.fillStyle = '#9fe6df';
  g.fillText(String((st.task && st.task.title) || '当前没有任务').slice(0, 16), 18, 92);
  const busy = st.mode === 'working' || st.mode === 'handoff';
  g.fillStyle = st.mode === 'idle' ? '#1e3346' : accent;
  for (let i = 0; i < 6; i++) {
    g.globalAlpha = busy ? 0.55 + 0.45 * Math.abs(Math.sin(performance.now() / 700 + i)) : 0.28;
    g.fillRect(18, 124 + i * 30, 90 + ((i * 53) % 190), 12);
  }
  g.globalAlpha = 1; g.fillStyle = '#3f6a80'; g.font = '16px "Microsoft YaHei",sans-serif';
  g.fillText('AI TEAM · WORKSPACE', 18, c.height - 14);
  u.tex.needsUpdate = true;
  u.screenMat.emissiveIntensity = busy ? 1.5 : (st.mode === 'idle' ? 0.55 : 1.0);
}

/* ---------------- 场景实例 ---------------- */
export function createOffice(opts) {
  let host = opts.host, labelLayer = opts.labels;
  const onSelect = opts.onSelect || (() => {});
  let state = opts.state, selected = opts.selected || 'chief';
  let sceneConfig = resolveSceneConfig(state);
  const units = {}, pickables = [];
  let disposed = false, built = false, nextWalkAt = 1;
  let detailView = false;

  const canvas = document.createElement('canvas');
  canvas.className = 'office-3d-canvas';
  host.appendChild(canvas);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, sceneConfig.quality === 'low' ? 1 : sceneConfig.quality === 'high' ? 2 : 1.25));
  renderer.shadowMap.enabled = sceneConfig.quality !== 'low';
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xe4edf0);
  scene.fog = new THREE.Fog(0xe4edf0, 35, 80);

  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 120);
  camera.position.set(12, 15, 20);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(0, 0, 3);
  controls.enableDamping = true;
  controls.dampingFactor = 0.06;
  controls.minDistance = 1.8;
  controls.maxDistance = 42;
  controls.maxPolarAngle = Math.PI * 0.49;
  controls.update();

  // Conference furniture belongs to the same scene, so scene changes keep animation alive.
  const conference = new THREE.Group();
  const table = new THREE.Mesh(new THREE.CylinderGeometry(2.65, 2.65, .16, 64), mat(0x173b4b,.4,.2));
  table.position.y=.81; table.scale.z=.72; table.receiveShadow=true; conference.add(table);
  const base = new THREE.Mesh(new THREE.CylinderGeometry(.65,.95,.72,32),mat(0x223342));
  base.position.y=.36; conference.add(base);
  const light = new THREE.Mesh(new THREE.TorusGeometry(2.55,.025,8,80),new THREE.MeshBasicMaterial({color:0x4fd6c8}));
  light.rotation.x=Math.PI/2;light.scale.y=.72;light.position.y=.9;conference.add(light);
  for(let i=0;i<state.roles.length;i++){const a=i*Math.PI*2/state.roles.length;const pad=new THREE.Mesh(new THREE.BoxGeometry(.35,.012,.25),mat(0x6dceca));pad.position.set(Math.sin(a)*2.18,.9,Math.cos(a)*1.54);pad.rotation.y=a;conference.add(pad);}
  conference.position.z=7.3;conference.visible=true;scene.add(conference);
  let conferenceMode=false;
  function isMeeting(){return Boolean(state.organization?.active || state.scene_preview);}
  function meetingMembers(){
    const rows=state.organization?.active?.participants;
    return rows?.length ? new Set(['chief',...rows.map(r=>r.role)]) : new Set(state.roles.map(r=>r.id));
  }
  function meetingSpeaking(u){
    const m=state.organization?.active;
    return Boolean(!state.scene_preview && m && ((m.participants||[]).some(t=>t.role===u.role.id && t.status==='running') || (state.tasks||[]).some(t=>t.role===u.role.id && t.status==='running' && (t.parent_id===m.id || t.id===m.id))));
  }
  function applyRoom(){
    const next=isMeeting(), members=meetingMembers();
    if(next!==conferenceMode){detailView=false;camera.position.set(...(next?[8,9,16]:[12,15,20]));controls.target.set(0,next?.8:0,next?7.3:3);}
    conferenceMode=next;conference.visible=true;
    Object.values(units).forEach(u=>{
      const destination=next && members.has(u.role.id)?'meeting':'office';
      if(u.destination!==destination) routeToSeat(u,destination);
    });
    canvas.dataset.scene=next?'meeting':'office';
  }
  function restoreRig(u){
    u.mixer.stopAllAction();
    u.rest.forEach(r=>{r.b.position.copy(r.p);r.b.quaternion.copy(r.q);r.b.scale.copy(r.s);});
  }
  function setWorld(u,x,y,z){u.person.position.set(x-u.officePosition.x,y,z-u.officePosition.z);}
  function routeToSeat(u,destination){
    const here=u.person.getWorldPosition(new THREE.Vector3());
    const dest=destination==='meeting'?u.meetingSeat:u.officeSeat;
    u.destination=destination;u.gesture=0;u.walk=null;
    const side=here.x<0?-4.3:4.3;
    const points=[];
    if(here.z<3.6){points.push([here.x,here.z-.35],[side,here.z-.35],[side,3.7]);}
    else {
      // Retrace an outer ellipse before using the aisle, also on mid-journey reversal.
      const a=Math.atan2(here.x/4.3,(here.z-7.3)/3.5),end=side<0?-Math.PI/2:Math.PI/2;
      const radius=Math.max(1,Math.hypot(here.x/4.3,(here.z-7.3)/3.5));
      points.push([Math.sin(a)*4.3*radius,7.3+Math.cos(a)*3.5*radius]);
      const delta=Math.atan2(Math.sin(end-a),Math.cos(end-a));
      for(let n=1;n<=8;n++){const angle=a+delta*n/8;points.push([Math.sin(angle)*4.3*radius,7.3+Math.cos(angle)*3.5*radius]);}
      points.push([side,7.3],[side,3.7]);
    }
    if(destination==='meeting'){
      // Approach around the outside of the ellipse, never through the tabletop.
      const angle=Math.atan2(dest.x,(dest.z-7.3)*3.45/2.7);
      const start=side<0?-Math.PI/2:Math.PI/2;
      let delta=Math.atan2(Math.sin(angle-start),Math.cos(angle-start));
      points.push([side,7.3]);
      for(let n=1;n<=8;n++){const a=start+delta*n/8;points.push([Math.sin(a)*4.3,7.3+Math.cos(a)*3.5]);}
      points.push([dest.x,dest.z]);
    }else{points.push([side,dest.z-.35],[dest.x,dest.z-.35],[dest.x,dest.z]);}
    const wasWalking=u.phase==='walking';
    const startPose=u.rest.map(r=>r.b.quaternion.clone());
    if(!wasWalking){u.mixer.stopAllAction();u.rest.forEach((r,i)=>r.b.quaternion.copy(startPose[i]));}
    u.motion={points,index:0,time:0,startY:here.y,startPose};
    u.phase=wasWalking?'walking':'standing';
    if(sceneConfig.reducedMotion){setWorld(u,dest.x,u.home.y,dest.z);finishSeat(u);}
  }
  function finishSeat(u){
    u.person.userData.seatKind=u.destination;
    restoreRig(u);
    u.rest.forEach(r=>{r.seated=r[u.destination].clone();r.b.quaternion.copy(r.seated);});
    const seat=u.destination==='meeting'?u.meetingSeat:u.officeSeat;
    setWorld(u,seat.x,u.home.y,seat.z);u.person.rotation.y=seat.angle;
    u.phase='seated';u.motion=null;
  }
  function advanceMotion(u,dt){
    if(!u.motion)return false;
    const m=u.motion,p=u.person;m.time+=dt;
    if(u.phase==='standing' || u.phase==='sitting'){
      const k=Math.min(m.time/.85,1),ease=k*k*(3-2*k),standing=u.phase==='standing';
      u.rest.forEach((r,i)=>r.b.quaternion.copy(m.startPose[i]).slerp(standing?r.q:r[u.destination],ease));
      p.position.y=m.startY+((standing?0:u.home.y)-m.startY)*ease;
      if(k===1){if(u.phase==='sitting')finishSeat(u);else{u.phase='walking';m.time=0;if(u.walkAction)u.walkAction.reset().play();}}
      return true;
    }
    u.mixer.update(dt);p.position.y=0;
    const target=m.points[m.index],x=p.position.x+u.officePosition.x,z=p.position.z+u.officePosition.z;
    const dx=target[0]-x,dz=target[1]-z,d=Math.hypot(dx,dz),step=WALK_SPEED*dt;
    if(d>0.001)p.rotation.y=Math.atan2(dx,dz);
    const k=d<=step?1:step/d;setWorld(u,x+dx*k,0,z+dz*k);
    if(d<=step){m.index++;if(m.index>=m.points.length){
      m.startPose=u.rest.map(r=>r.b.quaternion.clone());m.startY=p.position.y;
      u.mixer.stopAllAction();u.rest.forEach((r,i)=>r.b.quaternion.copy(m.startPose[i]));
      u.phase='sitting';m.time=0;p.rotation.y=(u.destination==='meeting'?u.meetingSeat:u.officeSeat).angle;
    }}
    return true;
  }
  const clock = new THREE.Clock();
  let lastTick = -1;
  const raycaster = new THREE.Raycaster(), pointer = new THREE.Vector2();

  let campus = createCampus(scene, sceneConfig);

  /* --- 灯光 --- */
  scene.add(new THREE.HemisphereLight(0xe6f5ff, 0x728f91, 2));
  const key = new THREE.DirectionalLight(0xfff5df, 2.4);
  key.position.set(5.5, 9.5, 6.5); key.castShadow = true;
  key.shadow.mapSize.set(sceneConfig.quality==='high'?2048:1024,sceneConfig.quality==='high'?2048:1024);
  key.shadow.camera.near = 1; key.shadow.camera.far = 30;
  key.shadow.camera.left = -9; key.shadow.camera.right = 9;
  key.shadow.camera.top = 18; key.shadow.camera.bottom = -12;
  key.shadow.bias = -0.0016; scene.add(key);
  const fill = new THREE.DirectionalLight(0x6fb3ff, 0.35);
  fill.position.set(-6, 5, -5); scene.add(fill);
  for (const z of [-2.3, 0, 2.3]) {
    const p = new THREE.PointLight(0xbfe3ff, 12, 7, 2);
    p.position.set(0, HEIGHT - 0.3, z); scene.add(p);
  }

  /* --- 状态推导：全部来自真实任务队列 --- */
  function roleState(id) {
    const rows = state.tasks.filter(t => t.role === id);
    const running = rows.find(t => t.status === 'running');
    const active = running || rows.find(t => ['delegated','consulting','learning'].includes(t.status)) || rows.find(t => t.status === 'queued');
    const waiting = rows.find(t => ['waiting_input', 'needs_review', 'failed'].includes(t.status));
    const latest = active || waiting || rows[0];
    if (!state.online) return { mode: 'offline', label: '连接中断', task: latest };
    if (running) return { mode: 'working', label: '正在处理', task: running };
    if (state.engine && state.engine.daily_limit_reached) return { mode: 'paused', label: '今日调用已达上限', task: latest };
    if (state.engine && state.engine.blocked_until) return { mode: 'paused', label: '额度暂停', task: latest };
    if (!state.settings.enabled) return { mode: 'paused', label: '队列暂停', task: latest };
    if (active) return { mode: ['delegated','consulting','learning'].includes(active.status) ? 'handoff' : 'queued', label: '等待岗位交接', task: active };
    if (waiting) return { mode: 'waiting', label: '等待补充 / 审阅', task: waiting };
    return { mode: 'idle', label: '待命', task: latest };
  }

  function employeeCaption(u){
    if(u.phase==='standing')return '起身中';
    if(u.phase==='walking')return u.destination==='meeting'?'前往会议室':'返回工位';
    if(u.phase==='sitting')return '入座中';
    const st=u.state||{mode:'idle'};
    return u.destination==='meeting' ? (state.scene_preview?'会议室预览':(meetingSpeaking(u)?'正在汇报 / 讨论':(['paused','offline'].includes(st.mode)?st.label:'参会 · 等待发言'))) : (STATUS_TEXT[st.mode] || st.label);
  }
  function applyState() {
    if (!built) return;
    applyRoom();
    for (const r of state.roles) {
      const u = units[r.id]; if (!u) continue;
      const st = roleState(r.id); st.name = r.name;
      const wasIdle = u.state && u.state.mode === 'idle';
      u.state = st;
      u.label.className = 'ws-label ' + st.mode + (selected === r.id ? ' selected' : '');
      u.label.querySelector('b').textContent = conferenceMode && r.name.length>8 ? r.name.slice(0,8)+'…' : r.name;
      u.label.querySelector('span').textContent = employeeCaption(u);
      u.label.style.setProperty('--ws', STATUS_COLOR[st.mode] || '#54708a');
      drawScreen(u, st);
      u.screenMat.color.copy(new THREE.Color(ROLE_COLOR[r.id] || 0x4fd6c8)).lerp(new THREE.Color(0xffffff), 0.25);
      if (u.ring) u.ring.material.color.set(STATUS_COLOR[st.mode] || '#54708a');
      // 新完成的成果 → 起身示意
      const doneAt = state.tasks.filter(t => t.role === r.id && t.status === 'completed').map(t => t.updated_at).sort().pop();
      if (u.doneAt && doneAt && doneAt !== u.doneAt) celebrate(u);
      u.doneAt = doneAt;
    }
  }

  /* 任务完成时起身示意一下，再回座 */
  function celebrate(u) { u.lastDraw=0; }
  /* --- 建工位 --- */
  async function build() {
    const avatars = await Promise.all(['Business_Male_01','Business_Female_01'].map(async name=>{
      // Version the URL to replace cached GLBs that used embedded blob: images.
      const avatar=await new GLTFLoader().loadAsync('./3d/models/humans/'+name+'.glb?v=same-origin-textures-1');
      avatar.scene.traverse(o=>{if(o.isMesh)for(const m of Array.isArray(o.material)?o.material:[o.material]){
        if(!m.map?.image)throw new Error('人物贴图未加载完整，请刷新重试');
      }});
      return avatar;
    }));
    if (disposed) return;

    for (const r of state.roles) {
      const extra=state.roles.filter(x=>x.is_employee).findIndex(x=>x.id===r.id);
      const [x, z] = LAYOUT[r.id] || [-5+(Math.max(extra,0)%2)*10,-4.5+Math.floor(Math.max(extra,0)/2)*1.2];
      const chief = r.id === 'chief';
      const g = new THREE.Group();
      g.position.set(x, 0, z);
      scene.add(g);

      const desk = makeDesk();
      if (chief) desk.scale.x = 1.18;
      g.add(desk);
      const chair = makeChair();
      chair.position.set(0, 0, -0.72); g.add(chair);

      const workObjects=[desk];
      const monitor = makeMonitor();
      workObjects.push(monitor.group);
      if (chief) {
        monitor.group.position.set(-0.36, 0, 0);
        monitor.group.rotation.y = -0.32;
        const second = makeMonitor(monitor);
        second.group.position.set(0.44, 0, 0);
        second.group.rotation.y = 0.38; g.add(second.group);workObjects.push(second.group);
      }
      g.add(monitor.group);

      const avatarIndex=['hr','media','finance','research'].includes(r.id)?1:0;
      const gltf=avatars[avatarIndex];
      const clips=Object.fromEntries(gltf.animations.map(c=>[c.name,c]));
      const person = skeletonClone(gltf.scene);
      person.userData.humanAvatar=true;
      person.userData.character=avatarIndex?'商务女性':'商务男性';
      const color = new THREE.Color(ROLE_COLOR[r.id] || 0x4fd6c8);
      person.traverse(o => {
        if (o.isMesh || o.isSkinnedMesh) {
          o.castShadow = true; o.receiveShadow = true; o.frustumCulled = false;
          // Preserve skin, hair and clothing textures; role identity lives in desk/ring UI.
          o.material = Array.isArray(o.material)?o.material.map(m=>m.clone()):o.material.clone();
        }
      });
      const rest=[];person.traverse(b=>{if(b.isBone)rest.push({b,p:b.position.clone(),q:b.quaternion.clone(),s:b.scale.clone()});});
      poseSeatedBones(person);
      rest.forEach(r=>{r.office=r.b.quaternion.clone();r.seated=r.office.clone();});
      const off = seatedOffsetY(person);
      rest.forEach(r=>r.b.quaternion.copy(r.q));
      person.userData.seatKind='meeting';poseSeatedBones(person);
      rest.forEach(r=>{r.meeting=r.b.quaternion.clone();r.b.quaternion.copy(r.office);});
      person.userData.seatKind='office';
      person.position.set(0, off, -0.72);
      g.add(person);

      // 骨骼引用一次性缓存，避免每帧遍历整棵树
      const b = {
        spine: bone(person, 'Spine1'), spine0: bone(person, 'Spine'),
        neck: bone(person, 'Neck'), head: bone(person, 'Head'),
        la: bone(person, 'LeftArm'), ra: bone(person, 'RightArm'),
        lf: bone(person, 'LeftForeArm'), rf: bone(person, 'RightForeArm'),
        lh: bone(person, 'LeftHand'), rh: bone(person, 'RightHand')
      };
      const mixer = new THREE.AnimationMixer(person);
      const walkAction = clips['walk'] ? mixer.clipAction(clips['walk']) : null;
      const agreeAction = clips['agree'] ? mixer.clipAction(clips['agree']) : null;
      if (agreeAction) { agreeAction.setLoop(THREE.LoopOnce); agreeAction.clampWhenFinished = true; }
      if (walkAction) { walkAction.setEffectiveWeight(1); walkAction.timeScale = 1.15; }

      const ring = new THREE.Mesh(
        new THREE.RingGeometry(0.62, 0.7, 40),
        new THREE.MeshBasicMaterial({ color: 0x54708a, transparent: true, opacity: 0.5, side: THREE.DoubleSide })
      );
      ring.rotation.x = -Math.PI / 2; ring.position.set(0, 0.012, -0.72); g.add(ring);

      const hit = new THREE.Mesh(new THREE.BoxGeometry(2.0, 1.7, 2.0), new THREE.MeshBasicMaterial({ visible: false }));
      hit.position.set(0, 0.85, -0.2); hit.userData.roleId = r.id; g.add(hit); pickables.push(hit);

      const label = document.createElement('div');
      label.className = 'ws-label';
      label.innerHTML = '<b></b><span></span>';
      labelLayer.appendChild(label);

      const seatIndex=state.roles.findIndex(row=>row.id===r.id),a=seatIndex*Math.PI*2/state.roles.length;
      const meetingSeat={x:Math.sin(a)*3.45,z:7.3+Math.cos(a)*2.7,angle:Math.atan2(-Math.sin(a)*3.45,-Math.cos(a)*2.7)};
      const meetingChair=makeChair();meetingChair.position.set(meetingSeat.x,0,meetingSeat.z);meetingChair.rotation.y=meetingSeat.angle;scene.add(meetingChair);
      units[r.id] = {rest,hit,meetingChair,meetingSeat,officeSeat:{x,z:z-.72,angle:0},destination:'office',phase:'seated',motion:null,
        workObjects,officeChair:chair,officePosition:g.position.clone(),targetPosition:g.position.clone(),targetRotation:0,
        group: g, canvas: monitor.canvas, tex: monitor.tex, screenMat: monitor.screenMat,
        person, ring, label, role: r, bones: b, mixer, walkAction, agreeAction,
        home: new THREE.Vector3(0, off, -0.72),
        seed: Math.random() * 100, walk: null, walkCooldown: 6 + Math.random() * 22
      };
    }
    batchStaticFurniture(scene,Object.values(units).flatMap(u=>[...u.workObjects,u.officeChair,u.meetingChair]));
    built = true;
    applyState();
    if (opts.onReady) opts.onReady();
  }

  /* --- 交互 --- */
  function focusEmployee(){
    const u=units[selected];if(!u)return;
    const head=bone(u.person,'Head').getWorldPosition(new THREE.Vector3());
    const angle=u.person.rotation.y;
    const offset=new THREE.Vector3(1.9,.75,1.3).applyAxisAngle(new THREE.Vector3(0,1,0),angle);
    controls.target.copy(head).add(new THREE.Vector3(0,-.15,0));
    camera.position.copy(controls.target).add(offset);controls.update();
  }
  function onPointerDown(e) {
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObjects(pickables, false)[0];
    if (hit && hit.object.userData.roleId) {
      selected = hit.object.userData.roleId;
      applyState();
      if(detailView)focusEmployee();
      onSelect(selected);
    }
  }
  renderer.domElement.addEventListener('pointerdown', onPointerDown);

  function resize() {
    const w = Math.max(320, host.clientWidth || 800), h = Math.max(260, host.clientHeight || 520);
    renderer.shadowMap.enabled=sceneConfig.quality==='high' || (sceneConfig.quality==='auto' && w>=700);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov=Math.min(85,2*Math.atan(Math.tan(42*Math.PI/360)*Math.max(1,1.65/camera.aspect))*180/Math.PI);
    camera.updateProjectionMatrix();
    canvas.style.width = '100%'; canvas.style.height = '100%';
  }
  resize();
  const ro = new ResizeObserver(resize); ro.observe(host);

  /* --- 主循环：动作幅度按「十米外看得见」设计 --- */
  const _v = new THREE.Vector3();
  let raf = 0, elapsed = 0;
  function animate() {
    if (disposed) return;
    raf = requestAnimationFrame(animate);
    const dt = Math.min(clock.getDelta(), 0.1);
    elapsed += dt;
    const t = elapsed;


    for (const id in units) {
      const u = units[id];
      if (!u.person) continue;
      const st = u.state || { mode: 'idle' };
      const p = u.person, B = u.bones;
      const busy = u.destination==='meeting'?meetingSpeaking(u):st.mode==='working', handoff = st.mode === 'handoff';
      const moved=advanceMotion(u,dt);
      if(u.labelPhase!==u.phase){u.label.querySelector('span').textContent=employeeCaption(u);u.labelPhase=u.phase;}
      u.hit.position.set(p.position.x,p.position.y+1,p.position.z);
      u.ring.position.set(p.position.x,.012,p.position.z);
      if(moved)continue;
      if(sceneConfig.reducedMotion)continue;

      if(p.userData.humanAvatar){
        p.position.y=u.home.y;
        animateHumanSeated(u,t,busy,u.destination==='meeting');
        if(u.ring)u.ring.material.opacity=busy?.55+.2*Math.abs(Math.sin(t*2.4)):.4;
        if(busy&&(!u.lastDraw||t-u.lastDraw>.35)){drawScreen(u,u.state);u.lastDraw=t;}
        continue;
      }

      /* ---- 坐姿动作 ---- */
      const spd = busy ? 2.6 : (handoff ? 1.5 : 1.15);       // 呼吸频率
      const amp = busy ? 0.034 : (st.mode === 'idle' ? 0.030 : 0.016); // 起伏幅度（米）
      p.position.y = u.home.y; // 呼吸只作用于上身，双脚保持落地。
      // 躯干：呼吸 + 忙碌时前倾
      if (B.spine) B.spine.rotation.x = 0.05 + (busy ? 0.09 : 0) + Math.sin(t * spd * 0.9 + u.seed) * 0.035;
      if (B.spine0) B.spine0.rotation.x = 0.07 + (busy ? 0.05 : 0) + Math.sin(t * spd * 0.7 + u.seed) * 0.02;
      // 头：缓慢点头 + 不规则的转头张望（待命时更明显）
      const lookAmp = busy ? 0.12 : 0.52;
      if (B.head) B.head.rotation.y = Math.sin(t * 0.33 + u.seed) * Math.sin(t * 0.12 + u.seed * 1.7) * lookAmp;
      if (B.head) B.head.rotation.x = -0.04 + Math.sin(t * spd * 0.8 + u.seed) * 0.05 + (busy ? 0.10 : 0);
      if (B.neck) B.neck.rotation.y = Math.sin(t * 0.33 + u.seed + 0.6) * Math.sin(t * 0.12 + u.seed * 1.7) * lookAmp * 0.4;
      // 手臂与手：忙碌时大幅打字，待命时轻微摆动
      const w = conferenceMode ? (busy ? 2.6 : .8) : (busy ? 9 : (handoff ? 3.4 : 1.6));
      const swing = busy ? 0.46 : (handoff ? 0.20 : 0.12);
      if (B.lf) B.lf.rotation.x = Math.sin(t * w + u.seed) * swing;
      if (B.rf) B.rf.rotation.x = Math.sin(t * w + Math.PI + u.seed) * swing;
      if (B.la) B.la.rotation.z = -0.72 + Math.sin(t * w * 0.5 + u.seed) * swing * 0.25;
      if (B.ra) B.ra.rotation.z = 0.72 - Math.sin(t * w * 0.5 + Math.PI + u.seed) * swing * 0.25;
      if (B.lh) B.lh.rotation.x = Math.sin(t * w * 1.3 + u.seed) * swing * 0.5;
      if (B.rh) B.rh.rotation.x = Math.sin(t * w * 1.3 + Math.PI + u.seed) * swing * 0.5;
      // 状态环
      if (u.ring) u.ring.material.opacity = busy ? 0.55 + 0.3 * Math.abs(Math.sin(t * 2.4)) : 0.4;
      if (busy && (!u.lastDraw || t - u.lastDraw > 0.35)) { drawScreen(u, u.state); u.lastDraw = t; }
    }
    controls.update();
    updateLabels();
    renderer.render(scene, camera);
    // 每 0.5 秒回报一次运行状态：既是有用信息，也便于确认场景确实在跑
    if (opts.onTick && t - lastTick > 0.5) {
      lastTick = t;
      opts.onTick({ seconds: t, walking: Object.values(units).filter(u => u.phase==='walking').length, built });
    }


  }

  function updateLabels() {
    const w = host.clientWidth, h = host.clientHeight;
    const candidates=[];
    for (const u of Object.values(units)) {
      const id=u.role.id;if (!u.label) continue;
      const px = u.group.position.x + u.person.position.x;
      const pz = u.group.position.z + u.person.position.z;
      _v.set(px, u.phase==='walking'?2.1:1.95, pz + 0.1);
      _v.project(camera);
      // Keep the meeting table readable; everyone remains selectable via the seat or roster.
      const x=(_v.x*.5+.5)*w,y=(-_v.y*.5+.5)*h;
      u.label.style.display='block';
      const lw=u.label.offsetWidth,lh=u.label.offsetHeight;
      candidates.push({id,x,y,z:_v.z,width:lw,height:lh,selected:id===selected,
        speaking:meetingSpeaking(u),working:u.state?.mode==='working'});
    }
    const maxVisible=Math.max(2,Math.min(conferenceMode?6:12,Math.floor(w*h/(conferenceMode?52000:33000))));
    const reservedRects=opts.labelObstacles?.()||[];
    for(const placement of layoutOfficeLabels(candidates,{width:w,height:h},{maxVisible,reservedRects})) {
      const label=units[placement.id].label;
      label.style.display=placement.visible?'block':'none';
      label.dataset.layout=placement.visible?(placement.displaced?'shifted':'anchored'):placement.reason;
      label.setAttribute('aria-hidden',String(!placement.visible));
      if(placement.visible)label.style.transform=`translate(-50%,-100%) translate(${placement.x}px,${placement.y}px)`;
    }
  }

  build().catch(err => {
    host.querySelectorAll('.office-3d-loading').forEach(n=>n.remove());
    const el = document.createElement('div');
    el.className = 'office-3d-error';
    el.textContent = '三维场景加载失败：' + ((err && err.message) || err) + '（请确认服务已启动，刷新后重试）';
    host.appendChild(el);
    if(opts.onError)opts.onError(el.textContent);
  });
  animate();

  return {
    get host() { return host; },
    /* 界面重渲染会换掉容器元素；此时把画布与标签搬过去即可，
       不能销毁重建 —— 否则每次重渲染动画都会从 0 重新开始。 */
    attach(newHost, newLabels) {
      if (!newHost) return;
      if (built) newHost.querySelectorAll('.office-3d-loading').forEach(n=>n.remove());
      if (newHost !== host) {
        newHost.querySelectorAll('canvas').forEach(c => c.remove());
        newHost.appendChild(canvas);
        host = newHost;
        ro.disconnect(); ro.observe(host);
      }
      if (newLabels && newLabels !== labelLayer) {
        for (const id in units) if (units[id].label) newLabels.appendChild(units[id].label);
        labelLayer = newLabels;
      }
      resize();
    },
    update(next) {
      state = next;
      const resolved=resolveSceneConfig(state);
      if(JSON.stringify(resolved)!==JSON.stringify(sceneConfig)){sceneConfig=resolved;campus.dispose();campus=createCampus(scene,sceneConfig);resize();}
      applyState();
    },
    select(id) { selected = id; applyState();if(detailView)focusEmployee(); },
    resize,
    configure() {
      sceneConfig = resolveSceneConfig(state);
      campus.dispose(); campus = createCampus(scene, sceneConfig);
      renderer.setPixelRatio(Math.min(devicePixelRatio, sceneConfig.quality === 'low' ? 1 : sceneConfig.quality === 'high' ? 2 : 1.25));
      renderer.shadowMap.enabled = sceneConfig.quality !== 'low';
      const size=sceneConfig.quality==='high'?2048:1024;
      if(key.shadow.mapSize.x!==size){key.shadow.map?.dispose();key.shadow.map=null;key.shadow.mapSize.set(size,size);}
      if(sceneConfig.reducedMotion)Object.values(units).filter(u=>u.motion).forEach(finishSeat);
      resize();
    },
    view(id) {
      detailView=id==='detail';if(detailView){focusEmployee();return;}
      const views = { overview:[[12,15,20],[0,0,3]], office:[[7,9,-10],[0,.6,0]], detail:[[2.1,1.9,-2.8],[0,1,-.35]], meeting:[[8,9,16],[0,.8,7.3]], lab:[[13,8,7],[7,1,-.5]], reception:[[-13,8,15],[-7,1,7]] };
      const v=views[id] || views.overview; camera.position.set(...v[0]); controls.target.set(...v[1]);controls.update();
    },
    /* 让指定岗位立刻起身走一圈，供验收与演示 */
    walk(id) { const u = units[id]; if (u) routeToSeat(u,u.destination==='meeting'?'office':'meeting'); },
    diagnostics() {scene.updateMatrixWorld(true);return {built,selected,detailView,camera:{position:camera.position.toArray(),target:controls.target.toArray()},meeting:conferenceMode,preview:Boolean(state.scene_preview),drawCalls:renderer.info.render.calls,triangles:renderer.info.render.triangles,memory:{...renderer.info.memory},units:Object.values(units).map(u=>({id:u.role.id,character:u.person.userData.character,humanAvatar:Boolean(u.person.userData.humanAvatar),phase:u.phase,destination:u.destination,speaking:meetingSpeaking(u),yaw:u.person.rotation.y,forward:[Math.sin(u.person.rotation.y),0,Math.cos(u.person.rotation.y)],position:u.person.getWorldPosition(new THREE.Vector3()).toArray(),desk:u.group.position.toArray(),chair:u.meetingChair.position.toArray(),bones:Object.fromEntries(['Hips','LeftUpLeg','LeftLeg','LeftFoot','RightUpLeg','RightLeg','RightFoot','LeftHand','RightHand','Head'].map(n=>[n,bone(u.person,n)?.getWorldPosition(new THREE.Vector3()).toArray()]))}))};},
    dispose() {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener('pointerdown', onPointerDown);
      labelLayer.querySelectorAll('.ws-label').forEach(n => n.remove());
      scene.traverse(o => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => { if (m.map) m.map.dispose(); m.dispose(); });
      });
      renderer.dispose();
      canvas.remove();
    }
  };
}
