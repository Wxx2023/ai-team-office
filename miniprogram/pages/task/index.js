const api=require('../../utils/api');const view=require('../../utils/view');
Page(require('../../utils/effects-page')({
  data:{bound:false,canWrite:false,error:'',loading:false,busy:false,task:null,operation:null,sources:[],sourcesNote:'',note:'',canAccept:false,canRework:false},
  onLoad(query){this.ident=query.id||'';},onShow(){this.load();},onPullDownRefresh(){this.load().finally(()=>wx.stopPullDownRefresh());},login:view.login,
  async load(){
    if(!view.start(this)){this.setData({task:null,operation:null,sources:[]});return;}
    if(!/^[a-zA-Z0-9_-]+$/.test(this.ident)){this.setData({error:'任务编号无效，请从今日页重新进入。'});return;}
    this.setData({loading:true});
    try{const result=await api.request('/task?id='+this.ident);const t=result.task||{};const o=result.operation;this.setData({task:view.task(t),operation:o||null,sources:(result.sources||[]).map(s=>typeof s==='string'?{title:s}:s),sourcesNote:result.sources_note||'引用来源由成果提供，尚未在手机端独立核验。',loading:false,error:'',canAccept:!!(o&&o.result_hash&&o.status==='awaiting_review'&&t.report&&!t.report_truncated),canRework:!!(o&&o.result_hash&&['completed','needs_review','waiting_input','failed','cancelled'].includes(t.status))});}
    catch(e){view.error(this,e);}
  },
  input(e){this.setData({note:e.detail.value});},
  async review(e){
    if(this.data.busy||!api.canWrite()||!this.data.operation)return;
    const action=e.currentTarget.dataset.action;
    if(action==='accept'&&this.data.task&&this.data.task.report_truncated){this.setData({error:'手机仅展示成果片段，请回电脑阅读全文后验收。'});return;}
    if(action==='rework'&&!this.data.note.trim()){this.setData({error:'请写明需要补充或修改的内容，再退回重做。'});return;}
    const reworkMessage=this.data.task&&this.data.task.report_truncated?'手机仅展示成果片段。这次反馈依据你已读的片段，不代表阅读全文；将按反馈继续处理同一任务，完整成果仍需验收。':'将按你的反馈继续处理同一个任务，新的成果仍需你验收。';
    const yes=await view.confirm(action==='accept'?'验收当前这份成果？':'退回当前成果重做？',action==='accept'?'确认你已阅读成果并核对验收标准。此次验收只确认内部交付，不执行对外动作。':reworkMessage,action==='accept'?'验收通过':'退回重做');if(!yes)return;
    this.setData({busy:true,error:''});
    try{await api.post('/review',{id:this.data.operation.id,action,expected_result_hash:this.data.operation.result_hash,note:this.data.note.trim()});this.setData({busy:false,note:''});await this.load();}
    catch(err){view.error(this,err);}
  }
}));
