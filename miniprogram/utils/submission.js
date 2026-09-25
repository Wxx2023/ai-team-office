'use strict';
// Persist the exact confirmed request. A timeout must reuse the same request ID.
function makeId() { return 'mobile-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,12); }
function createSubmission(api,storage) {
  let busy=false;
  const key=api.DRAFT;
  return {
    get(){return storage.getStorageSync(key)||null;},
    prepare(fields){
      if(busy)throw new Error('正在提交，请稍候。');
      const previous=this.get();
      const signature=JSON.stringify(fields);
      if(previous && previous.signature===signature)return previous;
      if(previous && previous.sent)throw new Error('上次交办结果尚未确认，请先重试原任务或在今日页核对。');
      const draft={signature,payload:Object.assign({},fields,{client_request_id:makeId()}),sent:false};
      storage.setStorageSync(key,draft);return draft;
    },
    async submit(){
      if(busy)throw new Error('正在提交，请勿重复点击。');
      const draft=this.get();if(!draft)throw new Error('请先确认交办内容。');
      busy=true;draft.sent=true;storage.setStorageSync(key,draft);
      try {const result=await api.post('/tasks',draft.payload);storage.removeStorageSync(key);return result;}
      catch(error){
        // A definite validation/permission rejection did not create a task.
        // Keep ambiguous network/5xx/409 results pinned to the original request.
        if([400,401,403,404,422].includes(error.status)){draft.sent=false;storage.setStorageSync(key,draft);}
        throw error;
      }
      finally {busy=false;}
    },
    clear(){if(busy)throw new Error('请等待提交结束。');storage.removeStorageSync(key);}
  };
}
module.exports={createSubmission};
