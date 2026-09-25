'use strict';
/* 董事长AI总裁办 · 本机前端
   原则：界面不写死业务事实（日期、金额、产品名、客户名），全部从 /api/state 生成。
   资料变化后旧结论会自动消失，不会留在界面上继续误导。 */
let state=null,view='today',filter='all',query='',selectedTask=null,toastTimer;

const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const names={delegate:'交办',progress:'进展',results:'成果',people:'团队',learning:'学习收件箱',onboarding:'企业开通与交付',today:'今日',operations:'执行中心',team:'AI团队',tasks:'任务与交付',hr:'AI人事',projects:'项目战情室',ask:'问公司',approvals:'待我审阅',library:'公司知识库',company:'企业设置',business:'业务证据',quality:'运行质量'};
let librarySearchResults=null;
let linkedTaskOpened=false;
let knowledgeSearchResults=null;
const statuses={queued:'排队中',running:'正在处理',delegated:'岗位协作中',consulting:'请教同事中',learning:'学习研讨中',completed:'已交付',waiting_input:'等待资料',needs_review:'等待审阅',failed:'未完成',cancelled:'已停止'};
const role=id=>state.roles.find(r=>r.id===id)||state.roles[0];
const fmt=s=>s?new Date(s).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'待确认';
const dateLabel=()=>new Date().toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'});
const badge=s=>`<span class="badge ${esc(s)}">${esc(statuses[s]||s)}</span>`;
const mb=n=>((Number(n)||0)/1048576).toFixed(1)+' MB';

/* ---------- 从真实资料派生的事实 ---------- */
const dayStart=()=>new Date(new Date().setHours(0,0,0,0));
const costItems=()=>(state.costs&&Array.isArray(state.costs.items))?state.costs.items:[];
const receiptRows=()=>(state.receipts&&Array.isArray(state.receipts.receipts))?state.receipts.receipts:[];
const projectRows=()=>(state.projects||[]).filter(Boolean);
const meetingRows=()=>(state.meetings||[]).filter(m=>m&&m.scheduled_start_at).slice()
  .sort((a,b)=>String(a.scheduled_start_at).localeCompare(String(b.scheduled_start_at)));

/* 最近一场会议：优先今天及以后，其次最近一次已过去的会议（结果通常待补）。 */
function meetingFocus(){
  const list=meetingRows(),start=dayStart();
  const upcoming=list.find(m=>new Date(m.scheduled_start_at)>=start);
  if(upcoming)return{meeting:upcoming,kicker:new Date(upcoming.scheduled_start_at)<new Date()?'今日接待 · 结果待补':'已确认的下一场接待'};
  const past=list.filter(m=>new Date(m.scheduled_start_at)<start).pop();
  return past?{meeting:past,kicker:'最近一次会议 · 结果待核'}:null;
}
/* 最近有业务更新的项目，替代原先写死的“生产基地与重点客户推进”。 */
function focusProject(){
  return projectRows().slice()
    .sort((a,b)=>String(b.last_business_update_at||'').localeCompare(String(a.last_business_update_at||'')))[0]||null;
}
/* 建议问题按当前资料生成，避免过期数字留在界面上。 */
function suggestQuestions(){
  const out=[],focus=focusProject(),ci=costItems(),fu=state.funding||{},mf=meetingFocus();
  if(focus)out.push(focus.name+'现在是什么状态？');
  if(mf&&mf.meeting)out.push(mf.meeting.title+'需要准备什么？');
  if(ci.length)out.push('目前登记的'+ci.length+'项产品成本分别是多少？');
  if(fu.round_financing_target_yuan)out.push('本轮资金计划有哪些待确认条件？');
  if((state.candidates||[]).length)out.push('哪些候选人资料还需要补充？');
  return out.slice(0,4);
}

