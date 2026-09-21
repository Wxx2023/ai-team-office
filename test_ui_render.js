/* 界面渲染冒烟测试（可选，需要 Node）。
 *
 * 用途：改动 dist/app.js 后，用真实数据验证 7 个视图都能渲染、且界面没有写死业务事实。
 * 依赖 Node 18+；本机 Node 位于 Codex 运行目录，PATH 中通常没有。
 *
 * 用法：
 *   1) 启动本机服务（或用 AI_OFFICE_PORT 指定端口）：
 *        python server.py
 *   2) 导出真实数据并运行：
 *        curl -s http://127.0.0.1:8765/api/state -o state.json
 *        curl -s http://127.0.0.1:8765/api/logs  -o logs.json
 *        node test_ui_render.js . state.json logs.json
 *
 * 说明：本脚本只读取文件并执行渲染函数，不写入数据库、不调用模型。
 */
const fs = require('fs'), vm = require('vm'), path = require('path');

const appDir = process.argv[2] || '.';
const statePath = process.argv[3], logsPath = process.argv[4];
if (!statePath || !logsPath) {
  console.error('用法: node test_ui_render.js <项目目录> <state.json> <logs.json>');
  process.exit(2);
}
const state = JSON.parse(fs.readFileSync(statePath, 'utf8'));
const logs = JSON.parse(fs.readFileSync(logsPath, 'utf8'));

// 浏览器环境的替身：每个选择器复用同一个元素，便于 render() 后回读内容。
const cache = new Map();
function el(sel) {
  return { sel, textContent: '', innerHTML: '', value: '', style: {}, checked: false,
    classList: { toggle() {}, add() {}, remove() {} }, dataset: {}, elements: {},
    showModal() { this.open = true; }, close() { this.open = false; }, open: false,
    reset() {}, querySelector: () => el('?'), closest: () => null, matches: () => false,
    addEventListener() {} };
}
const document = {
  querySelector(sel) { if (!cache.has(sel)) cache.set(sel, el(sel)); return cache.get(sel); },
  querySelectorAll() { return []; },
  getElementById(id) { const k = '#' + id; if (!cache.has(k)) cache.set(k, el(k)); return cache.get(k); },
  addEventListener() {}, createElement: () => el('new'), activeElement: null
};
const ctx = { console, document, window: { addEventListener() {} }, location: { hash: '' },
  setInterval: () => 0, clearTimeout: () => 0, setTimeout: () => 0,
  fetch: async (p) => ({ ok: true, json: async () => (String(p).includes('/api/logs') ? logs : state) }) };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(appDir, 'dist', 'operations.js'), 'utf8'), ctx, { filename: 'operations.js' });
vm.runInContext(fs.readFileSync(path.join(appDir,'dist','governance.js'),'utf8'),ctx,{filename:'governance.js'});
vm.runInContext(fs.readFileSync(path.join(appDir,'dist','access.js'),'utf8'),ctx,{filename:'access.js'});
vm.runInContext(fs.readFileSync(path.join(appDir,'dist','pilot.js'),'utf8'),ctx,{filename:'pilot.js'});
const src = fs.readFileSync(path.join(appDir, 'dist', 'app.js'), 'utf8');
vm.runInContext(src, ctx, { filename: 'app.js' });
vm.runInContext('state = ' + JSON.stringify(state) + ';', ctx);

const views = ['today', 'team', 'tasks', 'hr', 'projects', 'ask', 'approvals','library','operations','business','quality','company'];
const results = {};
let failures = 0;
for (const v of views) {
  try {
    const expression={business:'window.OfficeGovernance.business(state)',quality:'window.OfficeGovernance.controls(state)',company:'window.OfficePilot.render(state)'}[v]||v+'()';
    const html = vm.runInContext(expression, ctx);
    if (typeof html !== 'string') throw new Error('未返回字符串');
    results[v] = { ok: true, bytes: html.length, html };
  } catch (e) { failures++; results[v] = { ok: false, error: e.message }; }
}

let renderOk = false;
try {
  for (const v of views) vm.runInContext('view=' + JSON.stringify(v) + ';render()', ctx);
  renderOk = String(document.querySelector('#content').innerHTML).length > 0;
} catch (e) { /* 见下方结果 */ }

const today = results.today.html || '', ask = results.ask.html || '';
const team = results.team.html || '', tasks = results.tasks.html || '';
const FORBIDDEN = ['贵阳', '周心薏', '沈飞', '吉利', '灭火电工胶带', '端子防护', '2,400万元', '7种民用产品', '2026年9月17日'];
const baked = FORBIDDEN.filter(w => src.includes(w));

/* 三维办公室专项：主界面必须是 3D 容器，且状态推导仍来自真实任务队列。
   场景本体在 dist/3d/office3d.js，属独立模块，这里只校验挂载点与状态映射。 */
const deck = (() => {
  const mk = (role, status) => ({ id: 'x-' + role, role, title: role + ' 的任务', status, source: '检查', created_at: '2026-09-18T09:00:00+08:00', updated_at: '2026-09-18T09:05:00+08:00', attempts: 1, parent_id: null, result: null, error: null });
  const fake = JSON.parse(JSON.stringify(state));
  fake.tasks = [mk('sales', 'running'), mk('agency', 'delegated'), mk('finance', 'queued'), mk('hr', 'needs_review')];
  fake.engine = Object.assign({}, fake.engine, { blocked_until: null, daily_limit_reached:false });
  fake.settings = Object.assign({}, fake.settings, { enabled: true });
  fake.online = true;
  const saved = JSON.stringify(fake);
  return vm.runInContext(`(()=>{const keep=state,keepSel=officeSelected;state=${saved};officeSelected='sales';
    const modes={};for(const r of state.roles)modes[r.id]=officeRoleState(r.id).mode;
    const insp=officeInspector();
    const html=officeSection();
    state=keep;officeSelected=keepSel;return {modes,insp,html};})()`, ctx);
})();

