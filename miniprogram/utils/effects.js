'use strict';
const MOTION='team.mobile.motion.v1';
const clamp=(value,min,max)=>Math.max(min,Math.min(max,value));
function geometry(info,menu){
 const width=info.windowWidth||375,height=info.windowHeight||720,status=info.statusBarHeight||24;
 const usable=menu&&menu.width>0&&menu.top>=status;
 const top=usable?menu.top:status+8;const barHeight=usable?menu.height:32;
 return {width,height,status,navTop:top,navHeight:barHeight+16,navBottom:top+barHeight+12,titleWidth:Math.max(140,(usable?menu.left:width-100)-24)};
}
module.exports={MOTION,clamp,geometry};
