const api=require('../../utils/api');const view=require('../../utils/view');const {createSubmission}=require('../../utils/submission');
const EMPTY={title:'',instruction:'',owner:'',deliverable:'一份可供审阅的内部方案，列明来源、结论、缺口和下一步。',acceptance:'逐项回应交办要求；区分事实与建议；不确定的信息明确标注；提交后等待我验收。',due_at:'',priority:'normal'};
Page(require('../../utils/effects-page')({
  data:{bound:false,canWrite:false,error:'',loading:false,busy:false,recommending:false,roles:[],ownerName:'请选择负责岗位',priorities:['普通','优先','较低'],priorityIndex:0,form:Object.assign({},EMPTY),confirming:false,pendingUnknown:false,recommendation:'',jevAvailable:false},
  onLoad(){this.submission=createSubmission(api,wx);},
  onScopeChange(){this.setData({form:Object.assign({},EMPTY),confirming:false,pendingUnknown:false,ownerName:'请选择负责岗位',priorityIndex:0});},
  onShow(){this.load();},onPullDownRefresh(){this.load().finally(()=>wx.stopPullDownRefresh());},login:view.login,
  async load(){
    if(!view.start(this)){this.setData({form:Object.assign({},EMPTY),confirming:false,roles:[],pendingUnknown:false});return;}
    this.setData({loading:true});
    try{const results=await Promise.all([api.refreshSession(),api.request('/team')]);const s=results[0];const roles=results[1].roles||[];const saved=this.submission.get();let form=this.data.form;if(saved)form=Object.assign({},saved.payload);const owner=roles.find(r=>r.id===form.owner);this.setData({roles,form,canWrite:api.canWrite(),jevAvailable:!!s.capabilities.jev,ownerName:owner?owner.name:'请选择负责岗位',confirming:!!saved,pendingUnknown:!!(saved&&saved.sent),loading:false,error:''});}
    catch(e){view.error(this,e);}
  },
  input(e){if(this.data.confirming)return;this.setData({['form.'+e.currentTarget.dataset.field]:e.detail.value,error:'',recommendation:''});},
  ownerChange(e){const r=this.data.roles[+e.detail.value];if(r)this.setData({'form.owner':r.id,ownerName:r.name,error:''});},
  priorityChange(e){const index=+e.detail.value;this.setData({'form.priority':['normal','high','low'][index],priorityIndex:index});},
  dateChange(e){this.setData({'form.due_at':e.detail.value});},
  clearDate(){this.setData({'form.due_at':''});},
  preview(){
    const f=Object.assign({},this.data.form);Object.keys(f).forEach(k=>f[k]=typeof f[k]==='string'?f[k].trim():f[k]);
    if(!f.title||!f.instruction||!f.owner||!f.deliverable||!f.acceptance){this.setData({error:'请填写事项名称、具体要求、负责人、交付内容和验收标准。'});return;}
    if(!this.data.roles.some(r=>r.id===f.owner)){this.setData({error:'岗位已变化，请重新选择负责人。'});return;}
    try{this.submission.prepare(f);this.setData({form:f,confirming:true,error:'',pendingUnknown:false});wx.pageScrollTo({scrollTop:0});}
    catch(e){view.error(this,e);}
  },
  edit(){if(this.data.busy||this.data.pendingUnknown)return;this.submission.clear();this.setData({confirming:false,error:''});},
  async submit(){
    if(this.data.busy||!api.canWrite()||!this.data.confirming)return;
    this.setData({busy:true,error:''});
    try{const result=await this.submission.submit();this.setData({busy:false,confirming:false,pendingUnknown:false,form:Object.assign({},EMPTY),ownerName:'请选择负责岗位',priorityIndex:0});if(result.task_id)view.openTask(result.task_id);else wx.switchTab({url:'/pages/today/index'});}
    catch(e){this.setData({pendingUnknown:!!(this.submission.get()&&this.submission.get().sent)});view.error(this,e);}
  },
  async recommend(){
    if(this.data.recommending||!api.canWrite())return;
    if(!this.data.form.instruction.trim()){this.setData({error:'先填写具体要求，再请 AI 建议负责岗位。'});return;}
    const yes=await view.confirm('发送交办描述以推荐岗位？','本次将仅把你填写的“具体要求”发送到已配置的 TypeSafe（JEV）服务，获取辅助分工建议。不要包含密码或无需发送的敏感信息。','同意并推荐');if(!yes)return;
    this.setData({recommending:true,error:''});
    try{const result=await api.post('/recommend',{instruction:this.data.form.instruction,public_input_confirmed:true});const role=this.data.roles.find(r=>r.id===result.owner);this.setData({recommending:false,recommendation:role?('建议由「'+role.name+'」负责，请在负责岗位中自行确认。'):'未得到可用岗位建议，请自行选择。'});}
    catch(e){this.setData({recommending:false});view.error(this,e);}
  },
  today(){wx.switchTab({url:'/pages/today/index'});}
}));
