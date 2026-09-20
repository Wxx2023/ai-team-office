/* Single-company pilot configuration. Company facts come only from this instance. */
'use strict';
window.OfficePilot=(()=>{
 const e=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const n=v=>v===null||v===undefined?'未知':Number(v).toLocaleString('zh-CN');
 const money=v=>v===null||v===undefined?'未能估算':'¥'+Number(v).toFixed(4);
 function brand(s){
  const c=s.company||{},name=c.company_name||'企业工作台',admin=c.admin_name||'管理员';
  for(const [id,value] of [['company-brand',name],['company-mark',name.slice(0,1)],['company-admin',admin],['company-avatar',admin.slice(0,1)]]){const el=document.getElementById(id);if(el)el.textContent=value}
  document.title=name+' · AI团队工作台';
 }
 function render(s){
  const c=s.company||{},ready=c.initialized,u=s.usage||{},t=u.today||{},cfg=u.config||{},security=s.credentials||{};
  return `<div class="heading"><div><div class="eyebrow">ENTERPRISE PILOT</div><h1>企业设置与用量</h1><p class="muted">${e(s.product?.version)} · 一家企业一个独立实例 · 北京时间 · 本机管理员使用</p></div></div>
  ${c.restore_pending?`<section class="panel"><div class="panel-head"><h2>恢复后核对</h2></div><div class="panel-body"><p>请核对下方企业、业务台账和公司资料目录，确认均属于本企业且原始文件已恢复。确认不会开启自动工作。</p><form id="pilot-restore-form"><input type="hidden" name="profile_id" value="${e(c.profile_id)}"><label><input name="sources_verified" type="checkbox" required>我已核对这些目录与原始文件</label><button class="button primary" type="submit">完成恢复核对</button></form></div></section>`:''}
  <section class="panel"><div class="panel-head"><h2>${ready?'企业档案':'初始化你的企业'}</h2><span class="chip">${ready?'实例已建档':'尚未连接公司资料'}</span></div><div class="panel-body">
  <form id="pilot-company-form"><input type="hidden" name="action" value="${ready?'metadata':'initialize'}"><input type="hidden" name="profile_id" value="${e(c.profile_id)}">
  <div class="form-row"><label>企业名称<input name="company_name" required maxlength="120" value="${e(c.company_name)}"></label><label>行业<input name="industry" required maxlength="120" value="${e(c.industry||'新材料与工业品')}"></label></div>
  <label>管理员称呼<input name="admin_name" required maxlength="80" value="${e(c.admin_name)}"></label>
  ${ready?`<p class="source-line">公司资料：${e(c.library_root||'未配置')}<br>业务台账：${e(c.source_root)}<br>实例编号：${e(c.profile_id)}</p><p class="muted">资料目录已锁定。接入另一家企业，请解压一套独立试点包。</p>`:`<label>公司资料目录（已存在的绝对路径）<input name="library_root" required placeholder="D:\\试点企业\\公司资料"></label><label>业务台账目录（新目录或空目录）<input name="source_root" required placeholder="D:\\试点企业\\业务台账"></label><p class="muted">两个目录须放在程序和运行数据目录之外，且不能互相包含。初始化只创建空台账。完成后在 AI 团队页面配置模型并开启所需任务。</p>`}
  <p class="muted">首版业务与联网学习模板面向新材料、工业品；修改行业名称不会自动生成该行业专业能力。</p><button class="button primary" type="submit">${ready?'保存基本信息':'创建独立企业实例'}</button></form></div></section>
  ${ready?`<section class="panel"><div class="panel-head"><h2>模型凭据与备份</h2><span class="chip">${security.configured?.deepseek_api_key||s.model?.key_configured?'已配置凭据':'等待配置'}</span></div><div class="panel-body"><p>模型密钥由当前 Windows 用户加密保存。普通备份移除模型密钥，恢复时重新填写。</p><p class="muted">备份仍含业务台账、知识索引及成果。原始公司文件另行备份；历史旧备份不受本次升级追溯清理。</p><a class="button compact" href="/api/export" download>下载业务备份</a> <button class="button compact" data-view="team">模型与运行设置 →</button></div></section>
  <section class="panel"><div class="panel-head"><h2>今日实际模型调用</h2><span class="chip">从本次升级后开始计量</span></div><div class="panel-body"><div class="stats">${[['尝试次数',n(t.attempts)],['成功返回',n(t.success)],['用量未返回',n(t.usage_missing)],['已知部分费用估算',money(t.known_estimated_cost_cny)]].map(([label,value])=>`<div class="stat"><div class="stat-title">${label}</div><div class="stat-value" style="font-size:24px">${value}</div></div>`).join('')}</div><p class="muted">输入 ${n(t.reported_input_tokens)} / 输出 ${n(t.reported_output_tokens)} tokens；费用未知 ${n(t.cost_unknown)} 次。${e(u.billing_note)}</p><p class="muted">${e(u.limit_note)}</p>
  <form id="pilot-budget-form" class="settings-row"><label>每日已知费用估算阈值（元，0 为关闭）<input name="daily_estimate_cap_cny" type="number" min="0" step="0.01" value="${e(cfg.daily_estimate_cap_cny??0)}"></label><button class="button compact" type="submit">保存预算阈值</button></form>
  <details class="collab-item"><summary>设置客户实际模型价格（人民币 / 百万 tokens）</summary><p class="muted">按客户账单或供应商当前价目填写，未配置价格显示未知。新价格只用于后续调用；本地运行另有硬件与运维成本。</p><form id="pilot-price-form"><div class="form-row"><label>后端<select name="provider"><option value="deepseek">DeepSeek</option><option value="codex">Codex（有可计量价格时）</option><option value="local">本地模型</option></select></label><label>模型精确名称<input name="model" required maxlength="120" placeholder="与供应商返回名称一致"></label></div><div class="settings-row"><label>生效日期<input name="effective_date" required type="date"></label><label>输入<input name="input_per_million" required type="number" min="0" step="0.000001"></label><label>缓存命中输入<input name="cached_input_per_million" required type="number" min="0" step="0.000001"></label><label>输出<input name="output_per_million" required type="number" min="0" step="0.000001"></label></div><button class="button compact" type="submit">保存新价格版本</button></form>${(u.prices||[]).slice(0,8).map(p=>`<p class="source-line">${e(p.provider)} · ${e(p.model)} · ${e(p.effective_date)}：输入 ${n(p.input_per_million)} / 缓存 ${n(p.cached_input_per_million)} / 输出 ${n(p.output_per_million)}</p>`).join('')}</details>
  <details class="collab-item"><summary>近 30 天：${n(u.last_30_days?.attempts)} 次尝试，${money(u.last_30_days?.known_estimated_cost_cny)}</summary>${(u.recent_attempts||[]).slice(0,30).map(a=>`<div class="collab-item"><strong>${e(a.provider)} · ${e(a.model||'模型名称未知')}</strong> <span class="chip">${e(a.status)}</span><p class="muted">${e(a.started_at)} · ${a.elapsed_ms==null?'耗时未知':n(Math.round(a.elapsed_ms)/1000)+' 秒'} · ${money(a.estimated_cost_cny)}<br>输入 ${n(a.input_tokens)} / 缓存 ${n(a.cached_input_tokens)} / 输出 ${n(a.output_tokens)} · ${e(a.cost_status)} · 任务 ${e(a.task_id)}</p></div>`).join('')||'<p class="muted">尚未产生新计量记录。历史调用不会被虚构成已知费用。</p>'}</details></div></section>`:''}`;
 }
 async function submit(f,data,api){
  if(f.id==='pilot-restore-form')return api('/api/company/profile',{action:'confirm_restore',profile_id:data.profile_id,sources_verified:data.sources_verified==='on'});
  if(f.id==='pilot-company-form'){if(!data.profile_id)delete data.profile_id;return api('/api/company/profile',data)}
  if(f.id==='pilot-budget-form')return api('/api/usage/config',{daily_estimate_cap_cny:Number(data.daily_estimate_cap_cny),account_mode:'customer_byok'});
  if(f.id==='pilot-price-form')return api('/api/usage/config',{prices:[{...data,currency:'CNY',input_per_million:Number(data.input_per_million),cached_input_per_million:Number(data.cached_input_per_million),output_per_million:Number(data.output_per_million)}]});
 }
 return{brand,render,submit};
})();