function toast(s){$('#toast').textContent=s;$('#toast').style.display='block';clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').style.display='none',3800)}

async function api(path,body){
  const r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json','X-Office-Token':state?.csrf||''}:{},body:body?JSON.stringify(body):undefined});
  const j=await r.json();
  if(!r.ok)throw new Error(j.error||'请求失败');
  return j
}

async function refresh(renderAll=true){
  try{
    const session=await api('/api/access/session');
    if(session.enabled&&!session.user){window.OfficeWorkspace?.clearShell();window.OfficePilot?.brand({});selectedTask=null;state={csrf:session.csrf};if(!$('#access-login-form'))$('#content').innerHTML=window.OfficeAccess.login();$('#runtime').textContent='需要登录';$('#nav').style.display='none';return;}
    const nextState=await api('/api/state');
    $('#nav').style.display=nextState.session_user?.role==='admin'?'':'none';
    if(nextState.session_user&&nextState.session_user.role!=='admin'){window.OfficeWorkspace?.clearShell();selectedTask=null;const changed=state?.session_user?.id!==nextState.session_user.id;state=nextState;window.OfficePilot.brand(state);if(renderAll||changed)$('#content').innerHTML=window.OfficeAccess.workspace(state);$('#runtime').textContent='已登录 · 受限工作空间';return;}
    const officeKey=officeSignature(nextState);
    const officeChanged=officeKey!==officeRenderKey||!officeOnline;
    officeOnline=true;state=nextState;state.online=true;
    if(window.OfficePilot)window.OfficePilot.brand(state);
    window.OfficeBoss?.navigation(state,view);
    if(state.company?.initialized===false){view='company';location.hash='company'}
    // 三维场景常驻运行，必须每次轮询都收到最新状态，否则会停在旧状态
    if(office3d)office3d.update({...state,scene_preview:officePreview,online:officeOnline});
    $('#notice').textContent='';
    const bad=(state.source_health||[]).filter(x=>!x.ok);
    if(window.OfficeBoss&&!window.OfficeBoss.supported(state))$('#notice').textContent='新版界面已就绪，后台仍是旧版本。请重启办公室服务，启用定时恢复关注和新的提案整理机制。';
    if(bad.length&&state.company?.initialized!==false)$('#notice').textContent='已登记资料读取异常：'+bad.map(x=>x.label).join('、')+'。相关看板内容可能不完整，请到“AI团队 → 运行与维护”查看。';
    $('#runtime').textContent=state.engine.blocked_until?('额度受限 · 暂停至 '+fmt(state.engine.blocked_until)):(state.engine.daily_limit_reached&&!state.engine.active_task?'今日调用已达上限 · 排队待续':(state.settings.enabled?(state.engine.active_task?'AI正在处理任务':'已值班 · 等待任务'):'AI已暂停'));
    if($('#approval-count'))$('#approval-count').textContent=state.approvals.filter(a=>a.status==='pending').length;
    if(renderAll&&!document.activeElement?.closest('#ws-contact-search')&&(view!=='today'||window.OfficeBoss?.mode==='boss'||officeChanged))render();
    if(!linkedTaskOpened&&typeof URLSearchParams!=='undefined'){
      const linked=new URLSearchParams(location.search||'').get('task');
      if(linked&&state.tasks.some(t=>t.id===linked)){linkedTaskOpened=true;showTask(linked);}
      const employee=new URLSearchParams(location.search||'').get('employee');
      if(employee&&state.roles.some(r=>r.id===employee)){linkedTaskOpened=true;bossDialog(role(employee).name,window.OfficeBoss.personDetail(employee,state));}
    }
    syncDetailDialog()
  }catch(e){officeOnline=false;if(state){state.online=false;if(office3d)office3d.update(state);}$('#runtime').textContent='连接中断';$('#notice').textContent='未能连接本机工作台，请确认系统已启动。'+e.message;if(view==='today'&&state&&renderAll)render()}
}

function heading(title,sub,button=true){
  return `<div class="heading"><div><div class="eyebrow">ENTERPRISE · AI OFFICE</div><h1>${esc(title)}</h1><div class="muted">${esc(sub)}</div></div>${button?'<button class="button primary" data-action="new-task">＋ 交给AI团队</button>':''}</div>`
}
function taskRows(tasks){
  if(!tasks.length)return '<div class="empty">当前没有符合条件的任务。把一个目标交给团队，工作记录会出现在这里。</div>';
  return tasks.map(t=>`<div class="task-row" role="button" tabindex="0" data-task="${t.id}"><div class="avatar" style="color:${role(t.role).color}">${role(t.role).initial}</div><div class="task-info"><h3>${esc(t.title)}</h3><p>${esc(role(t.role).name)} · ${esc(t.source)} · ${fmt(t.created_at)}</p>${t.result?.summary?`<div class="sub">${esc(t.result.summary.slice(0,120))}</div>`:''}</div>${badge(t.status)}</div>`).join('')
}
function roster(){
  return state.roles.map(r=>{
    const run=state.tasks.find(t=>t.role===r.id&&t.status==='running');
    const pending=state.tasks.filter(t=>t.role===r.id&&t.status==='queued').length;
    return `<div class="role-line"><div class="avatar" style="color:${r.color}">${r.initial}</div><div>${r.name}<small>${r.label}</small></div><span>${esc(officeRoleState(r.id).label)}</span></div>`
  }).join('')
}
function filteredTasks(){
  const kw=query.trim().toLowerCase();
  return state.tasks.filter(t=>(filter==='all'||t.status===filter)&&(!kw||(t.title+' '+(t.result?.summary||'')+' '+role(t.role).name).toLowerCase().includes(kw)));
}
/* 近期重点卡片：有会议显示会议，否则显示最近更新的项目，都没有就说明尚未登记。 */
function priorityCard(){
  const f=meetingFocus();
  if(f){
    const m=f.meeting;
    const place=m.location_user_text||m.location_address||'地点待确认';
    return `<div class="priority"><div class="kicker">${esc(f.kicker)}</div><h3>${esc(m.title||'已登记会议')}</h3><div class="metadata"><span>◷ ${fmt(m.scheduled_start_at)}</span><span>接待：${esc(m.reception_owner||m.reception_owner_title||'待确认')}</span><span>${esc(place)}</span></div><p class="muted">${esc(m.next_action||'围绕已登记事项准备；现场结果由负责人补充。')}</p><div class="chips">${projectRows().slice(0,3).map(p=>`<span class="chip">${esc(p.name)}</span>`).join('')}</div><button class="button compact" data-action="visit-plan" data-meeting="${esc(m.id||'')}">让团队整理接待事项 ↗</button></div>`
  }
  const p=focusProject();
  if(p){
    return `<div class="priority"><div class="kicker">当前经营重点</div><h3>${esc(p.name)}</h3><div class="metadata"><span>◷ 业务更新 ${fmt(p.last_business_update_at)}</span><span>负责人：${esc(p.owner||'待确认')}</span></div><p class="muted">${esc(p.status||'')}</p><div class="chips">${projectRows().slice(0,3).map(x=>`<span class="chip">${esc(x.name)}</span>`).join('')}</div><button class="button compact" data-project="${esc(p.id)}">让团队推进 ↗</button></div>`
  }
  return '<div class="priority"><div class="kicker">当前经营重点</div><h3>尚未登记项目</h3><p class="muted">工作台暂无已登记项目。在下方“业务新信息”补充后，这里会显示最近更新的项目。</p></div>'
}
function noteList(limit=3){
  const rows=(state.board_notes||[]).slice(0,limit);
  if(!rows.length)return '<p class="muted">还没有登记业务新信息。写下来的内容会保存在本机数据库，并作为后续任务的资料。</p>';
  return `<div class="timeline">${rows.map(n=>`<div class="event"><time>${fmt(n.created_at)}</time>${esc(n.body.slice(0,200))}</div>`).join('')}</div>`
}
/* The office is a view of the real queue, never simulated business activity. */
/* ============================================================
   九岗位 3D 办公室 —— 主界面即三维场景（three.js / WebGL）
   场景本体在 dist/3d/office3d.js，按需动态加载；此处只负责挂载、传状态与右侧详情面板。
   ============================================================ */
const KINDLABEL={internal:'内部文档',external_message:'对外沟通',quote:'报价',hiring:'用人',contract:'合同',ai_staffing:'AI增员',outbound:'对外发送',payment:'付款'};
let officeSelected = 'chief', officeRenderKey = '';
let officeOnline = true;
let office3d = null, officeSceneControls = null;
let officePreview=false,officeFoldOpen=false,officeRosterKey='',officeMountGeneration=0;

const officeRoleColor = { chief: '#4fd6c8', sales: '#5aa9ff', agency: '#e0b45f', hr: '#a98cf0', project: '#5fd39a', finance: '#e0904f', media: '#f0799f', product: '#4fc9e0', research: '#8fa8c8' };

/* 控制首页重渲染时机：数据没变就不重建三维场景，避免动画被打断 */
function officeSignature(s) {
  return JSON.stringify([new Date().toLocaleDateString(), s.tasks, s.organization, s.operations, s.roles, s.calls_today, s.settings.daily_limit, s.library, s.innovation, s.collaboration, s.settings.peer_learning, s.settings.enabled, s.engine.blocked_until, s.approvals, s.events, s.source_updated_at, s.meetings, s.projects, s.board_notes, s.deliverable_count]);
}
function officeRoleState(id) {
  const rows = state.tasks.filter(t => t.role === id);
  const running = rows.find(t => t.status === 'running');
  const active = running || rows.find(t => ['delegated','consulting','learning'].includes(t.status)) || rows.find(t => t.status === 'queued');
  const waiting = rows.find(t => ['waiting_input', 'needs_review', 'failed'].includes(t.status));
  const latest = active || waiting || rows[0];
  if (!officeOnline) return { mode: 'offline', label: '连接中断', task: latest };
  if (running) return { mode: 'working', label: '正在处理', task: running };
  if (state.engine.daily_limit_reached) return { mode: 'paused', label: '今日调用已达上限', task: latest };
  if (state.engine.blocked_until) return { mode: 'paused', label: '额度暂停', task: latest };
  if (!state.settings.enabled) return { mode: 'paused', label: '队列暂停', task: latest };
  if (active) return { mode: ['delegated','consulting','learning'].includes(active.status) ? 'handoff' : 'queued', label: ['delegated','consulting','learning'].includes(active.status) ? '等待岗位交接' : '任务排队', task: active };
  if (waiting) return { mode: 'waiting', label: waiting.status === 'failed' ? '任务需处理' : '等待补充 / 审阅', task: waiting };
  return { mode: 'idle', label: '待命', task: latest };
}
function officeInspector() {
  const r = role(officeSelected), s = officeRoleState(r.id);
  const color = officeRoleColor[r.id] || '#4fd6c8';
  const count = state.tasks.filter(t => t.role === r.id && t.status === 'completed').length;
  const busy = ['working', 'handoff', 'queued'].includes(s.mode);
  return `<div class="office-inspector"><div class="inspector-top"><span class="eyebrow">STATION ${String(state.roles.findIndex(x => x.id === r.id) + 1).padStart(2, '0')}</span><span class="office-state ${s.mode}">${esc(s.label)}</span></div><div class="employee-swatch" style="--employee:${color}"><span>${esc(r.initial)}</span></div><h2>${esc(r.name)}</h2><p class="employee-job">${esc(r.job)}</p><div class="desk-task"><div class="label">${s.task ? (busy ? '当前任务' : '最近相关任务') : '当前任务'}</div>${s.task ? `<button class="link-button" data-task="${s.task.id}">${esc(s.task.title)} ↗</button><div class="desk-task-meta">${badge(s.task.status)}<span>${fmt(s.task.updated_at || s.task.created_at)}</span></div>` : '<p>当前没有任务，可以交办一个新目标。</p>'}</div><div class="employee-count"><strong>${count}</strong><span>项已完成任务<br>按当前任务记录统计</span></div><button class="button primary wide-btn" data-assign="${r.id}">交给${esc(r.name)} <span>↗</span></button></div>`;
}
function officeSection() {
  if(state.product?.office_3d===false)return `<section class="panel"><div class="panel-head"><h2>AI员工工作状态</h2><span class="chip">标准试点工作视图</span></div><div class="roster">${roster()}</div><div class="panel-body"><p class="muted">查看真实任务、讨论、交付和审阅记录。</p></div></section>`;
  const active = state.tasks.filter(t => ['queued', 'running', 'delegated', 'consulting', 'learning'].includes(t.status)).length;
  return `<section class="office-section" aria-labelledby="office-title"><div class="office-section-head"><div><span class="eyebrow">AI OFFICE · 3D</span><h2 id="office-title">${state.organization?.active?'AI 团队会议室':(officePreview?'会议室预览 · 不召开会议':state.roles.length+'位 AI 员工的办公室')}</h2></div><div class="office-controls"><span class="office-live" id="office-live-tick">${officeOnline ? '真实任务状态' : '连接中断'}</span><button class="button compact" data-action="preview-meeting">${officePreview?'退出预览':'预览会议室'}</button><a class="button compact" href="/office3d.html" target="_blank" rel="noopener">全屏办公室 ↗</a><span class="office-hint">拖动旋转 · 滚轮缩放 · 点工位查看</span></div></div><div id="office-scene-controls"></div><div class="office-layout"><div class="office-3d-host" id="office-3d-host"><div class="ws-labels" id="office-3d-labels"></div><div class="office-3d-loading">正在加载三维办公室…</div></div><div id="office-inspector-host">${officeInspector()}</div></div>${(state.organization?.active||officePreview)?`<div class="meeting-roster">${state.roles.map(r=>`<button class="button compact" data-office-role="${esc(r.id)}">${esc(r.name.replace(/（待批）/g,''))}</button>`).join('')}</div>`:''}<div class="office-caption"><span>工位状态随真实任务更新 · 画面不代表业务已完成${active ? ' · 推进中 ' + active + ' 项' : ''}</span><button class="link-button" data-view="team">岗位与运行设置 ↗</button></div></section>`;
}
/* 挂载 / 更新 / 卸载三维场景。视图切走时释放 WebGL 上下文。 */
function mountSceneControls() {
  const holder=document.getElementById('office-scene-controls');
  if(!holder)return;
  if(officeSceneControls){officeSceneControls.attach(holder);officeSceneControls.update(state);return;}
  import('/3d/scene-controls.js').then(m=>{
    if(!holder.isConnected || holder.childElementCount)return;
    officeSceneControls=m.createSceneControls({host:holder,state,selected:officeSelected,onChange(){office3d?.configure();},onView(id){office3d?.view(id);},onEmployee(id){chooseOfficeEmployee(id);office3d?.view('detail');}});
  }).catch(()=>{holder.textContent='场景设置暂时无法加载，请刷新重试。';});
}
function mountOffice3D() {
  const host = document.getElementById('office-3d-host');
  const labels = document.getElementById('office-3d-labels');
  const fold=document.getElementById('office-fold');
  if (!host || (fold&&!fold.open)) {
    officeMountGeneration++;
    if(officeSceneControls){officeSceneControls.dispose();officeSceneControls=null;}
    if (office3d) { office3d.dispose(); office3d = null; }
    return;
  }
  const rosterKey=state.roles.map(x=>x.id).join(',');
  if(office3d&&officeRosterKey!==rosterKey){office3d.dispose();office3d=null;}
  officeRosterKey=rosterKey;
  mountSceneControls();
  const sceneState={...state,scene_preview:officePreview,online:officeOnline};
  if (office3d) {
    // 复用已有三维场景：只把画布搬进新容器，绝不在重渲染时重建
    office3d.attach(host, labels);
    office3d.update(sceneState);
    return;
  }
  const generation=++officeMountGeneration;
  const loading = host.querySelector('.office-3d-loading');
  let load;
  try { load = import('/3d/office3d.js'); }
  catch (e) { if (loading) loading.textContent = '当前环境不支持动态加载三维场景。'; return; }
  load.then(m => {
    if(!host.isConnected || generation!==officeMountGeneration)return;
    office3d = m.createOffice({
      host, labels, state:sceneState, selected: officeSelected,
      labelObstacles() {
        const liveHost=document.getElementById('office-3d-host');if(!liveHost)return [];
        const base=liveHost.getBoundingClientRect();
        return [...document.querySelectorAll('#office-scene-controls details[open] .scene-controls__form')]
          .filter(el=>el.offsetWidth&&el.offsetHeight).map(el=>{const r=el.getBoundingClientRect();return {l:r.left-base.left,r:r.right-base.left,t:r.top-base.top,b:r.bottom-base.top};});
      },
      onReady() { if (loading) loading.remove();document.querySelectorAll('#office-3d-host .office-3d-loading').forEach(n=>n.remove()); },
      onTick(info) {
        const el = document.getElementById('office-live-tick');
        if (el) el.textContent = (state.organization?.active?'例会进行中 · 状态来自真实任务':officePreview?'会议室预览 · 未触发例会':state.engine?.active_task?'员工正在处理任务':'等待任务 / 人工反馈')+(info.leisure?' · '+info.leisure+' 人休闲场景（不影响任务）':'');
      },
      onSelect(id) {
        chooseOfficeEmployee(id);
      }
    });
  }).catch(e => {
    if (loading) { loading.textContent = '三维场景加载失败：' + e.message + '（请确认服务已启动，刷新重试）'; loading.style.color = '#e2685f'; }
  });
}

function chooseOfficeEmployee(id){
  officeSelected=id;office3d?.select(id);officeSceneControls?.select(id);
  const box=document.getElementById('office-inspector-host');if(box)box.innerHTML=officeInspector();
}

function today(){
  const pending=state.approvals.filter(a=>a.status==='pending').length;
  const active=state.tasks.filter(t=>['queued','running','delegated','consulting','learning'].includes(t.status)).length;
  const waiting=state.tasks.filter(t=>t.status==='waiting_input').length;
  const done=state.tasks.filter(t=>t.status==='completed').length;
  return heading('董事长，'+dateLabel(),'把目标交给团队，查看交付，处理需要你决定的事。')
   +`<div class="stats">${[['待我审阅',pending,'具体方案等你决定'],['团队推进中',active,'根据实际队列统计'],['等待资料',waiting,'补充后可继续处理'],['已交付成果',state.deliverable_count||done,'保留来源与执行记录']].map(s=>`<div class="stat"><div class="stat-title">${s[0]}</div><div class="stat-value">${s[1]}</div><div class="stat-note">${s[2]}</div></div>`).join('')}</div>`
   +window.OfficeGovernance.focus(state)+operationSummary()+`<details class="panel office-fold" id="office-fold" ${officeFoldOpen?'open':''}><summary>查看 AI 办公室与员工工作状态</summary>${officeSection()}</details>`+collaborationPanel(true)
   +`<div class="layout"><div>`
   +`<div class="panel"><div class="panel-head"><h2>近期重点</h2><span class="mini-label">来自真实业务记录</span></div><div class="panel-body">${priorityCard()}</div></div>`
   +`<div class="panel"><div class="panel-head"><h2>团队正在推进</h2><button class="link-button" data-view="tasks">全部任务 →</button></div>${taskRows(state.tasks.filter(t=>!t.parent_id).slice(0,5))}</div>`
   +`<div class="panel"><div class="panel-head"><h2>业务新信息</h2><span class="mini-label">直接告诉幕僚长</span></div><div class="panel-body"><form id="note-form"><textarea name="body" required rows="2" maxlength="8000" placeholder="例如：某客户想先采购一批产品，下周要样品…"></textarea><div class="composer-actions"><span class="muted">保存后，幕僚长自动整理影响与下一步。</span><button class="button compact" type="submit">记录并处理</button></div></form></div>${noteList()}</div>`
   +`</div><aside>`
   +`<div class="panel"><div class="panel-head"><h2>AI团队值班</h2><button class="link-button" data-view="team">管理</button></div><div class="roster">${roster()}</div></div>`
   +`<div class="panel"><div class="panel-head"><h2>工作动态</h2></div><div class="timeline">${state.events.slice(0,5).map(e=>`<div class="event"><time>${fmt(e.created_at)} · ${esc(role(e.role).name)}</time>${esc(e.message)}</div>`).join('')||'<p class="muted">任务开始后，这里显示真实交接与执行记录。</p>'}</div></div>`
   +`</aside></div>`
}
function operations(){return window.OfficeOperations.render(state)}
function operationSummary(){
 const o=state.operations||{},c=o.counts||{},review=c.awaiting_review||0;
 const ready=(o.approved_internal||[]).length;
 return `<section class="panel"><div class="panel-head"><h2>执行与验收</h2><button class="link-button" data-view="operations">进入执行中心 →</button></div><div class="panel-body"><div class="stats">${[['待验收',review],['推进中',(c.queued||0)+(c.running||0)],['等待补充',c.waiting_input||0],['明确期限已逾期',c.overdue||0]].map(([label,n])=>`<div class="stat"><div class="stat-title">${label}</div><div class="stat-value">${n}</div></div>`).join('')}</div><p class="muted">${ready} 项已同意的内部方案可转为执行任务。每项记录负责人、交付物和验收标准；完成文稿后由你验收。</p></div></section>`
}
function openOperationDialog(mode,id,expectedHash){
 selectedTask=null;
 const o=state.operations||{},item=(o.items||[]).find(x=>x.id===id);
 const choices=selected=>state.roles.map(r=>`<option value="${esc(r.id)}" ${r.id===selected?'selected':''}>${esc(r.name)}</option>`).join('');
 if(mode==='from-approval'){
  const a=(o.approved_internal||[]).find(x=>x.id===id)||(state.approvals||[]).find(x=>x.id===id&&x.kind==='internal');if(!a)throw new Error('方案状态已变化，请刷新');
  const owner=a.owner||a.role||state.tasks.find(t=>t.id===a.task_id)?.role||'chief';
  $('#detail-title').textContent='把已同意方案交给员工';
  $('#detail-body').innerHTML=`<form id="operation-create-form" data-approval-id="${esc(id)}"><p class="muted">核对本次内部交付的范围与验收要求，随后排入现有队列。</p><label>任务标题<input type="text" name="title" required maxlength="160" value="${esc(a.title)}"></label><label>负责员工<select name="owner">${choices(owner)}</select></label><label>内部工作要求<textarea name="instruction" rows="5" maxlength="6500" required>${esc(a.detail||'依据已同意方案准备内部交付材料，并注明缺口。')}</textarea></label><label>交付物<textarea name="deliverable" rows="2" maxlength="1200" required>可审阅的内部工作文档，附来源、待确认事项与下一步。</textarea></label><label>验收标准<textarea name="acceptance" rows="3" maxlength="1200" required>内容覆盖本次方案范围；区分已证实事实、建议和缺口；可追溯到来源；未执行对外动作。</textarea></label><div class="form-row"><label>优先级<select name="priority"><option value="normal">普通</option><option value="high">高</option><option value="low">低</option></select></label><label>期限（北京时间，可留空）<input type="datetime-local" name="due_at"></label></div><button type="submit" class="button primary">交办内部任务</button></form>`;
 }else{
  if(!item)throw new Error('任务不存在，请刷新');
  $('#detail-title').textContent=mode==='rework'?'填写修改要求':'调整执行安排';
  $('#detail-body').innerHTML=mode==='rework'?`<form id="operation-rework-form" data-id="${esc(id)}"><p><b>${esc(item.title)}</b></p><label>需要修改什么<textarea name="note" rows="6" maxlength="2000" required placeholder="指出未达到的验收标准、应补资料及修订方向"></textarea></label><button type="submit" class="button primary">退回修改并重新排队</button></form>`:`<form id="operation-edit-form" data-id="${esc(id)}"><p><b>${esc(item.title)}</b></p><label>优先级<select name="priority">${[['high','高'],['normal','普通'],['low','低']].map(([v,label])=>`<option value="${v}" ${item.priority===v?'selected':''}>${label}</option>`).join('')}</select></label><label>期限（北京时间，可留空）<input type="datetime-local" name="due_at" value="${esc((item.due_at||'').slice(0,16))}"></label><button type="submit" class="button primary">保存安排</button></form>`;
 }
 if(mode==='rework')$('#operation-rework-form').dataset.expectedHash=expectedHash??item.result_hash;
 $('#detail-dialog').showModal();
}
function collaborationPanel(compact=false){
 const data=state.collaboration||{},exchanges=data.exchanges||[],lessons=data.lessons||[];
 const pending=data.counts?.pending??lessons.filter(x=>x.status==='pending').length;
 const limit=compact?4:100;
 const reviews=Object.fromEntries((data.review||[]).map(x=>[x.id,x]));
 const ordered=[...lessons].sort((a,b)=>(a.requires_review?-1:a.status==='pending'?0:1)-(b.requires_review?-1:b.status==='pending'?0:1));
 return `<section class="panel collaboration-panel"><div class="panel-head"><h2>员工交流与学习</h2><span class="chip">${state.settings.peer_learning===false?'已暂停新请教与经验提炼':'已开启'} · ${pending}条经验待确认</span>${compact?'<button class="link-button" data-view="team">查看与管理 →</button>':''}</div><div class="panel-body"><p class="muted">围绕任务自动请教，最多两位同事、只交流一轮；回复后原岗位继续交付。经验经你确认后供本岗位后续参考。</p><div class="collab-columns"><div><h3>真实交流记录</h3>${exchanges.slice(0,limit).map(x=>{
 let reply={};try{reply=JSON.parse(x.result||'{}')}catch(e){}
 return `<details class="collab-item"><summary><b>${esc(role(x.from_role).name)} → ${esc(role(x.to_role).name)}</b> ${badge(x.status)}<div class="muted">${esc(x.question.slice(0,70))}</div></summary><p class="report">${esc(x.question)}</p><p class="report">${esc(reply.report||x.error||'正在等待该岗位回复。')}</p><button class="link-button" data-task="${esc(x.task_id)}">查看原任务 ↗</button> <button class="link-button" data-task="${esc(x.peer_task_id)}">查看回复与来源 ↗</button></details>`
 }).join('')||'<p class="muted">还没有员工请教记录。新任务需要其他岗位协助时，会在这里留下提问和回复。</p>'}</div><div><h3>经验库 · 来源与适用范围筛查</h3>${window.OfficeGovernance.lessonGroups(state)}<button class="button compact" data-action="lesson-review">整理经验审阅清单</button><p class="muted">筛查只提示重复、来源、政策与价格风险；确认后才进入对应岗位的后续任务。</p>${ordered.slice(0,limit).map(x=>`<details class="collab-item"><summary><b>${esc(x.title)}</b><div class="muted">${esc(role(x.role).name)} · ${esc(x.requires_review?'来源已变化 · 需重新确认':({pending:'草稿待确认',approved:'已确认 · 后续可参考',retired:'已停用'}[x.status]||'待确认'))}</div></summary><p class="report">${esc(x.body)}</p>${window.OfficeGovernance.lessonDetail(x,reviews[x.id])}<div class="note-box">${esc(reviews[x.id]?.review_category||'待筛查')}：${esc((reviews[x.id]?.flags||[]).join('；')||'有来源与适用条件，可优先人工审阅')}${reviews[x.id]?.duplicate_of?'<br>近似经验：'+esc(reviews[x.id].duplicate_of):''}</div><div class="inline-actions"><button class="link-button" data-task="${esc(x.task_id)}">来源任务 ↗</button>${(x.status==='pending'||x.requires_review)?`<button class="button compact" data-lesson="${esc(x.id)}" data-lesson-hash="${esc(x.content_hash||'')}" data-lesson-action="approve" ${x.source_valid===false?'disabled title="来源任务尚无有效成果"':''}>${x.requires_review?'重新确认并启用':'确认并启用'}</button>`:''}${x.status!=='retired'?`<button class="link-button" data-lesson="${esc(x.id)}" data-lesson-hash="${esc(x.content_hash||'')}" data-lesson-action="retire">${x.status==='pending'?'不采纳':'停用经验'}</button>`:''}</div></details>`).join('')||'<p class="muted">任务完成后自动提炼工作方法；未经确认的草稿不会作为后续任务依据。</p>'}</div></div></div></section>`;
}
function knowledgePanel(){
 const k=state.knowledge||{},cfg=state.settings,latest=(k.runs||[])[0];
 const statuses={running:'正在联网检索',completed:'本轮来源均已返回',partial:'部分来源返回，部分失败',failed:'本轮检索失败',interrupted:'上次检索被重启中断'};
 return `<section class="panel"><div class="panel-head"><h2>行业知识库 · 联网学习</h2><button class="button compact primary" data-action="knowledge-collect" ${latest?.status==='running'?'disabled':''}>现在查找公开资料</button></div><div class="panel-body">
 <div class="stats">${[['公开资料',k.count||0],['含已读取摘要',k.abstract_count||0],['获得资料的任务',k.provided_to_tasks||0],['近期学习笔记',(k.notes||[]).length]].map(([label,n])=>`<div class="stat"><div class="stat-title">${label}</div><div class="stat-value">${n}</div></div>`).join('')}</div>
 <div class="settings-row"><label><input id="knowledge_enabled" type="checkbox" ${cfg.knowledge_enabled?'checked':''}>每日联网检索</label><label>检索时间 <input id="knowledge_time" type="time" value="${esc(cfg.knowledge_time||'08:00')}"></label><label><input id="knowledge_auto_study" type="checkbox" ${cfg.knowledge_auto_study?'checked':''}>新资料自动安排学习与互评</label></div>
 <p class="muted">每天轮换两个公开行业主题：论文题录与摘要、预印本、行业资讯线索。只发送预设行业关键词，客户、成本、简历和公司原件不进入联网检索。自动学习沿用岗位队列与每日调用上限，积压时等待。</p>
 <div class="inline-actions">${(k.topics||[]).map(t=>`<span class="chip">${esc(t.name)}</span>`).join('')}</div>
 ${latest?`<div class="note-box"><b>${esc(statuses[latest.status]||latest.status)}</b> · ${fmt(latest.started_at)}<br>新增 ${latest.added||0} · 更新 ${latest.updated||0}${latest.study_task?` · <button class="link-button" data-task="${esc(latest.study_task)}">查看本轮研讨 ↗</button>`:''}${(latest.results||[]).map(r=>`<div>${esc(r.provider||'本轮')}：${r.status==='ok'?'读取 '+r.records+' 条':esc(r.error||r.status)}</div>`).join('')}</div>`:'<p class="muted">尚无联网读取记录。开启后会记录每个来源的真实返回或错误。</p>'}
 <form id="knowledge-search-form" class="settings-row top-gap"><input type="search" name="query" maxlength="200" placeholder="搜索已入库资料：涂层、thermal、fire…"><button class="button compact" type="submit">查知识库</button></form>
 <p class="muted">外部资料可供研究参考，不自动成为公司政策、产品性能或已确认经验。新闻仅收录标题线索；论文摘要不等于读完全文。</p>
 <div id="knowledge-results">${renderKnowledgeResults()}</div>
 <details class="collab-item"><summary>最近收录的 ${Math.min((k.sources||[]).length,30)} 条来源</summary>${(k.sources||[]).slice(0,30).map(r=>`<div class="collab-item"><a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.title)} ↗</a><div class="muted">${esc(r.provider)} · ${esc(r.kind)} · 发表 ${esc(r.published_at||'未提供')}<br>${esc(r.coverage)} · 获取 ${fmt(r.fetched_at)}</div></div>`).join('')}</details>
 <h3>员工学习笔记</h3><p class="muted">这里是基于所提供资料生成的分析草稿；来源清单表示传入了这些资料，不代表每项结论已核实。可复用工作方法仍需在经验库确认。</p>
 ${(k.notes||[]).map(n=>`<details class="collab-item"><summary>${esc(role(n.role).name)} · ${esc(n.title)} · ${fmt(n.created_at)}</summary><p class="report">${esc(n.report)}</p><div class="muted">传入来源ID：${esc(n.source_ids)}</div><button class="link-button" data-task="${esc(n.task_id)}">查看任务与讨论 ↗</button></details>`).join('')||'<p class="muted">员工完成学习后，笔记会自动保存在这里。</p>'}
 </div></section>`;
}
function renderKnowledgeResults(){return knowledgeSearchResults===null?'':knowledgeSearchResults.map(r=>`<details class="collab-item"><summary>${esc(r.title)}</summary><p class="muted">${esc(r.coverage)} · ${esc(r.provider)} · ${esc(r.published_at)}</p><p class="report">${esc(r.body||'仅有题录；正文尚未读取。')}</p><a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">原始来源 ↗</a><div class="muted">来源ID ${esc(r.id)}</div></details>`).join('')||'<p class="muted">已入库资料未匹配；这不代表互联网没有相关资料。</p>'}
function library(){
 const info=state.library||{},inn=state.innovation||{},cfg=state.settings;
 const phases={reading:'各岗位独立学习',review:'销售与产品交叉评议',summary:'幕僚长汇总',done:'本轮已返回',cancelled:'已停止'};
 return heading('公司知识库与改进提案','公司原始资料、联网研究与员工学习笔记；从可追溯的来源出发，形成可验证的改进建议。',false)
 +window.OfficeGovernance.search(state,renderLibraryResults())+knowledgePanel()+window.OfficeGovernance.topics(state)
 +`<div class="stats">${[['资料已建档',info.count||0],['含可检索文字',info.text_count||0],['仅登记 / 待读',info.metadata_count||0],['员工提案',(inn.ideas||[]).length]].map(([label,n])=>`<div class="stat"><div class="stat-title">${label}</div><div class="stat-value">${n}</div></div>`).join('')}</div>`
 +`<div class="panel"><div class="panel-head"><h2>自主学习安排</h2><button class="button compact primary" data-action="study-full">组织全员研讨</button></div><div class="panel-body"><div class="settings-row"><label><input id="library_enabled" type="checkbox" ${cfg.library_enabled?'checked':''}>任务可检索公司资料</label><label><input id="innovation_enabled" type="checkbox" ${cfg.innovation_enabled?'checked':''}>每日轮岗学习与互评</label><label>开始时间 <input id="innovation_time" type="time" value="${esc(cfg.innovation_time||'10:00')}"></label></div><p class="muted">全员研讨覆盖八个部门，幕僚长汇总；日常每次轮到两个岗位学习，再由产品与销售互评。使用现有调用额度，积压时等待，不重复启动。每5分钟检查资料变化。</p><div class="source-line">${esc(info.root||'尚未启用资料目录')}<br>最近检查 ${fmt(info.checked_at)} · 版本 ${esc(info.revision||'待建档')}</div>${info.last_error?`<p class="danger-text">资料库检查失败：${esc(info.last_error)}</p>`:''}${(inn.cycles||[]).slice(0,3).map(x=>`<div class="collab-item"><span class="chip">${phases[x.phase]||esc(x.phase)}</span> <button class="link-button" data-task="${x.root_task}">${esc(x.title)} ↗</button> ${badge(x.status)}</div>`).join('')}</div></div>`
 +`<div class="panel"><div class="panel-head"><h2>员工提出的改进建议</h2><span class="mini-label">提案与假设 · 未经验证</span></div><div class="panel-body">${(inn.ideas||[]).map(x=>`<details class="collab-item"><summary><b>${esc(x.title)}</b><div class="muted">${esc(role(x.role).name)} · ${esc({suggested:'待评议与选择',investigating:'内部验证中',parked:'已暂缓'}[x.status]||x.status)}</div></summary><h4>想法</h4><p class="report">${esc(x.proposal)}</p><h4>理由与假设</h4><p class="report">${esc(x.reason)}</p><h4>怎么验证</h4><p class="report">${esc(x.validation)}</p><h4>来源</h4><p class="report">${esc(x.sources)}</p><div class="inline-actions"><button class="link-button" data-task="${x.task_id}">查看论证与岗位交流 ↗</button>${x.status==='suggested'?`<button class="button compact" data-idea="${x.id}" data-idea-action="investigate">让团队继续内部验证</button><button class="link-button" data-idea="${x.id}" data-idea-action="park">暂缓</button>`:''}</div></details>`).join('')||'<p class="muted">学习交付后，员工的具体提案会出现在这里。</p>'}</div></div>`
 +`<div class="panel"><div class="panel-head"><h2>查阅资料依据</h2></div><div class="panel-body"><p class="muted">检索文字不等于核验全部图片、视频或性能。翻译版本、审核稿、模板和OCR均带读取说明；新确认口径优先。</p><details class="collab-item"><summary>查看 ${info.count||0} 份文件的读取范围</summary>${(info.files||[]).map(f=>`<div class="collab-item"><b>${esc(f.rel)}</b><div class="muted">${esc({text:'已提取文字',ocr:'已提取文字及OCR',visual:'已登记视觉摘要',metadata:'仅登记文件',error:'读取失败'}[f.status]||f.status)} · ${f.chunks}段</div><p class="muted">${esc(f.warning)}</p></div>`).join('')}</details></div></div>`;
}
function renderLibraryResults(){return librarySearchResults===null?'':librarySearchResults.map(r=>`<details class="collab-item"><summary>${esc(r.rel)} · ${esc(r.locator)}</summary><p class="report">${esc(r.body)}</p><p class="muted">${esc(r.warning)}</p></details>`).join('')||'<p class="muted">未找到匹配片段。</p>'}
function maintenance(){
  const bad=(state.source_health||[]).filter(x=>!x.ok);
    if(window.OfficeBoss&&!window.OfficeBoss.supported(state))$('#notice').textContent='新版界面已就绪，后台仍是旧版本。请重启办公室服务，启用定时恢复关注和新的提案整理机制。';
  const st=(state.task_stats||{}).by_status||{};
  return `<div class="panel top-gap"><div class="panel-head"><h2>运行与维护</h2><span class="mini-label">本机数据，不上传</span></div><div class="panel-body">`
   +(bad.length?`<div class="note-box danger-text"><b>源文件读取异常：</b>${bad.map(x=>esc(x.label)+'（'+esc(x.error||'不可读')+'）').join('；')}。相关看板会显示为空，请先修复文件再看结论。</div>`:'')
   +(state.engine.blocked_until?`<div class="note-box danger-text top-gap"><b>队列已暂停：</b>Codex账号额度或频率受限，暂停至 ${fmt(state.engine.blocked_until)} 后自动继续。<br>${esc(state.engine.block_reason||'')}</div>`:'' )
   +`<div class="source-line"><span>任务总数 ${(state.task_stats||{}).total||0}</span><span>排队 ${st.queued||0} · 处理中 ${st.running||0} · 未完成 ${st.failed||0}</span><span>已交付成果 ${state.deliverable_count||0} 份</span><span>本次启动 ${fmt(state.engine.started_at)}</span></div>`
   +`<div class="muted">当前模型：${esc((state.model||{}).active||'')}${state.model&&state.model.provider==='deepseek'&&!state.model.key_configured?'（<b>尚未配置密钥，任务会直接失败</b>）':''}</div>`
   +`<div class="muted">每日晨报：${state.schedule&&state.schedule.enabled?'已开启 · '+esc(state.schedule.time)+' · 下次 '+fmt(state.schedule.next_run_at):'已关闭'}${state.schedule&&state.schedule.last_task?' · 最近一次 '+esc(statuses[state.schedule.last_task.status]||state.schedule.last_task.status):''}</div>`
   +`<div class="inline-actions top-gap"><button class="button compact primary" data-action="test-model">测试模型连通性</button><a class="button compact" href="/api/export">导出本机备份（ZIP）</a><button class="button compact" data-action="show-logs">查看运行记录</button></div>`
   +`<div class="muted top-gap">备份包含数据库快照、成果原文和任务清单，属内部资料（含候选人自述信息），请勿外发。</div>`
   +`</div></div>`
}
function team(){
  const m=state.model||{},sch=state.schedule||{},cfg=state.settings||{};
  const rt=state.model_router||{},lr=rt.local||{},org=state.organization||{};
  const CN={deepseek:'DeepSeek',codex:'Codex',local:'本地备用模型'};
  const RN={};state.roles.forEach(r=>RN[r.id]=r.name);
  const healths=rt.health||[],attempts=rt.attempts||[];
  return heading('一支有分工的AI团队','你提出目标，幕僚长拆解；各岗位交付后，再由幕僚长汇总。')
   +`<div class="note-box">今日已调用 ${state.calls_today||0} / ${state.settings.daily_limit===0?'不限':state.settings.daily_limit} 次。${state.engine.daily_limit_reached?'已达上限，排队任务将在次日继续；可调整下方每日上限。':'队列按实际用量执行。'}</div>`
   +`<div class="panel"><div class="panel-head"><h2>模型设置</h2><span class="mini-label">当前：${esc(m.active||'')}</span></div><div class="panel-body">`
   +`<div class="settings-row"><label>模型后端 <select id="provider"><option value="deepseek" ${m.provider==='deepseek'?'selected':''}>DeepSeek API（本机直连）</option><option value="codex" ${m.provider==='codex'?'selected':''}>本机 Codex 账号</option></select></label>`
   +`<label>DeepSeek 模型 <select id="deepseek_model">${(m.deepseek_models||['deepseek-flash','deepseek-v4-pro']).map(x=>`<option value="${x}" ${m.deepseek_model===x?'selected':''}>${esc(x==='deepseek-v4-pro'?'DeepSeek-V4-Pro-0813':x==='deepseek-flash'?'DeepSeek-V4.1-Flash':x)}</option>`).join('')}</select></label>`
   +`<label>单次最大输出 <input type="number" id="deepseek_max_tokens" min="256" max="64000" value="${m.deepseek_max_tokens||16000}"> tokens</label></div>`
   +`<div class="settings-row"><label class="grow">DeepSeek API 密钥 <input type="password" id="deepseek_api_key" autocomplete="off" placeholder="${m.key_configured?'已保存，留空表示不修改':'粘贴 sk- 开头的密钥'}"></label>`
   +`<button class="button compact primary" data-action="save-key">保存密钥</button>`
   +`${m.key_configured?'<button class="link-button" data-action="clear-key">清除</button>':''}`
   +`<span class="chip">${m.key_configured?'密钥已配置':'密钥未配置'}</span>`
   +`<a class="link-button" href="https://platform.deepseek.com/api_keys" target="_blank" rel="noopener noreferrer">申请／查看密钥 ↗</a></div>`
   +`<div class="muted">密钥由本机 Windows 用户加密保存在独立凭据文件中，不会下发到页面（页面只能看到“已配置/未配置”）。选择 DeepSeek 时，本机服务会把资料快照发送到 DeepSeek 服务器；选择 Codex 时由本机 Codex 账号处理。Codex：${m.codex_installed?'已检测到可用':'未检测到'}。</div>`
   +`</div></div>`
   +`<div class="panel"><div class="panel-head"><h2>额度不足时自动切换</h2><span class="mini-label">${(rt.chain||[]).map(x=>CN[x]||x).join(' → ')}</span></div><div class="panel-body">`
   +`<div class="settings-row"><label><input type="checkbox" id="auto_fallback" ${cfg.auto_fallback!==false?'checked':''}>云端后端之间自动切换</label><label><input type="checkbox" id="local_fallback" ${cfg.local_fallback!==false?'checked':''}>允许额度不足时尝试本机备用模型</label></div>`
   +`<div class="source-line">本地备用模型：<b>${lr.available?'已就绪':'未就绪'}</b> · ${esc(lr.model||'')}${lr.available?'':' · '+esc(lr.reason||'')}${lr.available?'':' <button class="button compact" data-action="start-local">启动本地模型</button>'}</div>`
   +(healths.length?`<details class="collab-item"><summary>后端冷却记录（${healths.length}）</summary>${healths.map(h=>`<div class="collab-item"><span class="chip">${esc(CN[h.provider]||h.provider)}</span><span class="muted">${esc((h.reason||'').slice(0,180))}</span></div>`).join('')}</details>`:'')
   +(attempts.length?`<details class="collab-item"><summary>最近 ${attempts.length} 次后端调用</summary>${attempts.map(a=>`<div class="collab-item"><span class="chip">${esc(CN[a.provider]||a.provider)}</span> ${esc({running:'进行中',ok:'成功',failed:'失败'}[a.status]||a.status)}<span class="muted"> ${esc((a.detail||'').slice(0,160))}</span></div>`).join('')}</details>`:'')
   +(rt.verification?.ok?`<p class="note-box">最近切换演练：${fmt(rt.verification.checked_at)} · 模拟两个云端额度不足后，真实本地生成成功（${rt.verification.seconds} 秒）。演练没有调用云端；这不代表所有复杂任务都已验证。</p>`:'')
   +`<p class="muted">切换顺序：${(rt.chain||[]).map(x=>CN[x]||x).join(' → ')}。主后端额度或密钥不可用时自动尝试下一个；每日上限控制任务启动次数；一次任务中的各后端尝试另行计量。本机备用模型只在本机运行，不联网、不发送公司资料；资料过长时会明确标注已裁剪中段，不声称完整审核。</p>`
   +`</div></div>`
   +`<div class="panel"><div class="panel-head"><h2>AI 组织 · 每日例会</h2><button class="button compact primary" data-action="meeting-now">立即召开例会</button></div><div class="panel-body">`
   +`<div class="settings-row"><label><input type="checkbox" id="staffing_enabled" ${cfg.staffing_enabled!==false?'checked':''}>部门可提出增员申请（须经你批准）</label><label><input type="checkbox" id="meeting_enabled" ${cfg.meeting_enabled!==false?'checked':''}>每日自动例会</label><label>时间 <input type="time" id="meeting_time" value="${esc(cfg.meeting_time||'09:00')}"></label><label>参会范围 <select id="meeting_scope"><option value="incremental" ${cfg.meeting_scope!=='all'?'selected':''}>只讨论新增与未结事项</option><option value="all" ${cfg.meeting_scope==='all'?'selected':''}>全部岗位汇报</option></select></label></div>`
   +`<p class="muted">默认只邀请有相关议题的岗位；无新议题时保存简短记录，不调用模型。讨论与学习使用业务预留后剩余的启动额度。</p>`
   +(org.active?`<div class="collab-item"><span class="chip">${esc({reports:'议题岗位汇报',discussion:'交叉讨论',minutes:'纪要整理'}[org.active.phase]||org.active.phase)}</span> <button class="link-button" data-task="${org.active.id}">${esc(org.active.title||'本轮例会')} ↗</button></div>`+(org.active.participants||[]).map(x=>`<div class="collab-item"><span class="muted">${esc((RN[x.role]||x.role))}</span> ${esc(x.title)} ${badge(x.status)}</div>`).join(''):'<p class="muted">当前没有进行中的例会。</p>')
   +((org.staff||[]).length?`<div class="source-line">已入职 AI 专员 ${org.staff.length} 名：${org.staff.map(x=>esc(x.name)+'（'+esc(RN[x.department]||x.department)+'）').join('、')}</div>`:'<p class="muted">尚未新增 AI 专员。部门在任务中提出增员需求后，会先出现在「待我审阅」等你批准，批准后系统自动为其排入首项内部任务。</p>')
   +((org.requests||[]).length?`<details class="collab-item"><summary>增员申请记录（${org.requests.length}）</summary>${org.requests.map(r=>`<div class="collab-item"><b>${esc(r.name)}</b> · ${esc(RN[r.department]||r.department)} <span class="chip">${esc({pending:'待你批准',approved_executed:'已批准并入职',rejected:'已退回'}[r.status]||r.status)}</span><div class="muted">${esc((r.reason||'').slice(0,180))}</div></div>`).join('')}</details>`:'')
   +((org.history||[]).length?`<details class="collab-item"><summary>例会历史（${org.history.length}）</summary>${org.history.map(x=>`<div class="collab-item"><button class="link-button" data-task="${x.id}">${esc(x.day)} · ${esc(x.phase)} · v${x.version||1}${x.minutes_stale?' · 补交后待更新':''}</button></div>`).join('')}</details>`:'')
   +`<p class="muted">每个部门最多新增 2 名 AI 专员，共用现有模型与每日调用上限，不新增付费账号。增员审批只创建内部岗位与任务，不触发任何对外动作。</p>`
   +`</div></div>`
   +`<div class="panel"><div class="panel-body"><div class="settings-row"><label><input type="checkbox" id="enabled" ${state.settings.enabled?'checked':''}>自动处理任务队列</label><label><input type="checkbox" id="watch_sources" ${state.settings.watch_sources?'checked':''}>本地资料变更后检查</label><label><input type="checkbox" id="peer_learning" ${state.settings.peer_learning!==false?'checked':''}>员工自主请教与经验提炼</label><label>每日最多启动 <input type="number" id="daily_limit" min="0" max="100000" value="${state.settings.daily_limit}"> 次（0 表示不限）</label><label>失败自动重试 <input type="number" id="auto_retry" min="0" max="3" value="${state.settings.auto_retry??1}"> 次</label><label>调用记录保留 <input type="number" id="keep_runs_days" min="0" max="365" value="${state.settings.keep_runs_days??30}"> 天</label></div>`
   +`<div class="settings-row"><label><input type="checkbox" id="briefing_enabled" ${sch.enabled?'checked':''}>每日自动生成晨报</label><label>时间 <input type="time" id="briefing_time" value="${esc(sch.time||'08:30')}"></label><span class="chip">${sch.ran_today?'今日已排':(sch.catch_up?'待补排':'今日未到点')}</span><span class="muted">下次 ${fmt(sch.next_run_at)}</span></div>`
   +`<div class="muted">${esc(state.engine.health)}。一次处理一个岗位，成果自动交接。电脑开机且系统运行时值班；暂停后不接新任务，当前任务会完成。调用按所选后端计费或计额度。任务重启计入启动上限，每次后端尝试另行记录。保留天数填 0 表示不自动清理。</div></div></div>`
   +window.OfficeOperations.employeeCards(state)
   +collaborationPanel()+maintenance()
}
function tasks(){
  const list=filteredTasks();
  return heading('任务与交付','从接单、分工到交付，每一步都留下记录。')
   +`<div class="toolbar">${[['all','全部'],['running','处理中'],['queued','排队'],['waiting_input','待资料'],['completed','已交付'],['failed','未完成']].map(([v,n])=>`<button data-filter="${v}" class="${filter===v?'active':''}">${n}</button>`).join('')}<input id="task-search" class="search-input" type="search" placeholder="搜索任务、成果或岗位" value="${esc(query)}"></div>`
   +`<div class="panel" id="task-list">${taskRows(list)}</div>`
}
function hr(){
  const sync=state.hr_sync||{};
  return heading('AI人事 · 招聘工作台','整理投递、准备面试、跟进补件。最终人事决定由你负责。')
   +`<div class="source-line"><span>Gmail · ${esc(sync.account||'尚未导入')} · ${state.candidates.length}位投递者</span><span>资料读取：${fmt(sync.checked_at)} · 本地快照</span></div>`
   +`<div class="inline-actions"><button class="button primary" data-action="hr-task">让AI人事整理候选人</button><button class="button" data-action="hr-job">补充招聘岗位要求</button></div>`
   +`<div class="note-box top-gap">${esc(sync.coverage_note||'邮箱资料尚待导入。')} 后续邮箱同步通过当前Codex任务更新到本地资料库；本机系统会发现资料变化，持续邮箱直连尚未接入。</div>`
   +`<div class="panel top-gap"><div class="table-wrap"><table><thead><tr><th>候选人</th><th>投递方向 / 工作经历</th><th>材料状态</th><th>当前跟进</th><th>操作</th></tr></thead><tbody>${state.candidates.map(c=>`<tr><td class="name-cell">${esc(c.name)}<small>${fmt(c.received_at)}</small></td><td class="candidate-role">${esc(c.direction||'意向岗位待确认')}<small>${esc(c.summary)}</small></td><td>${esc(c.material_status)}<small>候选人自述，未经背调</small></td><td><span class="chip">${esc(c.workflow.status)}</span></td><td><button class="link-button" data-candidate="${c.id}">查看档案 →</button></td></tr>`).join('')||'<tr><td colspan="5">尚无候选人记录</td></tr>'}</tbody></table></div></div>`
}
function projects(){
  return heading('项目战情室','目标、状态、负责人和下一步，集中看清楚。')
   +`<div class="project-grid">${projectRows().map(p=>`<article class="project-card"><div class="tag-row"><h2>${esc(p.name)}</h2><span class="chip">${esc(p.owner||'负责人待补')}</span></div><p>${esc(p.status||'')}</p><div class="label">最新已登记进展</div><p>${esc(p.latest_progress||'待补')}</p><div class="label">下一步</div><p>${esc(p.next_action||'待补')}</p><div class="metadata"><span>业务更新 ${fmt(p.last_business_update_at)}</span></div><button class="button compact" data-project="${esc(p.id)}">交给团队推进 ↗</button></article>`).join('')||'<div class="empty">工作台尚未登记项目。</div>'}</div>`
   +`<div class="note-box top-gap">系统只呈现已登记证据，按记录日期显示进展。客户名称、历史送样计划和旧稿节点不代表已取得订单、量产供货或对外背书。</div>`
}
function ask(){
  const qs=suggestQuestions();
  return heading('问公司','先查已登记的业务资料，再给出有来源的答案。',false)
   +`<form class="composer" id="ask-form"><textarea name="question" required maxlength="8000" placeholder="例如：明天接待来访代理商，还有什么资料没准备好？"></textarea><div class="composer-actions"><span class="muted">由AI幕僚长处理 · 结果保留在任务与交付中</span><button class="button primary" type="submit">提问 ↗</button></div></form>`
   +(qs.length?`<div class="suggestions">${qs.map(q=>`<button data-question="${esc(q)}">${esc(q)}</button>`).join('')}</div>`:'')
   +`<div class="panel"><div class="panel-head"><h2>最近的幕僚长交付</h2></div>${taskRows(state.tasks.filter(t=>t.role==='chief'&&t.result).slice(0,6))}</div>`
}
function legacyApprovals(){
  const KIND={internal:'内部文档',external_message:'对外沟通',quote:'报价',hiring:'用人',contract:'合同',ai_staffing:'AI增员',outbound:'对外发送',payment:'付款'};
  const SAFE=['internal'];
  const isExternal=k=>!SAFE.includes(k);
  const pend=state.approvals.filter(a=>a.status==='pending');
  const done=state.approvals.filter(a=>a.status!=='pending');
  const groups={};pend.forEach(a=>{const k=a.kind||'internal';(groups[k]=groups[k]||[]).push(a)});
  const ks=Object.keys(groups).sort((a,b)=>((isExternal(a)?1:0)-(isExternal(b)?1:0))||groups[b].length-groups[a].length);
  const card=a=>`<article class="approval-card"><div class="tag-row"><h2>${esc(a.title)}</h2><span class="chip">${esc({pending:'待审阅',approved_pending_manual_execution:'已同意 · 待人工执行',rejected:'已退回',superseded:'任务已重做'}[a.status]||a.status)}</span>${a.kind&&a.kind!=='internal'?`<span class="chip">${esc(KIND[a.kind]||a.kind)}</span>`:''}</div><p class="report">${esc(a.detail)}</p><div class="muted">${fmt(a.created_at)} · <button class="link-button" data-task="${a.task_id}">查看任务依据</button></div>${a.status==='pending'?`<div class="approval-actions"><button class="button primary" data-approval="${a.id}" data-decision="approve">同意方案</button><button class="button" data-approval="${a.id}" data-decision="reject">退回</button></div>`:''}</article>`;
  const exTotal=ks.filter(isExternal).reduce((n,k)=>n+groups[k].length,0);
  const inTotal=pend.length-exTotal;
  const bar=pend.length>1?`<div class="panel"><div class="panel-head"><h2>批量处理</h2><span class="mini-label">待审 ${pend.length} 条 · 内部 ${inTotal} · 对外 ${exTotal}</span></div><div class="panel-body">`
   +ks.map(k=>`<div class="settings-row"><span class="chip">${esc(KIND[k]||k)} · ${groups[k].length} 条</span>`
     +(k==='ai_staffing'?'':`<button class="button compact" data-batch="${esc(k)}" data-batch-decision="approve" ${isExternal(k)?'data-batch-external="1"':''}>全部同意</button>`)
     +`<button class="button compact" data-batch="${esc(k)}" data-batch-decision="reject" ${isExternal(k)?'data-batch-external="1"':''}>全部退回</button></div>`).join('')
   +`<p class="muted">批量同意只写入「已获同意，待人工执行」的记录，<b>不会自动发送消息、报价、寄样或录用</b>。内部文档可整体处理；对外类（对外沟通/报价/用人）点击后会再确认一次，也可逐条处理。AI增员可批量退回，但<b>只能逐条批准</b>——批准会真的新增一名 AI 专员。</p>`
   +`</div></div>`:'';
  return heading('需要你审阅的方案','查看具体内容后再作决定；同意方案会留下记录，对外执行仍由人工完成。',false)
   +bar
   +(pend.map(card).join('')||'<div class="panel empty">目前没有待审方案。AI提交具体内容后会出现在这里。</div>')
   +(done.length?`<details class="collab-item top-gap"><summary>已处理记录（${done.length} 条）</summary>${done.slice(0,80).map(card).join('')}</details>`:'');
}
function approvals(){if(window.OfficeBoss?.mode==='boss')return window.OfficeBoss.decisions(state);return window.OfficeGovernance.decisions(state)+`<details class="panel"><summary class="panel-body">原始列表、批量操作与历史记录</summary><div class="panel-body">${legacyApprovals()}</div></details>`}
function render(){
  if(!state?.roles)return;
  if(state.session_user&&state.session_user.role!=='admin'){window.OfficeWorkspace?.clearShell();$('#content').innerHTML=window.OfficeAccess.workspace(state);return;}
  window.OfficeBoss?.navigation(state,view);
  window.OfficeWorkspace?.shell(state,view);
  $('#page-name').textContent=names[view];
  document.querySelectorAll('#nav button').forEach(b=>b.classList.toggle('active',b.dataset.view===view));
  $('#content').innerHTML=({today:()=>window.OfficeWorkspace?window.OfficeWorkspace.today(state):(window.OfficeBoss?.mode==='boss'?window.OfficeBoss.today(state):today()),delegate:()=>window.OfficeBoss.delegate(state),progress:()=>window.OfficeBoss.progress(state),results:()=>window.OfficeBoss.results(state),people:()=>window.OfficeBoss.people(state),learning:()=>window.OfficeBoss.learning(state),onboarding:()=>window.OfficeBoss.onboarding(state),operations,team,tasks,hr,projects,ask,approvals,library,company:()=>window.OfficePilot.render(state),business:()=>window.OfficeGovernance.business(state),quality:()=>window.OfficeGovernance.controls(state)}[view]||today)();
  mountOffice3D();
  if(view==='today')officeRenderKey=officeSignature(state)
}
function navigate(v){if(!(v in names))return;view=v;location.hash=v;render();window.scrollTo?.({top:0,behavior:'instant'})}
function openTask(r='chief',title='',instruction='',mode='work'){
  $('#role-select').innerHTML=state.roles.map(x=>`<option value="${x.id}">${x.name}</option>`).join('');
  if($('#detail-dialog').open)$('#detail-dialog').close();
  const f=$('#task-form');
  f.elements.role.value=r;f.elements.mode.value=mode;f.elements.title.value=title;f.elements.instruction.value=instruction;
  $('#task-dialog').showModal()
}
/* 详情弹窗跟随任务状态刷新。
   原写法是 `!$('#retry-form')` 才重绘，本意是别覆盖用户正在输入的内容，
   但重试/归档成功后旧表单仍留在 DOM 里，导致弹窗永远不再重绘，看起来“点了没反应”。
   现在改为：状态变了就重绘（并把已输入内容放回去），状态没变才按“是否在输入”决定。 */
