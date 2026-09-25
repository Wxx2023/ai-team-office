const api=require('../../utils/api');const view=require('../../utils/view');
Page(require('../../utils/effects-page')({
  data:{bound:false,company:{},error:'',loading:false,roles:[],meetings:[],updated:'',authExpired:false},
  onShow(){this.visible=true;this.load();},
  onHide(){this.visible=false;clearTimeout(this.timer);},
  onUnload(){this.visible=false;clearTimeout(this.timer);},
  onPullDownRefresh(){this.load().finally(()=>wx.stopPullDownRefresh());},
  login:view.login,
  async load(){
    clearTimeout(this.timer);
    if(this.data.loading)return;
    if(!view.start(this)){this.setData({roles:[],meetings:[],updated:''});return;}
    this.setData({loading:true});
    try{const result=await api.request('/team');this.setData({roles:(result.roles||[]).map(r=>Object.assign({},r,{statusLabel:view.status(r.status),initial:(r.name||'员').slice(0,1)})),meetings:(result.meetings||[]).map(view.meeting),updated:view.date(result.now||result.updated_at),loading:false,error:''});if(this.visible)this.timer=setTimeout(()=>this.load(),15000);}
    catch(e){view.error(this,e);}
  }
}));
