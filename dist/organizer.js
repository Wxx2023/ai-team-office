'use strict';
let data={},token='',tab='contacts',contactView='active',contactQuery='',deleteTarget=null;const $=s=>document.querySelector(s),e=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fields={name:'姓名 *',company:'公司',title:'职务',phone:'电话',email:'邮箱',province:'省份 / 地区',address:'地址',wechat:'微信',tags:'标签（客户、朋友、行业等）',notes:'认识场景、共同话题与备注'};
const categories=['客户资料','合同协议','产品研发','财务票据','人事资料','会议记录','其他资料'];
async function api(path,b){const r=await fetch('/api/'+path,{method:b?'POST':'GET',headers:b?{'Content-Type':'application/json','X-Office-Token':token}:{},body:b?JSON.stringify(b):undefined});const j=await r.json();if(!r.ok)throw Error(j.error||'请求失败');return j;}
async function load(){try{const s=await api('access/session');token=s.csrf;data=await api('organizer');render();}catch(err){$('#status').textContent=err.message;}}
function render(){document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));if(tab==='contacts')contacts();if(tab==='files')files();if(tab==='todos')todos();}
function contacts(query=contactQuery){
 contactQuery=query;
 const trash=contactView==='trash',supported=data.contact_trash_supported===true;
 const rows=(trash?data.deleted_contacts||[]:data.contacts||[]).filter(c=>Object.values(c).join(' ').toLowerCase().includes(query.toLowerCase()));
 $('#content').innerHTML=`<div class="contact-views" aria-label="客户列表范围"><button data-contact-view="active" class="${trash?'':'active'}" aria-pressed="${!trash}">全部客户与朋友 (${(data.contacts||[]).length})</button><button data-contact-view="trash" class="${trash?'active':''}" aria-pressed="${trash}">回收站 (${(data.deleted_contacts||[]).length})</button></div>
 ${!supported?'<p class="muted">删除与恢复功能需要新版后台，完成重启后刷新本页。</p>':''}
 ${trash?'<p class="muted">已删除的档案保留在这里，可以恢复。沟通记录与关联待办会一并恢复，上传附件仍保存在文件收件箱。</p>':''}
 <div class="actions"><input id="search" aria-label="搜索客户" placeholder="搜姓名、公司、地区、认识场景…" value="${e(query)}">${trash?'':'<button id="new">＋ 添加客户 / 朋友</button>'}</div>
 <div class="cards">${rows.map(c=>`<article class="card" data-contact-id="${e(c.id)}"><div class="person">${c.avatar?`<img class="avatar" src="/api/organizer/file?id=${e(c.avatar)}" alt="${e(c.name)}">`:''}<div><h3>${e(c.name)}</h3><div>${e(c.company)} ${e(c.title)}</div><small>${e(c.province)} · ${e(c.tags)}</small></div></div><p>${e(c.notes||'尚未填写认识场景')}</p><p>${e(c.phone)} ${e(c.email)}</p><small>${e(c.address)}</small>
 ${trash?`<p class="muted">移入回收站：${e(c.deleted_at?.slice(0,16).replace('T',' '))}</p><div class="actions"><button data-restore="${e(c.id)}" ${supported?'':'disabled'}>恢复档案</button></div>`:`<div class="actions"><button data-edit="${e(c.id)}">编辑档案</button><button data-record="${e(c.id)}">记一次沟通</button><button class="danger-outline" data-delete="${e(c.id)}" ${supported?'':'disabled'}>删除</button></div>${(data.interactions||[]).filter(x=>x.contact_id===c.id).slice(0,3).map(x=>`<p><small>${e(x.created_at.slice(0,16))}</small><br>${e(x.body)}</p>`).join('')}`}</article>`).join('')||`<p class="card">${query?'没有找到匹配的档案。':trash?'回收站为空。':'还没有档案。上传一张名片，或手动记录刚认识的朋友。'}</p>`}</div>`;
 $('#search').onchange=ev=>contacts(ev.target.value);
 if($('#new'))$('#new').onclick=()=>edit({});
 document.querySelectorAll('[data-contact-view]').forEach(b=>b.onclick=()=>{contactView=b.dataset.contactView;contactQuery='';contacts();});
 document.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>edit(data.contacts.find(c=>c.id===b.dataset.edit)));
 document.querySelectorAll('[data-record]').forEach(b=>b.onclick=()=>record(b.dataset.record));
 document.querySelectorAll('[data-delete]').forEach(b=>b.onclick=()=>confirmContactDelete(b.dataset.delete));
 document.querySelectorAll('[data-restore]').forEach(b=>b.onclick=async()=>{
  b.disabled=true;const name=data.deleted_contacts.find(c=>c.id===b.dataset.restore)?.name||'档案';
  try{await api('organizer/contact-restore',{id:b.dataset.restore});$('#status').textContent=`已恢复“${name}”，可在全部客户与朋友中查看。`;await load();}
  catch(err){$('#status').textContent=err.message;b.disabled=false;}
 });
}
function confirmContactDelete(id){
 const c=data.contacts.find(x=>x.id===id);if(!c)return;
 deleteTarget={id:c.id,name:c.name};
 $('#delete-contact-title').textContent=`删除“${c.name}”？`;
 $('#delete-contact-details').textContent=[c.company,c.title,c.phone,c.notes?.slice(0,100)].filter(Boolean).join(' · ');
 $('#delete-contact-error').textContent='';$('#confirm-contact-delete').disabled=false;
 $('#delete-contact-dialog').showModal();
}
$('#cancel-contact-delete').onclick=()=>$('#delete-contact-dialog').close();
$('#delete-contact-dialog').addEventListener('close',()=>{deleteTarget=null;});
$('#confirm-contact-delete').onclick=async()=>{
 const target=deleteTarget;if(!target)return;
 $('#confirm-contact-delete').disabled=true;
 try{await api('organizer/contact-delete',{id:target.id});$('#delete-contact-dialog').close();$('#status').textContent=`已将“${target.name}”移入回收站，可随时恢复。`;await load();}
 catch(err){$('#delete-contact-error').textContent=err.message;$('#confirm-contact-delete').disabled=false;}
};
function edit(c){$('#contact-form').reset();$('#fields').innerHTML=Object.entries(fields).map(([k,v])=>`<label class="${k==='notes'?'wide':''}">${v}${k==='notes'?`<textarea name="${k}" rows="3">${e(c[k])}</textarea>`:`<input name="${k}" value="${e(c[k])}" ${k==='name'?'required':''}>`}</label>`).join('');for(const k of ['id','avatar','card'])$('#contact-form').elements[k].value=c[k]||'';$('#ocr-text').value='';$('#ocr-status').textContent='';$('#avatar-preview').hidden=!c.avatar;if(c.avatar)$('#avatar-preview').src='/api/organizer/file?id='+c.avatar;$('#editor').showModal();}
async function upload(file,purpose){if(!file)throw Error('请选择文件');if(file.size>8*1024*1024)throw Error('单个文件不能超过8MB');const encoded=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(file);});return api('organizer/upload',{name:file.name,data:encoded,purpose});}
for(const purpose of ['card','avatar'])$('#'+purpose+'-upload').onchange=async ev=>{const input=ev.target;input.disabled=true;$('#ocr-status').textContent='正在上传'+(purpose==='card'?'并识别名片…':'头像…');try{const r=await upload(input.files[0],purpose);$('#contact-form').elements[purpose].value=r.id;if(purpose==='card'){for(const [k,v] of Object.entries(r.suggested))if(fields[k]&&!$('#contact-form').elements[k].value)$('#contact-form').elements[k].value=v;$('#ocr-text').value=r.text;}else{$('#avatar-preview').src='/api/organizer/file?id='+r.id;$('#avatar-preview').hidden=false;}$('#ocr-status').textContent=r.warning||'上传完成，请核对信息';}catch(err){$('#ocr-status').textContent=err.message;}finally{input.disabled=false;}};
$('#cancel').onclick=()=>$('#editor').close();$('#contact-form').onsubmit=async ev=>{ev.preventDefault();try{await api('organizer/contact',Object.fromEntries(new FormData(ev.target)));$('#editor').close();await load();}catch(err){$('#ocr-status').textContent=err.message;}};
function record(id){const c=data.contacts.find(x=>x.id===id);$('#content').innerHTML=`<div class="card"><h2>记录与 ${e(c.name)} 的沟通</h2><p class="muted">可以粘贴沟通要点或手动记录朋友圈线索。系统不自动访问微信朋友圈。</p><textarea id="record-body" rows="7" placeholder="何时何地认识、聊了什么、需要跟进什么…"></textarea><div class="actions"><button id="save-record">保存并提取待办草稿</button><button id="back">返回档案</button></div></div>`;$('#back').onclick=render;$('#save-record').onclick=async()=>{try{await api('organizer/interaction',{contact_id:id,body:$('#record-body').value});await load();}catch(err){$('#status').textContent=err.message;}};}
function files(){$('#content').innerHTML=`<div class="card"><h2>文件收件箱</h2><p>上传后自动提取文字、建议分类，并生成待办草稿。保存的是副本，不移动你的原文件。</p><input id="files-upload" type="file" multiple accept=".png,.jpg,.jpeg,.webp,.pdf,.docx,.xlsx,.pptx,.txt,.md,.csv"><p class="muted">单个文件8MB以内。图片使用本机OCR；扫描PDF暂需另行识别。</p></div><div class="card">${(data.files||[]).map(f=>`<div class="file"><div><a href="/api/organizer/file?id=${f.id}">${e(f.name)}</a><br><small>${e(f.warning)} · ${e(f.created_at.slice(0,10))}</small></div><select data-category="${f.id}">${categories.map(c=>`<option ${c===f.category?'selected':''}>${c}</option>`).join('')}</select></div>`).join('')||'还没有上传文件。'}</div>`;$('#files-upload').onchange=async ev=>{ev.target.disabled=true;try{for(const file of ev.target.files){$('#status').textContent='正在整理：'+file.name;await upload(file,'file');}$('#status').textContent='整理完成，分类与待办草稿可核对。';await load();}catch(err){$('#status').textContent=err.message;ev.target.disabled=false;}};document.querySelectorAll('[data-category]').forEach(s=>s.onchange=async()=>{try{await api('organizer/category',{id:s.dataset.category,category:s.value});await load();}catch(err){$('#status').textContent=err.message;}});}
function todos(){const rows=(data.todos||[]).filter(t=>!['done','dismissed'].includes(t.status));$('#content').innerHTML=`<div class="card"><h2>待办汇总 · ${rows.length} 项</h2><p class="muted">依据上传资料与沟通记录的文字规则提取，不是已确认的执行指令。请核对负责人和期限；未知信息不会自行补造。</p></div>${rows.map(t=>`<article class="card todo" data-id="${t.id}"><span class="tag">${t.status==='draft'?'待确认草稿':'已确认待办'}</span><h3>${e(t.title)}</h3><small>来源：${e(data.files.find(f=>f.id===t.source_id)?.name||'客户沟通记录')} · ${e(t.created_at.slice(0,10))}</small><div class="grid"><label>负责人<input name="owner" value="${e(t.owner)}"></label><label>期限<input name="due" value="${e(t.due)}"></label></div><div class="actions"><button data-status="confirmed">确认待办</button><button data-status="done">标记完成</button><button data-status="dismissed">忽略草稿</button></div></article>`).join('')||'<p>暂无待处理事项。</p>'}`;document.querySelectorAll('[data-status]').forEach(b=>b.onclick=async()=>{const card=b.closest('[data-id]');try{await api('organizer/todo',{id:card.dataset.id,status:b.dataset.status,owner:card.querySelector('[name=owner]').value,due:card.querySelector('[name=due]').value});await load();}catch(err){$('#status').textContent=err.message;}});}
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{tab=b.dataset.tab;render();});
const linkedParams=new URLSearchParams(location.search);if(['contacts','files','todos'].includes(linkedParams.get('tab')))tab=linkedParams.get('tab');
load().then(()=>{const id=linkedParams.get('contact'),c=(data.contacts||[]).find(x=>x.id===id);if(c)edit(c);});