let lastDetailStatus=null;
function syncDetailDialog(){
  if(!selectedTask)return;
  const dlg=$('#detail-dialog');
  if(!dlg||!dlg.open)return;
  const cur=state.tasks.find(x=>x.id===selectedTask);
  if(!cur){lastDetailStatus=null;return}
  const ta=document.querySelector('#retry-form textarea');
  const typed=ta?ta.value:'';
  if(cur.status!==lastDetailStatus){
    showTask(selectedTask,false);
    const back=document.querySelector('#retry-form textarea');
    if(back&&typed)back.value=typed;
    return
  }
  if(!$('#retry-form')&&!document.activeElement?.matches('input,textarea,select'))showTask(selectedTask,false)
}
function showTask(id,open=true){
  const t=state.tasks.find(t=>t.id===id);if(!t){api('/api/task?id='+encodeURIComponent(id)).then(row=>{state.tasks.push(row);showTask(id,open)}).catch(err=>toast(err.message));return;}
  $('#detail-dialog').classList.remove('boss-drawer');selectedTask=id;lastDetailStatus=t.status;$('#detail-title').textContent=t.title;
  const r=t.result;const children=state.tasks.filter(x=>x.parent_id===id);
  $('#detail-body').innerHTML=`<div class="detail-meta">${badge(t.status)}<span>${role(t.role).name}</span><span>${fmt(t.created_at)}</span><span>执行 ${t.attempts} 次</span></div><div class="detail-section"><h3>任务要求</h3><div class="report">${esc(t.instruction)}</div></div>${r?.summary?`<div class="result-summary">${esc(r.summary)}</div>`:''}${r?.report?`<div class="detail-section"><h3>工作成果</h3><div class="report">${esc(r.report)}</div><a class="button compact" href="/api/deliverable?id=${t.id}" target="_blank" rel="noopener">打开完整成果</a></div>`:''}${r?.missing_inputs?.length?`<div class="detail-section"><h3>需要补充</h3><ul>${r.missing_inputs.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`:''}${r?.evidence?.length?`<div class="detail-section"><h3>依据</h3><ul>${r.evidence.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`:''}${children.length?`<div class="detail-section"><h3>岗位分工与交接</h3>${taskRows(children)}</div>`:''}${t.error?`<div class="note-box danger-text">${esc(t.error)}</div>`:''}${['waiting_input','needs_review','failed','cancelled'].includes(t.status)?`<form id="retry-form" data-id="${t.id}" class="top-gap"><label>补充信息后继续<textarea name="context" rows="3" maxlength="8000" placeholder="补充缺失资料，或说明如何修改"></textarea></label><button class="button primary" type="submit">继续处理</button></form>`:''}${['queued','running','delegated','consulting','learning'].includes(t.status)?`<button class="button top-gap" data-cancel="${t.id}">停止本次任务</button>`:''}${['waiting_input','needs_review','failed'].includes(t.status)?`<button class="button top-gap" data-cancel="${t.id}">归档这个任务</button>`:''}`;
  $('#detail-body').innerHTML+=window.OfficeGovernance.quality(t,state);
  if(open&&!$('#detail-dialog').open)$('#detail-dialog').showModal()
}
function showCandidate(id){
  selectedTask=null;const c=state.candidates.find(x=>x.id===id);if(!c)return;
  $('#detail-title').textContent=c.name+' · 候选人档案';
  $('#detail-body').innerHTML=`<div class="detail-meta"><span>${esc(c.direction)}</span><span>投递 ${fmt(c.received_at)}</span></div><div class="report">${esc(c.summary)}</div><h3>岗位相关经历</h3><ul>${(c.experience||[]).map(x=>`<li>${esc(x)}</li>`).join('')}</ul><div class="note-box">${esc(c.material_status)}。简历中的经历与业绩均为候选人自述，需面试核实；不据此作自动录用或淘汰。</div><div class="detail-section"><h3>待补与面试核实</h3><ul>${(c.missing||[]).map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div><div class="inline-actions">${(c.sources||[]).filter(x=>x.url&&/^https:\/\/mail\.google\.com\//.test(x.url)).map(x=>`<a class="button compact" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">查看原邮件</a>`).join('')}<button class="button compact" data-interview="${c.id}">让AI准备面试提纲</button></div><form id="candidate-form" data-id="${c.id}"><label>人工跟进状态<select name="status">${['待沟通','待补材料','待安排面试','面试进行中','已结束跟进'].map(x=>`<option ${c.workflow.status===x?'selected':''}>${x}</option>`).join('')}</select></label><label>跟进备注<textarea name="note" rows="3" maxlength="5000">${esc(c.workflow.note||'')}</textarea></label><button class="button primary" type="submit">保存跟进记录</button></form>`;
  $('#detail-dialog').showModal()
}
/* 运行记录：调用日志、源文件健康、失败任务与接口错误。只读。 */
async function showLogs(){
  selectedTask=null;$('#detail-title').textContent='运行记录';
  $('#detail-body').innerHTML='<p class="loading">正在读取运行记录…</p>';
  if(!$('#detail-dialog').open)$('#detail-dialog').showModal();
  try{
    const j=await api('/api/logs');
    const health=j.source_health||[];
    const runs=j.runs||[];
    $('#detail-body').innerHTML=`<div class="detail-meta"><span>工作目录 ${mb(j.data_bytes)}</span><span>调用记录 ${mb(j.runs_bytes)}</span><span>模型：${esc((j.model||{}).active||'')}</span></div>`
     +((j.model||{}).provider==='deepseek'&&!(j.model||{}).key_configured?'<div class="note-box danger-text">当前后端为 DeepSeek，但尚未配置 API 密钥，任务会直接失败。</div>':'')
     +(j.engine.last_error?`<div class="note-box danger-text">最近一次错误：${esc(j.engine.last_error)}</div>`:'')
     +`<div class="detail-section"><h3>源文件状态</h3><ul>${health.map(x=>`<li>${esc(x.label)} · ${esc(x.path)} · ${x.ok?'可读':'<b>异常</b>：'+esc(x.error||'')}（${fmt(x.modified_at)}）</li>`).join('')}</ul></div>`
     +`<div class="detail-section"><h3>未完成任务</h3>${(j.failed_tasks||[]).length?`<ul>${j.failed_tasks.map(t=>`<li>${esc(t.title)} · ${fmt(t.updated_at)}<br><span class="muted">${esc(t.error||'')}</span></li>`).join('')}</ul>`:'<p class="muted">没有未完成任务。</p>'}</div>`
     +`<div class="detail-section"><h3>最近调用</h3>${runs.length?`<ul>${runs.slice(0,12).map(r=>{const tail=(r.attempts.map(a=>a.stderr_tail).filter(Boolean).pop()||'').slice(-300);return `<li>${esc(r.task_id)} · ${fmt(r.modified_at)} · 尝试 ${r.attempts.length} 次${tail?`<br><span class="muted">${esc(tail)}</span>`:''}</li>`}).join('')}</ul>`:'<p class="muted">尚无调用记录。</p>'}</div>`
     +`<div class="detail-section"><h3>最近事件</h3><ul>${(j.events||[]).slice(0,30).map(e=>`<li>${fmt(e.created_at)} · ${esc(e.kind)} · ${esc(e.message||'')}</li>`).join('')}</ul></div>`
     +(j.errors_tail?`<div class="detail-section"><h3>接口错误日志</h3><div class="report">${esc(j.errors_tail)}</div></div>`:'');
  }catch(e){$('#detail-body').innerHTML=`<div class="note-box danger-text">${esc(e.message)}</div>`}
}
async function submitTask(title,instruction,r='chief',mode='work'){
  const x=await api('/api/tasks',{title,instruction,role:r,mode});
  await refresh(false);
  if($('#task-dialog').open)$('#task-dialog').close();
  navigate('tasks');
  toast('已进入真实任务队列');
  showTask(x.id);
  return x
}
/* 接待任务说明按已登记会议现场生成，不写死日期与接待人。 */
function visitPlan(meetingId){
  const m=(state.meetings||[]).find(x=>x.id===meetingId)||meetingFocus()?.meeting;
  if(!m){toast('当前没有已登记的会议或接待');return}
  const future=new Date(m.scheduled_start_at)>new Date();
  const when=fmt(m.scheduled_start_at);
  const owner=m.reception_owner||m.reception_owner_title||'负责人待确认';
  const place=m.location_user_text||m.location_address||'地点待确认';
  const instruction='已登记接待/会议：'+(m.title||'未命名')+'；时间 '+when+'（'+(future?'尚未发生，按会前准备处理':'已过预约时间，按会后待补处理')+'）；接待负责人 '+owner+'；地点 '+place+'。'
   +'请招商和产品整理接待信息采集清单、需要准备的产品资料与待办，最后汇总；按当前日期区分会前准备与会后待补，不能声称接待已完成，不对外发送。';
  return openTask('chief',(m.title||'接待')+'协作',instruction,'plan')
}

/* 密钥只在本机保存，保存后清空输入框，页面上再也读不到明文。 */
async function saveKey(clear=false){
  const box=$('#deepseek_api_key');
  const value=clear?'':String(box?.value||'').trim();
  if(!clear&&!value){toast('请先粘贴 DeepSeek API 密钥');return}
  try{
    await api('/api/settings',{deepseek_api_key:value});
    if(box)box.value='';
    await refresh();
    toast(clear?'密钥已清除':'密钥已保存到本机数据库')
  }catch(e){toast(e.message)}
}
/* 连通性自检：走一遍真实的模型调用，用来确认后端与密钥可用。 */
function testModel(){
  const m=state.model||{};
  if(m.provider==='deepseek'&&!m.key_configured){toast('请先保存 DeepSeek API 密钥');return}
  if(m.provider==='codex'&&!m.codex_installed){toast('未检测到本机 Codex，请先安装并登录');return}
  return submitTask('模型连通性自检','这是一次连通性自检。直接用一句话回答：当前使用的模型后端与模型名称是什么？不要读取业务资料，不要提出待审事项。','chief','work')
}
document.addEventListener('click',async e=>{
  const b=e.target.closest('button,[data-task],a[data-view]');if(!b)return;
  try{
    if(await bossClick(b))return;
    if(b.dataset.accessMode){await api('/api/access/config',{action:'set_mode',enabled:b.dataset.accessMode==='true'});await refresh();return toast('本机账号模式已更新');}
    if(b.dataset.accessRevoke){await api('/api/access/config',{action:'revoke_sessions',id:b.dataset.accessRevoke});await refresh();return toast('会话已撤销');}
    if(b.dataset.action==='access-logout'){await api('/api/access/logout',{});await refresh();return;}
    if(false){}
    if(b.dataset.triage){await api('/api/governance/triage',{id:b.dataset.triage,content_hash:b.dataset.triageHash,action:b.dataset.triageAction});await refresh();return toast('审阅顺序已更新，原方案保留');}
    if(b.dataset.approveAssign){
      selectedTask=null;
      const a=state.approvals.find(x=>x.id===b.dataset.approveAssign);if(!a)return;
      openOperationDialog('from-approval',a.id);
      const f=document.querySelector('#operation-create-form');if(f){f.dataset.approveHash=b.dataset.approveHash;f.querySelector('button[type=submit]').textContent='确认此方案并交办内部任务';}
      return;
    }
    if(b.dataset.recordEdit){selectedTask=null;const r=state.governance.records.find(x=>x.id===b.dataset.recordEdit);if(!r)return;$('#detail-title').textContent=r.title;$('#detail-body').innerHTML=window.OfficeGovernance.recordForm(r);$('#detail-dialog').showModal();return;}

    if(b.dataset.officeRole){chooseOfficeEmployee(b.dataset.officeRole);return;}
    if(b.dataset.view)return navigate(b.dataset.view);
    if(b.dataset.close){$('#'+b.dataset.close).close();selectedTask=null;return}
    if(b.dataset.opFromApproval)return openOperationDialog('from-approval',b.dataset.opFromApproval);
    if(b.dataset.opEdit)return openOperationDialog('edit',b.dataset.opEdit);
    if(b.dataset.opReview){
      if(b.dataset.opReview==='rework')return openOperationDialog('rework',b.dataset.opId,b.dataset.opHash);
      b.disabled=true;if($('#detail-dialog').open)$('#detail-dialog').close();await api('/api/operations/review',{id:b.dataset.opId,action:'accept',expected_result_hash:b.dataset.opHash});await refresh();return toast('已验收当前版本，记录已保留');
    }
    if(b.dataset.task)return showTask(b.dataset.task);
    if(b.dataset.filter){filter=b.dataset.filter;return render()}
    if(b.dataset.assign)return openTask(b.dataset.assign);
    if(b.dataset.candidate)return showCandidate(b.dataset.candidate);
    if(b.dataset.question){$('#ask-form').elements.question.value=b.dataset.question;return}
    if(b.dataset.project){const p=state.projects.find(x=>x.id===b.dataset.project);if(!p)return;return openTask('chief',p.name+'推进准备','围绕'+p.name+'，依据已登记资料，整理当前事实、下一步与需要补充的资料，交付可使用的内部工作材料。','plan')}
    if(b.dataset.interview){const c=state.candidates.find(x=>x.id===b.dataset.interview);$('#detail-dialog').close();return openTask('hr',c.name+'面试提纲','根据候选人'+c.name+'的工作相关经历准备面试提纲。岗位要求未确认，先核实经历与案例，不自动作录用或淘汰结论。')}
    if(b.dataset.approval){b.disabled=true;if($('#detail-dialog').open)$('#detail-dialog').close();await api('/api/approval',{id:b.dataset.approval,decision:b.dataset.decision});await refresh();return toast('决定已记录，未执行对外操作')}
    if(b.dataset.batch){
      const kind=b.dataset.batch,external=b.dataset.batchExternal==='1',decision=b.dataset.batchDecision;
      const label=(KINDLABEL[kind]||kind);
      if(external&&!confirm('「'+label+'」属于对外/用人/报价类方案。批量'+(decision==='approve'?'同意':'退回')+'会一次处理该类型下全部待审条目，同意等同于你已看过并认可其内容。确定继续？'))return;
      if(!external&&decision==='approve'&&!confirm('将把「'+label+'」类型下全部待审方案一次性标记为已同意（仅记录，不会自动对外执行）。确定继续？'))return;
      b.disabled=true;
      const r=await api('/api/approvals-batch',{kind,decision,confirm_external:external});
      await refresh();
      return toast('已处理 '+r.processed+' 条'+(r.staff_created?('，新增 AI 专员 '+r.staff_created+' 名'):'')+(r.skipped?('，'+r.skipped+' 条跳过'):''));
    }
    if(b.dataset.lesson){b.disabled=true;await api('/api/lesson',{id:b.dataset.lesson,action:b.dataset.lessonAction,expected_hash:b.dataset.lessonHash});await refresh();return toast(b.dataset.lessonAction==='approve'?'经验已确认，将供该岗位后续参考':'经验已停用')}
    if(b.dataset.idea){b.disabled=true;await api('/api/company-idea',{id:b.dataset.idea,action:b.dataset.ideaAction});await refresh();return toast('提案处理已记录')}
    if(b.dataset.cancel){const cid=b.dataset.cancel;await api('/api/task-action',{id:cid,action:'cancel'});await refresh(true);showTask(cid,false);return toast('已归档该任务，不再跟进')}
    switch(b.dataset.action){
      case'connector-sync':b.disabled=true;await api('/api/connectors/sync',{});await refresh();return toast('同步已启动，请查看最后成功时间与覆盖范围');
      case'preview-meeting':officePreview=!officePreview;return render();
      case'lesson-review':b.disabled=true;await api('/api/lesson-review',{});await refresh();return toast('经验筛查清单已更新，原始经验状态未改变');
      case'knowledge-collect':b.disabled=true;await api('/api/knowledge-collect',{});await refresh();return toast('公开资料检索已开始，结果和读取范围会出现在知识库');
      case'new-task':return window.OfficeBoss?.mode==='boss'?navigate('delegate'):openTask('chief','','','plan');
      case'study-full':b.disabled=true;await api('/api/study-cycle',{full:true});await refresh();return toast('全员学习研讨已进入队列');
      case'visit-plan':return visitPlan(b.dataset.meeting);
      case'save-key':return saveKey();
      case'clear-key':return saveKey(true);
      case'test-model':return testModel();
      case'meeting-now':b.disabled=true;await api('/api/meeting',{});await refresh();return toast('例会已登记；按议题安排汇报与讨论，无新议题时保存简短记录');
      case'start-local':b.disabled=true;await api('/api/local-model',{});toast('正在启动本机备用模型，约需半分钟，稍后刷新查看');return;
      case'show-logs':return showLogs();
      case'hr-task':return openTask('hr','整理邮箱候选人与面试准备','整理当前已导入的投递者：按工作相关方向列出经历、资料缺口和面试核实问题。没有正式岗位要求，不排名或作录用/淘汰结论。');
      case'hr-job':return openTask('hr','梳理招聘岗位需求','请协助我整理招聘岗位要求。我的补充如下：\n岗位：\n工作地点：\n预算与人数：\n核心职责：');
    }
    if(b.id==='refresh'){await refresh();toast('已刷新本地工作记录')}
  }catch(err){toast(err.message);b.disabled=false}
});
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('[data-task]'))showTask(e.target.dataset.task)});
document.addEventListener('input',e=>{
  if(e.target.id!=='task-search')return;
  query=e.target.value;
  const box=$('#task-list');
  if(box)box.innerHTML=taskRows(filteredTasks())
});
document.addEventListener('change',async e=>{
  const ids=['knowledge_enabled','knowledge_time','knowledge_auto_study','library_enabled','innovation_enabled','innovation_time','peer_learning','enabled','watch_sources','daily_limit','auto_retry','keep_runs_days','briefing_enabled','briefing_time','provider','deepseek_model','deepseek_max_tokens','auto_fallback','local_fallback','staffing_enabled','meeting_enabled','meeting_time','meeting_scope'];
  if(!ids.includes(e.target.id))return;
  const t=e.target;
  const v=t.type==='checkbox'?t.checked:(t.type==='number'?Number(t.value):t.value);
  try{
    await api('/api/settings',{[t.id]:v});
    await refresh();toast('设置已保存')
  }catch(err){toast(err.message);await refresh()}
});
document.addEventListener('submit',async e=>{
  e.preventDefault();const f=e.target;const b=f.querySelector('button[type=submit]');if(b)b.disabled=true;
  try{
    const data=Object.fromEntries(new FormData(f));
    if(f.id==='access-login-form'){await api('/api/access/login',data);f.elements.password.value='';await refresh();return;}
    if(f.id==='access-user-form'){await api('/api/access/config',{action:'create_user',...data});f.elements.password.value='';await refresh();return toast('账号已创建');}
    if(await bossSubmit(f,data))return;
    if(f.id==='access-task-form'){await api('/api/tasks',{...data,mode:'work'});await refresh();return toast('本人公开输入任务已排队');}
    if(f.id==='governance-calendar-form'){const file=f.querySelector('input[type=file]').files[0];if(!file||file.size>40000)throw new Error('请选择40KB以内的ICS快照；较大日历请按时间范围导出');await api('/api/connectors/calendar',{text:await file.text(),filename:file.name,roles:['chief','project']});await refresh();return toast('日历快照已导入，请核对读取范围');}
    if(f.id==='governance-record-form'){
      const {title,kind,status,...payload}=data;const body={title,kind,status,payload};
      if(f.dataset.recordId){body.id=f.dataset.recordId;body.expected_version=Number(f.dataset.version);}
      await api('/api/governance/record',body);if($('#detail-dialog').open)$('#detail-dialog').close();await refresh();toast('新版本已保存，保留历史和证据状态');return;
    }
    if(f.id==='governance-policy-form'){
      const prior=state.settings.model_policy||{},priorSources=state.settings.source_model_policies||{};
      const model_policy={...prior,allowed_providers:['codex','deepseek','local'].filter(p=>data['provider_'+p]==='on'),require_full_context:data.require_full_context==='on'};
      const source_model_policies={};for(const key of ['hr','finance','library','connectors','business_records'])source_model_policies[key]={...(priorSources[key]||{}),local_only:data['local_'+key]==='on'};
      await api('/api/governance/policy',{model_policy,source_model_policies,business_reserved_calls:Number(data.business_reserved_calls)});await refresh();toast('后续调用的模型与资料策略已保存');return;
    }
    if(f.id==='governance-connector-form'){const payload={...data,enabled:data.enabled==='on',max_messages:Number(data.max_messages),lookback_days:Number(data.lookback_days),roles:data.roles.split(',').map(x=>x.trim()).filter(Boolean)};if(!payload.password)delete payload.password;await api('/api/connectors/config',payload);f.elements.password.value='';await refresh();toast('只读连接已保存，请执行同步核验');return;}
    if(f.id==='governance-topics-form'){const topics=data.topics.split('\n').map(x=>x.trim()).filter(Boolean).map((line,i)=>{const [name,query,news,terms,roles]=line.split('|').map(x=>x.trim());return{id:'topic_'+(i+1),name,query,news,terms:(terms||'').split(',').map(x=>x.trim()),roles:(roles||'product,research').split(',').map(x=>x.trim())}});await api('/api/knowledge/topics',{topics,public_queries_confirmed:data.confirm==='on'});await refresh();toast('公开研究方向已保存');return;}
    if(f.id.startsWith('pilot-')){await window.OfficePilot.submit(f,data,api,state);await refresh();toast('已保存');return}
    if(f.id==='operation-create-form'){
      if(data.due_at)data.due_at+=':00+08:00';
      if(f.dataset.approvalId)data.approval_id=f.dataset.approvalId;
      if(f.dataset.approveHash)data.content_hash=f.dataset.approveHash;
      await api(f.dataset.approveHash?'/api/governance/assign':f.dataset.approvalId?'/api/operations/from-approval':'/api/operations',data);
      f.reset();$('#detail-dialog').close();await refresh();toast('已交办，员工按优先级处理，交付后进入待验收');
    }
    else if(f.id==='operation-rework-form'){await api('/api/operations/review',{id:f.dataset.id,action:'rework',note:data.note,expected_result_hash:f.dataset.expectedHash});$('#detail-dialog').close();await refresh();toast('修改要求已保存，任务重新排队')}
    else if(f.id==='operation-edit-form'){if(data.due_at)data.due_at+=':00+08:00';await api('/api/operations/update',{id:f.dataset.id,...data});$('#detail-dialog').close();await refresh();toast('执行安排已更新')}
    else if(f.id==='task-form'){await submitTask(data.title,data.instruction,data.role,data.mode);$('#task-dialog').close()}
    else if(f.id==='ask-form')await submitTask(data.question.slice(0,80),data.question);
    else if(f.id==='note-form'){await api('/api/notes',data);f.reset();await refresh();toast('信息已保存，幕僚长已接单')}
    else if(f.id==='library-search-form'){const found=await api('/api/library-search?q='+encodeURIComponent(data.query));librarySearchResults=found.results;$('#library-results').innerHTML=renderLibraryResults()}
    else if(f.id==='knowledge-search-form'){const found=await api('/api/knowledge-search?q='+encodeURIComponent(data.query||''));knowledgeSearchResults=found.results;$('#knowledge-results').innerHTML=renderKnowledgeResults()}
    else if(f.id==='retry-form'){await api('/api/task-action',{id:f.dataset.id,action:'retry',context:data.context});await refresh(true);showTask(f.dataset.id,false);toast('已重新进入处理队列：任务状态变为「排队中」，AI 处理完后这里会自动更新')}
    else if(f.id==='candidate-form'){await api('/api/candidate',{id:f.dataset.id,...data});await refresh(false);toast('跟进记录已保存')}
  }catch(err){toast(err.message)}finally{if(b)b.disabled=false}
});
window.addEventListener('hashchange',()=>{const v=location.hash.slice(1);if(v in names){view=v;render()}});

