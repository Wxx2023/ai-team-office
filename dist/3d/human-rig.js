import * as T from './vendor/three.module.js';

export const humanBone = (root, name) => root.getObjectByName(name);
const v = (x,y,z) => new T.Vector3(x,y,z);

// Aim in the avatar's coordinate system, preserving the imported bind axes.
// Rocketbox's 3ds Max joints cannot use Mixamo's absolute Euler angles.
function aim(root, name, childName, direction) {
  const b=humanBone(root,name), c=humanBone(root,childName);
  if(!b || !c)return;
  root.updateWorldMatrix(true,true);
  const from=c.getWorldPosition(v()).sub(b.getWorldPosition(v())).normalize();
  const to=direction.clone().applyQuaternion(root.getWorldQuaternion(new T.Quaternion())).normalize();
  const delta=new T.Quaternion().setFromUnitVectors(from,to);
  const world=b.getWorldQuaternion(new T.Quaternion()).premultiply(delta);
  b.quaternion.copy(b.parent.getWorldQuaternion(new T.Quaternion()).invert().multiply(world));
  b.updateWorldMatrix(false,true);
}

export function poseHumanStanding(root) {
  for(const [side,sign] of [['Left',1],['Right',-1]]) {
    aim(root,side+'Arm',side+'ForeArm',v(sign*.08,-1,.04));
    aim(root,side+'ForeArm',side+'Hand',v(0,-1,.12));
  }
}

export function poseHumanSeated(root) {
  for(const [side,sign] of [['Left',1],['Right',-1]]) {
    const foot=humanBone(root,side+'Foot');
    const flat=foot.getWorldQuaternion(new T.Quaternion());
    aim(root,side+'UpLeg',side+'Leg',v(sign*.035,-.15,1));
    aim(root,side+'Leg',side+'Foot',v(0,-1,0));
    foot.quaternion.copy(foot.parent.getWorldQuaternion(new T.Quaternion()).invert().multiply(flat));
  }
  root.updateWorldMatrix(true,true);
  root.updateMatrixWorld(true); // Refresh attached skin bind inverses before measuring deformed soles.
  const floor=new T.Box3().setFromObject(root,true).min.y-root.getWorldPosition(v()).y;
  const inverse=root.getWorldQuaternion(new T.Quaternion()).invert();
  for(const [side,sign] of [['Left',1],['Right',-1]]) {
    // Analytic two-bone reach: both body proportions meet the same keyboard height.
    const shoulder=humanBone(root,side+'Arm').getWorldPosition(v());
    const elbow=humanBone(root,side+'ForeArm').getWorldPosition(v());
    const wrist=humanBone(root,side+'Hand').getWorldPosition(v());
    const lap=root.userData.seatKind==='meeting';
    const target=root.localToWorld(v(sign*.14,floor+(lap?.67:.815),lap?.26:.40));
    const l1=shoulder.distanceTo(elbow),l2=elbow.distanceTo(wrist),dir=target.clone().sub(shoulder);
    const distance=Math.min(dir.length(),l1+l2-.001);dir.normalize();
    const along=(l1*l1-l2*l2+distance*distance)/(2*distance);
    const bend=v(0,-1,0).addScaledVector(dir,dir.y).normalize();
    const elbowTarget=shoulder.clone().addScaledVector(dir,along).addScaledVector(bend,Math.sqrt(Math.max(0,l1*l1-along*along)));
    aim(root,side+'Arm',side+'ForeArm',elbowTarget.sub(shoulder).applyQuaternion(inverse));
    const actualElbow=humanBone(root,side+'ForeArm').getWorldPosition(v());
    aim(root,side+'ForeArm',side+'Hand',target.sub(actualElbow).applyQuaternion(inverse));
    aim(root,side+'Hand','Bip01_'+(sign===1?'L':'R')+'_Finger2',v(-sign*.08,-.12,1));
    const hand=humanBone(root,side+'Hand'),prefix='Bip01_'+(sign===1?'L':'R')+'_';
    const origin=hand.getWorldPosition(v());
    const index=humanBone(root,prefix+'Finger1').getWorldPosition(v()).sub(origin);
    const pinky=humanBone(root,prefix+'Finger4').getWorldPosition(v()).sub(origin);
    const axis=humanBone(root,prefix+'Finger2').getWorldPosition(v()).sub(origin).normalize();
    const normal=index.cross(pinky).normalize();
    const up=v(0,sign,0).applyQuaternion(root.getWorldQuaternion(new T.Quaternion()));
    normal.addScaledVector(axis,-normal.dot(axis)).normalize();up.addScaledVector(axis,-up.dot(axis)).normalize();
    const angle=Math.atan2(axis.dot(normal.clone().cross(up)),normal.dot(up));
    const world=hand.getWorldQuaternion(new T.Quaternion()).premultiply(new T.Quaternion().setFromAxisAngle(axis,angle));
    hand.quaternion.copy(hand.parent.getWorldQuaternion(new T.Quaternion()).invert().multiply(world));
  }
  root.updateWorldMatrix(true,true);
}

