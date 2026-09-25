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
import { createPlant } from './realistic-props.js';
import {createBilliardRoom} from './billiard-room.js';
import {LEISURE_SPOTS,eligibleForLeisure,leisurePath,leisureExitPath} from './leisure-routes.js';
import { createOfficeEnvironment, createArchitecturalMaterials } from './architectural-materials.js';
import { resolveSceneConfig } from './scene-config.js';
import { poseHumanSeated, animateHumanSeated, poseHumanLeisure } from './human-rig.js';
import { layoutOfficeLabels } from './label-layout.js';
import {createTableMeetingDisplay,meetingPresentation} from './meeting-panel.js';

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

function makeChair(cache=new Map()) {
  const g=new THREE.Group();
  const metal=mat(0xb3b5b1,.28,.85),rubber=mat(0x20221f,.9,0),fabric=mat(0x55564f,.97,0);
  function rounded(w,h,d,r) {
    const key=[w,h,d,r].join(",");if(cache.has(key))return cache.get(key);
    const shape=new THREE.Shape();shape.moveTo(-w/2+r,-h/2);shape.lineTo(w/2-r,-h/2);shape.quadraticCurveTo(w/2,-h/2,w/2,-h/2+r);shape.lineTo(w/2,h/2-r);shape.quadraticCurveTo(w/2,h/2,w/2-r,h/2);shape.lineTo(-w/2+r,h/2);shape.quadraticCurveTo(-w/2,h/2,-w/2,h/2-r);shape.lineTo(-w/2,-h/2+r);shape.quadraticCurveTo(-w/2,-h/2,-w/2+r,-h/2);
    const geometry=new THREE.ExtrudeGeometry(shape,{depth:d,bevelEnabled:true,bevelThickness:.008,bevelSize:.008,bevelSegments:2,steps:1,curveSegments:4});geometry.translate(0,0,-d/2);cache.set(key,geometry);return geometry;
  }
  const seat=new THREE.Mesh(rounded(.5,.46,.06,.09),fabric);seat.rotation.x=-Math.PI/2;seat.position.set(0,.46,0);seat.castShadow=seat.receiveShadow=true;g.add(seat);
  const back=new THREE.Mesh(rounded(.47,.57,.035,.10),fabric);back.position.set(0,.8,-.22);back.rotation.x=-.10;back.castShadow=true;g.add(back);
  const support=new THREE.Mesh(rounded(.055,.45,.035,.02),metal);support.position.set(0,.58,-.26);support.rotation.x=-.16;g.add(support);
  const lumbar=new THREE.Mesh(rounded(.35,.055,.03,.02),rubber);lumbar.position.set(0,.67,-.245);g.add(lumbar);
  const post=new THREE.Mesh(new THREE.CylinderGeometry(.028,.033,.37,16),metal);post.position.y=.245;g.add(post);
  const sleeve=new THREE.Mesh(new THREE.CylinderGeometry(.043,.045,.15,16),rubber);sleeve.position.y=.13;g.add(sleeve);
  for(let i=0;i<5;i++){
    const a=i*Math.PI*2/5;
    const spoke=new THREE.Mesh(new THREE.CylinderGeometry(.017,.024,.31,8),metal);spoke.rotation.z=Math.PI/2;spoke.rotation.y=-a;spoke.position.set(Math.cos(a)*.16,.065,Math.sin(a)*.16);g.add(spoke);
    for(const offset of [-.018,.018]){const wheel=new THREE.Mesh(new THREE.CylinderGeometry(.032,.032,.019,12),rubber);wheel.rotation.x=Math.PI/2;wheel.position.set(Math.cos(a)*.31,.034,Math.sin(a)*.31+offset);g.add(wheel);}
  }
  for(const side of [-1,1]){
    const upright=new THREE.Mesh(new THREE.CylinderGeometry(.017,.017,.2,10),metal);upright.position.set(side*.265,.55,-.1);g.add(upright);
    const arm=new THREE.Mesh(rounded(.065,.31,.04,.025),rubber);arm.rotation.x=-Math.PI/2;arm.position.set(side*.265,.66,-.02);g.add(arm);
  }
  return g;
}

