const api=require('../../utils/api');const view=require('../../utils/view');
Page(require('../../utils/effects-page')({
  data:{bound:false,canWrite:false,error:'',loading:false,busy:false,company:{},user:{},origin:'',expires:'',development:false,showInbox:false,inboxLoading:false,files:[],todos:[]},
  onShow(){this.load();},onPullDownRefresh(){this.load().finally(()=>wx.stopPullDownRefresh());},login:view.login,
  async load(){
    if(!view.start(this)){this.setData({user:{},origin:'',files:[],todos:[],showInbox:false});return;}
    this.setData({loading:true});
    try{const s=await api.refreshSession();this.setData({company:s.company||{},user:s.user||{},canWrite:api.canWrite(),origin:api.connection().baseUrl,expires:view.date(s.expires_at),development:!!s.development,loading:false,error:''});}
    catch(e){view.error(this,e);}
  },
  contacts(){wx.navigateTo({url:'/pages/contacts/index'});},privacy:view.privacy,
  async inbox(){
    if(this.data.showInbox){this.setData({showInbox:false});return;}
    this.setData({showInbox:true,inboxLoading:true,error:''});
    try{const r=await api.request('/contacts');this.setData({files:r.files||[],todos:(r.todos||[]).map(t=>Object.assign({},t,{statusLabel:view.status(t.status)})),inboxLoading:false});}
    catch(e){this.setData({inboxLoading:false});view.error(this,e);}
  },
  async logout(){
    if(this.data.busy)return;const yes=await view.confirm('退出这台设备？','本机绑定凭据和未完成的交办草稿将清除。公司资料仍保留在公司服务中。','退出登录');if(!yes)return;
    this.setData({busy:true});
    const result=await api.logout();this.setData({busy:false,bound:false,company:{},user:{},files:[],todos:[],showInbox:false,error:result.revoked?'':'本机已退出。服务器未确认撤销，请管理员在电脑端撤销该设备绑定。'});
  }
}));
