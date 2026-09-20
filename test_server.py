"""Isolated regression checks; no model calls or business database writes."""
import io, json, os, sys, inspect, tempfile, threading, time, unittest, urllib.request, urllib.error, zipfile
from pathlib import Path
from unittest.mock import patch
from test_fixtures import IsolatedCompany
import server as app

class OfficeTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.fixture=IsolatedCompany(app,candidates=8)
  cls.http=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler);app.PORT=cls.http.server_port
  cls.url=f'http://127.0.0.1:{app.PORT}'
  threading.Thread(target=cls.http.serve_forever,daemon=True).start()
  cls.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 @classmethod
 def tearDownClass(cls):cls.http.shutdown();cls.http.server_close();cls.fixture.close()
 def request(self,path,body=None,token=True,origin=None):
  headers={'Content-Type':'application/json'}
  if token:headers['X-Office-Token']=app.TOKEN
  if origin:headers['Origin']=origin
  req=urllib.request.Request(self.url+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
  try:
   with self.opener.open(req) as r:return r.status,json.load(r)
  except urllib.error.HTTPError as e:return e.code,json.load(e)
 def raw(self,path):
  with self.opener.open(urllib.request.Request(self.url+path)) as r:return r.status,r.headers.get('Content-Type'),r.read()
 def test_csrf_and_cross_origin(self):
  self.assertEqual(self.request('/api/tasks',{'title':'t','instruction':'i'},token=False)[0],403)
  self.assertEqual(self.request('/api/tasks',{'title':'t','instruction':'i'},origin='https://example.com')[0],403)
 def test_recursive_consultation_cancel_and_lesson_review(self):
  with app.connect() as c:
   root=app.new_task(c,'协作树','测试','chief','plan')
   child=app.new_task(c,'部门任务','测试','sales',parent=root)
   peer=app.new_task(c,'请教','测试','finance','peer',parent=child)
   c.execute("UPDATE tasks SET status='delegated' WHERE id=?",(root,))
   c.execute("UPDATE tasks SET status='consulting' WHERE id=?",(child,))
   app.learning.remember(c,{'id':child,'role':'sales'},{'lessons':[{'title':'测试方法','body':'核实来源再交付'}]},app.uid,app.now)
   lesson=c.execute('SELECT id FROM lessons WHERE task_id=?',(child,)).fetchone()[0]
   c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(json.dumps({'report':'已核对来源的内部测试交付'}),child))
  self.assertEqual(self.request('/api/lesson',{'id':lesson,'action':'approve'},token=False)[0],403)
  self.assertEqual(self.request('/api/lesson',{'id':lesson,'action':'approve'})[0],200)
  self.assertEqual(self.request('/api/lesson',{'id':lesson,'action':'approve'})[0],400)
  self.assertEqual(self.request('/api/lesson',{'id':lesson,'action':'retire'})[0],200)
  with app.connect() as c:c.execute("UPDATE tasks SET status='consulting' WHERE id=?",(child,))
  self.assertEqual(self.request('/api/task-action',{'id':root,'action':'cancel'})[0],200)
  with app.connect() as c:
   for ident in (root,child,peer):self.assertEqual(c.execute('SELECT status FROM tasks WHERE id=?',(ident,)).fetchone()[0],'cancelled')
 def test_request_validation(self):
  self.assertEqual(self.request('/api/tasks',[])[0],400)
  self.assertEqual(self.request('/api/tasks',{'title':'','instruction':'i'})[0],400)
  self.assertEqual(self.request('/api/tasks',{'title':'t','instruction':'i','role':'invalid'})[0],400)
 def test_create_retry_recovery(self):
  status,result=self.request('/api/tasks',{'title':'恢复检查','instruction':'内部任务','role':'finance'})
  self.assertEqual(status,201);ident=result['id']
  with app.connect() as c:c.execute("UPDATE tasks SET status='running' WHERE id=?",(ident,))
  app.init()
  with app.connect() as c:self.assertEqual(c.execute('SELECT status FROM tasks WHERE id=?',(ident,)).fetchone()[0],'failed')
  self.assertEqual(self.request('/api/task-action',{'id':ident,'action':'retry','context':'补充'})[0],200)
 def test_approval_records_without_external_execution(self):
  with app.connect() as c:c.execute('INSERT INTO approvals VALUES(?,?,?,?,?,?,?,NULL)',('review1',None,'external_message','草稿','具体内容','pending',app.now()))
  status,r=self.request('/api/approval',{'id':'review1','decision':'approve'})
  self.assertEqual(status,200);self.assertFalse(r['external_action_executed'])
  self.assertEqual(r['status'],'approved_pending_manual_execution')
  self.assertEqual(self.request('/api/approval',{'id':'review1','decision':'approve'})[0],400)
 def test_deliverable_path_boundary(self):
  self.assertEqual(self.request('/api/deliverable?id=../../server.py')[0],400)
  self.assertEqual(self.request('/data/office.sqlite3')[0],404)
 def test_plan_and_cancel_children(self):
  engine=app.Engine()
  engine.run_model=lambda *a:{'summary':'分工','tasks':[{'role':'hr','title':'人事','instruction':'整理资料'},{'role':'agency','title':'招商','instruction':'整理待办'}]}
  with app.connect() as c:
   ident=app.new_task(c,'协作','分析','chief','plan');t=dict(c.execute('SELECT * FROM tasks WHERE id=?',(ident,)).fetchone())
  engine.execute(t)
  with app.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM tasks WHERE parent_id=?',(ident,)).fetchone()[0],2)
  self.assertEqual(self.request('/api/task-action',{'id':ident,'action':'cancel'})[0],200)
  with app.connect() as c:self.assertTrue(all(r[0]=='cancelled' for r in c.execute('SELECT status FROM tasks WHERE parent_id=?',(ident,))))
 def test_candidate_record_persists(self):
  candidates=app.source_data()['candidates'];self.assertEqual(len(candidates),8)
  self.assertEqual({x['id'] for x in candidates},set(self.fixture.candidate_ids))
  self.assertTrue(all(x['name'].startswith('虚构候选人') for x in candidates))
  ident=candidates[0]['id']
  self.assertEqual(self.request('/api/candidate',{'id':ident,'status':'待沟通','note':'隔离测试'})[0],200)
  app.init()
  with app.connect() as c:self.assertEqual(c.execute('SELECT note FROM candidate_notes WHERE candidate_id=?',(ident,)).fetchone()[0],'隔离测试')
 def test_hr_evidence_includes_resume_text(self):
  """简历正文必须进入提示词链路，否则人事任务会一直报“缺简历原文”。"""
  for role in ('hr','chief'):
   data=json.loads(app.evidence(role))
   self.assertIn('候选人简历正文',data,role+' 应能看到简历正文')
   self.assertIn('candidates',data,role+' 应能看到候选人台账')
   resumes=data['候选人简历正文']
   self.assertTrue(resumes,role+' 应当加载到至少一份简历正文')
   self.assertTrue(all(r.get('简历正文') for r in resumes))
   self.assertTrue(all(len(r['简历正文'])<=app.HR_RESUME_CHARS+40 for r in resumes),'单份简历应受长度约束')
   self.assertTrue(all(r.get('姓名') and r.get('候选人编号') for r in resumes),'简历需带姓名与编号以便对应')
  data=json.loads(app.evidence('hr'))
  self.assertIn('简历提取核验',data)
 def test_roles_without_hr_scope_do_not_get_candidates(self):
  """资料按岗位隔离：销售客户等岗位不应拿到候选人资料，避免越权处理人事。"""
  data=json.loads(app.evidence('sales'))
  self.assertNotIn('candidates',data)
  self.assertNotIn('候选人简历正文',data)
 def test_plan_prompt_warns_about_role_data_scope(self):
  """幕僚长分派前必须知道各岗位能看到什么，否则会把人事活派给销售客户。"""
  src=inspect.getsource(app.Engine.execute)
  self.assertIn('派错岗位会让该岗位看不到所需数据',src)
  for role_name in ['AI人事','财务经营','项目督办','招商代理','销售客户','产品技术','新媒体','情报融资']:
   self.assertIn(role_name,src)
 def test_parked_tasks_can_be_archived(self):
  """等待资料 / 等待审阅的任务必须能归档，否则会永久占着列表。"""
  engine=app.Engine()
  with app.connect() as c:ident=app.new_task(c,'归档检查','内部任务','finance')
  for parked in ('waiting_input','needs_review','failed'):
   with app.connect() as c:c.execute('UPDATE tasks SET status=? WHERE id=?',(parked,ident))
   self.assertEqual(self.request('/api/task-action',{'id':ident,'action':'cancel'})[0],200,f'{parked} 应可归档')
   with app.connect() as c:self.assertEqual(c.execute('SELECT status FROM tasks WHERE id=?',(ident,)).fetchone()[0],'cancelled')
  with app.connect() as c:c.execute("UPDATE tasks SET status='completed' WHERE id=?",(ident,))
  self.assertEqual(self.request('/api/task-action',{'id':ident,'action':'cancel'})[0],400,'已交付的任务不应可归档')
 def test_resume_text_never_enters_the_state_payload(self):
  """简历正文不得进入 /api/state，否则每 5 秒轮询都会把这几十 KB 重传给浏览器。"""
  payload=json.dumps(self.request('/api/state')[1],ensure_ascii=False)
  self.assertNotIn('候选人简历正文',payload)
  self.assertTrue(all('text_file' in c for c in json.loads(payload)['candidates'] if c.get('text_file')),'台账仍保留路径字段')
 def test_health_reports_database_and_codex(self):
  status,r=self.request('/api/health')
  self.assertEqual(status,200);self.assertEqual(r['service'],'ai-office');self.assertEqual(r['database'],'ok')
  self.assertIn('codex_installed',r);self.assertTrue(r['ok'])
 def test_notes_are_listed_not_only_written(self):
  self.assertEqual(self.request('/api/notes',{'body':'隔离测试：新增客户需求'})[0],201)
  status,r=self.request('/api/notes')
  self.assertEqual(status,200);self.assertTrue(any('隔离测试' in n['body'] for n in r['notes']))
 def test_settings_boundaries(self):
  self.assertEqual(self.request('/api/settings',{'auto_retry':2})[0],200)
  self.assertEqual(self.request('/api/settings',{'auto_retry':9})[0],400)
  self.assertEqual(self.request('/api/settings',{'keep_runs_days':0})[0],200)
  self.assertEqual(self.request('/api/settings',{'keep_runs_days':-1})[0],400)
  self.assertEqual(self.request('/api/settings',{'auto_retry':True})[0],400)
 def test_logs_snapshot_shape(self):
  status,r=self.request('/api/logs')
  self.assertEqual(status,200)
  for key in ['engine','runs','failed_tasks','events','source_health','data_bytes','runs_bytes','settings']:self.assertIn(key,r)
  self.assertTrue(any(x['label']=='工作台' for x in r['source_health']))
 def test_state_includes_health_notes_and_stats(self):
  status,r=self.request('/api/state')
  self.assertEqual(status,200)
  for key in ['source_health','board_notes','task_stats','deliverable_count']:self.assertIn(key,r)
  self.assertTrue(all('ok' in x for x in r['source_health']))
 def test_export_zip_contains_database_and_task_list(self):
  status,ctype,raw=self.raw('/api/export')
  self.assertEqual(status,200);self.assertEqual(ctype,'application/zip')
  with zipfile.ZipFile(io.BytesIO(raw)) as z:
   names=z.namelist()
   self.assertIn('office.sqlite3',names);self.assertIn('任务清单.csv',names);self.assertIn('导出说明.txt',names)
   self.assertTrue(z.read('任务清单.csv').startswith(b'\xef\xbb\xbf'))
 def test_evidence_pack_trims_without_breaking_json(self):
  big={'items':[{'i':i,'text':'x'*200} for i in range(2000)]}
  raw=app.pack_evidence(big,limit=5000)
  self.assertLessEqual(len(raw),5000)
  self.assertIn('_裁剪说明',raw)
  json.loads(raw)
  small={'items':[1,2,3]}
  self.assertEqual(json.loads(app.pack_evidence(small,limit=5000)),small)
 def test_watch_scans_directory_and_reports_broken_source(self):
  tmp=tempfile.TemporaryDirectory();root=Path(tmp.name)
  (root/'经营数据').mkdir();(root/'人事').mkdir();(root/'代理体系').mkdir()
  (root/'工作台.json').write_text('{}',encoding='utf-8')
  (root/'经营数据'/'收款台账.json').write_text('{}',encoding='utf-8')
  old=app.SOURCE;app.SOURCE=root
  try:
   with app.connect() as c:
    app.set_setting(c,'enabled',True);app.set_setting(c,'watch_sources',True)
    c.execute("UPDATE settings SET value=? WHERE key='source_fingerprint'",(json.dumps(''),))
    c.execute("DELETE FROM tasks WHERE source='资料更新'")
   engine=app.Engine();engine.watch()
   (root/'经营数据'/'民用灭火产品成本价_2026-10-01.json').write_text('{"items":[]}',encoding='utf-8')
   engine.last_watch=0;engine.watch()
   with app.connect() as c:
    rows=[dict(r) for r in c.execute("SELECT title,instruction FROM tasks WHERE source='资料更新'")]
   self.assertEqual(len(rows),1)
   self.assertIn('产品成本',rows[0]['instruction'])
   (root/'经营数据'/'收款台账.json').write_text('{ 损坏',encoding='utf-8')
   app.source_data()
   self.assertTrue(any('收款台账' in k for k in app.SOURCE_ERRORS))
   health={x['label']:x for x in app.source_health()}
   self.assertFalse(health['收款台账']['ok'])
   self.assertTrue(health['工作台']['ok'])
  finally:
   app.SOURCE=old;tmp.cleanup()
 def test_watch_rebaselines_without_task_after_version_change(self):
  tmp=tempfile.TemporaryDirectory();root=Path(tmp.name)
  (root/'经营数据').mkdir();(root/'人事').mkdir();(root/'代理体系').mkdir()
  (root/'工作台.json').write_text('{}',encoding='utf-8')
  old=app.SOURCE;app.SOURCE=root
  try:
   with app.connect() as c:
    app.set_setting(c,'enabled',True);app.set_setting(c,'watch_sources',True)
    c.execute("UPDATE settings SET value=? WHERE key='source_fingerprint'",(json.dumps('旧算法指纹'),))
    c.execute("UPDATE settings SET value=? WHERE key='watch_version'",(json.dumps(app.WATCH_VERSION-1),))
    c.execute("DELETE FROM tasks WHERE source='资料更新'")
   engine=app.Engine();engine.watch()
   with app.connect() as c:
    after=c.execute("SELECT count(*) FROM tasks WHERE source='资料更新'").fetchone()[0]
    version=json.loads(c.execute("SELECT value FROM settings WHERE key='watch_version'").fetchone()[0])
   self.assertEqual(after,0)
   self.assertEqual(version,app.WATCH_VERSION)
  finally:
   app.SOURCE=old;tmp.cleanup()
 def test_find_codex_falls_back_when_path_entry_is_stale(self):
  real_which,real_local=app.shutil.which,os.environ.get('LOCALAPPDATA')
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);exe=root/'OpenAI'/'Codex'/'bin'/'deadbeef'/'codex.exe'
   exe.parent.mkdir(parents=True);exe.write_text('stub',encoding='utf-8')
   try:
    app.shutil.which=lambda name:None
    os.environ['LOCALAPPDATA']=str(root)
    self.assertEqual(app.find_codex(force=True),str(exe))
   finally:
    app.shutil.which=real_which
    if real_local is None:os.environ.pop('LOCALAPPDATA',None)
    else:os.environ['LOCALAPPDATA']=real_local
    app.find_codex(force=True)
 def test_codex_error_detail_reads_events_log(self):
  with tempfile.TemporaryDirectory() as tmp:
   rd=Path(tmp)
   (rd/'stderr.log').write_text('',encoding='utf-8')
   (rd/'events.jsonl').write_text('\n'.join([
    json.dumps({'type':'thread.started'}),
    json.dumps({'type':'error','message':"You've hit your usage limit. try again at 4:10 PM."}),
    json.dumps({'type':'turn.failed','error':{'message':'usage limit'}})]),encoding='utf-8')
   detail=app.run_error_detail(rd)
   self.assertIn('usage limit',detail)
   self.assertTrue(app.is_quota_error(detail))
   self.assertFalse(app.is_quota_error('网络连接超时'))
   self.assertFalse(app.is_quota_error(''))
 def test_quota_error_is_not_auto_retried(self):
  self.assertFalse(issubclass(app.QuotaError,app.TransientError))
  self.assertTrue(issubclass(app.TransientError,RuntimeError))
  self.assertTrue(issubclass(app.QuotaError,RuntimeError))
 def test_quota_block_is_reported_to_the_console(self):
  app.ENGINE.blocked_until=time.time()+600;app.ENGINE.block_reason='额度受限测试'
  try:
   status,r=self.request('/api/state')
   self.assertEqual(status,200)
   self.assertIsNotNone(r['engine']['blocked_until'])
   self.assertEqual(r['engine']['block_reason'],'额度受限测试')
  finally:
   app.ENGINE.blocked_until=0;app.ENGINE.block_reason=None
 def test_ui_has_no_baked_business_facts(self):
  """界面不得写死业务事实，否则资料变化后仍会显示过期结论。"""
  src=(app.ROOT/'dist'/'app.js').read_text('utf-8')
  for word in ['贵阳','周心薏','沈飞','吉利','灭火电工胶带','端子防护','2,400万元','7种民用产品','2026年9月17日']:
   self.assertNotIn(word,src,'界面源码不应写死业务事实：'+word)
 def test_ui_wires_every_console_endpoint(self):
  src=(app.ROOT/'dist'/'app.js').read_text('utf-8')
  for endpoint in ['/api/state','/api/tasks','/api/notes','/api/export','/api/settings','/api/task-action','/api/approval','/api/candidate','/api/logs']:
   self.assertIn(endpoint,src,'界面应调用：'+endpoint)
 def test_html_loads_only_local_assets(self):
  """页面只能引用本机资源，与 CSP 的 script-src 'self' 一致。"""
  html=(app.ROOT/'dist'/'index.html').read_text('utf-8')
  for asset in ['/app.js','/style.css','/favicon.svg']:self.assertIn(asset,html)
  self.assertNotIn('http://',html.replace('http://127.0.0.1',''))
  self.assertNotIn('https://',html)
 def test_briefing_plan_timing_and_once_per_day(self):
  base={'enabled':True,'briefing_enabled':True,'briefing_time':'08:30','briefing_last_date':''}
  mk=lambda **kw:dict(base,**kw)
  at=lambda h,m:app.datetime(2026,9,17,h,m,tzinfo=app.TZ)
  self.assertFalse(app.briefing_plan(mk(),at(8,29))[0],'未到计划时间不应排入')
  self.assertTrue(app.briefing_plan(mk(),at(8,30))[0],'到点应排入')
  self.assertTrue(app.briefing_plan(mk(),at(14,0))[0],'错过计划时间应补排')
  self.assertFalse(app.briefing_plan(mk(briefing_last_date='2026-09-17'),at(23,0))[0],'同一天只排一次')
  self.assertFalse(app.briefing_plan(mk(enabled=False),at(14,0))[0],'队列暂停时不排入')
  self.assertFalse(app.briefing_plan(mk(briefing_enabled=False),at(14,0))[0],'晨报关闭时不排入')
  self.assertEqual(app.briefing_plan(mk(briefing_time='8:30'),at(8,30))[1],'08:30')
 def test_parse_clock_rejects_bad_input(self):
  self.assertEqual(app.parse_clock('08:30'),(8,30))
  self.assertEqual(app.parse_clock('8:05'),(8,5))
  self.assertEqual(app.parse_clock('00:00'),(0,0))
  self.assertEqual(app.parse_clock('25:00'),(8,30))
  self.assertEqual(app.parse_clock('abc'),(8,30))
  self.assertEqual(app.parse_clock('12:00',None),(12,0))
  self.assertIsNone(app.parse_clock('bad',None))
 def test_schedule_enqueues_once_per_day(self):
  engine=app.Engine()
  with app.connect() as c:
   c.execute("DELETE FROM tasks WHERE source='每日晨报'")
   app.set_setting(c,'briefing_time','00:00');app.set_setting(c,'briefing_last_date','')
   app.set_setting(c,'briefing_enabled',True);app.set_setting(c,'enabled',True)
   app.set_setting(c,'provider','deepseek');app.set_setting(c,'deepseek_api_key','synthetic-scheduler-key')
  engine.last_schedule=0;engine.schedule()
  engine.last_schedule=0;engine.schedule()
  with app.connect() as c:rows=[dict(r) for r in c.execute("SELECT * FROM tasks WHERE source='每日晨报'")]
  self.assertEqual(len(rows),1,'同一天不得重复排入晨报')
  self.assertEqual(rows[0]['role'],'chief')
  self.assertIn('Gmail',rows[0]['instruction'])
  self.assertIn('未覆盖',rows[0]['instruction'],'必须声明云端数据源本轮未覆盖')
  self.assertEqual(app.schedule_state()['last_task']['id'],rows[0]['id'])
 def test_schedule_skipped_when_backend_not_configured(self):
  """后端不可用时不排晨报，避免每天白排一个必然失败的任务。

  开启故障切换后，“不可用”指整条切换链都不可用，因此这里显式关闭切换来构造该场景。
  """
  only={'provider':'deepseek','deepseek_api_key':'','auto_fallback':False,'local_fallback':False}
  self.assertEqual(app.backend_problem(only),'DeepSeek 未配置密钥')
  self.assertIsNone(app.backend_problem({'provider':'deepseek','deepseek_api_key':'sk-x'}))
  engine=app.Engine()
  with app.connect() as c:
   c.execute("DELETE FROM tasks WHERE source='每日晨报'")
   app.set_setting(c,'briefing_time','00:00');app.set_setting(c,'briefing_last_date','')
   app.set_setting(c,'briefing_blocked_date','');app.set_setting(c,'provider','deepseek')
   app.set_setting(c,'deepseek_api_key','');app.set_setting(c,'enabled',True)
   app.set_setting(c,'briefing_enabled',True)
   app.set_setting(c,'auto_fallback',False);app.set_setting(c,'local_fallback',False)
  try:
   engine.last_schedule=0;engine.schedule()
   with app.connect() as c:
    self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE source='每日晨报'").fetchone()[0],0)
    last=json.loads(c.execute("SELECT value FROM settings WHERE key='briefing_last_date'").fetchone()[0])
   self.assertEqual(last,'','未排入时不应把当天标记为已排，配置后仍可补排')
   self.assertEqual(app.schedule_state()['catch_up'],True,'配置完成后应当仍能补排')
  finally:
   with app.connect() as c:
    app.set_setting(c,'auto_fallback',True);app.set_setting(c,'local_fallback',True)

 def test_backend_failover_chain_and_cooldown(self):
  """故障切换：链路顺序正确；任一后端可用即不阻塞；冷却期视为不可用。"""
  self.assertEqual(app.router.chain({'provider':'deepseek'}),['deepseek','codex','local'])
  self.assertEqual(app.router.chain({'provider':'codex'}),['codex','deepseek','local'])
  self.assertEqual(app.router.chain({'provider':'deepseek','auto_fallback':False}),['deepseek','local'])
  self.assertEqual(app.router.chain({'provider':'deepseek','auto_fallback':False,'local_fallback':False}),['deepseek'])
  self.assertEqual(app.router.chain({'provider':'local'}),['local','deepseek','codex'])
  self.assertIsNone(app.backend_problem({'provider':'deepseek','deepseek_api_key':'sk-x'}))
  # 主后端冷却时，若还有备用后端就不该判定为不可用
  with app.connect() as c:
   c.execute('INSERT OR REPLACE INTO provider_health VALUES(?,?,?,?)',('deepseek',time.time()+600,'测试冷却',app.now()))
  try:
   solo=app.backend_problem({'provider':'deepseek','deepseek_api_key':'sk-x','auto_fallback':False,'local_fallback':False})
   self.assertIn('冷却',solo,'唯一后端冷却时应报出原因')
   with patch.object(app,'find_codex',return_value='synthetic-codex'):
    self.assertIsNone(app.backend_problem({'provider':'deepseek','deepseek_api_key':'sk-x'}),
      '还有备用后端时不应因主后端冷却而停排')
  finally:
   with app.connect() as c:
    c.execute('DELETE FROM provider_health WHERE provider=?',('deepseek',));c.commit()

 def test_approvals_batch_guards_and_processing(self):
  """批量处理：内部类可直接处理；选中范围含对外类时必须显式确认；任何批量都不触发对外动作。"""
  with app.connect() as c:
   root=app.new_task(c,'批量测试来源','测试','chief','work')
   made={}
   for kind,title in [('internal','批量内部A'),('internal','批量内部B'),('quote','批量报价C'),('contract','批量合同D')]:
    ident=app.uid();made[title]=ident
    c.execute('INSERT INTO approvals VALUES(?,?,?,?,?,?,?,NULL)',(ident,root,kind,title,'详述','pending',app.now()))
   c.commit()
  def status_of(aid):
   with app.connect() as c:return c.execute('SELECT status FROM approvals WHERE id=?',(aid,)).fetchone()['status']
  # 1) 选中范围含对外类但未确认 → 拒绝，且一条都不改
  code,_=self.request('/api/approvals-batch',{'kind':'quote','decision':'approve'})
  self.assertEqual(code,400,'含对外类未确认时必须拒绝')
  self.assertEqual(status_of(made['批量报价C']),'pending')
  # 2) 显式确认后才处理对外类
  code,body=self.request('/api/approvals-batch',{'kind':'quote','decision':'approve','confirm_external':True})
  self.assertEqual(code,200)
  self.assertEqual(body['by_kind'].get('quote'),1)
  self.assertFalse(body['external_action_executed'],'批量同意不得触发任何对外动作')
  self.assertEqual(status_of(made['批量报价C']),'approved_pending_manual_execution')
  # 2b) 合同类同样必须确认（白名单之外的类型都算对外）
  code,_=self.request('/api/approvals-batch',{'kind':'contract','decision':'approve'})
  self.assertEqual(code,400,'合同类未确认时必须拒绝')
  self.assertEqual(status_of(made['批量合同D']),'pending')
  # 3) 内部类无需确认即可处理
  code,body=self.request('/api/approvals-batch',{'ids':[made['批量内部A'],made['批量内部B']],'decision':'approve'})
  self.assertEqual(code,200)
  self.assertEqual(body['processed'],2)
  self.assertEqual(status_of(made['批量内部A']),'approved_pending_manual_execution')
  self.assertEqual(status_of(made['批量内部B']),'approved_pending_manual_execution')
  # 4) 已处理的不被二次改动
  code,body=self.request('/api/approvals-batch',{'ids':[made['批量内部A']],'decision':'reject'})
  self.assertEqual(code,200)
  self.assertEqual(body['processed'],0,'已处理的审批不应被再次改动')
  self.assertEqual(status_of(made['批量内部A']),'approved_pending_manual_execution')
  # 5) 无效决定被拒绝
  self.assertEqual(self.request('/api/approvals-batch',{'kind':'internal','decision':'maybe'})[0],400)

 def test_ai_staffing_request_and_approval(self):
  """部门提出增员 → 董事长批准 → 新增 AI 员工并自动排入首项任务。"""
  with app.connect() as c:
   root=app.new_task(c,'增员测试来源','测试','product','work')
   result={'staffing_requests':[{'name':'测试材料专员','job':'负责材料测试与判据整理',
     'reason':'当前缺少材料测试能力，验证环节卡在同一人身上','first_task':'整理现有测试清单与缺口'}]}
   app.org.save_requests(c,app,{'id':root,'role':'product'},result)
   row=c.execute("SELECT s.id AS sid,a.id AS aid FROM staff_requests s JOIN approvals a ON a.id=s.id").fetchone()
   self.assertIsNotNone(row,'应生成增员申请与待审记录')
   ident=row['aid']
  self.assertEqual(app.backend_problem({'provider':'deepseek','deepseek_api_key':'sk-x'}),None)
  before=len(app.ROLES)
  status,body=self.request('/api/approval',{'id':ident,'decision':'approve'})
  self.assertEqual(status,200)
  self.assertEqual(body['status'],'approved_executed')
  self.assertFalse(body['external_action_executed'],'增员审批不得触发任何对外动作')
  self.assertEqual(len(app.ROLES),before+1,'批准后名册应新增一名 AI 员工')
  emp=[r for r in app.ROLES if r['id']==body['employee_id']]
  self.assertEqual(len(emp),1)
  self.assertEqual(emp[0]['department'],'product')
  self.assertTrue(emp[0]['is_employee'])
  with app.connect() as c:
   n=c.execute("SELECT count(*) FROM tasks WHERE role=? AND source='董事长批准AI增员'",(body['employee_id'],)).fetchone()[0]
  self.assertEqual(n,1,'应自动排入首项任务')
  self.assertEqual(self.request('/api/approval',{'id':ident,'decision':'approve'})[0],400,'同一申请不得重复批准')
  # 收尾：恢复基础名册，避免影响后续测试
  with app.connect() as c:
   c.execute('DELETE FROM ai_staff WHERE id=?',(body['employee_id'],))
   c.execute("DELETE FROM tasks WHERE role=?",(body['employee_id'],))
   app.refresh_roles(c);c.commit()
  self.assertEqual(len(app.ROLES),before,'测试结束应恢复原名册')
 def test_schedule_skipped_while_queue_paused(self):
  engine=app.Engine()
  with app.connect() as c:
   c.execute("DELETE FROM tasks WHERE source='每日晨报'")
   app.set_setting(c,'briefing_time','00:00');app.set_setting(c,'briefing_last_date','');app.set_setting(c,'enabled',False)
  try:
   engine.last_schedule=0;engine.schedule()
   with app.connect() as c:self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE source='每日晨报'").fetchone()[0],0)
  finally:
   with app.connect() as c:app.set_setting(c,'enabled',True)
 def test_schedule_state_reports_next_run(self):
  today=app.datetime.now(app.TZ).strftime('%Y-%m-%d')
  with app.connect() as c:
   app.set_setting(c,'briefing_time','08:30');app.set_setting(c,'briefing_last_date',today)
  st=app.schedule_state()
  self.assertTrue(st['ran_today']);self.assertFalse(st['catch_up']);self.assertEqual(st['time'],'08:30')
  self.assertIn('next_run_at',st)
 def test_briefing_settings_validation(self):
  self.assertEqual(self.request('/api/settings',{'briefing_time':'07:15'})[0],200)
  self.assertEqual(self.request('/api/settings',{'briefing_time':'25:00'})[0],400)
  self.assertEqual(self.request('/api/settings',{'briefing_time':'abc'})[0],400)
  self.assertEqual(self.request('/api/settings',{'briefing_enabled':False})[0],200)
  self.assertEqual(self.request('/api/settings',{'briefing_enabled':'yes'})[0],400)
 def test_api_key_never_reaches_the_browser(self):
  with app.connect() as c:app.set_setting(c,'deepseek_api_key','sk-secret-12345')
  try:
   self.assertNotIn('deepseek_api_key',app.public_settings(),'密钥不得出现在下发给浏览器的设置里')
   self.assertTrue(app.public_settings()['deepseek_key_configured'])
   self.assertNotIn('sk-secret-12345',json.dumps(self.request('/api/state')[1],ensure_ascii=False))
   self.assertNotIn('sk-secret-12345',json.dumps(self.request('/api/logs')[1],ensure_ascii=False))
   self.assertTrue(self.request('/api/state')[1]['model']['key_configured'])
  finally:
   with app.connect() as c:app.set_setting(c,'deepseek_api_key','')
 def test_provider_and_model_settings_validation(self):
  ok=lambda b:self.assertEqual(self.request('/api/settings',b)[0],200)
  bad=lambda b:self.assertEqual(self.request('/api/settings',b)[0],400)
  ok({'provider':'codex'});bad({'provider':'openai'})
  ok({'deepseek_model':'deepseek-v4-pro'});bad({'deepseek_model':'gpt-4'})
  ok({'deepseek_base_url':'https://api.deepseek.com'});bad({'deepseek_base_url':'ftp://x'})
  bad({'deepseek_max_tokens':100});ok({'deepseek_max_tokens':8000})
  ok({'deepseek_api_key':'sk-x'});bad({'deepseek_api_key':'x'*201})
  ok({'provider':'deepseek'})
 def test_schema_hint_satisfies_deepseek_json_mode(self):
  hint=app.schema_hint(app.BASE_SCHEMA)
  self.assertIn('json',hint.lower(),'官方要求提示词中必须出现 json 字样')
  for field in ['summary','report','status','missing_inputs','evidence','proposed_actions']:
   self.assertIn(field,hint)
  self.assertIn('"kind": "external_message"',hint,'枚举示例应取自 schema 自身')
 def test_validate_schema_catches_bad_model_output(self):
  self.assertIsNone(app.validate_schema(VALID_RESULT,app.BASE_SCHEMA))
  self.assertIn('缺少字段',app.validate_schema({'summary':'a'},app.BASE_SCHEMA))
  self.assertIn('允许范围',app.validate_schema({**VALID_RESULT,'status':'done'},app.BASE_SCHEMA))
  self.assertIn('数组',app.validate_schema({**VALID_RESULT,'missing_inputs':'x'},app.BASE_SCHEMA))
  self.assertIn('未定义字段',app.validate_schema({**VALID_RESULT,'extra':1},app.BASE_SCHEMA))
  self.assertIn('允许范围',app.validate_schema({**VALID_RESULT,'proposed_actions':[{'kind':'hack','title':'t','detail':'d'}]},app.BASE_SCHEMA))
  self.assertIn('json 对象',app.validate_schema(['x'],app.BASE_SCHEMA))
 def test_deepseek_requires_api_key(self):
  engine=app.Engine()
  with tempfile.TemporaryDirectory() as tmp:
   with self.assertRaises(RuntimeError) as cm:
    engine.run_deepseek(Path(tmp),'提示',app.BASE_SCHEMA,{**DEEPSEEK_CFG,'deepseek_api_key':''})
   self.assertIn('密钥',str(cm.exception))
 def test_deepseek_builds_json_mode_request_and_hides_key(self):
  engine=app.Engine();captured={}
  def opener(*a,**k):
   class O:
    def open(self,req,timeout=None):
     captured['url']=req.full_url;captured['body']=json.loads(req.data.decode('utf-8'))
     captured['auth']=req.get_header('Authorization');captured['timeout']=timeout
     return _FakeResp(json.dumps({'choices':[{'message':{'content':json.dumps(VALID_RESULT,ensure_ascii=False)}}]},ensure_ascii=False).encode('utf-8'))
   return O()
  real=app.urllib.request.build_opener;app.urllib.request.build_opener=opener
  try:
   with tempfile.TemporaryDirectory() as tmp:
    result=engine.run_deepseek(Path(tmp),'提示',app.BASE_SCHEMA,DEEPSEEK_CFG)
    self.assertEqual(result['status'],'completed')
    self.assertEqual(captured['url'],'https://api.deepseek.com/chat/completions')
    self.assertEqual(captured['body']['response_format'],{'type':'json_object'})
    self.assertEqual(captured['body']['model'],'deepseek-flash')
    self.assertEqual(captured['body']['stream'],False)
    self.assertIn('json',captured['body']['messages'][0]['content'].lower())
    self.assertEqual(captured['auth'],'Bearer sk-test-key')
    self.assertNotIn('sk-test-key',(Path(tmp)/'request.json').read_text('utf-8'),'归档的请求不得包含密钥')
  finally:app.urllib.request.build_opener=real
 def test_deepseek_maps_http_errors_to_clear_messages(self):
  engine=app.Engine()
  cases=[(401,RuntimeError,'拒绝访问'),(402,app.QuotaError,'余额不足'),(429,app.QuotaError,'频率'),(500,app.TransientError,'暂时不可用')]
  real=app.urllib.request.build_opener
  try:
   for code,exc,fragment in cases:
    err=urllib.error.HTTPError('https://api.deepseek.com/chat/completions',code,'err',{},io.BytesIO(b'{"error":"x"}'))
    app.urllib.request.build_opener=lambda *a,**k:fake_opener(error=err)
    with tempfile.TemporaryDirectory() as tmp:
     with self.assertRaises(exc) as cm:engine.run_deepseek(Path(tmp),'提示',app.BASE_SCHEMA,DEEPSEEK_CFG)
     self.assertIn(fragment,str(cm.exception),f'HTTP {code} 的提示应说明原因')
  finally:app.urllib.request.build_opener=real
 def test_deepseek_empty_content_is_retryable(self):
  engine=app.Engine()
  real=app.urllib.request.build_opener
  app.urllib.request.build_opener=lambda *a,**k:fake_opener({'choices':[{'message':{'content':''}}]})
  try:
   with tempfile.TemporaryDirectory() as tmp:
    with self.assertRaises(app.TransientError) as cm:engine.run_deepseek(Path(tmp),'提示',app.BASE_SCHEMA,DEEPSEEK_CFG)
   self.assertIn('空内容',str(cm.exception))
  finally:app.urllib.request.build_opener=real
 def test_deepseek_rejects_non_json_content(self):
  engine=app.Engine()
  real=app.urllib.request.build_opener
  app.urllib.request.build_opener=lambda *a,**k:fake_opener({'choices':[{'message':{'content':'好的，这是结果：'}}]})
  try:
   with tempfile.TemporaryDirectory() as tmp:
    with self.assertRaises(app.TransientError) as cm:engine.run_deepseek(Path(tmp),'提示',app.BASE_SCHEMA,DEEPSEEK_CFG)
   self.assertIn('不是有效JSON',str(cm.exception))
  finally:app.urllib.request.build_opener=real
 def test_deepseek_rejects_invalid_key_without_network(self):
  """模拟供应商401；验证无效密钥映射，不向外网提交测试请求。"""
  engine=app.Engine()
  err=urllib.error.HTTPError('https://api.deepseek.com/chat/completions',401,'invalid key',{},io.BytesIO(b'{"error":"invalid api key"}'))
  with patch.object(app.urllib.request,'build_opener',return_value=fake_opener(error=err)):
   with tempfile.TemporaryDirectory() as tmp:
    with self.assertRaises(RuntimeError) as error:
     engine.run_deepseek(Path(tmp),'只输出一个 json 对象',app.BASE_SCHEMA,{**DEEPSEEK_CFG,'deepseek_api_key':'sk-invalid-key-for-local-test'})
    self.assertIn('拒绝访问',str(error.exception))
 def test_enum_repair_saves_the_deliverable(self):
  """模型自创枚举值时，按安全兜底修正并保留交付，而不是丢掉整份内容。"""
  notes=[]
  bad={**VALID_RESULT,'status':'done','proposed_actions':[{'kind':'decision','title':'待定事项','detail':'内容'},{'kind':'external_message','title':'发信','detail':'内容'}]}
  self.assertIsNotNone(app.validate_schema(bad,app.BASE_SCHEMA),'未修正时应被拦下')
  fixed=app.repair_enums(bad,app.BASE_SCHEMA,notes)   # 原地修正
  self.assertEqual(fixed['status'],'needs_review','无效状态应保守归为待审阅')
  self.assertEqual(fixed['proposed_actions'][0]['kind'],'internal','无效动作类型应归为内部事项')
  self.assertEqual(fixed['proposed_actions'][1]['kind'],'external_message','合法取值不得被改动')
  self.assertEqual(len(notes),2)
  self.assertIsNone(app.validate_schema(fixed,app.BASE_SCHEMA),'修正后应通过本机校验')
 def test_schema_hint_lists_allowed_values(self):
  hint=app.schema_hint(app.BASE_SCHEMA)
  self.assertIn('取值限制',hint)
  self.assertIn('禁止自创',hint)
  self.assertIn('internal',hint)
  self.assertIn('needs_review',hint)
 def test_deepseek_reports_truncation_clearly(self):
  """输出被 max_tokens 截断时要说清楚原因，且不应按可重试处理（否则白烧额度）。"""
  engine=app.Engine()
  real=app.urllib.request.build_opener
  app.urllib.request.build_opener=lambda *a,**k:fake_opener({'choices':[{'finish_reason':'length','message':{'content':'{"summary":"没写完'}}],'usage':{'completion_tokens':8000}})
  try:
   with tempfile.TemporaryDirectory() as tmp:
    try:
     engine.run_deepseek(Path(tmp),'提示',app.BASE_SCHEMA,DEEPSEEK_CFG)
     self.fail('截断应当报错')
    except app.TransientError as e:
     self.fail('截断不应按可重试处理：'+str(e))
    except RuntimeError as e:
     self.assertIn('截断',str(e));self.assertIn('16000',str(e))
  finally:app.urllib.request.build_opener=real
 def test_cost_file_follows_newest_dated_record(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/'经营数据').mkdir()
   (root/'经营数据'/'民用灭火产品成本价_2026-09-16.json').write_text('{}',encoding='utf-8')
   (root/'经营数据'/'民用灭火产品成本价_2026-12-31.json').write_text('{}',encoding='utf-8')
   old=app.SOURCE;app.SOURCE=root
   try:self.assertEqual(app.cost_file().name,'民用灭火产品成本价_2026-12-31.json')
   finally:app.SOURCE=old
