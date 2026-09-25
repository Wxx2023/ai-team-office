// Page decorator keeps native onPageScroll semantics without component-page coupling.
module.exports=function withEffects(config){
  const originalScroll=config.onPageScroll,originalResize=config.onResize;
  return Object.assign({},config,{
    data:Object.assign({motionEnabled:true},config.data),
    onPageScroll(event){
      const now=Date.now();if(now-(this._effectsScrollAt||0)>=50){this._effectsScrollAt=now;const component=this.selectComponent&&this.selectComponent('#officeEffects');if(component)component.scroll(event.scrollTop||0);}
      if(originalScroll)originalScroll.call(this,event);
    },
    onVisualMode(event){this.setData({motionEnabled:!!event.detail.enabled});},
    onEffectsReady(event){this.setData({motionEnabled:!!event.detail.enabled});},
    onResize(event){const component=this.selectComponent&&this.selectComponent('#officeEffects');if(component)component.measure();if(originalResize)originalResize.call(this,event);}
  });
};
