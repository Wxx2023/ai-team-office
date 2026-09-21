import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import {Quaternion,Vector3} from './dist/3d/vendor/three.module.js';
const source=fs.readFileSync(new URL('./dist/3d/office3d.js',import.meta.url),'utf8');
class V {constructor(x=0,y=0,z=0){this.x=x;this.y=y;this.z=z;}set(x,y,z){Object.assign(this,{x,y,z});return this;}copy(v){return this.set(v.x,v.y,v.z);}}
const context={THREE:{Vector3:V},WALK_SPEED:1.45,sceneConfig:{reducedMotion:false},poseSeatedBones(){}};
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('  function restoreRig'),source.indexOf('  const clock')),context);
function employee(){const u={officePosition:new V(-2.45,0,-2.05),officeSeat:{x:-2.45,z:-2.77,angle:0},meetingSeat:{x:0,z:10,angle:Math.PI},home:{y:-.48},destination:'office',phase:'seated',rest:[],mixer:{stopAllAction(){},update(){}},person:{userData:{},position:new V(0,-.48,-.72),rotation:{y:0},getWorldPosition(v){return v.set(this.position.x+u.officePosition.x,this.position.y,this.position.z+u.officePosition.z)}}};return u;}
function run(u){for(let i=0;i<3000&&u.motion;i++)context.advanceMotion(u,1/60);assert.equal(u.phase,'seated');}
const u=employee();context.routeToSeat(u,'meeting');assert.equal(u.phase,'standing');run(u);assert.ok(Math.abs(u.person.position.z+u.officePosition.z-10)<1e-9);assert.equal(u.person.rotation.y,Math.PI);assert.equal(u.officePosition.z,-2.05);
context.routeToSeat(u,'office');run(u);assert.ok(Math.abs(u.person.position.x)<1e-9);assert.ok(Math.abs(u.person.position.z+.72)<1e-9);
context.routeToSeat(u,'meeting');for(let i=0;i<150;i++)context.advanceMotion(u,1/60);const before=u.person.getWorldPosition(new V());context.routeToSeat(u,'office');const after=u.person.getWorldPosition(new V());assert.deepEqual(after,before,'reversing a journey must not teleport');run(u);
context.sceneConfig.reducedMotion=true;context.routeToSeat(u,'meeting');assert.equal(u.phase,'seated');assert.equal(u.motion,null);
console.log('PASS: office→meeting→office, stationary furniture coordinates, reversal continuity, reduced motion.');
for(let seat=0;seat<9;seat++){
 const v=employee(),a=seat*2*Math.PI/9;v.meetingSeat={x:Math.sin(a)*3.45,z:7.3+Math.cos(a)*2.7,angle:0};
 context.sceneConfig.reducedMotion=true;context.routeToSeat(v,'meeting');context.sceneConfig.reducedMotion=false;
 context.routeToSeat(v,'office');
 for(let frame=0;frame<4000&&v.motion;frame++){context.advanceMotion(v,1/60);const p=v.person.getWorldPosition(new V());const table=Math.pow(p.x/2.7,2)+Math.pow((p.z-7.3)/2,2);assert.ok(table>1,`seat ${seat}: return crossed table at ${p.x}, ${p.z}`);}
 assert.equal(v.phase,'seated');
}
console.log('PASS: all 9 meeting seats exit around the table without crossing its footprint.');

// A real quaternion joint catches pose snaps that position-only stubs cannot detect.
context.sceneConfig.reducedMotion=false;
const actor=employee(),standing=new Quaternion(),office=new Quaternion().setFromAxisAngle(new Vector3(1,0,0),1.1),meeting=new Quaternion().setFromAxisAngle(new Vector3(0,0,1),.7);
const joint={position:new V(),scale:new V(1,1,1),quaternion:office.clone()};
actor.rest=[{b:joint,p:joint.position,s:joint.scale,q:standing,office,meeting,seated:office.clone()}];
context.routeToSeat(actor,'meeting');assert.ok(joint.quaternion.angleTo(office)<1e-7,'starting a route must retain current seated pose');
context.advanceMotion(actor,.22);const partial=joint.quaternion.clone(),height=actor.person.position.y;
context.routeToSeat(actor,'office');context.advanceMotion(actor,0);
assert.ok(joint.quaternion.angleTo(partial)<1e-7,'reversing during standing must retain current pose');assert.equal(actor.person.position.y,height);
context.routeToSeat(actor,'meeting');
for(let n=0;n<3000&&actor.phase!=='sitting';n++)context.advanceMotion(actor,1/60);
assert.equal(actor.phase,'sitting');context.advanceMotion(actor,.849);const beforeLanding=joint.quaternion.clone();context.advanceMotion(actor,.002);
assert.equal(actor.phase,'seated');assert.ok(joint.quaternion.angleTo(meeting)<1e-7,'land directly in the destination meeting pose');
assert.ok(beforeLanding.angleTo(joint.quaternion)<.001,'final frame must not snap from office to meeting arms');
context.routeToSeat(actor,'office');run(actor);assert.ok(joint.quaternion.angleTo(office)<1e-7);
console.log('PASS: actual joint continuity on departure, mid-rise reversal, destination sitting and final landing.');
