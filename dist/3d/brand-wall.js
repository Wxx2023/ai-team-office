import * as THREE from './vendor/three.module.js';

// Crisp lightbox faces in-world; a screen-resolution nameplate only at long range.
export function createBrandWall(root,config,{host,renderer}={}) {
  const group=new THREE.Group();group.name='illuminated-brand-wall';root.add(group);
  const dark=new THREE.MeshStandardMaterial({color:0x16312e,roughness:.48,metalness:.38});
  const bronze=new THREE.MeshStandardMaterial({color:0xbca37a,roughness:.35,metalness:.75});
  const light=new THREE.MeshBasicMaterial({color:0xffe5ba,toneMapped:false});
  const geometry=new THREE.BoxGeometry(1,1,1);
  function box(x,y,z,w,h,d,material){const m=new THREE.Mesh(geometry,material);m.position.set(x,y,z);m.scale.set(w,h,d);group.add(m);return m;}
  box(1,1.88,-7.20,7.25,2.48,.19,bronze);
  box(1,1.88,-7.08,7.12,2.36,.12,dark);
  for(const y of [.78,2.98])box(1,y,-6.998,6.88,.018,.012,light);
  for(const x of [-2.43,4.43])box(x,1.88,-6.998,.014,2.2,.012,bronze);
  const faces=[];
  function lettering(label,y,width,height,color){
    const canvas=document.createElement('canvas');canvas.width=4096;canvas.height=256;
    const ctx=canvas.getContext('2d');ctx.textAlign='center';ctx.textBaseline='middle';
    let size=208;ctx.font=`600 ${size}px "Microsoft YaHei",sans-serif`;
    while(ctx.measureText(label).width>3900&&size>40){size-=4;ctx.font=`600 ${size}px "Microsoft YaHei",sans-serif`;}
    // A restrained halo stays behind a sharp, fully opaque glyph face.
    ctx.fillStyle=color;ctx.shadowColor='#ffd599';ctx.shadowBlur=8;ctx.fillText(label,2048,132);
    ctx.shadowBlur=0;ctx.fillText(label,2048,132);
    const map=new THREE.CanvasTexture(canvas);map.colorSpace=THREE.SRGBColorSpace;
    map.anisotropy=Math.min(16,renderer?.capabilities.getMaxAnisotropy()||4);
    const material=new THREE.MeshBasicMaterial({map,transparent:true,depthWrite:false,toneMapped:false});
    const mesh=new THREE.Mesh(new THREE.PlaneGeometry(width,height),material);mesh.position.set(1,y,-6.97);group.add(mesh);faces.push(mesh);
  }
  const primary=config.companyName||'AI TEAM OFFICE',secondary=config.companySecondaryName||'';
  lettering(primary,secondary?2.36:2.22,6.72,.47,'#fff6e5');
  if(secondary)lettering(secondary,1.79,5.35,.41,'#e8d5b0');
  lettering(config.template==='materials-tech'?'新材料 · 研发 · 产业协同':'企业协作 · 交付 · 决策',1.18,4.2,.23,'#b8d6ca');
  let plate=null,rect=null;
  if(host){
    plate=document.createElement('div');plate.className='office-brand-distance';plate.hidden=true;
    plate.setAttribute('aria-label',primary+(secondary?'，'+secondary:''));
    plate.style.cssText='position:absolute;z-index:3;pointer-events:none;box-sizing:border-box;padding:10px 16px;text-align:center;border:1px solid #c2a778;border-radius:3px;background:linear-gradient(120deg,#122c2af5,#22433ff5);box-shadow:0 3px 18px #11272544,inset 0 1px #fff2;transform:translate(-50%,-50%);';
    const name=document.createElement('div');name.textContent=primary;name.style.cssText='font:600 15px/1.65 "Microsoft YaHei",sans-serif;color:#fff6e5;text-shadow:0 0 7px #ffda9477;overflow-wrap:anywhere;';plate.append(name);
    if(secondary){const sub=document.createElement('div');sub.textContent=secondary;sub.style.cssText='font:500 13px/1.65 "Microsoft YaHei",sans-serif;color:#efddb9;text-shadow:0 0 5px #ffda9455;overflow-wrap:anywhere;';plate.append(sub);}
    host.append(plate);
  }
  const anchor=new THREE.Vector3(),top=new THREE.Vector3(),bottom=new THREE.Vector3();
  return {
    update(camera){
      if(!plate)return;
      const w=host.clientWidth,h=host.clientHeight;
      anchor.set(1,2.08,-6.95).project(camera);top.set(1,2.56,-6.95).project(camera);bottom.set(1,2.16,-6.95).project(camera);
      const glyphHeight=Math.abs(top.y-bottom.y)*h/2;
      const inView=camera.position.z>-6.9&&anchor.z>-1&&anchor.z<1&&Math.abs(anchor.x)<.98&&Math.abs(anchor.y)<.94;
      const show=inView&&glyphHeight<(plate.hidden?15:18);
      plate.hidden=!show;faces.forEach(face=>face.visible=!show);rect=null;
      if(show){
        plate.style.maxWidth=Math.max(120,w-32)+'px';plate.style.width='max-content';
        const pw=plate.offsetWidth,ph=plate.offsetHeight;
        const x=Math.max(pw/2+12,Math.min(w-pw/2-12,(anchor.x*.5+.5)*w));
        const y=Math.max(ph/2+12,Math.min(h-ph/2-12,(-anchor.y*.5+.5)*h));
        plate.style.left=x+'px';plate.style.top=y+'px';rect={l:x-pw/2-6,r:x+pw/2+6,t:y-ph/2-6,b:y+ph/2+6};
      }
    },reservedRect(){return rect;},dispose(){plate?.remove();}
  };
}
