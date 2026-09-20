/* 全屏三维办公室：独立页面入口（内联脚本会被 CSP 拦截，故独立成文件） */
import { createOffice } from './office3d.js';

const host = document.getElementById('host');
const labels = document.getElementById('labels');
const meta = document.getElementById('meta');
let office = null, tick = null, latest = null;

async function pull() {
  try {
    const r = await fetch('/api/state', { cache: 'no-store' });
    const s = await r.json();
    s.online = true;
    latest = s; render();
    if (!office) {
      office = createOffice({
        host, labels, state: s,
        onReady() { const l = document.getElementById('loading'); if (l) l.remove(); },
        onTick(info) { tick = info; render(); }
      });
    } else office.update(s);
  } catch (e) {
    meta.textContent = '连接工作台失败：' + e.message;
    const l = document.getElementById('loading');
    if (l) l.textContent = '连接工作台失败：' + e.message;
  }
}
function render() {
  if (!latest) return;
  const active = latest.tasks.filter(x => ['queued', 'running', 'delegated'].includes(x.status)).length;
  meta.textContent = '推进中 ' + active + ' · 岗位 ' + latest.roles.length +
    (tick ? ' · 场景运行 ' + tick.seconds.toFixed(0) + 's' + (tick.walking ? ' · 走动 ' + tick.walking + ' 人' : '') : ' · 场景加载中…');
}
pull();
setInterval(pull, 5000);
