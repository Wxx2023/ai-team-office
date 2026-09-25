'use strict';
(() => {
 let csrf='',busy=false;
 const $=s=>document.querySelector(s);
 const show=t=>{$('#notice').textContent=t;};
 async function api(path,body){
  const r=await fetch(path,{method:body?'POST':'GET',credentials:'same-origin',headers:body?{'Content-Type':'application/json','X-Office-Token':csrf}:{},body:body?JSON.stringify(body):undefined});
  const text=await r.text();let data;try{data=JSON.parse(text);}catch{throw new Error('当前后台尚不支持手机接入，请使用新版开发服务。');}
  if(!r.ok)throw new Error(data.error||'操作未完成');return data;
 }
 function text(tag,value){const el=document.createElement(tag);el.textContent=String(value||'');return el;}
 async function refresh(){
  const session=await api('/api/access/session');csrf=session.csrf;
  if(!session.user||session.user.role!=='admin')throw new Error('请先在电脑工作台以管理员身份登录。');
  const data=await api('/api/mobile/devices');const config=data.configuration||{};
  $('#config-fields').disabled=false;$('#invite-fields').disabled=false;
  const form=$('#config-form');if(document.activeElement!==form.elements.app_id)form.elements.app_id.value=config.app_id||'';
  if(document.activeElement!==form.elements.public_base_url)form.elements.public_base_url.value=config.public_base_url||'';
  $('#config-status').textContent='AppSecret：'+(config.secret_configured?'已加密配置':'待配置')+'；开发联调：'+(config.development_enabled?'已开启，仅限本机':'未开启');
  $('#invite-mode option[value="development"]').disabled=!config.development_enabled;
  const list=$('#devices');list.replaceChildren();
  for(const device of data.bindings||[]){
   const row=text('div','');row.className='device';const info=text('div','');info.append(text('strong',device.device_name||'已授权设备'),text('p',(device.role==='owner'?'老板':'观察员')+' · '+(device.revoked_at?'已撤销':'已授权')));row.append(info);
   if(!device.revoked_at){const b=text('button','撤销权限');b.className='danger';b.onclick=async()=>{if(!confirm('撤销此设备权限？该设备需重新授权才能连接。'))return;b.disabled=true;try{await api('/api/mobile/revoke',{id:device.id});await refresh();show('设备权限已撤销。');}catch(e){show(e.message);b.disabled=false;}};row.append(b);}list.append(row);
  }
  if(!list.childNodes.length)list.append(text('p','尚未绑定设备。'));
 }
 $('#config-form').onsubmit=async event=>{event.preventDefault();if(busy)return;busy=true;$('#config-fields').disabled=true;const f=event.currentTarget;try{await api('/api/mobile/config',{app_id:f.elements.app_id.value.trim(),public_base_url:f.elements.public_base_url.value.trim(),app_secret:f.elements.app_secret.value});f.elements.app_secret.value='';await refresh();show('配置已保存。正式微信登录仍需域名与服务实际部署完成。');}catch(e){show(e.message);}finally{busy=false;$('#config-fields').disabled=false;}};
 $('#invite-form').onsubmit=async event=>{event.preventDefault();if(busy)return;busy=true;$('#invite-fields').disabled=true;try{const f=event.currentTarget;const data=await api('/api/mobile/invites',{role:f.elements.role.value,mode:f.elements.mode.value});const out=$('#invite-output');out.replaceChildren(text('p','请在小程序绑定页面输入：'),text('code',data.invite_code),text('p','有效期至 '+data.expires_at+'，使用后立即失效。'));out.hidden=false;show('绑定码已生成，请勿公开转发。');}catch(e){show(e.message);}finally{busy=false;$('#invite-fields').disabled=false;}};
 $('#refresh').onclick=()=>refresh().then(()=>show('设备列表已更新。')).catch(e=>show(e.message));
 refresh().then(()=>show('请选择设备权限并完成绑定。')).catch(e=>show(e.message));
})();
