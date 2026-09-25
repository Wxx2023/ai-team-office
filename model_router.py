"""Bounded failover across configured accounts and a strictly local Ollama model."""
import json, time, urllib.request, urllib.error, socket, os, subprocess, threading
from pathlib import Path
import usage_metering as metering
import model_policy

LOCAL_URL='http://127.0.0.1:11434'
LOCAL_MODEL='qwen3.5:9b'
class BudgetError(RuntimeError):pass
class CancelledError(RuntimeError):pass
PolicyError=model_policy.PolicyError

def init(c):
 c.executescript('''CREATE TABLE IF NOT EXISTS provider_health(provider TEXT PRIMARY KEY,blocked_until REAL,reason TEXT,updated_at TEXT);
 CREATE TABLE IF NOT EXISTS model_attempts(id INTEGER PRIMARY KEY,task_id TEXT,provider TEXT,status TEXT,detail TEXT,created_at TEXT);''')
 metering.init(c)
 for k,v in [('auto_fallback',True),('local_fallback',True)]:c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(k,json.dumps(v)))

def local_json(path,body=None,timeout=3):
 req=urllib.request.Request(LOCAL_URL+path,data=None if body is None else json.dumps(body,ensure_ascii=False).encode(),headers={'Content-Type':'application/json'})
 # Never send company context via system proxies or follow redirects away from localhost.
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*args,**kwargs):return None
 with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(req,timeout=timeout) as r:return json.load(r)

_probe={'at':0,'value':None}
def local_state(force=False):
 if not force and time.time()-_probe['at']<30 and _probe['value'] is not None:return _probe['value']
 try:
  models=local_json('/api/tags').get('models',[])
  ready=any(m.get('name')==LOCAL_MODEL and not m.get('remote_host') for m in models)
  value={'available':ready,'model':LOCAL_MODEL,'url':LOCAL_URL,'reason':'本地模型已加载到磁盘，可调用' if ready else '本地服务没有指定的离线模型'}
 except (OSError,ValueError,urllib.error.URLError) as e:value={'available':False,'model':LOCAL_MODEL,'url':LOCAL_URL,'reason':'本地Ollama未就绪：'+str(e)[:120]}
 _probe.update(at=time.time(),value=value);return value

def _local_uses_gpu():
 """模型是否真的进了显存。只有已载入模型时才能确定；否则返回 None（不做判断）。

 注意：不要靠解析 Ollama 日志判断 —— 它的 server.log 是追加写入、不随重启轮转，
 rfind 找到的往往是上一次启动的记录，会给出错误的结论。
 """
 try:
  models=local_json('/api/ps',timeout=5).get('models',[])
  if models:return any(m.get('size_vram',0)>0 for m in models)
 except Exception:
  pass
 return None