function makeDesk() {
  const g = new THREE.Group();
  g.name = 'office-desk';
  // Seated employee is on -Z, looking along +Z. Keep input devices on that edge.
  g.userData.ergonomics = { seat: [0, 0.6, -0.72], keyboard: [0, DESK_H + 0.035, -0.24], spacebarZ: -0.292, mouseX: -0.34 };
  const top = new THREE.Mesh(new THREE.BoxGeometry(DESK_W, 0.05, DESK_D), mat(0xd5c2a0, 0.72, 0.08));
  top.name="desk-top";top.position.set(0, DESK_H, 0); top.castShadow = top.receiveShadow = true; g.add(top);
  const legMat = mat(0xc6c7c3, 0.3, 0.8);
  for (const sx of [-1, 1]) for(const sz of [-1,1]) {
    const leg = new THREE.Mesh(new THREE.BoxGeometry(0.045, DESK_H, .045), legMat);
    leg.position.set(sx * (DESK_W / 2 - 0.09), DESK_H / 2, sz*(DESK_D/2-.10));leg.castShadow=true;g.add(leg);
  }
  const rail = new THREE.Mesh(new THREE.BoxGeometry(DESK_W - 0.3, 0.05, 0.05), legMat);
  rail.position.set(0, 0.16, 0); g.add(rail);
  const kb = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.02, 0.15), mat(0xc6c7c4, 0.35, 0.7));
  kb.name = 'keyboard-body';
  kb.position.set(0, DESK_H + 0.035, -0.24); g.add(kb);
  const keyMat = mat(0xf2f1e9, 0.7, 0.02);
  const keyGeo = new THREE.BoxGeometry(0.027, 0.008, 0.023);
  for (let row = 0; row < 3; row++) for (let col = 0; col < 12; col++) {
    const key = new THREE.Mesh(keyGeo, keyMat);
    key.position.set(-0.18 + col * 0.032, DESK_H + 0.05, -0.198 - row * 0.029); g.add(key);
  }
  const spacebar = new THREE.Mesh(new THREE.BoxGeometry(0.19, 0.008, 0.022), keyMat);
  spacebar.name = 'keyboard-spacebar';
  spacebar.position.set(0, DESK_H + 0.05, -0.292); g.add(spacebar);
  const mouse = new THREE.Mesh(new THREE.SphereGeometry(1, 12, 8), mat(0xf3f2ee, 0.38, 0.06));
  mouse.name = 'mouse'; mouse.scale.set(0.036, 0.021, 0.052);
  mouse.position.set(-0.34, DESK_H + 0.042, -0.24); g.add(mouse);
  const wheel = new THREE.Mesh(new THREE.BoxGeometry(0.009, 0.008, 0.025), keyMat);
  wheel.position.set(-0.34, DESK_H + 0.064, -0.222); g.add(wheel);
  const mug = new THREE.Mesh(new THREE.CylinderGeometry(0.038, 0.032, 0.1, 14), mat(0xbfd4e6, 0.6, 0.05));
  mug.position.set(0.62, DESK_H + 0.075, 0.2); mug.castShadow = true; g.add(mug);
  const paper = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.012, 0.32), mat(0xc8d8e8, 0.9, 0.02));
  paper.position.set(-0.66, DESK_H + 0.032, 0.16); paper.rotation.y = 0.22; g.add(paper);
  const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.055, 0.1, 12), mat(0x2a4a56, 0.8, 0.05));
  pot.name="desktop-plant-pot";pot.position.set(-0.68, DESK_H + 0.075, -0.22); g.add(pot);
  const leafMat = mat(0x2f7a5f, 0.75, 0.02);
  for (let i = 0; i < 5; i++) {
    const a = (i / 5) * Math.PI * 2;
    const leaf = new THREE.Mesh(new THREE.ConeGeometry(0.035, 0.22, 6), leafMat);
    leaf.name="desktop-plant-leaf";leaf.position.set(-0.68 + Math.cos(a) * 0.04, DESK_H + 0.2, -0.22 + Math.sin(a) * 0.04);
    leaf.rotation.set(Math.cos(a) * 0.42, 0, -Math.sin(a) * 0.42); g.add(leaf);
  }
  return g;
}