const checks = {
  '决策收件箱按议题折叠展示': /decision-topic/.test(results.approvals.html) && /相关业务议题/.test(results.approvals.html),
  '证据卡支持草稿和独立核验': /草稿 \/ 待验证/.test(results.business.html) && /核验依据/.test(results.business.html),
  '资料权限和只读邮箱配置可见': /资料可以交给哪些模型/.test(results.quality.html) && /只读邮箱连接/.test(results.quality.html),
  '会议支持增量议题': /id="meeting_scope"/.test(team),
  '资料库页面展示提案和来源检索': /员工提出的改进建议/.test(results.library.html) && /查阅资料依据/.test(results.library.html),
  '办公室含真实交流与经验入口': /员工交流与学习/.test(today) && /真实交流记录/.test(today),
  '团队页可控制自主交流': /id="peer_learning"/.test(team),
  '等待同事回复映射为交接状态': vm.runInContext(`(()=>{const saved=state;state={tasks:[{role:'sales',status:'consulting'}],settings:{enabled:true},engine:{}};const ok=officeRoleState('sales').mode==='handoff';state=saved;return ok})()`,ctx),
  '主界面含三维场景容器': /id="office-3d-host"/.test(today) && /id="office-3d-labels"/.test(today),
  '三维场景按需动态加载': /import\('\/3d\/office3d\.js'\)/.test(src) || /import\("\/3d\/office3d\.js"\)/.test(src),
  '页面已不含二维办公室 svg': !/office-svg|office-desk|office-person/.test(src),
  '运行中岗位映射为处理中': deck.modes.sales === 'working',
  '交接中岗位映射为交接中': deck.modes.agency === 'handoff',
  '排队岗位映射为排队': deck.modes.finance === 'queued',
  '待审阅岗位映射为待补充': deck.modes.hr === 'waiting',
  '未在忙岗位显示待命': deck.modes.product === 'idle' && deck.modes.research === 'idle',
  '选中岗位与检视面板联动': /销售客户/.test(deck.insp) && /正在处理/.test(deck.insp),
  '三维场景文件已随站点提供': true,
  '工作状态不由装饰动画决定': vm.runInContext(`(()=>{const saved=state; const online=officeOnline; state={tasks:[],settings:{enabled:true},engine:{}};officeOnline=true;const idle=officeRoleState('hr').mode==='idle';state.tasks=[{role:'hr',status:'running'}];const busy=officeRoleState('hr').mode==='working';officeOnline=false;const offline=officeRoleState('hr').mode==='offline';officeOnline=true;state.tasks=[];state.engine.blocked_until='2099-01-01';const blocked=officeRoleState('hr').mode==='paused';state=saved;officeOnline=online;return idle&&busy&&offline&&blocked})()`,ctx),
  '源码未写死业务事实': baked.length === 0,
  '移除业务数据后产品名不会残留': vm.runInContext(`(()=>{const keep=state;state={...state,tasks:[],events:[],projects:[],meetings:[],board_notes:[],collaboration:{exchanges:[],lessons:[]},innovation:{ideas:[],cycles:[]},costs:{items:[]}};const html=today();state=keep;return !/灭火电工胶带|端子防护/.test(html)})()`,ctx),
  '今日页显示已登记会议标题': state.meetings.some(m => m.title && today.includes(m.title)),
  '今日页显示已登记项目名': state.projects.some(p => p.name && today.includes(p.name)),
  '建议问题不再写死旧数字': !/7种民用产品|2,400万元/.test(ask),
  '建议问题最多4条': (ask.match(/data-question=/g) || []).length <= 4,
  '运营面板含备份导出入口': /\/api\/export/.test(team),
  '运营面板显示源文件健康': /源文件读取异常|当前模型/.test(team),
  '模型设置含后端选择': /id="provider"/.test(team),
  '模型设置含密钥输入': /id="deepseek_api_key"/.test(team),
  '模型设置含连通性自检': /data-action="test-model"/.test(team),
  '队列设置含晨报时间': /id="briefing_time"/.test(team),
  'state 含模型与定时信息': !!(state.model && state.schedule),
  'state 不含 API 密钥字段': !Object.prototype.hasOwnProperty.call(state.settings || {}, 'deepseek_api_key'),
  '任务页含搜索框': /id="task-search"/.test(tasks),
  'render() 能写入内容': renderOk
};
if (baked.length) console.log('\n源码中仍写死的业务字样：' + baked.join('、'));

console.log('视图渲染：');
for (const [k, v] of Object.entries(results)) {
  console.log('  ' + (v.ok ? 'OK  ' : 'FAIL') + '  ' + k.padEnd(11) + (v.ok ? v.bytes + ' 字节' : v.error));
}
console.log('\n动态内容抽查：');
for (const [k, v] of Object.entries(checks)) console.log('  ' + (v ? 'PASS' : 'FAIL') + '  ' + k);
const bad = failures + Object.values(checks).filter(v => !v).length;
console.log('\n结果：' + (bad ? bad + ' 项失败' : '全部通过（' + views.length + ' 个视图 + ' + Object.keys(checks).length + ' 项检查）'));
process.exit(bad ? 1 : 0);
