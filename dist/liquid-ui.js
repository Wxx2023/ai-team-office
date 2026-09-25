/* Liquid workspace: local visual effects, no data requests or invented business state. */
(()=>{'use strict';
 if(window.OfficeLiquid)window.OfficeLiquid.destroy();
 const root=document.body,content=document.querySelector('#content');
 const header=document.querySelector('main>header')||document.querySelector('body>header');
 if(!root||!content||!header)return;
 const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const covers=[{id:'dawn',label:'晨雾',src:'/liquid-cover-dawn.svg'},{id:'ocean',label:'深海',src:'/liquid-cover-ocean.svg'},{id:'dusk',label:'暮金',src:'/liquid-cover-dusk.svg'}];
 const storage={get(k){try{return localStorage.getItem('ai-office:liquid:'+k)}catch{return null}},set(k,v){try{localStorage.setItem('ai-office:liquid:'+k,v)}catch{}}};
 let coverIndex=Math.max(0,covers.findIndex(c=>c.id===storage.get('cover'))),preference=storage.get('motion')||'full';
 let frame=0,refreshFrame=0,paletteFrame=0,floatFrame=0,disposed=false,hero=null,scrollY=window.scrollY,visible=new Set(),items=new Set(),palette=null,coverVersion=0;
 const removers=[],images=new Map();
 const on=(target,name,fn,options)=>{target.addEventListener(name,fn,options);removers.push(()=>target.removeEventListener(name,fn,options))};
 root.classList.add('liquid-ui');if(!document.querySelector('.sidebar'))root.classList.add('lq-organizer');
 header.classList.add('lq-header');
 const atmosphere=document.createElement('div');atmosphere.className='lq-atmosphere';atmosphere.setAttribute('aria-hidden','true');atmosphere.innerHTML='<i></i><i></i><i></i>';root.prepend(atmosphere);
 const toggle=document.createElement('button');toggle.type='button';toggle.className='lq-motion-toggle';(header.querySelector('.header-right')||header).append(toggle);
 const filterSvg=document.createElementNS('http://www.w3.org/2000/svg','svg');filterSvg.setAttribute('width','0');filterSvg.setAttribute('height','0');filterSvg.setAttribute('aria-hidden','true');filterSvg.style.position='absolute';filterSvg.innerHTML='<defs><filter id="lq-glass-refraction" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB"><feTurbulence type="fractalNoise" baseFrequency=".015 .085" numOctaves="1" seed="8" result="noise"/><feDisplacementMap in="SourceGraphic" in2="noise" scale="5" xChannelSelector="R" yChannelSelector="G"/></filter></defs>';root.append(filterSvg);
 const refractionEdges=[];if(window.CSS?.supports('backdrop-filter','url("#lq-glass-refraction")')){for(let i=0;i<2;i++){const edge=document.createElement('span');edge.className='lq-refraction-edge';edge.setAttribute('aria-hidden','true');header.append(edge);refractionEdges.push(edge)}}
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.classList.add('lq-float-svg');svg.setAttribute('aria-hidden','true');svg.innerHTML='<circle r="10"/><path d=""/>';root.append(svg);
 const anchorShape=svg.querySelector('circle'),bridge=svg.querySelector('path');
 const floater=document.createElement('button');floater.type='button';floater.className='lq-float';floater.setAttribute('aria-label','交办一件事；可拖动浮标后松手回位');floater.title='交办一件事 · 拖动体验液滴';floater.innerHTML='<strong>交办</strong>';root.append(floater);
 const hint=document.createElement('span');hint.className='lq-float-help';hint.textContent='交办一件事';root.append(hint);
 let anchor={x:0,y:0},point={x:0,y:0},drag=null,spring=0,detached=false,suppressClick=false,anchorRecoil=null;
 function motion(){return preference==='full'&&!reduced.matches}
 function setMotion(value){preference=value==='full'?'full':'simple';storage.set('motion',preference);applyMotion()}
 function applyMotion(){const full=motion();root.dataset.liquidMotion=full?'full':'simple';toggle.textContent=full?'动态视觉':'简洁视觉';toggle.setAttribute('aria-pressed',String(full));toggle.title=reduced.matches?'已遵循系统减少动态效果设置':'切换动态 / 简洁视觉';if(!full){for(const el of items)clearEffect(el);cancelAnimationFrame(spring);cancelAnimationFrame(floatFrame);spring=0;floatFrame=0;if(drag&&floater.hasPointerCapture(drag.id))floater.releasePointerCapture(drag.id);drag=null;detached=false;point={...anchor};paintFloat()}schedule()}
 on(toggle,'click',()=>setMotion(preference==='full'?'simple':'full'));
 on(reduced,'change',applyMotion);
 function makeHero(el){
  if(!el||el.classList.contains('lq-cover'))return;el.classList.add('lq-cover');hero=el;
  const visual=document.createElement('div');visual.className='lq-cover-visual';visual.setAttribute('aria-hidden','true');
  for(let i=0;i<2;i++){const img=document.createElement('img');img.alt='';img.decoding='async';img.src=covers[coverIndex].src;img.className=i===0?'is-current':'';visual.append(img)}
  const options=document.createElement('div');options.className='lq-cover-options';options.setAttribute('aria-label','工作空间封面');options.innerHTML='<span>空间氛围</span>';
  covers.forEach((cover,index)=>{const b=document.createElement('button');b.type='button';b.textContent=cover.label;b.dataset.lqCover=cover.id;b.setAttribute('aria-pressed',String(index===coverIndex));b.addEventListener('click',()=>setCover(index));options.append(b)});
  el.prepend(visual);el.append(options);
 }
 function loadImage(index){if(images.has(index))return images.get(index);const promise=new Promise(resolve=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=()=>resolve(null);img.src=covers[index].src});images.set(index,promise);return promise}
 function sample(img){
  const canvas=document.createElement('canvas');canvas.width=40;canvas.height=14;const ctx=canvas.getContext('2d',{willReadFrequently:true});if(!ctx)return null;
  try{ctx.drawImage(img,0,0,40,14);const {data}=ctx.getImageData(0,0,40,14),zones=[[],[],[]];for(let y=0;y<14;y++)for(let x=0;x<40;x++){const i=(y*40+x)*4;if(data[i+3]<180)continue;zones[Math.min(2,Math.floor(x/14))].push([data[i],data[i+1],data[i+2]])}return zones.map(zone=>[0,1,2].map(k=>Math.round(zone.reduce((sum,p)=>sum+p[k],0)/Math.max(1,zone.length))))}catch{return null}
 }
 async function setCover(index){
  index=typeof index==='string'?covers.findIndex(c=>c.id===index):index;if(!Number.isInteger(index)||index<0||index>=covers.length)return;
  coverIndex=index;storage.set('cover',covers[index].id);const version=++coverVersion;const img=await loadImage(index);if(disposed||version!==coverVersion||!img)return;
  const colors=sample(img);if(colors){cancelAnimationFrame(paletteFrame);const from=palette||colors,start=performance.now();function tint(time){if(disposed)return;const progress=motion()?clamp((time-start)/1100,0,1):1,t=progress*progress*(3-2*progress);palette=colors.map((row,i)=>row.map((value,k)=>Math.round(from[i][k]+(value-from[i][k])*t)));for(let i=0;i<3;i++)root.style.setProperty('--lq-'+['a','b','c'][i],palette[i].join(','));if(progress<1)paletteFrame=requestAnimationFrame(tint);else paletteFrame=0}tint(start)}
  if(hero?.isConnected){const imgs=hero.querySelectorAll('.lq-cover-visual img'),current=hero.querySelector('.lq-cover-visual img.is-current'),next=[...imgs].find(x=>x!==current)||imgs[0];next.src=covers[index].src;next.classList.add('is-current');if(current&&current!==next)current.classList.remove('is-current');hero.querySelectorAll('[data-lq-cover]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.lqCover===covers[index].id)))}schedule();
 }
 function clearEffect(el){for(const key of ['--lq-turn','--lq-scale','--lq-bright','--lq-blur','--lq-opacity'])el.style.removeProperty(key)}
 const observer='IntersectionObserver'in window?new IntersectionObserver(entries=>{for(const entry of entries){if(entry.isIntersecting)visible.add(entry.target);else{visible.delete(entry.target);clearEffect(entry.target)}}schedule()},{rootMargin:'120px'}):null;
 function refresh(){
  refreshFrame=0;if(disposed)return;hero=content.querySelector(':scope>.heading');makeHero(hero);
  // Only inspection lists curve. Forms, approvals, business decision cards and
  // dialog content are intentionally excluded, even when a selector evolves.
  const next=new Set([...content.querySelectorAll('.boss-person,.role-card,.task-row,.role-line,.project-card')].filter(el=>!el.closest('form,dialog,.approval-card,.boss-decision,.decision-card')&&!el.querySelector('form,input,textarea,select,[data-approval],[data-decision]')));
  for(const el of items)if(!next.has(el)){observer?.unobserve(el);visible.delete(el);el.classList.remove('lq-cylinder');clearEffect(el)}
  for(const el of next)if(!items.has(el)){el.classList.add('lq-cylinder');if(observer)observer.observe(el);else visible.add(el)}items=next;
  root.classList.toggle('lq-modal-open',!!document.querySelector('dialog[open]'));placeAnchor();schedule();
 }
 function queueRefresh(){if(!refreshFrame&&!disposed)refreshFrame=requestAnimationFrame(refresh)}
 const mutation=new MutationObserver(records=>{if(records.some(r=>r.type==='childList'&&[...r.addedNodes,...r.removedNodes].some(n=>n.nodeType===1&&!n.classList?.contains('lq-cover-visual')&&!n.classList?.contains('lq-cover-options'))))queueRefresh()});mutation.observe(content,{childList:true,subtree:true});
 const dialogObserver=new MutationObserver(()=>{root.classList.toggle('lq-modal-open',!!document.querySelector('dialog[open]'))});dialogObserver.observe(root,{subtree:true,attributes:true,attributeFilter:['open']});
 const themeObserver=new MutationObserver(schedule);themeObserver.observe(root,{attributes:true,attributeFilter:['data-theme']});
 function luminance(rgb){return (rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722)/255}
 function headerTone(){
  const rect=header.getBoundingClientRect(),sampleX=clamp(rect.left+rect.width*.55,0,innerWidth-1),sampleY=clamp(rect.bottom+2,0,innerHeight-1);let bright=root.dataset.theme==='light'||root.classList.contains('lq-organizer');
  const under=document.elementsFromPoint(sampleX,sampleY).find(el=>!header.contains(el)&&!el.closest('.lq-float,.lq-float-svg,.lq-float-help,.lq-atmosphere'));
  if(under?.closest('.lq-cover'))bright=palette?luminance(palette[0])>.65:false;
  else if(under){for(let el=under;el&&el!==root;el=el.parentElement){const color=getComputedStyle(el).backgroundColor.match(/[\d.]+/g);if(color&&color.length>=3&&(color.length===3||Number(color[3])>.7)){bright=luminance(color.map(Number))>.55;break}}}
  root.style.setProperty('--lq-head-bg',bright?'243,250,252':'10,29,44');root.style.setProperty('--lq-head-ink',bright?'#173b4c':'#eaf6fc');root.style.setProperty('--lq-head-sub',bright?'#456477':'#b6cbd7');header.dataset.tone=bright?'light':'dark';
 }
 function schedule(){if(!frame&&!disposed&&!document.hidden)frame=requestAnimationFrame(update)}
 function update(){
  frame=0;if(disposed)return;scrollY=window.scrollY;const full=motion(),vh=innerHeight;
  root.style.setProperty('--lq-shine',(35+Math.sin(scrollY/380)*34).toFixed(1)+'%');root.style.setProperty('--lq-edge',(0.22+Math.min(scrollY/500,.5)).toFixed(2));headerTone();
  if(full){[...atmosphere.children].forEach((el,i)=>{const depth=clamp(scrollY/1700,0,1);el.style.transform=`translate3d(0,${-Math.min(scrollY,1800)*[.025,.06,.115][i]}px,0)`;el.style.filter=`blur(${[76,52,30][i]+depth*[16,10,4][i]}px) brightness(${[.76,.91,1.09][i]-depth*[.15,.09,.04][i]})`});
   if(hero?.isConnected){const rect=hero.getBoundingClientRect(),distance=Math.max(0,header.getBoundingClientRect().bottom-rect.top);hero.style.setProperty('--lq-cover-shift',Math.min(distance*.18,65)+'px');hero.style.setProperty('--lq-cover-blur',Math.min(distance/220,1.5)+'px');hero.style.setProperty('--lq-cover-light',Math.max(.83,1-distance/3000))}
   for(const el of visible){if(!el.isConnected)continue;const rect=el.getBoundingClientRect(),normalized=clamp(((rect.top+rect.bottom)/2-vh*.54)/(vh*.54),-1,1),edge=clamp((Math.abs(normalized)-.28)/.72,0,1),curve=edge*edge;el.style.setProperty('--lq-turn',(-Math.sign(normalized)*curve*44).toFixed(2)+'deg');el.style.setProperty('--lq-scale',(1-curve*.14).toFixed(4));el.style.setProperty('--lq-bright',(1-curve*.24).toFixed(3));el.style.setProperty('--lq-blur',(Math.max(0,edge-.72)*2).toFixed(2)+'px');el.style.setProperty('--lq-opacity',(1-curve*.72).toFixed(3))}
  }if(!drag&&!spring)placeAnchor();
 }
 function unsafeAt(x,y){const important='button,input,select,textarea,a,[role=button],summary,form,.boss-status-strip,.stats,.stat,.metric,.boss-metrics,.report,.boss-document,.source-line,td,th,p,h1,h2,h3,small,strong,.task-info,.file,.todo';return [[x,y],[x-24,y],[x+24,y],[x,y-24],[x,y+24],[x-18,y-18],[x-18,y+18]].some(([px,py])=>document.elementsFromPoint(clamp(px,0,innerWidth-1),clamp(py,0,innerHeight-1)).some(el=>!el.closest('.lq-float,.lq-float-svg,.lq-float-help')&&el.closest(important)))}
 function placeAnchor(){if(drag||spring)return;const vv=window.visualViewport,w=vv?.width||innerWidth,h=vv?.height||innerHeight,offset=vv?.offsetTop||0;const x=clamp(w-42,35,w-35),candidates=[h+offset-48,h+offset-118].filter(y=>y>100);const safe=candidates.find(y=>!unsafeAt(x,y));const occluded=safe===undefined;floater.hidden=occluded;svg.toggleAttribute('hidden',occluded);hint.hidden=occluded;if(occluded)return;anchor={x,y:safe};point={...anchor};paintFloat();hint.style.left=Math.max(12,anchor.x-166)+'px';hint.style.top=anchor.y-12+'px';}
 function paintFloat(){const radius=floater.offsetWidth/2;floater.style.transform=`translate3d(${point.x-radius}px,${point.y-radius}px,0)`;const dx=point.x-anchor.x,dy=point.y-anchor.y,d=Math.hypot(dx,dy);anchorShape.setAttribute('cx',anchor.x);anchorShape.setAttribute('cy',anchor.y);anchorShape.setAttribute('r',detached?'8':String(Math.max(3,10-d*.055)));floater.classList.toggle('is-detached',detached);hint.style.opacity=drag||spring?'0':'1';
  if(!motion()||!drag||detached||d<4){bridge.setAttribute('d','');return}const nx=-dy/d,ny=dx/d,r0=Math.max(3,10-d*.055),r1=radius*.8,midX=(anchor.x+point.x)*.5,midY=(anchor.y+point.y)*.5,neck=Math.max(1,12-d*.1);
  const a=[anchor.x+nx*r0,anchor.y+ny*r0],b=[point.x+nx*r1,point.y+ny*r1],c=[point.x-nx*r1,point.y-ny*r1],e=[anchor.x-nx*r0,anchor.y-ny*r0];bridge.setAttribute('d',`M${a} Q${midX+nx*neck},${midY+ny*neck} ${b} L${c} Q${midX-nx*neck},${midY-ny*neck} ${e}Z`);
 }
 on(floater,'pointerdown',event=>{if(event.button!==0)return;cancelAnimationFrame(spring);anchorRecoil?.cancel();spring=0;drag={id:event.pointerId,x:event.clientX,y:event.clientY,px:point.x,py:point.y,moved:false};detached=false;suppressClick=false;floater.setPointerCapture(event.pointerId)});
 on(floater,'pointermove',event=>{if(!drag||event.pointerId!==drag.id)return;const dx=event.clientX-drag.x,dy=event.clientY-drag.y;if(Math.hypot(dx,dy)>6)drag.moved=true;point={x:clamp(drag.px+dx,32,innerWidth-32),y:clamp(drag.py+dy,90,innerHeight-32)};if(!detached&&Math.hypot(point.x-anchor.x,point.y-anchor.y)>118){detached=true;if(motion()&&anchorShape.animate)anchorRecoil=anchorShape.animate([{transform:'scale(.55)',opacity:1},{transform:'scale(1.25)',opacity:1,offset:.35},{transform:'scale(.85)',opacity:.9,offset:.65},{transform:'scale(0)',opacity:0}],{duration:520,easing:'ease-out',fill:'forwards'})}if(!floatFrame)floatFrame=requestAnimationFrame(()=>{floatFrame=0;paintFloat()})});
 function release(event){if(!drag||event.pointerId!==drag.id)return;suppressClick=drag.moved||event.type==='pointercancel';drag=null;if(floater.hasPointerCapture(event.pointerId))floater.releasePointerCapture(event.pointerId);bridge.setAttribute('d','');if(!motion()){point={...anchor};detached=false;paintFloat();return}let vx=0,vy=0,last=performance.now();function tick(time){const dt=Math.min(2,(time-last)/16.667);last=time;vx=(vx+(anchor.x-point.x)*.16*dt)*Math.pow(.7,dt);vy=(vy+(anchor.y-point.y)*.16*dt)*Math.pow(.7,dt);point.x+=vx*dt;point.y+=vy*dt;paintFloat();if(Math.hypot(point.x-anchor.x,point.y-anchor.y)<.3&&Math.hypot(vx,vy)<.3){spring=0;point={...anchor};detached=false;paintFloat();placeAnchor()}else spring=requestAnimationFrame(tick)}spring=requestAnimationFrame(tick)}
 on(floater,'pointerup',release);on(floater,'pointercancel',release);
 on(floater,'click',event=>{if(suppressClick&&event.detail!==0){suppressClick=false;event.preventDefault();return}if(document.querySelector('.sidebar')){location.hash='delegate';window.scrollTo({top:0,behavior:'instant'})}else location.assign('/#delegate')});
 on(window,'scroll',schedule,{passive:true});on(window,'resize',()=>{queueRefresh();schedule()},{passive:true});on(window.visualViewport||window,'resize',schedule,{passive:true});on(window,'hashchange',queueRefresh);on(document,'focusin',event=>{if(event.target.closest('input,textarea,select'))hint.style.opacity='0'});on(document,'visibilitychange',()=>{if(document.hidden){cancelAnimationFrame(frame);frame=0}else schedule()});
 const resize='ResizeObserver'in window?new ResizeObserver(schedule):null;resize?.observe(content);
 function destroy(){disposed=true;cancelAnimationFrame(frame);cancelAnimationFrame(refreshFrame);cancelAnimationFrame(spring);cancelAnimationFrame(paletteFrame);cancelAnimationFrame(floatFrame);anchorRecoil?.cancel();mutation.disconnect();dialogObserver.disconnect();themeObserver.disconnect();observer?.disconnect();resize?.disconnect();removers.forEach(fn=>fn());for(const el of items){el.classList.remove('lq-cylinder');clearEffect(el)}document.querySelectorAll('.lq-cover').forEach(el=>{el.classList.remove('lq-cover');el.querySelector('.lq-cover-visual')?.remove();el.querySelector('.lq-cover-options')?.remove();for(const key of ['--lq-cover-shift','--lq-cover-blur','--lq-cover-light'])el.style.removeProperty(key)});[atmosphere,toggle,svg,floater,hint,filterSvg,...refractionEdges].forEach(el=>el.remove());root.classList.remove('liquid-ui','lq-organizer','lq-modal-open');delete root.dataset.liquidMotion;header.classList.remove('lq-header');delete header.dataset.tone;for(const key of ['a','b','c','head-bg','head-ink','head-sub','shine','edge'])root.style.removeProperty('--lq-'+key);delete window.OfficeLiquid}
 on(window,'pagehide',event=>{if(!event.persisted)destroy()});window.OfficeLiquid={destroy,setMotion,setCover,get state(){return{motion:motion()?'full':'simple',cover:covers[coverIndex].id,palette,visible:visible.size,curved:items.size,dragging:!!drag,detached,floatVisible:!floater.hidden,headerTone:header.dataset.tone}}};
 applyMotion();refresh();setCover(coverIndex);
})();
