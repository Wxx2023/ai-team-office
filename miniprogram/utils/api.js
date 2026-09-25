'use strict';
// No tokens in URLs; each session is scoped to the exact validated server origin.
const SETTINGS = 'team.mobile.connection.v1';
const SESSION = 'team.mobile.session.v1';
const DRAFT = 'team.mobile.assignment.v1';
const PREFIX = '/api/mobile/v1';
let epoch = 0;
let memory = null;
function runtime() { return wx; }
function initialize() { memory = null; }
function failure(message, code, status) {
  const e = new Error(message); e.code = code || 'REQUEST_FAILED'; e.status = status || 0; return e;
}
function connection() { return runtime().getStorageSync(SETTINGS) || {baseUrl:'',development:false}; }
function normalizeUrl(value, development) {
  const clean = String(value || '').trim().replace(/\/+$/, '');
  if (!clean || clean.length > 300 || /[\s?#@\\]/.test(clean)) throw failure('请填写不含账号、参数和路径的服务域名。', 'INVALID_ORIGIN');
  const dev = /^http:\/\/(127\.0\.0\.1|localhost)(:\d{1,5})?$/.test(clean);
  const prod = /^https:\/\/(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}(?::\d{1,5})?$/.test(clean);
  if (!(prod || (development && dev))) throw failure('正式环境请填写 HTTPS 域名；本机 HTTP 仅限勾选开发模式后使用。', 'INVALID_ORIGIN');
  const port = clean.match(/:(\d+)$/); if (port && (+port[1] < 1 || +port[1] > 65535)) throw failure('服务端口不正确。', 'INVALID_ORIGIN');
  return clean.toLowerCase();
}
function clearSession() { epoch += 1; memory = null; runtime().removeStorageSync(SESSION); }
function saveConnection(baseUrl, development) {
  const normalized = normalizeUrl(baseUrl, !!development);
  const old = connection();
  // Always invalidate before persisting a changed origin or security mode.
  if (old.baseUrl !== normalized || !!old.development !== !!development) {
    clearSession(); runtime().removeStorageSync(DRAFT);
  }
  runtime().setStorageSync(SETTINGS, {baseUrl:normalized,development:!!development});
  return connection();
}
function session() {
  const saved = memory || runtime().getStorageSync(SESSION);
  if (!saved || !saved.token) return null;
  if (saved.origin !== connection().baseUrl || !saved.expires_at || !Number.isFinite(Date.parse(saved.expires_at)) || Date.parse(saved.expires_at) <= Date.now()) {
    clearSession(); return null;
  }
  memory = saved; return saved;
}
function canWrite() { const s=session(); return !!(s && s.capabilities && s.capabilities.write); }
function request(path, options) {
  const opt = options || {};
  const config=connection(); let origin;
  try { origin=normalizeUrl(config.baseUrl,config.development); }
  catch(e) { return Promise.reject(e); }
  if (!/^\/[a-z0-9/-]+(?:\?id=[a-zA-Z0-9_-]+)?$/.test(path)) return Promise.reject(failure('接口地址无效。','INVALID_PATH'));
  const s=opt.public ? null : session();
  if (!opt.public && !s) return Promise.reject(failure('请先绑定公司，或重新绑定已过期的设备。','AUTH_REQUIRED',401));
  const startEpoch=epoch;
  return new Promise((resolve,reject) => {
    runtime().request({
      url:origin+PREFIX+path, method:opt.method || 'GET', data:opt.data,
      timeout: opt.timeout || 20000,
      header:Object.assign({'Content-Type':'application/json'},s?{'Authorization':'Bearer '+s.token}:{}),
      success(res) {
        if (epoch !== startEpoch || connection().baseUrl !== origin) { reject(failure('公司连接已变更，请重新操作。','CONNECTION_CHANGED')); return; }
        const payload=res.data;
        if (res.statusCode === 401) { clearSession(); reject(failure('绑定已过期或已被撤销，请重新绑定设备。','AUTH_REQUIRED',401)); return; }
        if (res.statusCode < 200 || res.statusCode >= 300 || !payload || typeof payload!=='object' || Array.isArray(payload) || payload.error) {
          const msg=payload && typeof payload.error==='string' ? payload.error : '服务暂时无法完成请求（'+res.statusCode+'），请稍后重试。';
          reject(failure(msg, payload && payload.code, res.statusCode)); return;
        }
        resolve(payload);
      },
      fail(err) {
        reject(failure((err.errMsg || '').includes('timeout') ? '连接超时。操作结果暂未确认，请刷新查看后再重试。' : '无法连接公司服务，请检查网络、服务域名和服务器状态。','NETWORK_ERROR'));
      }
    });
  });
}
function bind(inviteCode, deviceName) {
  const config=connection();
  const startEpoch=epoch; const origin=config.baseUrl;
  const previous=runtime().getStorageSync(SESSION);
  const doAuth=code=>request(config.development?'/auth/pair':'/auth/wechat', {public:true,method:'POST',data:{invite_code:String(inviteCode||'').trim(),device_name:String(deviceName||'').trim(),code:code||undefined}});
  const pending=config.development?doAuth():new Promise((resolve,reject)=>runtime().login({success:r=>r.code?resolve(r.code):reject(failure('微信登录未返回有效凭据，请重试。','WECHAT_LOGIN')),fail:()=>reject(failure('微信登录失败，请稍后重试。','WECHAT_LOGIN'))})).then(doAuth);
  return pending.then(result=>{
    if (epoch!==startEpoch || origin!==connection().baseUrl) throw failure('服务地址已变更，请重新绑定。','CONNECTION_CHANGED');
    if (!result.token || typeof result.token!=='string' || !result.expires_at || !Number.isFinite(Date.parse(result.expires_at)) || Date.parse(result.expires_at)<=Date.now()) throw failure('服务返回的绑定信息不完整，请联系管理员。','INVALID_SESSION');
    if(previous&&((previous.company&&previous.company.profile_id)!==(result.company&&result.company.profile_id)||(previous.user&&previous.user.role)!==(result.user&&result.user.role)))runtime().removeStorageSync(DRAFT);
    epoch+=1;
    memory=Object.assign({},result,{origin}); runtime().setStorageSync(SESSION,memory); return memory;
  });
}
function refreshSession() {
  return request('/session').then(result=>{
    const current=session(); if (!current) throw failure('绑定已过期，请重新绑定。','AUTH_REQUIRED',401);
    memory=Object.assign({},current,result,{token:current.token,origin:current.origin}); runtime().setStorageSync(SESSION,memory); return memory;
  });
}
function logout() {
  // Revocation is explicit; local deletion still occurs if the server is unreachable.
  return request('/logout',{method:'POST',data:{}}).then(()=>({revoked:true}),()=>({revoked:false})).then(result=>{clearSession();runtime().removeStorageSync(DRAFT);return result;});
}
function post(path,data) { return request(path,{method:'POST',data}); }
module.exports={initialize,connection,saveConnection,normalizeUrl,session,canWrite,request,post,bind,refreshSession,clearSession,logout,DRAFT};
