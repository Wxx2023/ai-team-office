// Read-only meeting presentation. Never infer speech from unrelated work or animate fake tokens.
const parsed=value=>{try{return typeof value==='string'?JSON.parse(value):value||{};}catch{return {};}};
const text=value=>typeof value==='string'?value:'';
export function meetingPresentation(state={}){
  const m=state.organization?.active;
  if(!m)return {visible:!!state.scene_preview,id:'preview',preview:!!state.scene_preview,rows:[],running:[],phase:'会议室预览'};
  const tasks=new Map((state.tasks||[]).map(t=>[t.id,t]));
  const rows=(m.participants||[]).map(p=>({...tasks.get(p.id),...p}));
  const root=tasks.get(m.id);
  if(root&&m.phase==='minutes')rows.push(root);
  const blocked=state.engine?.daily_limit_reached?'今日调用已达 '+state.calls_today+'/'+state.settings?.daily_limit+' 次':state.engine?.block_reason||'';
  const named=rows.map(t=>{const r=parsed(t.result);return {...t,name:(state.roles||[]).find(r=>r.id===t.role)?.name||t.role||'待确认岗位',body:text(r.report)||text(r.summary),summary:text(r.summary)};});
  return {visible:true,id:m.id,preview:false,offline:state.online===false,paused:state.settings?.enabled===false||!!blocked,blocked,phase:({reports:'岗位汇报',discussion:'交叉讨论',minutes:'幕僚长总结'})[m.phase]||'会议进行中',rows:named,running:state.online===false||state.settings?.enabled===false||!!blocked?[]:named.filter(t=>t.status==='running')};
}
export function createMeetingPanel(host,initial){
  if(!document.querySelector('link[data-meeting-style]')){const l=document.createElement('link');l.rel='stylesheet';l.href='/3d/meeting-panel.css';l.dataset.meetingStyle='1';document.head.append(l);}
  const box=document.createElement('section');box.className='meeting-panel';box.setAttribute('aria-label','会议发言');
  const top=document.createElement('div');top.className='meeting-panel__top';
  const heading=document.createElement('strong');heading.setAttribute('aria-live','polite');
  const collapse=document.createElement('button');collapse.type='button';collapse.textContent='收起';collapse.setAttribute('aria-expanded','true');top.append(heading,collapse);
  const content=document.createElement('div');content.className='meeting-panel__content';
  const status=document.createElement('p');status.className='meeting-panel__status';status.setAttribute('aria-live','polite');
  const speaker=document.createElement('h2'),caption=document.createElement('p');caption.className='meeting-panel__caption';
  const body=document.createElement('div');body.className='meeting-panel__speech';body.tabIndex=0;body.setAttribute('aria-label','发言内容');
  const foot=document.createElement('div');foot.className='meeting-panel__footer';
  const history=document.createElement('select');history.setAttribute('aria-label','回看本场发言');
  const source=document.createElement('a');source.textContent='查看完整任务 ↗';
  foot.append(history,source);content.append(status,speaker,caption,body,foot);box.append(top,content);host.append(box);
  let latest=initial,meetingId=null,pinned='',signature='',bodyKey='';
  collapse.onclick=()=>{content.hidden=!content.hidden;collapse.textContent=content.hidden?'展开发言':'收起';collapse.setAttribute('aria-expanded',String(!content.hidden));};
  history.onchange=()=>{pinned=history.value;signature='';update(latest);};
  function update(state){
    latest=state;const p=meetingPresentation(state);box.hidden=!p.visible;if(!p.visible){meetingId=null;return;}
    if(meetingId!==p.id){meetingId=p.id;pinned='';signature='';content.hidden=false;collapse.textContent='收起';collapse.setAttribute('aria-expanded','true');}
    const completed=p.rows.filter(t=>t.body&&['completed','needs_review','waiting_input'].includes(t.status));
    if(pinned&&!completed.some(t=>t.id===pinned))pinned='';
    const running=p.running[0],shown=pinned?completed.find(t=>t.id===pinned):(running||completed.at(-1));
    const key=JSON.stringify([p,shown?.id,pinned]);if(key===signature)return;signature=key;
    heading.textContent=p.preview?'会议预览':p.phase;
    status.textContent=p.preview?'预览模式 · 不产生真实发言':p.offline?'连接中断 · 以下为上次同步记录':p.paused?'团队已暂停 · 以下为会议记录':running?'正在发言 · '+running.name+(p.running.length>1?' 等'+p.running.length+'个岗位':''):'等待下一位发言';
    speaker.textContent=shown?.name||(p.preview?'发言人将在这里展示':'等待岗位汇报');
    caption.textContent=pinned?'回看本场记录 · '+text(shown?.title):running?'正在整理本次发言 · 完成后自动展示正文':shown?'最近完成的发言 · '+text(shown.title):'会议内容会随真实任务更新';
    const speech=p.preview?'开会时，这里显示当前发言岗位、汇报内容及本场发言记录。':running&&!pinned?'正在生成发言内容，尚未收到完整正文…':shown?.body||'本场暂无已完成发言。';
    const nextBodyKey=(shown?.id||'')+speech;if(nextBodyKey!==bodyKey){body.textContent=speech;body.scrollTop=0;bodyKey=nextBodyKey;}
    history.replaceChildren();const live=document.createElement('option');live.value='';live.textContent='跟随当前发言';history.append(live);
    for(const t of completed){const o=document.createElement('option');o.value=t.id;o.textContent=t.name+' · '+text(t.title);history.append(o);}history.value=pinned;history.hidden=p.preview||!completed.length;
    source.hidden=!shown?.id||p.preview;if(shown?.id)source.href='/?task='+encodeURIComponent(shown.id)+'#tasks';
    box.dataset.speaking=String(!!running&&!p.paused&&!p.offline);
  }
  update(initial);
  return {update,attach(next){next.append(box);host=next;},rect(){if(box.hidden)return null;const r=box.getBoundingClientRect(),b=host.getBoundingClientRect();return {l:r.left-b.left,r:r.right-b.left,t:r.top-b.top,b:r.bottom-b.top};},dispose(){box.remove();}};
}