def _stop_ollama():
 """停掉当前 Ollama，以便用带 GPU 变量的环境重新接管。"""
 for name in ('ollama.exe','ollama app.exe'):
  try:subprocess.run(['taskkill','/F','/IM',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
  except Exception:pass
 time.sleep(3)

def ensure_local():
 st=local_state(True)
 # A working CPU server may belong to another application; never kill it to switch GPU.
 if st['available']:return True
 exe=Path.home()/'AppData/Local/Programs/Ollama/ollama.exe'
 manifest=Path.home()/'.ollama/models/manifests/registry.ollama.ai/library/qwen3.5/9b'
 if not exe.exists() or not manifest.exists():return False
 env=os.environ.copy();env.update(OLLAMA_HOST='127.0.0.1:11434',OLLAMA_NO_CLOUD='1',
  OLLAMA_IGPU_ENABLE='1',OLLAMA_VULKAN='1',OLLAMA_FLASH_ATTENTION='1',
  OLLAMA_KV_CACHE_TYPE='q8_0',OLLAMA_KEEP_ALIVE='30m',OLLAMA_MAX_LOADED_MODELS='1')
 subprocess.Popen([str(exe),'serve'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 for _ in range(60):
  if local_state(True)['available']:return True
  time.sleep(1)
 return False

def local_run(rd,prompt,schema,cancelled=None):
 if not ensure_local():raise RuntimeError('免费本地模型未就绪，任务已保留；未寻找共享密钥或开通付费服务。')
 info=local_json('/api/show',{'model':LOCAL_MODEL})
 if info.get('remote_host') or info.get('remote_model'):raise RuntimeError('拒绝将云端模型当作本地免费模型')
 # Explicit truncation preserves the task/guards and reports narrower evidence coverage.
 limit=model_policy.LOCAL_INPUT_LIMIT;short=prompt if len(prompt)<=limit else prompt[:12000]+'\n【本地后端资料裁剪：中段资料未覆盖，不得声称完整读取】\n'+prompt[-6000:]
 # 实测：启用集显后约 16 token/秒（纯 CPU 约 11）。
 # num_predict 6000 需约 370 秒，故降到 4000（约 250 秒）并放宽超时到 900 秒 —— 本地只是最后兜底，慢可接受，失败不可接受。
 short+='\n本地备用输出要求：保持全部JSON字段；report控制在600个汉字内，其他字段简洁，少重复。缺证据列missing_inputs，不猜测。\nJSON schema：'+json.dumps(schema,ensure_ascii=False)
 body={'model':LOCAL_MODEL,'messages':[{'role':'user','content':short}], 'format':schema,'think':False,'stream':True,'keep_alive':'5m','options':{'temperature':0.1,'num_ctx':32768,'num_predict':3000}}
 data=local_stream(body,rd,cancelled)
 metering.capture_payload(rd,'local',data)
 (rd/'local-response.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
 if data.get('done_reason')=='length':raise RuntimeError('本地模型输出达到长度上限，任务未完成')
 result=json.loads(data.get('message',{}).get('content',''))
 if len(prompt)>limit and isinstance(result,dict) and isinstance(result.get('evidence'),list):result['evidence'].append('本地备用模型输入过长，已明确裁剪中段资料；本次不是完整资料审核。')
 return result

def local_stream(body,rd,cancelled=None):
 """Read bounded streaming JSON with visible progress and cancellation between chunks."""
 started=time.monotonic();parts=[];done=False;last_write=0;data={}
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*args,**kwargs):return None
 req=urllib.request.Request(LOCAL_URL+'/api/chat',data=json.dumps(body,ensure_ascii=False).encode(),headers={'Content-Type':'application/json'})
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
 with opener.open(req,timeout=180) as resp:
  for raw in resp:
   if cancelled and cancelled():raise CancelledError('任务已取消，已关闭本地生成连接')
   elapsed=time.monotonic()-started
   if elapsed>900:raise TimeoutError('本地模型超过15分钟总时限')
   if not raw.strip():continue
   chunk=json.loads(raw)
   if chunk.get('error'):raise RuntimeError(str(chunk['error'])[:400])
   parts.append(chunk.get('message',{}).get('content',''))
   if sum(map(len,parts))>60000:raise RuntimeError('本地模型结果超出长度限制')
   if elapsed-last_write>3 or chunk.get('done'):
    (rd/'local-progress.json').write_text(json.dumps({'elapsed_seconds':round(elapsed,1),'output_chars':sum(map(len,parts)),'done':bool(chunk.get('done'))}),encoding='utf-8');last_write=elapsed
   if chunk.get('done'):data=chunk;done=True;break
 if not done:raise RuntimeError('本地模型连接提前结束，未接受部分结果')
 data['message']={'content':''.join(parts)};data['wall_seconds']=round(time.monotonic()-started,1)
 return data

def state(app):
 with app.connect() as c:
  cfg={r['key']:json.loads(r['value']) for r in c.execute('SELECT * FROM settings')}
  health=[dict(r) for r in c.execute('SELECT * FROM provider_health')]
  attempts=[dict(r) for r in c.execute('SELECT * FROM model_attempts ORDER BY id DESC LIMIT 12')]
 verification=None
 try:verification=json.loads((app.DATA/'local-verification.json').read_text('utf-8'))
 except (OSError,ValueError):pass
 return {'local':local_state(),'health':health,'attempts':attempts,'chain':chain(cfg),'verification':verification}

def chain(cfg):
 """故障切换顺序：主后端 → 另一云后端（若开启自动切换）→ 本地免费模型（若开启）。"""
 primary=str(cfg.get('provider') or 'deepseek')
 order=[primary]
 if cfg.get('auto_fallback',True):order+=[p for p in ('deepseek','codex') if p!=primary]
 if cfg.get('local_fallback',True) and 'local' not in order:order.append('local')
 return order

def blocked(app,provider):
 """该后端是否处于失败冷却期。返回 (是否冷却, 原因)。"""
 try:
  with app.connect() as c:
   r=c.execute('SELECT blocked_until,reason FROM provider_health WHERE provider=?',(provider,)).fetchone()
  if r and (r['blocked_until'] or 0)>time.time():return True,(r['reason'] or '上次调用失败')
 except Exception:pass
 return False,''

def routing_metadata(rd):
 """No business output keys are injected into strict provider schemas."""
 try:return json.loads((Path(rd)/'model-routing.json').read_text('utf-8'))
 except (OSError,ValueError):return None

def run_with_metadata(engine,app,t,rd,prompt,schema,cfg):
 result=run(engine,app,t,rd,prompt,schema,cfg)
 return {'result':result,'routing':routing_metadata(rd)}

def run(engine,app,t,rd,prompt,schema,cfg):
 routing=model_policy.plan(chain(cfg),t,cfg,len(prompt))
 routing.update(actual_backend=None,actual_model=None,limitations=[],attempts=[],status='pending',semantic_verified=False)
 def write_routing():
  Path(rd).mkdir(parents=True,exist_ok=True)
  (Path(rd)/'model-routing.json').write_text(json.dumps(routing,ensure_ascii=False,indent=2),encoding='utf-8')
 write_routing();order=routing['candidates']
 if not order:
  routing['status']='policy_blocked';write_routing()
  raise PolicyError('没有符合任务和资料权限的可用后端：'+' / '.join(x['provider']+'：'+x['reason'] for x in routing['skipped']))
 problems=[];attempted=0;estimate_blocked=False
 for provider in order:
  with app.LOCK,app.connect() as c:
   row=c.execute('SELECT status FROM tasks WHERE id=?',(t['id'],)).fetchone()
   if row and row['status']=='cancelled':raise CancelledError('任务已取消')
   health=c.execute('SELECT * FROM provider_health WHERE provider=?',(provider,)).fetchone()
   if health and health['blocked_until']>time.time():
    reason=provider+'仍在冷却期：'+health['reason'];problems.append(reason);routing['skipped'].append({'provider':provider,'reason':reason});continue
   if provider=='deepseek' and not cfg.get('deepseek_api_key'):
    problems.append('DeepSeek未配置密钥');routing['skipped'].append({'provider':provider,'reason':'DeepSeek未配置密钥'});continue
   if provider=='codex' and not app.find_codex():
    problems.append('Codex未安装');routing['skipped'].append({'provider':provider,'reason':'Codex未安装'});continue
   model=str(cfg.get('deepseek_model') or 'deepseek-v4-pro') if provider=='deepseek' else LOCAL_MODEL if provider=='local' else cfg.get('codex_model')
   budget_problem=metering.budget_check(c,app,provider,model=model,task_id=t['id'])
   if budget_problem:
    problems.append(provider+'：'+budget_problem);routing['skipped'].append({'provider':provider,'reason':budget_problem});estimate_blocked=True;continue
   if attempted:
    count=c.execute("SELECT count(*) FROM events WHERE kind='started' AND created_at LIKE ?",(app.now()[:10]+'%',)).fetchone()[0]
    if cfg['daily_limit']>0 and count>=cfg['daily_limit']:raise BudgetError('自动切换等待：今日应用调用上限已达，下一日继续；这不是账号余额不足。')
    app.event(c,t['id'],t['role'],'started','备用后端调用：'+provider+'（同样计入每日上限）')
   c.execute('INSERT INTO model_attempts(task_id,provider,status,detail,created_at) VALUES(?,?,?,?,?)',(t['id'],provider,'running','',app.now()));attempt_id=c.execute('SELECT last_insert_rowid()').fetchone()[0]
   metering.begin(c,app,attempt_id,t['id'],provider,model)
  routing['status']='running';routing['attempts'].append({'provider':provider,'attempt_id':attempt_id,'status':'running'});write_routing()
  attempted+=1;target=rd if attempted==1 else rd/provider
  before=metering.artifact_stamp(target,provider);started=time.monotonic();outcome='failed';detail=''
  try:
   target.mkdir(exist_ok=True)
   (target/'schema.json').write_text(json.dumps(schema,ensure_ascii=False),encoding='utf-8')
   if provider=='deepseek':result=engine.run_deepseek(target,prompt,schema,cfg)
   elif provider=='codex':result=engine.run_codex(target,prompt,schema)
   else:
    def cancelled():
     with app.connect() as c:
      row=c.execute('SELECT status FROM tasks WHERE id=?',(t['id'],)).fetchone()
     return bool(row and row[0]=='cancelled')
    result=local_run(target,prompt,schema,cancelled)
   with app.connect() as c:
    task_status=c.execute('SELECT status FROM tasks WHERE id=?',(t['id'],)).fetchone()
   if task_status and task_status[0]=='cancelled':raise CancelledError('任务已取消，保留本次实际用量')
   # Validate all backends before accepting a fallback's output.
   notes=[];result=app.learning.normalize_notes(result,notes);result=app.repair_enums(result,schema,notes)
   problem=app.validate_schema(result,schema)
   if problem:raise app.TransientError('返回结构不符合要求：'+problem)
   if notes and isinstance(result.get('evidence'),list):result['evidence']+=notes
   outcome='completed'
  except CancelledError:
   outcome='cancelled';detail='董事长取消任务'
   with app.LOCK,app.connect() as c:c.execute("UPDATE model_attempts SET status='cancelled',detail='董事长取消任务' WHERE id=?",(attempt_id,))
   raise
  except (RuntimeError,OSError,ValueError,urllib.error.URLError,socket.timeout) as exc:
   detail=str(exc)[:600];key=str(cfg.get('deepseek_api_key') or '')
   if key:detail=detail.replace(key,'[密钥已隐藏]')
   with app.connect() as c:task_status=c.execute('SELECT status FROM tasks WHERE id=?',(t['id'],)).fetchone()
   if task_status and task_status[0]=='cancelled':
    outcome='cancelled';detail='董事长取消任务'
    with app.LOCK,app.connect() as c:c.execute("UPDATE model_attempts SET status='cancelled',detail=? WHERE id=?",(detail,attempt_id))
    raise CancelledError(detail) from exc
   seconds=1800 if isinstance(exc,app.QuotaError) else 120
   with app.LOCK,app.connect() as c:
    c.execute('UPDATE model_attempts SET status=?,detail=? WHERE id=?',('failed',detail,attempt_id))
    c.execute('INSERT OR REPLACE INTO provider_health VALUES(?,?,?,?)',(provider,time.time()+seconds,detail,app.now()))
    app.event(c,t['id'],t['role'],'model_fallback',provider+'未完成：'+detail[:180]+'；尝试下一可用后端。')
   problems.append(provider+'：'+detail);continue
  finally:
   usage=metering.read_usage(target,provider,before)
   with app.LOCK,app.connect() as c:metering.finish(c,app,attempt_id,outcome,round((time.monotonic()-started)*1000),usage,detail)
   routing['attempts'][-1].update(status=outcome,detail=detail,model=usage.get('model') or model)
   routing['status']=outcome;write_routing()
  with app.LOCK,app.connect() as c:
   c.execute("UPDATE model_attempts SET status='completed' WHERE id=?",(attempt_id,))
   c.execute('DELETE FROM provider_health WHERE provider=?',(provider,))
   app.event(c,t['id'],t['role'],'model_used','本次实际使用：'+provider+(' · '+LOCAL_MODEL if provider=='local' else ''))
  routing.update(actual_backend=provider,actual_model=usage.get('model') or model,limitations=model_policy.assess(provider,routing['policy'],len(prompt))['limitations'],status='completed')
  write_routing()
  engine.health='实际调用已验证（'+provider+'）';engine.last_error=None;return result
 routing['status']='budget_blocked' if estimate_blocked else 'unavailable';routing['problems']=problems;write_routing()
 if estimate_blocked:raise BudgetError('费用策略阻止云端尝试，当前没有符合授权且可完成任务的后端；'+ ' / '.join(problems)[:1100])
 raise app.QuotaError('已配置后端均暂不可用，稍后自动重试；'+ ' / '.join(problems)[:1100])
