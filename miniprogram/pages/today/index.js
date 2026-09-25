const api=require('../../utils/api');
const view=require('../../utils/view');
Page(require('../../utils/effects-page')({
  data:{bound:false,canWrite:false,loading:false,busy:false,error:'',company:{},counts:{},tasks:[],visibleTasks:[],taskFilter:'all',taskSearch:'',showTaskSearch:false,meetings:[],decisions:[],updated:'',authExpired:false},
  onShow(){this.load();},onPullDownRefresh(){this.load().finally(()=>wx.stopPullDownRefresh());},
  login:view.login,
  async load(){
    if(!view.start(this)){this.setData({tasks:[],visibleTasks:[],meetings:[],decisions:[],counts:{},updated:''});return;}
    this.setData({loading:true});
    try{const results=await Promise.all([api.refreshSession(),api.request('/overview')]);const result=results[1];this.setData({company:result.company||results[0].company||{},counts:result.counts||{},tasks:(result.tasks||[]).map(view.task),meetings:(result.meetings||[]).map(view.meeting),decisions:result.decisions||[],updated:view.date(result.now),canWrite:api.canWrite(),loading:false,error:''});this.applyTaskFilter();}
    catch(e){view.error(this,e);}
  },
  openTask(e){view.openTask(e.currentTarget.dataset.id);},
  delegate(){wx.switchTab({url:'/pages/delegate/index'});},
  team(){wx.switchTab({url:'/pages/team/index'});},
  openSchedule(){if(this.data.bound)this.team();else this.login();},
  applyTaskFilter(){this.setData({visibleTasks:view.filterTasks(this.data.tasks,this.data.taskFilter,this.data.taskSearch)});},
  filterTasks(e){this.setData({taskFilter:e.currentTarget.dataset.filter});this.applyTaskFilter();},
  searchTasks(e){this.setData({taskSearch:e.detail.value});this.applyTaskFilter();},
  toggleTaskSearch(){const show=!this.data.showTaskSearch;this.setData({showTaskSearch:show,taskSearch:show?this.data.taskSearch:''});this.applyTaskFilter();},
  async decide(e){
    if(this.data.busy||!api.canWrite())return;
    const item=this.data.decisions.find(d=>d.id===e.currentTarget.dataset.id);
    if(!item||!item.actionable)return;
    const action=e.currentTarget.dataset.action;
    const yes=await view.confirm(action==='defer'?'暂缓这条提示？':'标记这条提示已阅？',item.title+'\n\n这只整理待办状态，不会执行付款、报价、合同或对外消息。',action==='defer'?'暂缓':'标记已阅');
    if(!yes)return;
    this.setData({busy:true,error:''});
    try{await api.post('/decision',{id:item.id,content_hash:item.content_hash,action});this.setData({busy:false});await this.load();}
    catch(err){view.error(this,err);}
  }
}));
