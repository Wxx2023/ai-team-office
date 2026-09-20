/* 钧御 · 九岗位 3D 办公室（可嵌入模块）
   真实三维场景：房间、办公桌、工学椅、显示器、键盘、绿植，以及九位 3D 人形员工。
   动作分三类，幅度都按「十米外看得见」设计：
     待命 —— 呼吸起伏、偶尔转头张望、按调度起身沿通道走一圈再回座
     处理中 —— 大幅打字、身体前倾、头部随屏幕微动、屏幕滚动
     交接中 —— 金色，动作放缓
   屏幕内容与工位状态全部取自真实任务队列。

   用法：const office = createOffice({ host, labels, state, selected, onSelect });
        office.update(state) / office.select(id) / office.dispose() */
import * as THREE from './vendor/three.module.js';
import { GLTFLoader } from './vendor/GLTFLoader.js';
import { clone as skeletonClone } from './vendor/SkeletonUtils.js';
import { OrbitControls } from './vendor/OrbitControls.js';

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
  const hips = bone(root, 'Hips');
  if (!hips) return 0;
  const v = new THREE.Vector3();
  hips.getWorldPosition(v);
  return -(v.y - 0.5);          // 让臀部落在坐垫高度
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
  const top = new THREE.Mesh(new THREE.BoxGeometry(DESK_W, 0.05, DESK_D), mat(0x44637f, 0.72, 0.08));
  top.position.set(0, DESK_H, 0); top.castShadow = top.receiveShadow = true; g.add(top);
  const legMat = mat(0x1a2b3c, 0.5, 0.5);
  for (const sx of [-1, 1]) {
    const leg = new THREE.Mesh(new THREE.BoxGeometry(0.07, DESK_H, DESK_D - 0.12), legMat);
    leg.position.set(sx * (DESK_W / 2 - 0.09), DESK_H / 2, 0); leg.castShadow = true; g.add(leg);
  }
  const rail = new THREE.Mesh(new THREE.BoxGeometry(DESK_W - 0.3, 0.05, 0.05), legMat);
  rail.position.set(0, 0.16, 0); g.add(rail);
  const kb = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.02, 0.15), mat(0x152435, 0.6, 0.2));
  kb.position.set(0, DESK_H + 0.035, 0.22); g.add(kb);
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

function makeMonitor() {
  const g = new THREE.Group();
  const shell = mat(0x152435, 0.55, 0.35);
  const stand = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.02, 0.14), shell);
  stand.position.set(0, DESK_H + 0.035, 0.02); g.add(stand);
  const col = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.2, 0.05), shell);
  col.position.set(0, DESK_H + 0.13, 0.02); g.add(col);
  const bezel = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.38, 0.035), shell);
  bezel.position.set(0, DESK_H + 0.42, 0.02); bezel.castShadow = true; g.add(bezel);
  const canvas = document.createElement('canvas');
  canvas.width = 512; canvas.height = 320;
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const screenMat = new THREE.MeshStandardMaterial({ map: tex, emissive: 0xffffff, emissiveMap: tex, emissiveIntensity: 1.1, roughness: 0.35, metalness: 0 });
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.57, 0.33), screenMat);
  screen.position.set(0, DESK_H + 0.42, 0.04); g.add(screen);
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
  g.fillText('JUNYU · AI OFFICE', 18, c.height - 14);
  u.tex.needsUpdate = true;
  u.screenMat.emissiveIntensity = busy ? 1.5 : (st.mode === 'idle' ? 0.55 : 1.0);
}

