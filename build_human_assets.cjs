// Reproducible local conversion. Reads only pinned, licensed Rocketbox sources.
const {chromium}=require('playwright');
const {browserPath,baseUrl}=require('./qa_environment.cjs');
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {externalizeHumanTextures}=require('./externalize_human_textures.cjs');
(async()=>{
 const browser=await chromium.launch({executablePath:browserPath,headless:true});
 try {
  const page=await browser.newPage();
  await page.route('**/*.fbx',route=>{
   const name=path.basename(new URL(route.request().url()).pathname);
   if(!/^Business_(Male|Female)_01\.fbx$/.test(name))return route.abort();
   return route.fulfill({contentType:'application/octet-stream',body:fs.readFileSync(path.join(__dirname,'dist/3d/models/humans',name.replace('.fbx',''),name))});
  });
  await page.route('**/human-build',r=>r.fulfill({contentType:'text/html',body:'<!doctype html><title>Local licensed avatar conversion</title>'}));
  await page.goto(baseUrl+'/human-build');
  const records=[];
  for(const [name,prefix] of [['Business_Male_01','m005'],['Business_Female_01','f014']]) {
   const result=await page.evaluate(async({name,prefix})=>{
    const T=await import('/3d/vendor/three.module.js');
    const {FBXLoader}=await import('/3d/vendor/FBXLoader.js');
    const {GLTFExporter}=await import('/3d/vendor/GLTFExporter.js');
    const {poseHumanStanding,createHumanWalk}=await import('/3d/human-rig.js');
    const base='/3d/models/humans/'+name+'/';
    // Do not request the historical absolute TGA paths or absent specular maps.
    const manager=new T.LoadingManager();manager.setURLModifier(u=>u.endsWith('.fbx')?u:base+prefix+'_body_color.png');
    const source=await new FBXLoader(manager).loadAsync(base+name+'.fbx');
    const textures={};for(const part of ['body','head','opacity']){
     const tex=await new T.TextureLoader().loadAsync(base+prefix+'_'+part+'_color.png');tex.colorSpace=T.SRGBColorSpace;textures[part]=tex;
    }
    const rename={Pelvis:'Hips',Spine:'Spine',Spine1:'Spine1',Spine2:'Spine2',Neck:'Neck',Head:'Head'};
    for(const [s,side] of [['L','Left'],['R','Right']])for(const [a,b] of Object.entries({Thigh:'UpLeg',Calf:'Leg',Foot:'Foot',Toe0:'ToeBase',Clavicle:'Shoulder',UpperArm:'Arm',Forearm:'ForeArm',Hand:'Hand'}))rename[s+'_'+a]=side+b;
    source.traverse(o=>{
     if(o.isBone){const k=o.name.replace(/^Bip01_/,'');if(rename[k])o.name=rename[k];}
     if(o.isMesh){o.material=(Array.isArray(o.material)?o.material:[o.material]).map(m=>{const part=m.name.includes('head')?'head':m.name.includes('opacity')?'opacity':'body';return new T.MeshStandardMaterial({name:prefix+'_'+part,map:textures[part],color:0xffffff,roughness:.88,metalness:0,alphaTest:part==='opacity'?.45:0,side:part==='opacity'?T.DoubleSide:T.FrontSide})});}
    });
    const root=new T.Group();root.name=name;source.scale.setScalar(.01);root.add(source);root.updateMatrixWorld(true);
    // Preserve world bind transforms while separating hips from breathing and arms from head turns.
    for(const side of ['Left','Right']){root.getObjectByName('Hips').attach(root.getObjectByName(side+'UpLeg'));root.getObjectByName('Spine2').attach(root.getObjectByName(side+'Shoulder'));}
    poseHumanStanding(root);
    const box=new T.Box3().setFromObject(root,true);source.position.y-=box.min.y;
    root.updateMatrixWorld(true);root.userData={avatar:'rocketbox',source:name,license:'MIT'};
    const animation=createHumanWalk(root);
    const data=await new GLTFExporter().parseAsync(root,{binary:true,animations:[animation],onlyVisible:true});
    return {bytes:Array.from(new Uint8Array(data)),height:new T.Box3().setFromObject(root,true).getSize(new T.Vector3()).y};
   },{name,prefix});
   const file=path.join('dist/3d/models/humans',name+'.glb');
   const {buffer:buf,textures}=externalizeHumanTextures(Buffer.from(result.bytes),file);fs.writeFileSync(file,buf);
   records.push({file,bytes:buf.length,height:result.height,sha256:crypto.createHash('sha256').update(buf).digest('hex'),textures});
  }
  fs.writeFileSync('dist/3d/models/humans/GENERATED.json',JSON.stringify({converter:'build_human_assets.cjs',three:'r160',changes:['centimeters to meters','preserved bind transforms','canonical joint names','authored walk cycle','PBR color and alpha materials','external same-origin PNG textures for production CSP'],files:records},null,2));console.log(JSON.stringify(records,null,2));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