view=location.hash.slice(1) in names?location.hash.slice(1):'today';
refresh();
setInterval(()=>{
  const typing=document.activeElement?.matches('input,textarea,select');
  const draft=[...document.querySelectorAll('#content textarea')].some(e=>e.value.trim());
  refresh(!typing&&!draft&&!document.querySelector('dialog[open]')&&!document.querySelector('details[open]'))
},5000);

if(document.modelContext?.registerTool){
  const controller=new AbortController();
  for(const tool of [
    {name:'read_office_tasks',description:'读取本机AI团队实际任务状态及交付摘要。',inputSchema:{type:'object',properties:{},additionalProperties:false},annotations:{readOnlyHint:true},execute:async()=>{await refresh(false);return state.tasks.map(t=>({id:t.id,title:t.title,role:t.role,status:t.status,summary:t.result?.summary||null}))}},
    {name:'create_internal_ai_task',description:'向本机AI团队创建一个内部分析任务，不发送外部消息。',inputSchema:{type:'object',properties:{title:{type:'string'},instruction:{type:'string'},role:{type:'string'}},required:['title','instruction'],additionalProperties:false},annotations:{readOnlyHint:false},execute:async input=>{if(typeof input?.title!=='string'||typeof input?.instruction!=='string')throw new Error('任务标题和要求必须为文字');return submitTask(input.title,input.instruction,input.role||'chief')}}
  ]){
    try{Promise.resolve(document.modelContext.registerTool(tool,{signal:controller.signal})).catch(()=>{})}catch{}
  }
  window.addEventListener('pagehide',()=>controller.abort(),{once:true})
}

