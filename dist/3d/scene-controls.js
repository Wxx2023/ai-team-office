import {SCENE_TEMPLATES,resolveSceneConfig,saveSceneConfig} from './scene-config.js';

export function createSceneControls({host,state={},onChange=()=>{},onView,onEmployee,selected='chief'}={}) {
  if(!host) throw new Error('Scene controls require a host');
  const root=document.createElement('div');root.className='scene-controls';
  const toggle=document.createElement('button');toggle.type='button';toggle.className='scene-controls__toggle';
  const panel=document.createElement('div');panel.className='scene-controls__panel';
  panel.id=(host.id||'office')+'-control-panel';
  toggle.setAttribute('aria-controls',panel.id);
  root.append(toggle,panel);
  const details=document.createElement('details'), summary=document.createElement('summary');
  summary.textContent='场景设置';details.append(summary);
  const form=document.createElement('form');form.className='scene-controls__form';
  const fields={};
  const field=(name,title,type,options)=>{
    const label=document.createElement('label'),caption=document.createElement('span');caption.textContent=title;
    const input=document.createElement(options?'select':'input');
    if(options) for(const [value,text] of options){const option=document.createElement('option');option.value=value;option.textContent=text;input.append(option);}
    else input.type=type;
    input.name=name;fields[name]=input;label.append(caption,input);form.append(label);return input;
  };
  field('template','空间风格','',Object.entries(SCENE_TEMPLATES).map(([key,value])=>[key,value.label]));
  field('companyName','公司展示名称','text').maxLength=64;
  field('companySecondaryName','公司名称第二行','text').maxLength=64;
  const brandLink=document.createElement('a');brandLink.href='/?view=company#company';brandLink.textContent='在企业设置中统一修改公司名称';form.append(brandLink);
  field('accent','品牌色','color');
  field('quality','画面质量','',[['auto','自动'],['high','精细'],['low','轻量']]);
  field('enableLeisure','员工自主休闲','checkbox');
  field('reducedMotion','减少动画','checkbox');
  field('showDepartments','显示部门标识','checkbox');
  const scope=document.createElement('p');scope.className='scene-controls__scope';scope.textContent='仅保存到本浏览器的当前企业，不影响其他企业和业务资料。';
  const status=document.createElement('p');status.className='scene-controls__status';status.setAttribute('role','status');
  const save=document.createElement('button');save.type='submit';save.textContent='保存场景';
  form.append(scope,save,status);details.append(form);panel.append(details);
  if(onView){const views=document.createElement('nav');views.className='scene-controls__views';views.setAttribute('aria-label','办公室视角');
    for(const [id,title] of [['interior','室内视角'],['overview','全景'],['brand','品牌墙'],['office','工位'],['detail','人物近景'],['meeting','会议室'],['lab','研发室'],['reception','接待区'],['pantry','茶水间'],['leisure','台球室'],['break','休闲演示']]){
      const b=document.createElement('button');b.type='button';b.textContent=title;b.onclick=()=>onView(id);views.append(b);
    }panel.append(views);
  }
  const employee=document.createElement('select');employee.className='scene-controls__employee';employee.setAttribute('aria-label','查看员工');
  let roster='';
  function fillEmployees(s){
    const roles=s.roles||[],key=JSON.stringify(roles.map(r=>[r.id,r.name]));if(key===roster)return;roster=key;
    const previous=employee.value||selected;employee.replaceChildren();
    for(const r of roles){const option=document.createElement('option');option.value=r.id;option.textContent=r.name;employee.append(option);}
    if(roles.some(r=>r.id===previous))employee.value=previous;
  }
  if(onEmployee){fillEmployees(state);panel.append(employee);employee.addEventListener('change',()=>onEmployee(employee.value));}
  let current=state,disposed=false,dirty=false;
  const companyScope=s=>String(s?.company?.profile_id||s?.company?.id||s?.company?.company_id||s?.company?.company_name||'unregistered');
  const toolbarKey=()=> 'ai-office-controls-open:'+companyScope(current);
  function setExpanded(open,persist=false){
    panel.hidden=!open;toggle.setAttribute('aria-expanded',String(open));
    toggle.textContent=open?'收起控制栏 ↑':'办公室控制 ▾';
    toggle.title=open?'收起场景、视角和员工选择（Esc）':'展开场景、视角和员工选择';
    if(!open)details.open=false;
    if(persist)try{localStorage.setItem(toolbarKey(),String(open));}catch{}
  }
  function restoreExpanded(){let open=false;try{open=localStorage.getItem(toolbarKey())==='true';}catch{}setExpanded(open);}
  toggle.addEventListener('click',()=>setExpanded(panel.hidden,true));
  root.addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden){e.preventDefault();e.stopPropagation();setExpanded(false,true);toggle.focus();}});
  restoreExpanded();
  const fill=()=>{const c=resolveSceneConfig(current);for(const [k,input] of Object.entries(fields))if(input.type==='checkbox')input.checked=c[k];else input.value=c[k];
    const managed=!!current.company?.profile_id;fields.companyName.disabled=managed;fields.companySecondaryName.disabled=managed;brandLink.hidden=!managed;
  };
  form.addEventListener('input',()=>{dirty=true;status.textContent='有未保存的场景设置';});
  form.addEventListener('change',()=>{dirty=true;status.textContent='有未保存的场景设置';});
  fields.template.addEventListener('change',()=>{fields.accent.value=SCENE_TEMPLATES[fields.template.value].accent;});
  form.addEventListener('submit',e=>{e.preventDefault();const patch={};for(const [k,input] of Object.entries(fields))if(!input.disabled)patch[k]=input.type==='checkbox'?input.checked:input.value;
    try {const config=saveSceneConfig(current,patch);fill();onChange(config);dirty=false;status.textContent='已保存，场景已应用。';}
    catch {status.textContent='未能保存或应用，请检查浏览器存储权限后重试。';}
  });
  host.append(root);fill();
  return {
    attach(nextHost){if(!disposed && nextHost && root.parentElement!==nextHost)nextHost.append(root);},
    select(id){if(!disposed&&Array.from(employee.options).some(o=>o.value===id))employee.value=id;},
    update(next){
      if(disposed)return;
      const before=companyScope(current);current=next||{};
      fillEmployees(current);
      if(before!==companyScope(current)){dirty=false;status.textContent='';fill();restoreExpanded();}
      else if(!dirty && !details.open)fill();
    },
    dispose(){disposed=true;root.remove();}
  };
}
