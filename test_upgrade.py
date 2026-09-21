import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import server as app
import office_org as org
import lesson_review
import model_router as router

class UpgradeTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.old=app.DATA,app.DB;self.oldroles=app.ROLES,app.ROLEMAP
  app.DATA=Path(self.temp.name);app.DB=app.DATA/'office.sqlite3';app.init()
  with app.connect() as c:app.set_setting(c,'meeting_enabled',False);app.set_setting(c,'meeting_scope','all')
 def tearDown(self):
  app.DATA,app.DB=self.old
  app.ROLES,app.ROLEMAP=self.oldroles
  self.temp.cleanup()
 def result(self):return dict(summary='测试结果',report='内部测试，来源待核实',status='completed',missing_inputs=[],evidence=[],proposed_actions=[])
 def test_minutes_revision_preserves_old_and_dedupes(self):
  with app.connect() as c:
   root=org.start(c,app,'2000-01-01')
   c.execute("UPDATE tasks SET status='completed',result=? WHERE parent_id=?",(json.dumps(self.result()),root))
   org.tick(c,app)
   c.execute("UPDATE tasks SET status='completed',result=? WHERE parent_id=?",(json.dumps(self.result()),root))
   org.tick(c,app)
   c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(json.dumps(self.result()),root))
   org.tick(c,app)
   self.assertEqual(c.execute('SELECT phase FROM office_meetings WHERE id=?',(root,)).fetchone()[0],'done')
   c.execute("UPDATE tasks SET result=?,updated_at='2099-01-01' WHERE parent_id=? AND role='media'",(json.dumps(dict(self.result(),report='补交')),root))
   org.tick(c,app);org.tick(c,app)
   self.assertEqual(c.execute('SELECT status FROM tasks WHERE id=?',(root,)).fetchone()[0],'queued')
   self.assertEqual(c.execute('SELECT count(*) FROM meeting_versions').fetchone()[0],1)
   self.assertEqual(c.execute("SELECT count(*) FROM events WHERE kind='minutes_refresh'").fetchone()[0],1)
   c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(json.dumps(dict(self.result(),report='新版纪要')),root))
   org.tick(c,app)
   self.assertEqual(c.execute('SELECT count(*) FROM meeting_versions').fetchone()[0],2)
 def test_cancelled_meeting_not_regenerated(self):
  with app.connect() as c:
   root=org.start(c,app,'2000-01-01');c.execute("UPDATE tasks SET status='cancelled' WHERE id=?",(root,));org.tick(c,app);org.tick(c,app)
   self.assertEqual(c.execute('SELECT phase FROM office_meetings').fetchone()[0],'cancelled')
 def test_lesson_review_preserves_decisions_and_flags(self):
  with app.connect() as c:
   t=app.new_task(c,'来源','测试','sales');c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(json.dumps(self.result()),t))
   for ident,title,body in [('a','核对方法','适用条件：交付前核实来源。局限：缺资料不能推断。'),('b','来源核对方法','适用条件：交付前核实来源。局限：缺资料不能推断。'),('c','价格规则','报价8800元永久有效')]:
    c.execute('INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?)',(ident,t,'sales',title,body,'pending',app.now(),app.now()))
   items=lesson_review.report(c,app)
   self.assertFalse(items[0]['flags']);self.assertEqual(items[1]['duplicate_of'],'a');self.assertTrue(items[2]['flags'])
   self.assertEqual(app.learning.context(c,'sales'),[])
   app.learning.decide(c,{'id':'a','action':'approve'},app.now)
   self.assertEqual(len(app.learning.context(c,'sales')),1);self.assertEqual(app.learning.context(c,'hr'),[])
 def test_failover_quota_to_local_and_budget(self):
  with app.connect() as c:
   tid=app.new_task(c,'故障演练','不调用云端','sales');app.event(c,tid,'sales','started','测试')
   t=dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
  rd=app.DATA/'run';rd.mkdir();engine=app.Engine();engine.run_deepseek=lambda *a:(_ for _ in ()).throw(app.QuotaError('balance'))
  cfg={'provider':'deepseek','deepseek_api_key':'test','auto_fallback':False,'local_fallback':True,'daily_limit':3}
  with patch.object(router,'local_run',return_value=self.result()) as local:
   r=router.run(engine,app,t,rd,'测试',app.BASE_SCHEMA,cfg);self.assertEqual(r['status'],'completed');self.assertEqual(local.call_count,1)
  with app.connect() as c:
   self.assertEqual(c.execute('SELECT count(*) FROM model_attempts').fetchone()[0],2)
   c.execute('DELETE FROM provider_health')
  cfg['daily_limit']=2
  with patch.object(router,'local_run') as local:
   with self.assertRaises(router.BudgetError):router.run(engine,app,t,rd,'测试',app.BASE_SCHEMA,cfg)
   local.assert_not_called()
 def test_cancel_does_not_try_next_backend(self):
  with app.connect() as c:
   tid=app.new_task(c,'取消','测试','sales');t=dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
  rd=app.DATA/'run';rd.mkdir()
  with patch.object(router,'local_run',side_effect=router.CancelledError('cancelled')):
   with self.assertRaises(router.CancelledError):router.run(app.Engine(),app,t,rd,'测试',app.BASE_SCHEMA,{'provider':'local','daily_limit':30})
  with app.connect() as c:self.assertEqual(c.execute('SELECT status FROM model_attempts').fetchone()[0],'cancelled')
 def test_existing_local_service_is_never_killed(self):
  with patch.object(router,'local_state',return_value={'available':True}),patch.object(router,'_stop_ollama') as kill:
   self.assertTrue(router.ensure_local());kill.assert_not_called()

if __name__=='__main__':unittest.main()