/* ---------------- 场景实例 ---------------- */
export function createOffice(opts) {
  let host = opts.host, labelLayer = opts.labels;
  const onSelect = opts.onSelect || (() => {});
  let state = opts.state, selected = opts.selected || 'chief';
  const units = {}, pickables = [];
  let disposed = false, built = false, nextWalkAt = 1;

  const canvas = document.createElement('canvas');
  canvas.className = 'office-3d-canvas';
  host.appendChild(canvas);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x070d16);
  scene.fog = new THREE.Fog(0x070d16, 15, 36);

  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 120);
  camera.position.set(4.7, 2.45, 7.0);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(0, 1.0, 0);
  controls.enableDamping = true;
  controls.dampingFactor = 0.06;
  controls.minDistance = 4;
  controls.maxDistance = 22;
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
  for(let i=0;i<9;i++){const a=i*Math.PI*2/9;const pad=new THREE.Mesh(new THREE.BoxGeometry(.35,.012,.25),mat(0x6dceca));pad.position.set(Math.sin(a)*2.18,.9,Math.cos(a)*1.54);pad.rotation.y=a;conference.add(pad);}
  conference.visible=false;scene.add(conference);
  let conferenceMode=false;
  function isMeeting(){return Boolean(state.organization?.active || state.scene_preview);}
  function applyRoom(){
    const next=isMeeting();
    if(next!==conferenceMode){camera.position.set(next?5:4.7,next?5.8:2.45,7);controls.target.set(0,1,0);}
    conferenceMode=next;conference.visible=next;
    Object.values(units).forEach((u,i)=>{
      if(u.walk && (next || next!==conferenceMode))sitDown(u);
      u.workObjects.forEach(o=>o.visible=!next);
      const a=i*Math.PI*2/Math.max(state.roles.length,1);
      const x=Math.sin(a)*3.45,z=Math.cos(a)*2.7;
      u.targetPosition=next?new THREE.Vector3(x,0,z):u.officePosition;
      u.targetRotation=next?Math.atan2(-x,-z):0;
    });
    canvas.dataset.scene=next?'meeting':'office';
  }
  const clock = new THREE.Clock();
  let lastTick = -1;
  const raycaster = new THREE.Raycaster(), pointer = new THREE.Vector2();

  /* --- 房间 --- */
  const floor = new THREE.Mesh(new THREE.BoxGeometry(ROOM, 0.2, ROOM), mat(0x0c1926, 0.9, 0.02));
  floor.position.y = -0.1; floor.receiveShadow = true; scene.add(floor);
  const grid = new THREE.GridHelper(ROOM, 26, 0x1d3348, 0x16293e);
  grid.position.y = 0.005; grid.material.opacity = 0.5; grid.material.transparent = true; scene.add(grid);
  const wallMat = mat(0x182b3f, 0.95, 0.02);
  const back = new THREE.Mesh(new THREE.BoxGeometry(ROOM, HEIGHT, 0.2), wallMat);
  back.position.set(0, HEIGHT / 2, -ROOM / 2); back.receiveShadow = true; scene.add(back);
  const sideWalls=[];
  for (const sx of [-1, 1]) {
    const side = new THREE.Mesh(new THREE.BoxGeometry(0.2, HEIGHT, ROOM), wallMat);
    side.position.set(sx * ROOM / 2, HEIGHT / 2, 0); side.receiveShadow = true; scene.add(side);
    sideWalls.push({mesh:side,sx});
  }
  // 天花板只从房间内侧可见，否则会挡住俯视镜头（曾导致整个场景看不见）
  const ceilMat = mat(0x0a1622, 0.95, 0.02); ceilMat.side = THREE.BackSide;
  const ceiling = new THREE.Mesh(new THREE.BoxGeometry(ROOM, 0.2, ROOM), ceilMat);
  ceiling.position.y = HEIGHT; scene.add(ceiling);
  const lampMat = new THREE.MeshStandardMaterial({ color: 0xdff3ff, emissive: 0xbfe6ff, emissiveIntensity: 1.5, roughness: 0.4 });
  const roofLamps=[];
  for (const z of [-3.4, 0, 3.4]) {
    const lamp = new THREE.Mesh(new THREE.BoxGeometry(4.6, 0.08, 0.34), lampMat);
    lamp.position.set(0, HEIGHT - 0.14, z); scene.add(lamp);
    roofLamps.push(lamp);
  }
  const boardMat = new THREE.MeshStandardMaterial({ color: 0x11253a, emissive: 0x1b4a5c, emissiveIntensity: 0.55, roughness: 0.6 });
  const board = new THREE.Mesh(new THREE.BoxGeometry(4.4, 1.25, 0.08), boardMat);
  board.position.set(0, 2.0, -ROOM / 2 + 0.16); scene.add(board);

  /* --- 灯光 --- */
  scene.add(new THREE.HemisphereLight(0x8fc4ff, 0x0a1420, 0.55));
  const key = new THREE.DirectionalLight(0xd8ecff, 1.15);
  key.position.set(5.5, 9.5, 6.5); key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.near = 1; key.shadow.camera.far = 30;
  key.shadow.camera.left = -9; key.shadow.camera.right = 9;
  key.shadow.camera.top = 9; key.shadow.camera.bottom = -9;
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
      u.label.querySelector('span').textContent = conferenceMode ? (state.scene_preview?'会议室预览':(st.mode==='working'?'正在发言 / 整理':(['paused','offline'].includes(st.mode)?st.label:'参会 · 等待发言'))) : (STATUS_TEXT[st.mode] || st.label);
      u.label.style.setProperty('--ws', STATUS_COLOR[st.mode] || '#54708a');
      drawScreen(u, st);
      u.screenMat.color.copy(new THREE.Color(ROLE_COLOR[r.id] || 0x4fd6c8)).lerp(new THREE.Color(0xffffff), 0.25);
      if (u.ring) u.ring.material.color.set(STATUS_COLOR[st.mode] || '#54708a');
      if (u.walk && u.walk.kind === 'wander' && st.mode !== 'idle') sitDown(u);
      if (u.walk && u.walk.kind === 'visit' && st.mode === 'working') sitDown(u);
      // 新完成的成果 → 起身示意
      const doneAt = state.tasks.filter(t => t.role === r.id && t.status === 'completed').map(t => t.updated_at).sort().pop();
      if (u.doneAt && doneAt && doneAt !== u.doneAt) celebrate(u);
      u.doneAt = doneAt;
    }
  }

  /* 任务完成时起身示意一下，再回座 */
  function celebrate(u) {
    if (u.gesture || u.walk) return;
    u.gesture = 2.8;
    if (u.agreeAction) { u.agreeAction.reset(); u.agreeAction.play(); }
    else if (u.walkAction) { u.mixer.stopAllAction(); poseSeatedBones(u.person); }
  }
  /* 幕僚长在交接时走到对应工位旁站一会儿 */
  function startVisit(chief, target) {
    if (chief.walk || chief.gesture) return;
    const tx = target.group.position.x, tz = target.group.position.z;
    const path = [
      new THREE.Vector2(chief.home.x, chief.home.z),
      new THREE.Vector2(tx, tz + 1.15),
      new THREE.Vector2(chief.home.x, chief.home.z)
    ];
    chief.walk = { kind: 'visit', path, seg: 0, t: 0, hold: 0, dwellAfter: 0, dwell: 5 };
    chief.visitTarget = target.role.id;
    if (chief.walkAction) { chief.walkAction.reset(); chief.walkAction.setLoop(THREE.LoopRepeat); chief.walkAction.play(); }
  }

  function sitDown(u) {
    if (!u.walk) return;
    u.walk = null;
    if (u.walkAction) u.walkAction.stop();
    if (u.mixer) u.mixer.stopAllAction();
    poseSeatedBones(u.person);
    u.person.position.set(u.home.x, u.home.y, u.home.z);
    u.person.rotation.y = 0;
    u.person.scale.setScalar(1);
  }

  function startWalk(u, dwellAfter, dwell) {
    if (u.walk || u.state.mode !== 'idle') return;
    // 从最近的环线点出发，绕一圈回到最近点
    let best = 0, bd = Infinity;
    WALK_LOOP.forEach((p, i) => {
      const d = (p[0] - u.home.x) ** 2 + (p[1] - u.home.z) ** 2;
      if (d < bd) { bd = d; best = i; }
    });
    const path = [new THREE.Vector2(u.home.x, u.home.z)];
    const a = WALK_LOOP[best], b = WALK_LOOP[(best + 1) % WALK_LOOP.length];
    path.push(new THREE.Vector2(a[0], a[1]));
    path.push(new THREE.Vector2(b[0], b[1]));
    path.push(new THREE.Vector2(u.home.x, u.home.z));
    u.walk = { kind: 'wander', path, seg: 0, t: 0, hold: 0, dwellAfter: dwellAfter === undefined ? -1 : dwellAfter, dwell: dwell || 0 };
    if (u.walkAction) { u.walkAction.reset(); u.walkAction.setLoop(THREE.LoopRepeat); u.walkAction.play(); }
  }

  /* --- 建工位 --- */
  async function build() {
    const gltf = await new GLTFLoader().loadAsync('./3d/models/Xbot.glb');
    if (disposed) return;
    const clips = {};
    for (const c of gltf.animations) clips[c.name] = c;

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
        const second = makeMonitor();
        second.group.position.set(0.44, 0, 0);
        second.group.rotation.y = -0.1; g.add(second.group);workObjects.push(second.group);
      } else monitor.group.rotation.y = 0.05;
      g.add(monitor.group);

      const person = skeletonClone(gltf.scene);
      const color = new THREE.Color(ROLE_COLOR[r.id] || 0x4fd6c8);
      const tint = new THREE.Color(0x6b7d92).lerp(color, 0.42);
      person.traverse(o => {
        if (o.isMesh || o.isSkinnedMesh) {
          o.castShadow = true; o.receiveShadow = true; o.frustumCulled = false;
          const m = o.material.clone();
          if (m.color) m.color.copy(tint);
          m.roughness = 0.92; m.metalness = 0.02;
          o.material = m;
        }
      });
      poseSeatedBones(person);
      const off = seatedOffsetY(person);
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

      units[r.id] = {
        workObjects,officePosition:g.position.clone(),targetPosition:g.position.clone(),targetRotation:0,
        group: g, canvas: monitor.canvas, tex: monitor.tex, screenMat: monitor.screenMat,
        person, ring, label, role: r, bones: b, mixer, walkAction, agreeAction,
        home: new THREE.Vector3(0, off, -0.72),
        seed: Math.random() * 100, walk: null, walkCooldown: 6 + Math.random() * 22
      };
    }
    built = true;
    applyState();
    if (opts.onReady) opts.onReady();
  }

  /* --- 交互 --- */
  function onPointerDown(e) {
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObjects(pickables, false)[0];
    if (hit && hit.object.userData.roleId) {
      selected = hit.object.userData.roleId;
      applyState();
      onSelect(selected);
    }
  }
  renderer.domElement.addEventListener('pointerdown', onPointerDown);

  function resize() {
    const w = Math.max(320, host.clientWidth || 800), h = Math.max(260, host.clientHeight || 520);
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
    const dt = Math.min(clock.getDelta(), 0.05);
    elapsed += dt;
    const t = elapsed;
    ceiling.visible=camera.position.y<HEIGHT-.2;
    roofLamps.forEach(l=>l.visible=ceiling.visible);
    sideWalls.forEach(w=>w.mesh.visible=camera.position.x*w.sx<ROOM/2-.2);

    // 交接时：幕僚长走到等待交接的工位旁站一会儿
    if (built && !conferenceMode) {
      const chief = units['chief'];
      const target = Object.values(units).find(u => u !== chief && u.state && u.state.mode === 'handoff');
      if (chief && !target) chief.visitTarget = null;
      else if (chief && target && chief.visitTarget !== target.role.id) startVisit(chief, target);
    }

    // 调度：每隔几秒让一位待命员工起身走一圈
    if (built && !conferenceMode && t > nextWalkAt) {
      nextWalkAt = t + 4 + Math.random() * 5;
      const walking = Object.values(units).filter(u => u.walk).length;
      const candidates = walking < 3 ? Object.values(units).filter(u => !u.walk && u.state && u.state.mode === 'idle') : [];
      if (candidates.length) {
        const pick = candidates[Math.floor(Math.random() * candidates.length)];
        startWalk(pick);
      }
    }

    for (const id in units) {
      const u = units[id];
      if (!u.person) continue;
      u.group.position.lerp(u.targetPosition,Math.min(1,dt*3));
      const diff=Math.atan2(Math.sin(u.targetRotation-u.group.rotation.y),Math.cos(u.targetRotation-u.group.rotation.y));
      u.group.rotation.y+=diff*Math.min(1,dt*3);
      const st = u.state || { mode: 'idle' };
      const p = u.person, B = u.bones;
      const busy = st.mode === 'working', handoff = st.mode === 'handoff';

      if (u.gesture > 0) {
        /* ---- 起身示意：交给骨骼动画驱动，结束时回到坐姿 ---- */
        u.gesture -= dt;
        if (u.mixer) u.mixer.update(dt);
        p.position.set(0, 0, u.home.z);
        p.rotation.y = 0;
        if (u.gesture <= 0) {
          u.gesture = 0;
          if (u.mixer) u.mixer.stopAllAction();
          poseSeatedBones(p);
          p.position.set(0, u.home.y, u.home.z);
        }
        continue;
      }

      if (u.walk) {
        /* ---- 走动 ---- */
        if (u.mixer) u.mixer.update(dt);
        const w = u.walk;
        if (w.hold > 0) { w.hold -= dt; continue; }      // 到点后原地停留
        const a = w.path[w.seg], b2 = w.path[w.seg + 1];
        if (!a || !b2) { sitDown(u); continue; }
        const segLen = a.distanceTo(b2);
        w.t += (WALK_SPEED * dt) / Math.max(segLen, 0.001);
        const k = Math.min(w.t, 1);
        const px = a.x + (b2.x - a.x) * k, pz = a.y + (b2.y - a.y) * k;
        p.position.set(px - u.group.position.x, 0, pz - u.group.position.z);
        p.rotation.y = Math.atan2(b2.x - a.x, b2.y - a.y);
        if (k >= 1) { if (w.dwellAfter === w.seg) w.hold = w.dwell; w.seg++; w.t = 0; if (w.seg >= w.path.length - 1) sitDown(u); }
        continue;
      }

      /* ---- 坐姿动作 ---- */
      const spd = busy ? 2.6 : (handoff ? 1.5 : 1.15);       // 呼吸频率
      const amp = busy ? 0.034 : (st.mode === 'idle' ? 0.030 : 0.016); // 起伏幅度（米）
      p.position.y = u.home.y + Math.sin(t * spd + u.seed) * amp;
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
      opts.onTick({ seconds: t, walking: Object.values(units).filter(u => u.walk).length, built });
    }


  }

  function updateLabels() {
    const w = host.clientWidth, h = host.clientHeight;
    for (const id in units) {
      const u = units[id]; if (!u.label) continue;
      const px = u.walk ? u.group.position.x + u.person.position.x : u.group.position.x;
      const pz = u.walk ? u.group.position.z + u.person.position.z : u.group.position.z;
      _v.set(px, u.walk ? 2.35 : 1.95, pz + 0.35);
      _v.project(camera);
      // Keep the meeting table readable; everyone remains selectable via the seat or roster.
      const showLabel=!conferenceMode || id===selected || u.state?.mode==='working';
      u.label.style.display = _v.z < 1 && showLabel ? 'block' : 'none';
      u.label.style.transform = `translate(-50%,-100%) translate(${(_v.x * .5 + .5) * w}px,${(-_v.y * .5 + .5) * h}px)`;
    }
  }

  build().catch(err => {
    const el = document.createElement('div');
    el.className = 'office-3d-error';
    el.textContent = '三维场景加载失败：' + ((err && err.message) || err) + '（请确认服务已启动，刷新后重试）';
    host.appendChild(el);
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
    update(next) { state = next; applyState(); },
    select(id) { selected = id; applyState(); },
    resize,
    /* 让指定岗位立刻起身走一圈，供验收与演示 */
    walk(id) { const u = units[id]; if (u) startWalk(u); },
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
