const api=require('./api');
const labels={queued:'等待执行',running:'正在推进',waiting_input:'等待资料',awaiting_review:'等待验收',completed:'已提交成果',needs_review:'待审阅',accepted:'已验收',failed:'遇到问题',cancelled:'已取消',idle:'待命',working:'工作中',waiting:'等待中',meeting:'会议中',scheduled:'已安排',preparing:'准备中',discussing:'讨论中',summarizing:'整理纪要',finished:'已结束',paused:'已暂停',reports:'岗位汇报',discussion:'交叉讨论',minutes:'整理纪要',done:'已完成',draft:'待核对',confirmed:'已确认',learning:'学习中',consulting:'讨论中',delegated:'已分派'};
function status(value) { return labels[value] || value || '状态待确认'; }
function date(value) { if(!value)return '未提供'; const d=new Date(value); if(Number.isNaN(d.getTime()))return String(value); return [d.getMonth()+1,d.getDate()].map(v=>String(v).padStart(2,'0')).join('/')+' '+[d.getHours(),d.getMinutes()].map(v=>String(v).padStart(2,'0')).join(':'); }
function task(item) { return Object.assign({},item,{statusLabel:status(item.status),updatedLabel:date(item.updated_at)}); }
function filterTasks(items,filter,query){
  const q=String(query||'').trim().toLowerCase();
  return items.filter(item=>{
    const matches=!q||[item.title,item.summary,item.role_name,item.role].filter(Boolean).join(' ').toLowerCase().includes(q);
    if(!matches)return false;
    if(filter==='review')return item.operation_status==='awaiting_review'||item.status==='needs_review';
    if(filter==='running')return ['queued','running','delegated','consulting','learning','meeting'].includes(item.status);
    if(filter==='waiting')return item.status==='waiting_input';
    if(filter==='delivered')return ['completed','needs_review','accepted'].includes(item.status);
    return true;
  });
}
function meeting(item) { return Object.assign({},item,{statusLabel:status(item.status),speechText:typeof item.speech==='string'?item.speech:'',speakerText:typeof item.current_speaker==='string'?item.current_speaker:(item.current_speaker && (item.current_speaker.name||item.current_speaker.role))||'',updatedLabel:date(item.updated_at),latestReportLabel:date(item.latest_report_at)}); }
function start(page) {
  const s=api.session();
  const scope=s?[s.origin,s.company&&s.company.profile_id,s.user&&s.user.role].join('|'):'';
  if(page._mobileScope!==undefined&&page._mobileScope!==scope){
    const reset={};
    const defaults={counts:{},tasks:[],visibleTasks:[],meetings:[],decisions:[],roles:[],task:null,operation:null,sources:[],sourcesNote:'',contacts:[],deleted:[],shown:[],files:[],todos:[],updated:'',note:'',recommendation:'',showInbox:false};
    Object.keys(defaults).forEach(key=>{if(Object.prototype.hasOwnProperty.call(page.data,key))reset[key]=defaults[key];});
    page.setData(reset);
    if(typeof page.onScopeChange==='function')page.onScopeChange();
  }
  page._mobileScope=scope;
  page.setData({bound:!!s,canWrite:api.canWrite(),error:'',company:s?s.company:{},authExpired:false});return !!s;
}
function error(page,e) { page.setData({error:e.message||'操作未完成，请重试。',loading:false,busy:false,authExpired:e.status===401,bound:e.status===401?false:!!api.session()}); }
function login() { wx.navigateTo({url:'/pages/login/index'}); }
function privacy() { wx.navigateTo({url:'/pages/privacy/index'}); }
function openTask(id) { if(id)wx.navigateTo({url:'/pages/task/index?id='+encodeURIComponent(id)}); }
function confirm(title,content,confirmText) { return new Promise(resolve=>wx.showModal({title,content,confirmText:confirmText||'确认',confirmColor:'#204e40',success:r=>resolve(!!r.confirm),fail:()=>resolve(false)})); }
module.exports={status,date,task,filterTasks,meeting,start,error,login,privacy,openTask,confirm};
