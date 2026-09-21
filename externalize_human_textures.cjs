// Keep the production CSP intact: glTF images are ordinary same-origin PNG files.
// Embedded images otherwise become blob: URLs inside GLTFLoader.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
function externalizeHumanTextures(input,outputFile){
 if(input.readUInt32LE(0)!==0x46546c67||input.readUInt32LE(4)!==2)throw Error('Expected GLB v2');
 const jsonLength=input.readUInt32LE(12),json=JSON.parse(input.toString('utf8',20,20+jsonLength));
 if(json.buffers?.length!==1)throw Error('Expected one embedded buffer');
 const binOffset=20+jsonLength+8,bin=input.subarray(binOffset);
 const removed=new Set(),textures=[];
 const folder=path.basename(outputFile,'.glb')+'_textures';
 for(const image of json.images||[]){
  if(image.bufferView===undefined)continue;
  if(image.mimeType!=='image/png')throw Error('Expected PNG from the avatar exporter');
  const view=json.bufferViews[image.bufferView],start=view.byteOffset||0;
  const bytes=bin.subarray(start,start+view.byteLength);
  const hash=crypto.createHash('sha256').update(bytes).digest('hex');
  const uri=folder+'/texture-'+hash.slice(0,16)+'.png',file=path.join(path.dirname(outputFile),uri);
  fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,bytes);
  textures.push({uri,bytes:bytes.length,sha256:hash});removed.add(image.bufferView);
  delete image.bufferView;image.uri=uri;
 }
 if(!removed.size)return {buffer:input,textures};
 const indexMap=new Map(),views=[],parts=[];let size=0;
 json.bufferViews.forEach((view,index)=>{
  if(removed.has(index))return;
  const start=view.byteOffset||0,bytes=bin.subarray(start,start+view.byteLength);
  if(bytes.length!==view.byteLength)throw Error('Invalid buffer view');
  indexMap.set(index,views.length);views.push({...view,byteOffset:size});parts.push(bytes);size+=bytes.length;
  const padding=(4-size%4)%4;if(padding){parts.push(Buffer.alloc(padding));size+=padding;}
 });
 json.bufferViews=views;json.buffers[0].byteLength=size;
 function remap(value){if(!value||typeof value!=='object')return;for(const [key,child] of Object.entries(value)){
  if(key==='bufferView'&&Number.isInteger(child)){if(!indexMap.has(child))throw Error('Unexpected reference to removed image buffer');value[key]=indexMap.get(child);}
  else remap(child);
 }}remap(json);
 const raw=Buffer.from(JSON.stringify(json)),jsonBytes=Buffer.concat([raw,Buffer.alloc((4-raw.length%4)%4,0x20)]),binary=Buffer.concat(parts);
 const header=Buffer.alloc(20);header.writeUInt32LE(0x46546c67);header.writeUInt32LE(2,4);header.writeUInt32LE(28+jsonBytes.length+binary.length,8);header.writeUInt32LE(jsonBytes.length,12);header.writeUInt32LE(0x4e4f534a,16);
 const binHeader=Buffer.alloc(8);binHeader.writeUInt32LE(binary.length);binHeader.writeUInt32LE(0x004e4942,4);
 return {buffer:Buffer.concat([header,jsonBytes,binHeader,binary]),textures};
}
module.exports={externalizeHumanTextures};
