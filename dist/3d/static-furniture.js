import * as THREE from './vendor/three.module.js';

// Fixed furniture only. Characters, live monitor textures, selection rings and hit targets stay dynamic.
export function batchStaticFurniture(scene, roots) {
  scene.updateMatrixWorld(true);
  const groups=new Map();
  for(const root of roots.filter(Boolean))root.traverse(o=>{
    if(!o.isMesh || o.isSkinnedMesh || o.isInstancedMesh || Array.isArray(o.material) || o.material.map || o.material.visible===false)return;
    const m=o.material,g=o.geometry;
    if(!g.parameters)return;
    const key=JSON.stringify([g.type,g.parameters,m.type,m.color?.getHex(),m.emissive?.getHex(),m.emissiveIntensity,m.roughness,m.metalness,m.opacity,m.transparent,m.side,o.castShadow,o.receiveShadow]);
    if(!groups.has(key))groups.set(key,[]);groups.get(key).push(o);
  });
  for(const items of groups.values()){
    if(items.length<2)continue;
    const first=items[0],batch=new THREE.InstancedMesh(first.geometry,first.material,items.length);
    batch.name='fixed-furniture-batch';batch.castShadow=first.castShadow;batch.receiveShadow=first.receiveShadow;
    items.forEach((o,i)=>batch.setMatrixAt(i,o.matrixWorld));batch.instanceMatrix.needsUpdate=true;scene.add(batch);
    items.forEach(o=>o.removeFromParent());
  }
}
