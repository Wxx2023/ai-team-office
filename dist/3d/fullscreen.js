/* 全屏三维办公室：独立页面入口（内联脚本会被 CSP 拦截，故独立成文件） */
import { createOffice } from './office3d.js';
import { createSceneControls } from './scene-controls.js';

const host = document.getElementById('host');
const labels = document.getElementById('labels');
const meta = document.getElementById('meta');
let office = null, tick = null, latest = null, settings = null, selected = null, preview = false;

async function pull() {
  try {
    const r = await fetch('/api/state', { cache: 'no-store' });
    const s = await r.json();
    if(!r.ok)throw new Error(`HTTP ${r.status}`);
    s.online = true;
    s.scene_preview = preview;
    latest = s; render();
    if (!office) {
      office = createOffice({
        host, labels, state: s,
        onSelect(id) {selected=id;settings?.select(id);renderEmployee();},
        onReady() { const l = document.getElementById('loading'); if (l) l.remove(); },
        onError(message) { const l=document.getElementById('loading');if(l)l.textContent=message; },
        onTick(info) { tick = info; render(); }
      });
      settings=createSceneControls({host:document.getElementById('scene-settings'),state:s,onChange(){office.configure();},onView(id){office.view(id);},onEmployee(id){selected=id;office.select(id);office.view('detail');renderEmployee();}});
      const toggle=document.createElement('button');toggle.type='button';toggle.textContent='预览开会';
      toggle.addEventListener('click',()=>{preview=!preview;latest={...latest,scene_preview:preview};office.update(latest);toggle.textContent=preview?'结束预览':'预览开会';render();});
      document.querySelector('#scene-settings .scene-controls__views').append(toggle);
    } else {office.update(s);settings?.update(s);}
    renderEmployee();
  } catch (e) {
    if(latest){latest.online=false;office?.update(latest);}
    meta.textContent = '连接工作台失败：' + e.message;
    const l = document.getElementById('loading');
    if (l) l.textContent = '连接工作台失败：' + e.message;
  }
}
function renderEmployee(){
  const box=document.getElementById('employee-info');
  const r=latest?.roles.find(r=>r.id===selected);if(!r){box.hidden=true;return;}
  box.hidden=false;box.replaceChildren();
  const h=document.createElement('h2');h.textContent=r.name;box.append(h);
  const job=document.createElement('p');job.textContent=r.job || '';box.append(job);
  const task=latest.tasks.find(t=>t.role===r.id && t.status==='running') || latest.tasks.find(t=>t.role===r.id);
  const p=document.createElement('p');p.textContent=task?'相关任务：'+task.title:'暂无任务 · 等待交办';box.append(p);
  const a=document.createElement('a');a.href='/#tasks';a.textContent='查看任务与交付 ↗';box.append(a);
}
function render() {
  if (!latest) return;
  const active = latest.tasks.filter(x => ['queued', 'running', 'delegated'].includes(x.status)).length;
  meta.textContent = (preview?'会议预览 · 不召开会议 · ':'') + '推进中 ' + active + ' · 岗位 ' + latest.roles.length +
    (tick ? ' · 场景运行 ' + tick.seconds.toFixed(0) + 's' + (tick.walking ? ' · 走动 ' + tick.walking + ' 人' : '') : ' · 场景加载中…');
}
pull();
setInterval(pull, 5000);