class _FakeResp:
 def __init__(self,payload):self._p=payload
 def read(self):return self._p
 def __enter__(self):return self
 def __exit__(self,*a):return False
def fake_opener(payload=None,error=None):
 """替身 opener：用于在不联网的前提下验证 DeepSeek 请求构造与错误映射。"""
 class O:
  def open(self,req,timeout=None):
   if error is not None:raise error
   return _FakeResp(json.dumps(payload,ensure_ascii=False).encode('utf-8'))
 return O()
DEEPSEEK_CFG={'deepseek_api_key':'sk-test-key','deepseek_model':'deepseek-flash',
 'deepseek_base_url':'https://api.deepseek.com','deepseek_max_tokens':8000}
VALID_RESULT={'summary':'结论','report':'正文','status':'completed','missing_inputs':[],'evidence':[],'proposed_actions':[]}

class LauncherTests(unittest.TestCase):
 """启动器行为：双击图标要打开页面，开机自启动要静默。"""
 def setUp(self):
  import launch
  self.launch=launch;self.opened=[];self.started=[]
  self.keep=(launch.webbrowser.open,launch.ready,launch.subprocess.Popen)
  launch.webbrowser.open=self.opened.append
  launch.ready=lambda:True                      # 服务已在运行
  launch.subprocess.Popen=lambda *a,**k:self.started.append(a) or None
 def tearDown(self):
  self.launch.webbrowser.open,self.launch.ready,self.launch.subprocess.Popen=self.keep
 def run_main(self,argv):
  old=sys.argv[:]
  try:
   sys.argv=['launch.py']+argv;self.launch.main()
  finally:sys.argv[:]=old
 def test_desktop_icon_opens_the_page(self):
  self.run_main([])
  self.assertEqual(len(self.opened),1)
  self.assertEqual(self.started,[])
 def test_autostart_stays_silent(self):
  self.run_main(['--no-browser'])
  self.assertEqual(self.opened,[])
 def test_autostart_env_variable_also_silences(self):
  os.environ['AI_OFFICE_NO_BROWSER']='1'
  try:
   self.run_main([])
   self.assertEqual(self.opened,[])
  finally:os.environ.pop('AI_OFFICE_NO_BROWSER',None)
 def test_running_service_is_not_started_twice(self):
  self.run_main([])
  self.assertEqual(self.started,[],'服务已在运行时不得重复启动')
if __name__=='__main__':unittest.main(verbosity=2)