function makeMonitor(shared = null) {
  const g = new THREE.Group();
  g.name = 'office-monitor';
  g.userData.ergonomics = { screenNormal: [0, 0, -1], screen: [0, DESK_H + 0.42, 0.138] };
  const shell = mat(0xb7b9b6, 0.3, 0.8);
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

  let meetingState=meetingPresentation(state);
  let sceneConfig = resolveSceneConfig(state);
  const units = {}, pickables = [];
  const chairGeometryCache=new Map();
  let disposed = false, built = false, nextWalkAt = 12;
  let detailView = false, sceneView="interior",noticeUntil=0;

  const canvas = document.createElement('canvas');
  canvas.className = 'office-3d-canvas';
  host.appendChild(canvas);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, sceneConfig.quality === 'low' ? 1 : sceneConfig.quality === 'high' ? 2 : 1.25));
  renderer.shadowMap.enabled = sceneConfig.quality !== 'low';
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xe1e5dc);
  scene.fog = new THREE.Fog(0xe1e5dc, 40, 100);

  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 120);
  camera.position.set(8.6, 2.05, 11.8);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(-1.1, 1.15, -.6);
  controls.enableDamping = true;
  controls.dampingFactor = 0.06;
  controls.minDistance = 1.8;
  controls.maxDistance = 42;
  controls.maxPolarAngle = Math.PI * 0.49;
  controls.update();

  const furnitureMaterials=createArchitecturalMaterials();
  // Conference furniture belongs to the same scene, so scene changes keep animation alive.
  const conference = new THREE.Group();
  const table = new THREE.Mesh(new THREE.CylinderGeometry(2.65, 2.65, .16, 64), furnitureMaterials.oak);
  table.position.y=.81; table.scale.z=.72; table.receiveShadow=true; conference.add(table);
  const base = new THREE.Mesh(new THREE.CylinderGeometry(.65,.95,.72,32),mat(0x7c7e78,.3,.8));
  base.position.y=.36; conference.add(base);
  const light = new THREE.Mesh(new THREE.TorusGeometry(2.55,.025,8,80),new THREE.MeshBasicMaterial({color:0xba9c73}));
  light.rotation.x=Math.PI/2;light.scale.y=.72;light.position.y=.9;conference.add(light);
  for(let i=0;i<state.roles.length;i++){const a=i*Math.PI*2/state.roles.length;const pad=new THREE.Mesh(new THREE.BoxGeometry(.35,.012,.25),mat(0x353c3b));pad.position.set(Math.sin(a)*2.18,.9,Math.cos(a)*1.54);pad.rotation.y=a;conference.add(pad);}
  conference.position.z=7.3;conference.visible=true;scene.add(conference);
  const meetingPanel=createTableMeetingDisplay(THREE,conference,canvas,camera,state);
  let conferenceMode=false;
  function isMeeting(){return Boolean(state.organization?.active || state.scene_preview);}
  function meetingMembers(){
    const rows=state.organization?.active?.participants;
    return rows?.length ? new Set(['chief',...rows.map(r=>r.role)]) : new Set(state.roles.map(r=>r.id));
  }
  function meetingSpeaking(u){
    return Boolean(meetingState.running.some(t=>t.role===u.role.id));
  }
  function applyRoom(){
    const next=isMeeting(), members=meetingMembers();
    if(next!==conferenceMode){sceneView=next?"meeting":"interior";detailView=false;camera.position.set(...(next?[0,6.8,12]:[8.6,2.05,11.8]));controls.target.set(next?0:-1.1,1.15,next?7.3:-.6);}
    conferenceMode=next;conference.visible=true;
    Object.values(units).forEach(u=>{
      const destination=next && members.has(u.role.id)?'meeting':'office';
      if(u.destination!==destination || (next&&u.leisure)) routeToSeat(u,destination);
    });
    canvas.dataset.scene=next?'meeting':'office';
  }
  function restoreRig(u){
    u.mixer.stopAllAction();
    u.rest.forEach(r=>{r.b.position.copy(r.p);r.b.quaternion.copy(r.q);r.b.scale.copy(r.s);});
  }
  function setWorld(u,x,y,z){u.person.position.set(x-u.officePosition.x,y,z-u.officePosition.z);}
  function routeToSeat(u,destination){
    let here=u.person.getWorldPosition(new THREE.Vector3());
    const leaving=u.leisure;
    const leisureExit=leaving?leisureExitPath(leaving,u.phase,u.motion?.index):[];
    if(leaving){u.leisure=null;u.nextBreakAt=elapsed+100;here={x:u.officeSeat.x,y:here.y,z:u.officeSeat.z};}
    const dest=destination==='meeting'?u.meetingSeat:u.officeSeat;
    u.destination=destination;u.gesture=0;u.walk=null;
    const side=here.x<0?-4.3:4.3;
    const points=[...leisureExit];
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
      u.rest.forEach((r,i)=>r.b.quaternion.copy(m.startPose[i]).slerp(standing?r.q:(u.leisure?.kind==='rest'?r.meeting:r[u.destination]),ease));
      p.position.y=m.startY+((standing?0:u.home.y+(u.leisure?.kind==='rest'?.04:0))-m.startY)*ease;
      if(k===1){if(u.phase==='sitting'){if(u.leisure){u.phase='leisure';u.motion=null;u.leisure.elapsed=0;}else finishSeat(u);}else{u.phase='walking';m.time=0;if(u.walkAction)u.walkAction.reset().play();}}
      return true;
    }
    u.mixer.update(dt);p.position.y=0;
    const target=m.points[m.index],x=p.position.x+u.officePosition.x,z=p.position.z+u.officePosition.z;
    const dx=target[0]-x,dz=target[1]-z,d=Math.hypot(dx,dz),step=WALK_SPEED*dt;
    if(d>0.001)p.rotation.y=Math.atan2(dx,dz);
    const k=d<=step?1:step/d;setWorld(u,x+dx*k,0,z+dz*k);
    if(d<=step){m.index++;if(m.index>=m.points.length){
      if(u.leisure){
        u.person.rotation.y=u.leisure.kind==='pool'&&u.leisure.slot===1?-Math.PI/2:LEISURE_SPOTS[u.leisure.kind].angle;
        if(u.leisure.kind==='rest'){
          m.startPose=u.rest.map(r=>r.b.quaternion.clone());m.startY=p.position.y;
          u.mixer.stopAllAction();u.rest.forEach((r,i)=>r.b.quaternion.copy(m.startPose[i]));u.phase='sitting';m.time=0;
        }else{restoreRig(u);u.person.position.y=0;u.phase='leisure';u.motion=null;u.leisure.elapsed=0;}
        return true;
      }
      m.startPose=u.rest.map(r=>r.b.quaternion.clone());m.startY=p.position.y;
      u.mixer.stopAllAction();u.rest.forEach((r,i)=>r.b.quaternion.copy(m.startPose[i]));
      u.phase='sitting';m.time=0;p.rotation.y=(u.destination==='meeting'?u.meetingSeat:u.officeSeat).angle;
    }}
    return true;
  }
  const clock = new THREE.Clock();
  let lastTick = -1;
  const raycaster = new THREE.Raycaster(), pointer = new THREE.Vector2();

  let campus = createCampus(scene, sceneConfig,{host,renderer});
  const billiards=createBilliardRoom();billiards.root.position.set(7,0,8.4);scene.add(billiards.root);
  const coffeeCup=new THREE.Group();coffeeCup.name='leisure-coffee-cup';scene.add(coffeeCup);
  const cupMaterial=mat(0xf3eee2,.3,0);
  const cupBody=new THREE.Mesh(new THREE.LatheGeometry([new THREE.Vector2(.023,0),new THREE.Vector2(.034,.005),new THREE.Vector2(.040,.09),new THREE.Vector2(.036,.093),new THREE.Vector2(.029,.012)],18),cupMaterial);coffeeCup.add(cupBody);
  const cupHandle=new THREE.Mesh(new THREE.TorusGeometry(.023,.005,6,14),cupMaterial);cupHandle.position.set(.042,.05,0);coffeeCup.add(cupHandle);coffeeCup.visible=false;
  function startLeisure(u,kind){
    if(!u||u.leisure||u.motion||u.destination!=='office'||!eligibleForLeisure(u.state?.mode,isMeeting(),sceneConfig.reducedMotion||sceneConfig.enableLeisure===false))return false;
    const peers=Object.values(units).filter(x=>x.leisure?.kind===kind);if(peers.length>=(kind==='pool'?2:1))return false;
    const here=u.person.getWorldPosition(new THREE.Vector3()),path=leisurePath(u.officeSeat,kind);
    const slot=kind==='pool'?(peers.some(x=>x.leisure.slot===0)?1:0):0;
    if(kind==='pool'&&slot===1){path.splice(-1,1,[8.35,5.8],[8.35,8.4]);}
    u.leisure={kind,path,slot,elapsed:0};u.phase='standing';
    u.motion={points:path,index:0,time:0,startY:here.y,startPose:u.rest.map(r=>r.b.quaternion.clone())};
    u.mixer.stopAllAction();return true;
  }
  function scheduleLeisure(t,demonstrate=false){
    if(isMeeting()||sceneConfig.reducedMotion||sceneConfig.enableLeisure===false)return 0;
    const active=Object.values(units).filter(u=>u.leisure).length;if(active>=2)return 0;
    const available=Object.values(units).filter(u=>!u.leisure&&!u.motion&&eligibleForLeisure(u.state?.mode,false,false)&&(demonstrate||t>u.nextBreakAt));
    available.sort((a,b)=>(a.lastBreakAt||0)-(b.lastBreakAt||0));
    let count=0;
    if(active===0&&available.length>=2&&(demonstrate||available.some(u=>u.breakCount%3===2))){for(const u of available.slice(0,2)){if(startLeisure(u,'pool')){u.lastBreakAt=t;u.breakCount++;count++;}}return count;}
    for(const u of available){
      const kinds=['coffee','rest'];
      const kind=kinds.find(k=>!Object.values(units).some(x=>x.leisure?.kind===k));
      if(kind&&startLeisure(u,kind)){u.lastBreakAt=t;u.breakCount++;count++;}
      if(active+count>=2)break;
    }return count;
  }

  /* --- 灯光 --- */
  const environment=createOfficeEnvironment(renderer);scene.environment=environment.texture;
  scene.add(new THREE.HemisphereLight(0xf4f6ff, 0x9b927e, .65));
  const key = new THREE.DirectionalLight(0xfff3da, 2.8);
  key.position.set(-12, 8, 3); key.castShadow = true;
  key.shadow.mapSize.set(sceneConfig.quality==='high'?2048:1024,sceneConfig.quality==='high'?2048:1024);
  key.shadow.camera.near = 1; key.shadow.camera.far = 45;
  key.shadow.camera.left = -16; key.shadow.camera.right = 16;
  key.shadow.camera.top = 18; key.shadow.camera.bottom = -12;
  key.shadow.bias = -0.00025; key.shadow.normalBias=.025; scene.add(key);
  const fill = new THREE.DirectionalLight(0xe4ecff, .55);
  fill.position.set(-6, 5, -5); scene.add(fill);
  for (const z of [-2.3, 0, 2.3]) {
    const p = new THREE.PointLight(0xfff3de, 7, 8, 2);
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
    if(u.leisure){const what=LEISURE_SPOTS[u.leisure.kind].label;return (u.phase==='leisure'?what:'前往'+what)+' · 场景活动';}
    if(u.phase==='standing')return '起身中';
    if(u.phase==='walking')return u.destination==='meeting'?'前往会议室':'返回工位';
    if(u.phase==='sitting')return '入座中';
    const st=u.state||{mode:'idle'};
    return u.destination==='meeting' ? (state.scene_preview&&!state.organization?.active?'会议室预览':(meetingSpeaking(u)?'正在汇报 / 讨论':(meetingState.paused?'会议暂停':(['paused','offline'].includes(st.mode)?st.label:'参会 · 等待发言')))) : (STATUS_TEXT[st.mode] || st.label);
  }
  function applyState() {
    if (!built) return;
    applyRoom();
    for (const r of state.roles) {
      const u = units[r.id]; if (!u) continue;
      u.role = r;
      const st = roleState(r.id); st.name = r.name;
      const wasIdle = u.state && u.state.mode === 'idle';
      u.state = st;
      if(u.leisure&&!eligibleForLeisure(st.mode,isMeeting(),sceneConfig.reducedMotion||sceneConfig.enableLeisure===false))routeToSeat(u,isMeeting()?'meeting':'office');
      u.label.className = 'ws-label ' + st.mode + (selected === r.id ? ' selected' : '') + (meetingSpeaking(u)?' meeting-speaking':'');
      u.label.querySelector('b').textContent = (r.display_name||r.name).replace(/[（(].*?[）)]/g,'').replace(/^待董事长指定人选.*$/,'人事规则专员');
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
      const [x, z] = LAYOUT[r.id] || (extra===0?[-6.5,-2.7]:[-5+(Math.max(extra,0)%2)*10,-4.5+Math.floor(Math.max(extra,0)/2)*1.2]);
      const chief = r.id === 'chief';
      const g = new THREE.Group();
      g.position.set(x, 0, z);
      scene.add(g);

      const desk = makeDesk();desk.getObjectByName("desk-top").material=furnitureMaterials.oak;
      for(const old of [...desk.children])if(old.name.startsWith("desktop-plant")){desk.remove(old);old.geometry.dispose();old.material.dispose();}
      const desktopPlant=createPlant(.32);desktopPlant.position.set(-.68,.785,-.22);desk.add(desktopPlant);
      if (chief) desk.scale.x = 1.18;
      g.add(desk);
      const chair = makeChair(chairGeometryCache);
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

      const label = document.createElement('button');
      label.type = 'button';
      label.className = 'ws-label';
      label.dataset.role = r.id;
      label.innerHTML = '<em aria-hidden="true">•</em><b></b><span></span><i class="ws-label-leader" aria-hidden="true"></i>';
      label.addEventListener('pointerdown', e => e.stopPropagation());
      label.addEventListener('click', e => {e.stopPropagation();selected=r.id;applyState();focusEmployee();onSelect(r.id);});
      labelLayer.appendChild(label);

      const seatIndex=state.roles.findIndex(row=>row.id===r.id),a=seatIndex*Math.PI*2/state.roles.length;
      const meetingSeat={x:Math.sin(a)*3.45,z:7.3+Math.cos(a)*2.7,angle:Math.atan2(-Math.sin(a)*3.45,-Math.cos(a)*2.7)};
      const meetingChair=makeChair(chairGeometryCache);meetingChair.position.set(meetingSeat.x,0,meetingSeat.z);meetingChair.rotation.y=meetingSeat.angle;scene.add(meetingChair);
      units[r.id] = {rest,hit,meetingChair,meetingSeat,officeSeat:{x,z:z-.72,angle:0},destination:'office',phase:'seated',motion:null,
        workObjects,officeChair:chair,officePosition:g.position.clone(),targetPosition:g.position.clone(),targetRotation:0,
        group: g, canvas: monitor.canvas, tex: monitor.tex, screenMat: monitor.screenMat,
        person, ring, label, role: r, bones: b, mixer, walkAction, agreeAction,
        home: new THREE.Vector3(0, off, -0.72),
        seed: Math.random() * 100, walk: null, walkCooldown: 6 + Math.random() * 22,
        leisure:null,nextBreakAt:18+seatIndex*4,breakCount:seatIndex%3,lastBreakAt:0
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
    camera.fov=Math.min(camera.position.y<3.35?58:85,2*Math.atan(Math.tan(42*Math.PI/360)*Math.max(1,1.65/camera.aspect))*180/Math.PI);
    camera.updateProjectionMatrix();
    canvas.style.width = '100%'; canvas.style.height = '100%';
  }
  resize();
  const ro = new ResizeObserver(resize); ro.observe(host);

  /* --- 主循环：动作幅度按「十米外看得见」设计 --- */
  const _v = new THREE.Vector3();
  let raf = 0, elapsed = 0, frameSamples=0, sampleStart=performance.now(), measuredFps=0;
  function animate() {
    if (disposed) return;
    raf = requestAnimationFrame(animate);
    const frameStartedAt=performance.now();
    const dt = Math.min(clock.getDelta(), 0.1);
    frameSamples++;if(performance.now()-sampleStart>=1000){measuredFps=1000*frameSamples/(performance.now()-sampleStart);frameSamples=0;sampleStart=performance.now();}
    elapsed += dt;
    const t = elapsed;
    if(t>noticeUntil)canvas.dataset.leisureNotice="";
    if(built&&t>nextWalkAt){scheduleLeisure(t);nextWalkAt=t+7;}
    coffeeCup.visible=false;
    const poolPlayers=Object.values(units).filter(u=>u.phase==='leisure'&&u.leisure?.kind==='pool').sort((a,b)=>a.leisure.slot-b.leisure.slot);
    billiards.update(t,!sceneConfig.reducedMotion&&poolPlayers.length===2,poolPlayers.map(u=>u.role.name));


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
      if(u.leisure&&u.phase==='leisure'){
        u.leisure.elapsed+=dt;
        if((u.leisure.kind==='pool'?billiards.elapsed:u.leisure.elapsed)>LEISURE_SPOTS[u.leisure.kind].duration||u.leisure.elapsed>100){routeToSeat(u,'office');continue;}
        p.position.y=u.leisure.kind==='rest'?u.home.y+.04:0;
        if(u.leisure.kind==='pool'&&(poolPlayers.length!==2||billiards.turn!==u.leisure.slot)){restoreRig(u);}else poseHumanLeisure(u,u.leisure.kind==='pool'?billiards.elapsed:t,u.leisure.kind);
        if(u.leisure.kind==='coffee'){p.updateMatrixWorld(true);bone(p,'RightHand').getWorldPosition(coffeeCup.position);coffeeCup.position.y-=.025;coffeeCup.visible=true;}continue;
      }
      if(sceneConfig.reducedMotion)continue;

      if(p.userData.humanAvatar){
        p.position.y=u.home.y;
        animateHumanSeated(u,t,busy,u.destination==='meeting');
        if(u.ring){u.ring.visible=u.role.id===selected;u.ring.material.opacity=.16;}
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
      if (u.ring) {u.ring.visible=u.role.id===selected;u.ring.material.opacity=.16;}
      if (busy && (!u.lastDraw || t - u.lastDraw > 0.35)) { drawScreen(u, u.state); u.lastDraw = t; }
    }
    controls.update();
    updateLabels();
    campus.update?.(camera);
    const renderStartedAt=performance.now();
    renderer.render(scene, camera);
    if(t-lastTick>.5)canvas.dataset.renderStats=JSON.stringify({fps:Math.round(measuredFps),frameWorkMs:Math.round(performance.now()-frameStartedAt),renderMs:Math.round(performance.now()-renderStartedAt),calls:renderer.info.render.calls,triangles:renderer.info.render.triangles,geometries:renderer.info.memory.geometries,textures:renderer.info.memory.textures,shadows:renderer.shadowMap.enabled,dpr:renderer.getPixelRatio(),activities:Object.values(units).filter(u=>u.leisure).map(u=>({id:u.role.id,kind:u.leisure.kind,phase:u.phase}))});
    // 每 0.5 秒回报一次运行状态：既是有用信息，也便于确认场景确实在跑
    if (opts.onTick && t - lastTick > 0.5) {
      lastTick = t;
      opts.onTick({ seconds: t, leisure: Object.values(units).filter(u=>u.leisure).length, leisureNotice:canvas.dataset.leisureNotice||'', walking: Object.values(units).filter(u => u.phase==='walking').length, built });
    }


  }

  let lastLabelLayout = -Infinity;
  function updateLabels() {
    const now=performance.now();
    if(now-lastLabelLayout<50)return;
    lastLabelLayout=now;
    const w=host.clientWidth,h=host.clientHeight;
    if(!w||!h)return;
    // Bone positions include seated, walking, leaning and meeting animations.
    scene.updateMatrixWorld(true);camera.updateMatrixWorld(true);
    const candidates=[];
    for(const u of Object.values(units)){
      if(!u.label)continue;
      u.bones.head.getWorldPosition(_v);_v.y+=.22;
      _v.applyMatrix4(camera.matrixWorldInverse);
      const behind=_v.z>=-.01;
      _v.applyMatrix4(camera.projectionMatrix);
      const x=((behind?-_v.x:_v.x)*.5+.5)*w;
      const y=(-(behind?-_v.y:_v.y)*.5+.5)*h;
      candidates.push({id:u.role.id,x,y,z:_v.z,behind,width:u.label.offsetWidth,height:u.label.offsetHeight});
    }
    const placements=layoutOfficeLabels(candidates,{width:w,height:h},{alwaysVisible:true,reservedRects:[...(opts.labelObstacles?.()||[]),...(meetingPanel.rect()?[meetingPanel.rect()]:[]),...(campus.brandRect?.()?[campus.brandRect()]:[])]});
    labelLayer.dataset.view=sceneView;
    const roster=placements[0]?.roster;
    labelLayer.dataset.mode=roster?'roster':'heads';
    if(roster){
      labelLayer.style.left=roster.l+'px';labelLayer.style.top=roster.t+'px';
      labelLayer.style.width=(roster.r-roster.l)+'px';labelLayer.style.height=(roster.b-roster.t)+'px';
      labelLayer.style.right='auto';labelLayer.style.bottom='auto';
    }else labelLayer.removeAttribute('style');
    for(const p of placements){
      const u=units[p.id],label=u.label,anchor=candidates.find(c=>c.id===p.id);
      label.dataset.layout=roster?'roster':p.offscreen?'edge':p.displaced?'shifted':'anchored';
      label.dataset.offscreen=String(p.offscreen);
      label.querySelector('em').textContent=p.direction;
      const location=p.offscreen?(p.behind?'镜头后方':'画面外'):'画面内';
      label.title=u.role.name+' · '+location+' · '+employeeCaption(u)+' · 点击定位';
      label.setAttribute('aria-label',u.role.name+'，'+location+'，点击定位');
      label.setAttribute('aria-hidden','false');
      label.style.transform=roster?'none':`translate(-50%,-100%) translate(${p.x}px,${p.y}px)`;
      const line=label.querySelector('i');
      const length=Math.hypot(anchor.x-p.x,anchor.y-p.y);
      line.style.display=!roster&&!p.offscreen&&p.displaced?'block':'none';
      if(!roster&&!p.offscreen&&p.displaced){
        line.style.width=length+'px';line.style.transform=`rotate(${Math.atan2(anchor.y-p.y,anchor.x-p.x)}rad)`;
      }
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
        meetingPanel.attach(host);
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
      meetingPanel.update(state);
      meetingState=meetingPresentation(state);
      const resolved=resolveSceneConfig(state);
      if(JSON.stringify(resolved)!==JSON.stringify(sceneConfig)){sceneConfig=resolved;campus.dispose();campus=createCampus(scene,sceneConfig,{host,renderer});resize();}
      applyState();
    },
    select(id) { selected = id; applyState();if(detailView)focusEmployee(); },
    resize,
    configure() {
      sceneConfig = resolveSceneConfig(state);
      campus.dispose(); campus = createCampus(scene, sceneConfig,{host,renderer});
      renderer.setPixelRatio(Math.min(devicePixelRatio, sceneConfig.quality === 'low' ? 1 : sceneConfig.quality === 'high' ? 2 : 1.25));
      renderer.shadowMap.enabled = sceneConfig.quality !== 'low';
      const size=sceneConfig.quality==='high'?2048:1024;
      if(key.shadow.mapSize.x!==size){key.shadow.map?.dispose();key.shadow.map=null;key.shadow.mapSize.set(size,size);}
      if(sceneConfig.reducedMotion||sceneConfig.enableLeisure===false)for(const u of Object.values(units))if(u.leisure)routeToSeat(u,'office');
      if(sceneConfig.reducedMotion)Object.values(units).filter(u=>u.motion).forEach(finishSeat);
      resize();
    },
    view(id) {
      if(id==='break'){
        noticeUntil=elapsed+8;
        const count=scheduleLeisure(elapsed,true);canvas.dataset.leisureNotice=count?'休闲演示仅改变场景，不中断真实任务':isMeeting()?'会议优先，结束会议后可休闲':sceneConfig.enableLeisure===false?'请先在场景设置中打开员工自主休闲':sceneConfig.reducedMotion?'请先关闭减少动画再演示':'空闲员工已在活动，或当前岗位都有待执行任务';
        id='leisure';
      }
      sceneView=id;
      detailView=id==='detail';if(detailView){focusEmployee();return;}
      const views = { brand:[[1,2.05,.8],[1,1.95,-7]], leisure:[[9.1,2.1,11.3],[6.8,1.05,8.3]], interior:[[8.6,2.05,11.8],[-1.1,1.15,-.6]], overview:[[16,19,25],[0,0,2.5]], office:[[4.1,1.75,-4.2],[0,1,1]], detail:[[2.1,1.9,-2.8],[0,1,-.35]], meeting:[[6.2,2.15,11.7],[0,1.1,7.3]], lab:[[9.3,1.85,4.5],[7.2,1.2,-2]], reception:[[-4.8,1.7,11.8],[-7.2,1,7]], pantry:[[-8.7,1.75,-3.5],[-6.2,1.4,-6.65]] };
      const v=views[id] || views.overview; camera.position.set(...v[0]); controls.target.set(...v[1]);controls.update();resize();
    },
    /* 让指定岗位立刻起身走一圈，供验收与演示 */
    walk(id) { const u = units[id]; if (u) routeToSeat(u,u.destination==='meeting'?'office':'meeting'); },
    diagnostics() {scene.updateMatrixWorld(true);return {built,selected,detailView,camera:{position:camera.position.toArray(),target:controls.target.toArray()},meeting:conferenceMode,preview:Boolean(state.scene_preview),drawCalls:renderer.info.render.calls,triangles:renderer.info.render.triangles,memory:{...renderer.info.memory},units:Object.values(units).map(u=>({id:u.role.id,character:u.person.userData.character,humanAvatar:Boolean(u.person.userData.humanAvatar),phase:u.phase,leisure:u.leisure?.kind||null,destination:u.destination,speaking:meetingSpeaking(u),yaw:u.person.rotation.y,forward:[Math.sin(u.person.rotation.y),0,Math.cos(u.person.rotation.y)],position:u.person.getWorldPosition(new THREE.Vector3()).toArray(),desk:u.group.position.toArray(),chair:u.meetingChair.position.toArray(),bones:Object.fromEntries(['Hips','LeftUpLeg','LeftLeg','LeftFoot','RightUpLeg','RightLeg','RightFoot','LeftHand','RightHand','Head'].map(n=>[n,bone(u.person,n)?.getWorldPosition(new THREE.Vector3()).toArray()]))}))};},
    dispose() {
      meetingPanel.dispose();
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener('pointerdown', onPointerDown);
      labelLayer.querySelectorAll('.ws-label').forEach(n => n.remove());
      scene.traverse(o => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => { if (m.map) m.map.dispose(); m.dispose(); });
      });
      billiards.dispose?.();
      environment.dispose();
      renderer.dispose();
      canvas.remove();
    }
  };
}
