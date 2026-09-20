/* Execution-center views. Render only; app.js owns events and every mutation. */
(function (global) {
  'use strict';

  const LABELS = {
    queued: '待推进', running: '处理中', waiting_input: '等资料',
    awaiting_review: '待验收', accepted: '已验收', failed: '需处理', cancelled: '已取消'
  };
  const PRIORITIES = {low: '低', normal: '普通', high: '高'};
  const BADGES = {awaiting_review: 'needs_review', accepted: 'completed'};
  const escape = value => String(value == null ? '' : value).replace(/[&<>"']/g,
    character => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[character]));
  const number = value => Number.isFinite(Number(value)) ? Math.max(0, Math.trunc(Number(value))) : 0;
  const rows = value => Array.isArray(value) ? value : [];

  function date(value) {
    if (!value) return '未设期限';
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return '期限待核对';
    return new Intl.DateTimeFormat('zh-CN', {
      timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hour12: false
    }).format(parsed);
  }

  function statusTag(status) {
    const known = Object.prototype.hasOwnProperty.call(LABELS, status) ? status : 'waiting_input';
    return `<span class="badge ${BADGES[known] || known}">${LABELS[known]}</span>`;
  }

  function taskButton(taskId, label) {
    return taskId ? `<button type="button" class="link-button" data-task="${escape(taskId)}">${escape(label)} ↗</button>` : '';
  }

  function card(item) {
    const priority = Object.prototype.hasOwnProperty.call(PRIORITIES, item.priority) ? item.priority : 'normal';
    const editable = !['accepted', 'cancelled'].includes(item.status);
    const lastReview = rows(item.reviews)[0];
    return `<article class="op-card op-card-${Object.prototype.hasOwnProperty.call(LABELS, item.status) ? item.status : 'waiting_input'}">
      <div class="op-card-top"><span class="op-priority op-priority-${priority}">${PRIORITIES[priority]}优先级</span>${statusTag(item.status)}</div>
      <h3>${escape(item.title || '未命名交办')}</h3>
      <div class="op-owner"><span class="op-owner-mark" aria-hidden="true">${escape(String(item.owner_name || '岗').slice(0, 1))}</span><span>${escape(item.owner_name || item.owner || '待分派')}</span></div>
      <dl class="op-spec"><div><dt>交付物</dt><dd>${escape(item.deliverable || '待明确')}</dd></div><div><dt>验收标准</dt><dd>${escape(item.acceptance || '待明确')}</dd></div></dl>
      <div class="op-deadline${item.overdue === true ? ' op-overdue' : ''}"><span>◷</span><span>${escape(date(item.due_at))}${item.due_at ? ' · 北京时间' : ''}${item.overdue === true ? '<strong>已过期限</strong>' : ''}</span></div>
      ${item.review_note ? `<div class="op-review-note"><span>最近反馈</span>${escape(item.review_note)}</div>` : lastReview?.note ? `<div class="op-review-note"><span>最近反馈</span>${escape(lastReview.note)}</div>` : ''}
      ${item.status === 'failed' ? '<p class="op-attention">任务未完成。打开任务查看原因并补充处理。</p>' : ''}
      ${item.status === 'waiting_input' ? '<p class="op-attention">员工正在等待补充资料。打开任务查看缺口。</p>' : ''}
      <div class="op-card-actions">${taskButton(item.task_id, item.status === 'awaiting_review' || item.status === 'accepted' ? '查看交付' : '打开任务')}${editable ? `<button type="button" class="link-button" data-op-edit="${escape(item.id)}" data-op-id="${escape(item.id)}">调整安排</button>` : ''}</div>
      ${item.status === 'awaiting_review' ? `<div class="op-review-actions"><button type="button" class="button primary compact" data-op-review="accept" data-op-id="${escape(item.id)}" data-op-hash="${escape(item.result_hash)}">验收通过</button><button type="button" class="button ghost compact" data-op-review="rework" data-op-id="${escape(item.id)}" data-op-hash="${escape(item.result_hash)}">退回改进</button></div>` : ['waiting_input', 'failed'].includes(item.status) ? `<div class="op-review-actions"><button type="button" class="button compact" data-op-review="rework" data-op-id="${escape(item.id)}" data-op-hash="${escape(item.result_hash)}">${item.status === 'waiting_input' ? '补充资料继续' : '补充后重做'}</button></div>` : ''}
      <div class="op-source">${item.source_approval ? '来源：已批准的内部方案' : '来源：董事长交办'}${item.task_id ? ' · 已关联任务' : ''}</div>
    </article>`;
  }

  function lane(status, items, description) {
    const matching = items.filter(item => item.status === status);
    return `<section class="op-lane" aria-labelledby="op-lane-${status}"><div class="op-lane-heading"><h2 id="op-lane-${status}"><span class="op-lane-dot op-dot-${status}"></span>${LABELS[status]}</h2><span class="op-lane-count">${matching.length}</span></div><p class="op-lane-description">${description}</p><div class="op-lane-cards">${matching.length ? matching.map(card).join('') : '<div class="op-lane-empty">当前没有事项</div>'}</div></section>`;
  }

  function createForm(state) {
    const roles = rows(state.roles).length ? rows(state.roles) : rows(state.operations?.employees);
    return `<details class="op-compose panel" ${rows(state.operations?.items).length ? '' : 'open'}><summary><span><strong>＋ 交办一项可验收的工作</strong><small>写清交付物、负责人和通过标准</small></span><span class="op-summary-action">展开 / 收起</span></summary><div class="panel-body"><form id="operation-create-form" class="op-create-form">
      <label class="op-full">工作目标<input name="title" type="text" required maxlength="160" placeholder="例如：整理灭火胶带的客户验证方案"></label>
      <label>负责人<select name="owner" required>${roles.map(role => `<option value="${escape(role.id)}">${escape(role.name || role.id)}</option>`).join('')}</select></label>
      <div class="op-form-pair"><label>优先级<select name="priority"><option value="normal">普通</option><option value="high">高</option><option value="low">低</option></select></label><label>期限（北京时间）<input name="due_at" type="datetime-local"></label></div>
      <label class="op-full">背景与任务要求<textarea name="instruction" required maxlength="6500" rows="3" placeholder="写下当前情况、可用资料、希望团队解决的问题。"></textarea></label>
      <label>需要交付什么<textarea name="deliverable" required maxlength="1200" rows="3" placeholder="例如：一份验证方案，包含目标客户、试样条件、待确认参数和下一步。"></textarea></label>
      <label>怎样算完成<textarea name="acceptance" required maxlength="1200" rows="3" placeholder="例如：每项判断注明来源；缺失参数列清单；不把论文性能写成公司已验证性能。"></textarea></label>
      <div class="op-form-footer op-full"><p>员工提交结果后进入待验收，由你确认是否达标。</p><button type="submit" class="button primary" ${roles.length ? '' : 'disabled'}>交给负责人 <span aria-hidden="true">↗</span></button></div>
    </form></div></details>`;
  }

  function approvedSchemes(data) {
    const schemes = rows(data.approved_internal || data.available_approvals);
    const blocked = rows(data.blocked_internal);
    return `<section class="panel op-schemes"><div class="panel-head"><h2>已批准 · 等待交办</h2><span class="chip">${schemes.length} 项内部方案</span></div>${schemes.length ? `<div class="op-scheme-list">${schemes.map(scheme => `<article class="op-scheme"><div><h3>${escape(scheme.title || '内部方案')}</h3><span class="muted">拟负责人：${escape(scheme.owner_name || scheme.owner || '待分派')}</span></div><div class="op-scheme-actions">${taskButton(scheme.task_id, '查看原方案')}<button type="button" class="button compact" data-op-from-approval="${escape(scheme.id)}">设置交付与验收 ↗</button></div></article>`).join('')}</div>` : '<div class="op-section-empty">目前没有尚未交办的已批准内部方案。也可以直接填写上方交办表。</div>'}${blocked.length ? `<details class="op-blocked"><summary>旧来源需核对 <span>${blocked.length} 项</span></summary><p>这些批准记录仍保留；原任务内容或状态已变化，核对当前版本后再交办。</p><div class="op-blocked-list">${blocked.map(scheme => `<article><h3>${escape(scheme.title || '内部方案')}</h3><span>${escape(scheme.owner_name || scheme.owner || '负责人待确认')}</span><p>${escape(scheme.block_reason || '当前来源需重新核对')}</p>${taskButton(scheme.task_id, '核对来源')}</article>`).join('')}</div></details>` : ''}<p class="op-scheme-note">这里交办内部研究、材料与改进工作；对外发送、正式报价、签约和付款仍按原审批流程处理。</p></section>`;
  }

  function employeeCards(state = {}) {
    const employees = rows(state.operations?.employees);
    if (!employees.length) return '<div class="op-section-empty">员工工作记录还未生成。</div>';
    return `<div class="op-employees">${employees.map(employee => {
      const role = rows(state.roles).find(role => role.id === employee.id) || {};
      return `<article class="op-employee"><div class="op-employee-heading"><div class="op-avatar" aria-hidden="true">${escape(String(employee.name || '岗').slice(0, 1))}</div><div><h3>${escape(employee.name || employee.id)}</h3><span>${employee.is_employee ? '部门 AI 员工' : '部门岗位'}</span></div><span class="op-employee-state ${number(employee.active_tasks) ? 'op-has-work' : ''}">${number(employee.active_tasks) ? '有待办工作' : '待命'}</span></div>${role.job || employee.job ? `<p class="op-employee-job">${escape(role.job || employee.job)}</p>` : ''}<dl class="op-employee-metrics"><div><dt>进行中任务</dt><dd>${number(employee.active_tasks)}</dd></div><div><dt>已提交交付</dt><dd>${number(employee.delivered)}</dd></div><div><dt>已验收事项</dt><dd>${number(employee.accepted)}</dd></div><div><dt>可复用经验</dt><dd>${number(employee.approved_lessons)}</dd></div></dl><div class="op-employee-foot"><span>待确认经验 ${number(employee.pending_lessons)}</span><span>经验待复核 ${number(employee.review_required_lessons ?? employee.requires_review_lessons)}</span><span>有来源记录的任务 ${number(employee.sourced_tasks)}</span><span>全部任务 ${number(employee.total_tasks)}</span></div><button type="button" class="button compact op-employee-assign" data-assign="${escape(employee.id)}">交办任务 <span aria-hidden="true">↗</span></button></article>`;
    }).join('')}</div>${state.operations?.source_metrics_complete === false ? '<p class="op-metrics-note">公司资料库的部分读取记录暂不可用，“有来源记录的任务”数量可能不完整；待连接恢复后自动更新。</p>' : ''}`;
  }

  function render(state = {}) {
    const data = state.operations || {};
    const items = rows(data.items);
    const counts = data.counts || {};
    const counted = status => Object.prototype.hasOwnProperty.call(counts, status) ? number(counts[status]) : items.filter(item => item.status === status).length;
    const failures = items.filter(item => item.status === 'failed');
    const accepted = items.filter(item => item.status === 'accepted');
    const cancelled = items.filter(item => item.status === 'cancelled');
    return `<div class="operations-page"><div class="heading"><div><div class="eyebrow">AI TEAM · EXECUTION</div><h1>执行中心</h1><div class="muted">让想法变成有负责人、有交付物、能验收的工作。</div></div><span class="chip">任务记录驱动</span></div>
      <div class="op-overview"><div><span>推进中</span><strong>${counted('queued') + counted('running')}</strong><small>排队与正在处理</small></div><div><span>等待补充</span><strong>${counted('waiting_input')}</strong><small>补齐资料后继续</small></div><div><span>待你验收</span><strong>${counted('awaiting_review')}</strong><small>查看交付再作决定</small></div><div><span>已验收</span><strong>${counted('accepted')}</strong><small>${number(counts.overdue) ? `另有 ${number(counts.overdue)} 项已过期限` : '按验收记录统计'}</small></div></div>
      ${createForm(state)}
      <div class="op-workflow" aria-label="工作流程"><span>交办目标</span><i aria-hidden="true">→</i><span>员工执行</span><i aria-hidden="true">→</i><span>提交交付</span><i aria-hidden="true">→</i><span>董事长验收</span></div>
      <div class="op-board">${lane('queued', items, '已明确要求，等待执行')}${lane('running', items, '负责人正在处理任务')}${lane('waiting_input', items, '查看缺口，补充后继续')}${lane('awaiting_review', items, '对照标准检查交付结果')}</div>
      ${failures.length ? `<section class="panel op-failure-panel"><div class="panel-head"><h2>需处理的事项</h2><span class="badge failed">${failures.length} 项</span></div><div class="op-archive-grid">${failures.map(card).join('')}</div></section>` : ''}
      <details class="panel op-archive"><summary><span>已验收的工作</span><span class="chip">${accepted.length} 项</span></summary>${accepted.length ? `<div class="op-archive-grid">${accepted.map(card).join('')}</div>` : '<div class="op-section-empty">验收通过的工作会保留在这里。</div>'}</details>
      ${cancelled.length ? `<details class="panel op-archive"><summary><span>已取消的事项</span><span class="chip">${cancelled.length} 项</span></summary><div class="op-archive-grid">${cancelled.map(card).join('')}</div></details>` : ''}
      ${approvedSchemes(data)}
      <section class="op-records"><div class="op-section-heading"><h2>员工工作记录</h2><p>依据任务、验收和经验记录统计；提交交付不等于验收通过。</p></div>${employeeCards(state)}</section>
    </div>`;
  }

  global.OfficeOperations = Object.freeze({render, employeeCards});
})(window);
