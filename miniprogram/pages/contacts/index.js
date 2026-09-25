const api=require('../../utils/api');const view=require('../../utils/view');
const fields=['name','company','title','phone','email','province','address','wechat','tags','notes','avatar','card'];
function empty(){const value={};fields.forEach(f=>value[f]='');return value;}
Page(require('../../utils/effects-page')({
  data:{bound:false,canWrite:false,loading:false,busy:false,error:'',contacts:[],deleted:[],shown:[],trash:false,query:'',editing:false,form:empty(),interactionId:'',interactionName:'',interactionBody:''},
  onScopeChange(){this.setData({editing:false,form:empty(),interactionId:'',interactionName:'',interactionBody:'',trash:false,query:''});},
  onShow(){this.load();},onPullDownRefresh(){this.load().finally(()=>wx.stopPullDownRefresh());},login:view.login,
  async load(){
    if(!view.start(this)){this.setData({contacts:[],deleted:[],shown:[],editing:false,form:empty(),interactionId:'',interactionBody:''});return;}
    this.setData({loading:true});
    try{const results=await Promise.all([api.refreshSession(),api.request('/contacts')]);this.setData({contacts:results[1].contacts||[],deleted:results[1].deleted_contacts||[],canWrite:api.canWrite(),loading:false,error:''});this.filter();}
    catch(e){view.error(this,e);}
  },
  filter(){const list=this.data.trash?this.data.deleted:this.data.contacts;const query=this.data.query.trim().toLowerCase();this.setData({shown:list.filter(c=>!query||[c.name,c.company,c.province,c.notes,c.phone].filter(Boolean).join(' ').toLowerCase().includes(query))});},
  search(e){this.setData({query:e.detail.value});this.filter();},
  tab(e){this.setData({trash:e.currentTarget.dataset.view==='trash'});this.filter();},
  add(){if(!api.canWrite())return;this.setData({form:empty(),editing:true,interactionId:'',error:''});wx.pageScrollTo({scrollTop:0});},
  edit(e){if(!api.canWrite())return;const record=this.data.contacts.find(c=>c.id===e.currentTarget.dataset.id);if(record){this.setData({form:Object.assign(empty(),record),editing:true,interactionId:'',error:''});wx.pageScrollTo({scrollTop:0});}},
  cancel(){if(this.data.busy)return;this.setData({editing:false,form:empty(),interactionId:'',interactionBody:'',error:''});},
  input(e){this.setData({['form.'+e.currentTarget.dataset.field]:e.detail.value});},
  async save(){
    if(this.data.busy||!api.canWrite())return;
    if(!this.data.form.name.trim()){this.setData({error:'请先填写姓名或你平时使用的称呼。'});return;}
    this.setData({busy:true,error:''});
    const body={};fields.forEach(k=>body[k]=this.data.form[k]||'');if(this.data.form.id)body.id=this.data.form.id;
    try{await api.post('/contact',body);this.setData({busy:false,editing:false,form:empty()});await this.load();}
    catch(e){view.error(this,e);}
  },
  async trashAction(e){
    if(this.data.busy||!api.canWrite())return;
    const restoring=e.currentTarget.dataset.action==='restore';const id=e.currentTarget.dataset.id;const item=(restoring?this.data.deleted:this.data.contacts).find(c=>c.id===id);if(!item)return;
    const yes=await view.confirm(restoring?'恢复这份档案？':'移入回收站？',item.name+'\n'+(item.company||'未填写公司')+'\n'+(item.phone||'未填写电话')+'\n\n'+(restoring?'将恢复档案及关联的沟通和待办记录。':'档案及关联沟通、待办将从日常列表隐藏，可在回收站恢复。'),restoring?'恢复档案':'移入回收站');if(!yes)return;
    this.setData({busy:true,error:''});
    try{await api.post(restoring?'/contact-restore':'/contact-delete',{id});this.setData({busy:false});await this.load();}catch(err){view.error(this,err);}
  },
  startInteraction(e){const c=this.data.contacts.find(c=>c.id===e.currentTarget.dataset.id);if(!c||!api.canWrite())return;this.setData({interactionId:c.id,interactionName:c.name,interactionBody:'',editing:false,error:''});wx.pageScrollTo({scrollTop:0});},
  interactionInput(e){this.setData({interactionBody:e.detail.value});},
  async saveInteraction(){
    if(this.data.busy||!api.canWrite())return;if(!this.data.interactionBody.trim()){this.setData({error:'请填写这次沟通的内容。'});return;}
    this.setData({busy:true,error:''});
    try{await api.post('/interaction',{contact_id:this.data.interactionId,body:this.data.interactionBody.trim()});this.setData({busy:false,interactionId:'',interactionBody:''});await this.load();}catch(e){view.error(this,e);}
  },
  call(e){const c=this.data.contacts.find(c=>c.id===e.currentTarget.dataset.id);if(!c||!c.phone)return;wx.makePhoneCall({phoneNumber:c.phone,fail:()=>{}});}
}));