// Physical tabletop display: depth-tested with the room, never a screen-space overlay.
export function createTableMeetingDisplay(THREE,tableGroup,canvas,camera,initial){
 if(!document.querySelector('link[data-meeting-style]')){const l=document.createElement('link');l.rel='stylesheet';l.href='/3d/meeting-panel.css';l.dataset.meetingStyle='1';document.head.append(l);}
 const surface=document.createElement('canvas');surface.width=2048;surface.height=1475;
 const ctx=surface.getContext('2d'),texture=new THREE.CanvasTexture(surface);texture.colorSpace=THREE.SRGBColorSpace;
 texture.anisotropy=8;
 const material=new THREE.MeshBasicMaterial({map:texture,toneMapped:false});
 const mesh=new THREE.Mesh(new THREE.CircleGeometry(1.98,128),material);mesh.scale.y=.72;mesh.rotation.x=-Math.PI/2;mesh.position.y=.905;tableGroup.add(mesh);
 let latest=initial,signature='',page=0,pages=1,start=null;
 function wrap(value,width){const lines=[];for(const paragraph of String(value).split('\n')){let line='';for(const ch of paragraph){if(ctx.measureText(line+ch).width>width&&line){lines.push(line);line='';}line+=ch;}lines.push(line);}return lines;}
 function draw(state,force=false){latest=state;const p=meetingPresentation(state);mesh.visible=p.visible;if(!p.visible)return;
 const current=p.running[0]||p.rows.filter(t=>t.body&&['completed','needs_review','waiting_input'].includes(t.status)).at(-1);
 const key=JSON.stringify([p,current?.id]);if(!force&&key===signature)return;if(key!==signature)page=0;signature=key;
 ctx.fillStyle='#142622';ctx.fillRect(0,0,2048,1475);
 ctx.strokeStyle='#a89e7c';ctx.lineWidth=5;ctx.beginPath();ctx.ellipse(1024,737.5,995,716,0,0,Math.PI*2);ctx.stroke();
 ctx.textAlign='center';ctx.fillStyle='#caba91';ctx.font='500 36px Microsoft YaHei';ctx.fillText('AI TEAM  /  '+p.phase,1024,255,1200);
 ctx.fillStyle='#eff8f1';ctx.font='600 76px Microsoft YaHei';
 const name=p.paused?'会议暂停':current?.name||(p.preview?'会议桌面显示屏':'等待岗位汇报');ctx.fillText(name,1024,368,1450);
 ctx.fillStyle='#7ed7b0';ctx.font='36px Microsoft YaHei';ctx.fillText(p.offline?'连接中断 · 上次同步记录':p.paused?'会议暂停 · '+(p.blocked||'团队已暂停'):p.running.length?'正在发言':p.preview?'会议室预览':'等待下一位发言',1024,438,1450);
 ctx.strokeStyle='#40564b';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(300,488);ctx.lineTo(1748,488);ctx.stroke();
 ctx.font='48px Microsoft YaHei';const completed=p.rows.filter(t=>t.body&&['completed','needs_review','waiting_input'].includes(t.status)).length;
 const progress='已完成 '+completed+' / '+p.rows.length+' 项 · 排队 '+p.rows.filter(t=>t.status==='queued').length+' 项';
 const body=p.paused?(p.blocked||'团队已暂停')+'。\n'+progress+'。\n当前没有员工正在发言。'+(state.engine?.daily_limit_reached?'\n等待次日调用额度重置，或由董事长调整用量设置。':''):p.preview?'正式开会时，发言人和汇报内容会显示在会议桌上。':p.running.length?'正在生成本次发言，完成后自动展示正文。':current?.body||'本场暂无已完成发言。';
 const lines=wrap(body,1420);pages=Math.max(1,Math.ceil(lines.length/8));page=Math.min(page,pages-1);
 ctx.textAlign='left';ctx.fillStyle='#e5ede5';lines.slice(page*8,page*8+8).forEach((line,i)=>ctx.fillText(line,314,575+i*70));
 ctx.textAlign='center';ctx.fillStyle='#bcb599';ctx.font='32px Microsoft YaHei';ctx.fillText(pages>1?`点击桌面翻页  ·  ${page+1} / ${pages}`:progress,1024,1215,1200);
 texture.needsUpdate=true;
 }
 const ray=new THREE.Raycaster();
 function down(e){start={x:e.clientX,y:e.clientY};}
 function up(e){if(!start||Math.hypot(e.clientX-start.x,e.clientY-start.y)>5)return;start=null;if(!mesh.visible||pages<2)return;const r=canvas.getBoundingClientRect();ray.setFromCamera(new THREE.Vector2((e.clientX-r.left)/r.width*2-1,-(e.clientY-r.top)/r.height*2+1),camera);if(ray.intersectObject(mesh).length){page=(page+1)%pages;draw(latest,true);}}
 canvas.addEventListener('pointerdown',down);canvas.addEventListener('pointerup',up);draw(initial);
 return {update:draw,attach(){},rect(){return null;},dispose(){canvas.removeEventListener('pointerdown',down);canvas.removeEventListener('pointerup',up);mesh.removeFromParent();mesh.geometry.dispose();material.dispose();texture.dispose();}};
}