// Authored walking cycle; keep neutral anatomical axes and bake to GLB once.
export function createHumanWalk(root) {
  const bones=[];root.traverse(b=>{if(b.isBone)bones.push({b,q:b.quaternion.clone(),values:[]})});
  const times=[];
  for(let i=0;i<=32;i++) {
    bones.forEach(r=>r.b.quaternion.copy(r.q));
    const t=i/32;times.push(t);
    for(const [side,sign] of [['Left',1],['Right',-1]]) {
      root.updateWorldMatrix(true,true);
      const foot=humanBone(root,side+'Foot'),flat=foot.getWorldQuaternion(new T.Quaternion());
      const a=Math.sin(t*Math.PI*2)*.46*sign;
      const knee=Math.max(0,Math.cos(t*Math.PI*2)*sign)*.68;
      aim(root,side+'UpLeg',side+'Leg',v(sign*.025,-Math.cos(a),Math.sin(a)));
      aim(root,side+'Leg',side+'Foot',v(0,-Math.cos(a-knee),Math.sin(a-knee)));
      foot.quaternion.copy(foot.parent.getWorldQuaternion(new T.Quaternion()).invert().multiply(flat));
      aim(root,side+'Arm',side+'ForeArm',v(sign*.08,-1,-Math.sin(a)*.58));
      aim(root,side+'ForeArm',side+'Hand',v(0,-.92,.25-Math.sin(a)*.25));
    }
    bones.forEach(r=>r.values.push(...r.b.quaternion.toArray()));
  }
  bones.forEach(r=>r.b.quaternion.copy(r.q));root.updateWorldMatrix(true,true);
  return new T.AnimationClip('walk',1,bones.map(r=>new T.QuaternionKeyframeTrack(r.b.name+'.quaternion',times,r.values)));
}

// Small additive motions retain each character's seated pose and bind orientation.
export function animateHumanSeated(unit,time,busy,inMeeting) {
  const wave=Math.sin(time*(busy?2.5:1.25)+unit.seed);
  for(const r of unit.rest)r.b.quaternion.copy(r.seated);
  const rotate=(name,axis,angle)=>{
    const b=humanBone(unit.person,name);if(!b)return;
    unit.person.updateWorldMatrix(true,true);
    const worldAxis=axis.applyQuaternion(unit.person.getWorldQuaternion(new T.Quaternion()));
    const localAxis=worldAxis.applyQuaternion(b.parent.getWorldQuaternion(new T.Quaternion()).invert());
    b.quaternion.premultiply(new T.Quaternion().setFromAxisAngle(localAxis,angle));
  };
  rotate('Spine1',v(1,0,0),wave*.008);
  rotate('Head',v(0,1,0),Math.sin(time*.44+unit.seed)*(busy?.035:.12));
  rotate('Head',v(1,0,0),wave*.018);
  if(busy)for(const [side,sign] of [['Left',1],['Right',-1]]) {
    rotate(side+'ForeArm',v(1,0,0),Math.sin(time*(inMeeting?2.4:8)+sign)* (inMeeting?.085:.018));
    rotate(side+'Hand',v(1,0,0),Math.sin(time*9+sign)*.026);
  }
}

// Leisure is a visual state only. Use anatomical IK rather than bind-axis guesses.
export function poseHumanLeisure(unit,time,kind) {
  const root=unit.person;
  for(const r of unit.rest)r.b.quaternion.copy(kind==='rest'?r.meeting:r.q);
  const rotate=(name,angle)=>{
    const b=humanBone(root,name);if(!b)return;
    root.updateWorldMatrix(true,true);
    const axis=v(1,0,0).applyQuaternion(root.getWorldQuaternion(new T.Quaternion())).applyQuaternion(b.parent.getWorldQuaternion(new T.Quaternion()).invert());
    b.quaternion.premultiply(new T.Quaternion().setFromAxisAngle(axis,angle));
  };
  function reach(side,targetLocal){
    root.updateWorldMatrix(true,true);
    const shoulder=humanBone(root,side+'Arm').getWorldPosition(v()),elbow=humanBone(root,side+'ForeArm').getWorldPosition(v()),hand=humanBone(root,side+'Hand').getWorldPosition(v());
    const target=root.localToWorld(targetLocal),l1=shoulder.distanceTo(elbow),l2=elbow.distanceTo(hand),dir=target.clone().sub(shoulder),d=Math.min(dir.length(),l1+l2-.002);dir.normalize();
    const along=(l1*l1-l2*l2+d*d)/(2*d),bend=v(0,-1,0).addScaledVector(dir,dir.y).normalize();
    const e=shoulder.clone().addScaledVector(dir,along).addScaledVector(bend,Math.sqrt(Math.max(0,l1*l1-along*along)));
    const inverse=root.getWorldQuaternion(new T.Quaternion()).invert();
    aim(root,side+'Arm',side+'ForeArm',e.sub(shoulder).applyQuaternion(inverse));
    const actual=humanBone(root,side+'ForeArm').getWorldPosition(v());aim(root,side+'ForeArm',side+'Hand',target.sub(actual).applyQuaternion(inverse));
  }
  if(kind==='pool'){
    const phase=time%10,aiming=phase<2.15;
    rotate('Spine',aiming?.3:.10);rotate('Spine1',aiming?.35:.08);rotate('Head',.1);
    const stroke=aiming?-Math.sin(Math.min(phase,1.5)*Math.PI/1.5)*.13:0;
    if(aiming){reach('Left',v(.015,.843,.62));reach('Right',v(-.015,.845,.12+stroke));}
    else {poseHumanStanding(root);reach('Right',v(.18,.92,0));}
  }else if(kind==='coffee'){
    poseHumanStanding(root);reach('Right',v(-.15,1.03+Math.max(0,Math.sin(time*.7))*.22,.30));rotate('Head',.02);
  }else rotate('Head',Math.sin(time*.45)*.035);
  const blend=Math.min(1,(unit.leisure?.elapsed||0)/.8);
  if(kind!=='rest'&&blend<1)for(const r of unit.rest){const target=r.b.quaternion.clone();r.b.quaternion.copy(r.q).slerp(target,blend);}
}
