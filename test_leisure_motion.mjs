import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import {LEISURE_SPOTS,eligibleForLeisure,leisurePath,leisureExitPath} from './dist/3d/leisure-routes.js';
import {createBilliardRoom} from './dist/3d/billiard-room.js';
class V{constructor(x=0,y=0,z=0){Object.assign(this,{x,y,z});}set(x,y,z){Object.assign(this,{x,y,z});return this;}}
const source=fs.readFileSync(new URL('./dist/3d/office3d.js',import.meta.url),'utf8');
const c={THREE:{Vector3:V},WALK_SPEED:1.45,sceneConfig:{reducedMotion:false},elapsed:55,LEISURE_SPOTS,eligibleForLeisure,leisurePath,leisureExitPath,units:{},isMeeting:()=>false};vm.createContext(c);
vm.runInContext(source.slice(source.indexOf('  function restoreRig'),source.indexOf('  const clock')),c);
vm.runInContext(source.slice(source.indexOf('  function startLeisure'),source.indexOf('  function scheduleLeisure')),c);
function employee(){const u={state:{mode:'idle'},officePosition:new V(-2.45,0,-2.05),officeSeat:{x:-2.45,z:-2.77,angle:0},meetingSeat:{x:0,z:10,angle:Math.PI},home:{y:-.48},destination:'office',phase:'seated',rest:[],mixer:{stopAllAction(){},update(){}},person:{userData:{},position:new V(0,-.48,-.72),rotation:{y:0},getWorldPosition(v){return v.set(this.position.x+u.officePosition.x,this.position.y,this.position.z+u.officePosition.z);}}};return u;}
function advance(u){let n=0;for(;n<4000&&u.motion;n++){
  const before=u.person.getWorldPosition(new V());c.advanceMotion(u,1/60);const p=u.person.getWorldPosition(new V());
  assert.ok(Math.hypot(p.x-before.x,p.z-before.z)<=1.45/60+.00001,'no horizontal teleport');
  assert.ok(Math.pow(p.x/2.7,2)+Math.pow((p.z-7.3)/2,2)>1,'route cannot cross meeting table');
  assert.ok(!(p.x>6.2&&p.x<7.8&&p.z>6.98&&p.z<9.82),'route cannot cross pool table');
}assert.ok(n<4000,'route completes');}
for(const kind of Object.keys(LEISURE_SPOTS)){
  const u=employee();c.units={a:u};assert.equal(c.startLeisure(u,kind),true);advance(u);
  assert.equal(u.phase,'leisure');const p=u.person.getWorldPosition(new V());assert.ok(Math.abs(p.x-LEISURE_SPOTS[kind].x)<1e-9);assert.ok(Math.abs(p.z-LEISURE_SPOTS[kind].z)<1e-9);
  c.routeToSeat(u,'office');advance(u);assert.equal(u.phase,'seated');assert.equal(u.leisure,null);assert.ok(Math.abs(u.person.position.z+.72)<1e-9);
  const v=employee();c.units={a:v};c.startLeisure(v,kind);for(let i=0;i<150;i++)c.advanceMotion(v,1/60);
  const before=v.person.getWorldPosition(new V());c.routeToSeat(v,'meeting');assert.deepEqual(v.person.getWorldPosition(new V()),before);advance(v);assert.equal(v.phase,'seated');assert.equal(v.destination,'meeting');
}
for(const mode of ['working','handoff','queued','paused','offline'])assert.equal(eligibleForLeisure(mode,false,false),false);
assert.equal(eligibleForLeisure('idle',true,false),false);assert.equal(eligibleForLeisure('waiting',false,true),false);
const u=employee();c.units={a:u};c.startLeisure(u,'pool');advance(u);c.sceneConfig.reducedMotion=true;c.routeToSeat(u,'office');assert.equal(u.phase,'seated');assert.equal(u.leisure,null);
const room=createBilliardRoom();const ball=room.root.getObjectByName('cue-ball');room.update(0,true);for(let i=1;i<40;i++)room.update(i*.1,true);const moved=ball.position.clone();assert.ok(Math.abs(moved.x+.42)>.01,'active shot moves ball');room.update(5,false);room.update(10,false);assert.ok(ball.position.equals(moved),'inactive table must freeze');room.dispose();
console.log('PASS: coffee/rest/pool arrival and return, meeting interruption, no teleport/table crossing, task priority, reduced motion, active/frozen billiard animation.');


