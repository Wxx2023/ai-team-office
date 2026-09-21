"""Revision-bound lessons and meeting retries, using isolated temporary databases."""
import json,tempfile,unittest
from pathlib import Path
import server as app
import office_org as org
import team_learning as learning


class ReliabilityFollowupTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.old=app.DATA,app.DB,app.ROLES,app.ROLEMAP
  app.DATA=Path(self.temp.name);app.DB=app.DATA/'office.sqlite3';app.init()
  with app.connect() as c:app.set_setting(c,'meeting_enabled',False);app.set_setting(c,'meeting_scope','all')
 def tearDown(self):
  app.DATA,app.DB,app.ROLES,app.ROLEMAP=self.old;self.temp.cleanup()
 def result(self,report='内部核验报告'):
  return json.dumps(dict(summary=report,report=report,status='completed',missing_inputs=[],evidence=[],proposed_actions=[]))
 def done_meeting(self,c):
  root=org.start(c,app,'2000-01-01')
  for _ in range(2):
   c.execute("UPDATE tasks SET status='completed',result=? WHERE parent_id=?",(self.result(),root));org.tick(c,app)
  c.execute("UPDATE tasks SET status='needs_review',result=? WHERE id=?",(self.result('旧纪要'),root));org.tick(c,app)
  return root
 def lesson(self,c):
  tid=app.new_task(c,'来源交付','内部核验','sales')
  c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(self.result(),tid))
  learning.remember(c,{'id':tid,'role':'sales'},{'lessons':[{'title':'复用核验方法','body':'适用条件：有可查原件。边界：先核实再交付。'}]},app.uid,app.now)
  lid=c.execute('SELECT id FROM lessons WHERE task_id=?',(tid,)).fetchone()[0]
  return tid,lid
 def test_old_minutes_stay_stale_during_regeneration(self):
  with app.connect() as c:
   root=self.done_meeting(c)
   self.assertFalse(org.snapshot(c,app)['history'][0]['minutes_stale'])
   c.execute("UPDATE tasks SET result=? WHERE parent_id=? AND role='media'",(self.result('补交材料'),root))
   org.tick(c,app)
   current=org.snapshot(c,app)['active']
   self.assertEqual(current['phase'],'minutes');self.assertTrue(current['minutes_stale']);self.assertEqual(current['version'],1)
   c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(self.result('新版纪要'),root));org.tick(c,app)
   current=org.snapshot(c,app)['history'][0]
   self.assertEqual(current['version'],2);self.assertFalse(current['minutes_stale'])
 def test_manual_minutes_retry_returns_to_versioned_flow(self):
  with app.connect() as c:
   root=self.done_meeting(c)
   self.assertTrue(org.prepare_retry(c,app,root))
   c.execute("UPDATE tasks SET status='queued' WHERE id=?",(root,))
   self.assertTrue(org.snapshot(c,app)['active']['minutes_stale'])
   c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(self.result('人工补充后修订'),root));org.tick(c,app)
   self.assertEqual(org.snapshot(c,app)['history'][0]['version'],2)
   self.assertEqual(c.execute('SELECT result FROM meeting_versions WHERE version=1').fetchone()[0],self.result('旧纪要'))
 def test_retry_waits_for_children_and_does_not_touch_normal_task(self):
  with app.connect() as c:
   root=self.done_meeting(c)
   c.execute("UPDATE tasks SET status='running' WHERE parent_id=? AND role='media'",(root,))
   with self.assertRaisesRegex(ValueError,'仍在处理'):org.prepare_retry(c,app,root)
   tid=app.new_task(c,'普通任务','测试','sales')
   self.assertFalse(org.prepare_retry(c,app,tid))
 def test_failed_regeneration_never_archives_old_result_under_new_sources(self):
  with app.connect() as c:
   root=self.done_meeting(c)
   c.execute("UPDATE tasks SET result=? WHERE parent_id=? AND role='media'",(self.result('补交材料'),root));org.tick(c,app)
   c.execute("UPDATE tasks SET status='failed' WHERE id=?",(root,));org.tick(c,app)
   self.assertTrue(org.snapshot(c,app)['history'][0]['minutes_stale'])
   org.prepare_retry(c,app,root)
   self.assertEqual(c.execute('SELECT count(*) FROM meeting_versions').fetchone()[0],1)
 def test_new_source_same_result_still_records_a_revision(self):
  with app.connect() as c:
   root=self.done_meeting(c)
   c.execute("UPDATE tasks SET result=? WHERE parent_id=? AND role='media'",(self.result('补交材料'),root));org.tick(c,app)
   c.execute("UPDATE tasks SET status='completed' WHERE id=?",(root,));org.tick(c,app)
   self.assertEqual(c.execute('SELECT count(*) FROM meeting_versions').fetchone()[0],2)
   self.assertFalse(org.snapshot(c,app)['history'][0]['minutes_stale'])
 def test_source_retry_pauses_reuse_and_reapproval_keeps_history(self):
  with app.connect() as c:
   tid,lid=self.lesson(c);learning.decide(c,{'id':lid,'action':'approve'},app.now)
   self.assertEqual(len(learning.context(c,'sales')),1)
   c.execute("UPDATE tasks SET status='queued',instruction=instruction||' 新资料' WHERE id=?",(tid,))
   self.assertEqual(learning.context(c,'sales'),[])
   state=learning.snapshot(c)['lessons'][0]
   self.assertEqual(state['status'],'approved');self.assertTrue(state['requires_review'])
   with self.assertRaises(ValueError):learning.decide(c,{'id':lid,'action':'approve'},app.now)
   c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(self.result('更正后来源'),tid))
   self.assertEqual(learning.context(c,'sales'),[])
   learning.decide(c,{'id':lid,'action':'approve'},app.now)
   self.assertEqual(len(learning.context(c,'sales')),1)
   self.assertEqual(c.execute('SELECT count(*) FROM lesson_approvals WHERE lesson_id=?',(lid,)).fetchone()[0],2)
   learning.decide(c,{'id':lid,'action':'retire'},app.now)
   self.assertEqual(learning.context(c,'sales'),[])
   self.assertEqual(c.execute('SELECT count(*) FROM lesson_approvals WHERE lesson_id=?',(lid,)).fetchone()[0],2)
 def test_lesson_content_edit_invalidates_approval(self):
  with app.connect() as c:
   tid,lid=self.lesson(c);learning.decide(c,{'id':lid,'action':'approve'},app.now)
   c.execute("UPDATE lessons SET body=body||' 新边界' WHERE id=?",(lid,))
   self.assertEqual(learning.context(c,'sales'),[])
   self.assertIn('经验内容已变化',learning.snapshot(c)['lessons'][0]['review_reason'])
 def test_legacy_approval_needs_confirmation_without_erasing_history(self):
  with app.connect() as c:
   tid,lid=self.lesson(c);c.execute("UPDATE lessons SET status='approved' WHERE id=?",(lid,))
   self.assertEqual(learning.context(c,'sales'),[])
   self.assertTrue(learning.snapshot(c)['lessons'][0]['requires_review'])
   learning.decide(c,{'id':lid,'action':'approve'},app.now)
   self.assertEqual(len(learning.context(c,'sales')),1)


if __name__=='__main__':unittest.main()
