// Presentation-only activities; never change AI tasks, approvals or model execution.
export const LEISURE_SPOTS=Object.freeze({
  coffee:{label:'咖啡休息',x:-7.75,z:-5.42,angle:Math.PI,duration:28},
  rest:{label:'沙发休息',x:-7.2,z:8.05,angle:0,duration:38},
  pool:{label:'台球活动',x:5.65,z:8.4,angle:Math.PI/2,duration:50},
});
export function eligibleForLeisure(mode,meeting,reducedMotion){
  return !meeting&&!reducedMotion&&['idle','waiting'].includes(mode);
}
export function leisurePath(seat,kind){
  const spot=LEISURE_SPOTS[kind];if(!spot)throw new Error('Unknown leisure destination');
  const side=seat.x<0?-4.3:4.3;
  const path=[[seat.x,seat.z],[seat.x,seat.z-.35],[side,seat.z-.35]];
  if(kind==='coffee')path.push([side,-4.1],[-4.3,-4.1],[-4.3,-5.42],[spot.x,spot.z]);
  if(kind==='rest')path.push([side,3.7],[-4.3,3.7],[-5.3,5.8],[-5.3,9.15],[spot.x,9.15],[spot.x,spot.z]);
  if(kind==='pool')path.push([side,3.7],[4.3,3.7],[4.3,5.8],[5.45,5.8],[spot.x,spot.z]);
  return path.filter((p,i,a)=>i===0||Math.hypot(p[0]-a[i-1][0],p[1]-a[i-1][1])>.001);
}
export function leisureExitPath(activity,phase,index){
  if(!activity)return [];
  // Retrace only reached nodes on interruption; never jump to an unvisited room.
  return activity.path.slice(0,phase==='leisure'?activity.path.length:Math.max(1,index||0)).reverse().map(p=>[...p]);
}
