const api=require('../../utils/api');
const view=require('../../utils/view');
Page(require('../../utils/effects-page')({
  data:{baseUrl:'',development:false,inviteCode:'',deviceName:'我的手机',trusted:false,busy:false,error:'',bound:false},
  onLoad(){const c=api.connection();this.setData({baseUrl:c.baseUrl,development:c.development,bound:!!api.session()});},
  input(e){const field=e.currentTarget.dataset.field;const update={[field]:e.detail.value,error:''};if(field==='baseUrl'&&e.detail.value!==this.data.baseUrl)update.trusted=false;this.setData(update);},
  privacy:view.privacy,
  devChange(e){const development=e.detail.value;this.setData({development,baseUrl:development?(this.data.baseUrl||'http://127.0.0.1:8877'):(this.data.baseUrl.startsWith('http://')?'':this.data.baseUrl),trusted:false});},
  trustChange(e){this.setData({trusted:e.detail.value.length>0});},
  async bind(){
    if(this.data.busy)return;
    if(!this.data.trusted){this.setData({error:'请确认服务地址由你的公司管理员提供。'});return;}
    if(!this.data.deviceName.trim()){this.setData({error:'请填写设备名称，方便管理员管理和撤销。'});return;}
    if(this.data.development&&!this.data.inviteCode.trim()){this.setData({error:'开发绑定也需要一次性邀请。请向桌面管理员获取。'});return;}
    this.setData({busy:true,error:''});
    try{
      api.saveConnection(this.data.baseUrl,this.data.development);
      await api.bind(this.data.inviteCode,this.data.deviceName);
      this.setData({inviteCode:'',busy:false});
      wx.switchTab({url:'/pages/today/index'});
    }catch(e){view.error(this,e);}
  }
}));
