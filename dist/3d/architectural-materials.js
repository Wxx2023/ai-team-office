import * as THREE from './vendor/three.module.js';

// Deterministic, locally authored textures: no remote service or downloaded artwork.
export function createArchitecturalMaterials() {
  let seed=731; const rand=()=>{seed=(1664525*seed+1013904223)>>>0;return seed/4294967296;};
  function texture(kind) {
    const c=document.createElement('canvas');c.width=c.height=512;const g=c.getContext('2d');
    g.fillStyle=kind==='oak'?'#c9b08c':kind==='stone'?'#dedbd3':'#99968d';g.fillRect(0,0,512,512);
    if(kind==='oak'){
      for(let plank=0;plank<8;plank++){
        g.fillStyle=`rgba(${rand()>.5?'255,247,230':'95,66,32'},${.03+rand()*.07})`;g.fillRect(plank*64,0,64,512);
        for(let i=0;i<80;i++) {const x=plank*64+rand()*64;g.strokeStyle=`rgba(91,62,28,${.025+rand()*.065})`;g.lineWidth=.3+rand()*.7;g.beginPath();g.moveTo(x,0);for(let y=0;y<=512;y+=16)g.lineTo(x+Math.sin(y*.018+i)*(.6+rand()*1.3),y);g.stroke();}
        g.fillStyle='rgba(70,55,32,.18)';g.fillRect(plank*64,0,.6,512);g.fillRect(plank*64,(plank%3)*170,64,.7);
      }
    }else{
      for(let i=0;i<22000;i++){const v=rand()>.5?'255,255,255':'70,68,62';g.fillStyle=`rgba(${v},${rand()*.075})`;g.fillRect(rand()*512,rand()*512,kind==='stone'?1.8:.7,kind==='stone'?1.4:2);}
      if(kind==='fabric'){g.strokeStyle='rgba(40,38,33,.06)';for(let i=0;i<512;i+=3){g.beginPath();g.moveTo(i,0);g.lineTo(i,512);g.moveTo(0,i);g.lineTo(512,i);g.stroke();}}
    }
    const t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;t.wrapS=t.wrapT=THREE.RepeatWrapping;t.anisotropy=4;return t;
  }
  const oak=texture('oak'),stone=texture('stone'),fabric=texture('fabric');
  const floor=oak.clone();floor.repeat.set(5,5);floor.needsUpdate=true;
  const rug=fabric.clone();rug.repeat.set(8,8);rug.needsUpdate=true;
  return {
    oak:new THREE.MeshStandardMaterial({map:oak,color:0xf5ead6,roughness:.55}),
    floor:new THREE.MeshStandardMaterial({map:floor,roughness:.64,bumpMap:floor,bumpScale:.009}),
    stone:new THREE.MeshStandardMaterial({map:stone,roughness:.77,bumpMap:stone,bumpScale:.012}),
    plaster:new THREE.MeshStandardMaterial({color:0xf5f2ea,roughness:.93}),
    fabric:new THREE.MeshStandardMaterial({map:fabric,color:0xe1d8c7,roughness:1}),
    rug:new THREE.MeshStandardMaterial({map:rug,color:0xd5d0c3,roughness:1}),
    metal:new THREE.MeshStandardMaterial({color:0xbabdbb,roughness:.29,metalness:.85}),
    dark:new THREE.MeshStandardMaterial({color:0x30322f,roughness:.73}),
    glass:new THREE.MeshPhysicalMaterial({color:0xe6eeee,roughness:.08,metalness:0,transparent:true,opacity:.10,depthWrite:false,clearcoat:1}),
    light:new THREE.MeshBasicMaterial({color:0xfff6df}),
  };
}

export function createOfficeEnvironment(renderer) {
  const env=new THREE.Scene();env.background=new THREE.Color(0xb8b8b2);
  const room=new THREE.Mesh(new THREE.BoxGeometry(30,12,30),new THREE.MeshBasicMaterial({color:0x99968b,side:THREE.BackSide}));env.add(room);
  for(const [x,y,z,w,h,ry] of [[-14,2,0,24,8,Math.PI/2],[14,2,0,24,8,-Math.PI/2],[0,5,-12,20,4,0],[0,5,12,20,4,Math.PI]]) {
    const p=new THREE.Mesh(new THREE.PlaneGeometry(w,h),new THREE.MeshBasicMaterial({color:new THREE.Color(2.5,2.45,2.3)}));p.position.set(x,y,z);p.rotation.y=ry;env.add(p);
  }
  const generator=new THREE.PMREMGenerator(renderer);const target=generator.fromScene(env,.04);generator.dispose();
  env.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});return target;
}