document.addEventListener('toggle',e=>{if(e.target.id==='office-fold'){officeFoldOpen=e.target.open;mountOffice3D();}},true);

function bossDialog(title,html){selectedTask=null;$('#detail-dialog').classList.add('boss-drawer');$('#detail-title').textContent=title;$('#detail-body').innerHTML=html;if(!$('#detail-dialog').open)$('#detail-dialog').showModal();}
async function bossClick(b){
 if(window.OfficeWorkspace?.click(b)){render();return true;}
 if(!window.OfficeBoss)return false;
 if(b.dataset.bossLearningPage!==undefined){window.OfficeBoss.setLearningPage(Number(b.dataset.bossLearningPage));render();window.scrollTo?.({top:0});return true}
 if(b.dataset.bossPage!==undefined){window.OfficeBoss.setDecisionPage(Number(b.dataset.bossPage));render();window.scrollTo?.({top:0});return true}
 if(b.dataset.bossMode){window.OfficeBoss.prefs({mode:b.dataset.bossMode});render();return true}
 if(b.dataset.bossTheme){window.OfficeBoss.prefs({theme:b.dataset.bossTheme});render();return true}
 if(b.dataset.bossDecision){const g=state.governance.decisions.groups.find(x=>x.id===b.dataset.bossDecision);if(g)bossDialog('审阅具体方案',window.OfficeBoss.decisionDetail(g,state));return true}
 if(b.dataset.bossResult){let t=state.tasks.find(x=>x.id===b.dataset.bossResult);if(!t){t=await api('/api/task?id='+encodeURIComponent(b.dataset.bossResult));state.tasks.push(t);}bossDialog(t.title,window.OfficeBoss.resultDetail(t,state));return true}
 if(b.dataset.bossPerson){const r=role(b.dataset.bossPerson);bossDialog(r.name,window.OfficeBoss.personDetail(r.id,state));return true}
 if(b.dataset.bossTemplate!==undefined){navigate('delegate');const t=window.OfficeBoss.templates[Number(b.dataset.bossTemplate)];$('#boss-delegate-form').elements.instruction.value=t.text;$('#boss-delegate-form').elements.deliverable.value=t.output;return true}
 if(b.dataset.bossFill!==undefined){const t=window.OfficeBoss.templates[Number(b.dataset.bossFill)];$('#boss-delegate-form').elements.instruction.value=t.text;$('#boss-delegate-form').elements.deliverable.value=t.output;return true}
 if(b.dataset.bossCurate){b.disabled=true;await submitTask('本轮学习建议筛选','整理当前学习研讨的岗位交付和交叉评议，优先核对重复建议、来源变化、不同意见和真实业务需求。最多保留3项值得内部验证的建议，说明理由、负责人和交付。不再次生成与现有待审项相同的审批请求，不自动确认经验。','chief','work');return true}
 return false;
}
async function bossSubmit(f,data){
 if(window.OfficeWorkspace?.submit(f)){render();return true;}
 if(f.id==='boss-results-filter'){window.OfficeBoss.setResultFilter(data.query,data.filter);render();return true}
 if(f.id==='boss-delegate-form'){const d=window.OfficeBoss.draft(data);$('#boss-task-preview').innerHTML=window.OfficeBoss.preview(d,state);$('#boss-task-preview').scrollIntoView({block:'start',behavior:'smooth'});return true}
 if(f.id==='boss-confirm-task'){if(data.due_at)data.due_at+=':00+08:00';await api('/api/operations',data);await refresh(false);navigate('progress');toast('已交办内部任务，成果提交后可验收');return true}
 if(f.id==='boss-defer-form'){if(!window.OfficeBoss.supported(state))throw new Error('请先重启办公室服务');await api('/api/governance/triage',{id:f.dataset.group,content_hash:f.dataset.hash,action:'defer',resume_at:data.resume_at+':00+08:00',note:data.note});$('#detail-dialog').close();await refresh();toast('已暂缓，到期恢复关注；原方案保留');return true}
 return false;
}
