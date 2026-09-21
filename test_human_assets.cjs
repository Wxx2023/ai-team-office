const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const meta=JSON.parse(fs.readFileSync('dist/3d/models/humans/GENERATED.json'));
for(const record of meta.files){
 const bytes=fs.readFileSync(record.file);assert.equal(bytes.readUInt32LE(8),bytes.length);
 assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),record.sha256);
 const jsonLength=bytes.readUInt32LE(12),gltf=JSON.parse(bytes.toString('utf8',20,20+jsonLength));
 assert.equal(gltf.images.length,3);assert.equal(record.textures.length,3);
 for(const image of gltf.images){
  assert.equal(image.bufferView,undefined,'No embedded image may create a blob URL');
  assert.match(image.uri,/^Business_(Male|Female)_01_textures\/texture-[a-f0-9]{16}\.png$/);
  const texture=fs.readFileSync(path.join(path.dirname(record.file),image.uri));
  assert.equal(texture.subarray(1,4).toString(),'PNG');
  assert.equal(crypto.createHash('sha256').update(texture).digest('hex'),record.textures.find(t=>t.uri===image.uri).sha256);
 }
 const binaryLength=bytes.readUInt32LE(20+jsonLength);
 assert.equal(gltf.buffers[0].byteLength,binaryLength);
 for(const view of gltf.bufferViews)assert.ok((view.byteOffset||0)+view.byteLength<=binaryLength);
 for(const accessor of gltf.accessors)if(accessor.bufferView!==undefined)assert.ok(gltf.bufferViews[accessor.bufferView]);
 for(const material of gltf.materials){const texture=material.pbrMetallicRoughness?.baseColorTexture;assert.ok(texture);assert.ok(gltf.images[gltf.textures[texture.index].source]);}
 assert.ok(gltf.animations.some(a=>a.name==='walk'),'Preserve skeletal animations');
}
console.log('PASS: two GLBs, six hashed same-origin PNGs, material references, geometry buffers and walk clips.');
