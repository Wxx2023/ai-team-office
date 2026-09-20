"""Isolated collaboration lifecycle tests; no real model or production data writes."""
import json,tempfile,unittest
from pathlib import Path
from test_fixtures import IsolatedCompany
import server as app

def result(**extra):
 return dict(summary='测试交付',report='明确来源、口径和待核实项。',status='completed',missing_inputs=[],evidence=['隔离测试来源'],proposed_actions=[],lessons=[],**extra)

class CollaborationTests(unittest.TestCase):
 def setUp(self):
  self.fixture=IsolatedCompany(app);self.fixture.enable('peer_learning');self.engine=app.Engine()
 def tearDown(self):
  self.fixture.close()
 def task(self,role='sales'):
  with app.connect() as c:
   tid=app.new_task(c,'隔离协作验证','请核实口径',role)
   return dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
 def get(self,tid):
  with app.connect() as c:return dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
 def test_full_consult_reply_resume_learning(self):
  t=self.task();self.engine.run_model=lambda *args:result(consultations=[{'role':'finance','question':'核实毛利口径'}])
  self.engine.execute(t)
  self.assertEqual(self.get(t['id'])['status'],'consulting')
  with app.connect() as c:
   peer=dict(c.execute('SELECT * FROM tasks WHERE parent_id=?',(t['id'],)).fetchone())
   self.engine.resume_consultations(c)
  self.assertEqual(self.get(t['id'])['status'],'consulting')
  def answer(task,prompt,schema):
   self.assertNotIn('consultations',schema['properties'])
   return result()
  self.engine.run_model=answer;self.engine.execute(peer)
  with app.connect() as c:self.engine.resume_consultations(c)
  self.assertEqual(self.get(t['id'])['status'],'queued')
  def finish(task,prompt,schema):
   self.assertIn('同事交流记录',prompt);self.assertIn('核实毛利口径',prompt)
   self.assertNotIn('consultations',schema['properties'])
   r=result();r['lessons']=[{'title':'核算方法','body':'先确认单位和口径，再核算；暂时价格不可作为长期事实。'}];return r
  self.engine.run_model=finish;self.engine.execute(self.get(t['id']))
  with app.connect() as c:
   lessons=app.learning.snapshot(c)['lessons'];self.assertEqual(len(lessons),1)
   self.assertEqual(app.learning.context(c,'sales'),[])
   app.learning.decide(c,{'id':lessons[0]['id'],'action':'approve'},app.now)
   self.assertEqual(len(app.learning.context(c,'sales')),1)
   self.assertEqual(app.learning.context(c,'hr'),[])
  prompts=[]
  self.engine.run_model=lambda task,prompt,schema:(prompts.append(prompt) or result())
  self.engine.execute(self.task());self.assertIn('经董事长确认',prompts[0]);self.assertIn('核算方法',prompts[0])
  with app.connect() as c:
   app.learning.decide(c,{'id':lessons[0]['id'],'action':'retire'},app.now)
   self.assertEqual(app.learning.context(c,'sales'),[])
 def test_scope_dedupe_and_cap(self):
  t=self.task()
  with app.connect() as c:
   r={'consultations':[{'role':'finance','question':'a'},{'role':'finance','question':'b'},{'role':'product','question':'c'}]}
   self.assertEqual(app.learning.requests(c,t,r,app.ROLEMAP),[('finance','a')])
   self.assertFalse(app.learning.eligible('hr','sales'));self.assertFalse(app.learning.eligible('sales','hr'))
   self.assertTrue(app.learning.eligible('hr','chief'));self.assertFalse(app.learning.eligible('sales','sales'))
 def test_failed_peer_returns_to_owner(self):
  t=self.task();self.engine.run_model=lambda *args:result(consultations=[{'role':'finance','question':'q'}]);self.engine.execute(t)
  with app.connect() as c:
   c.execute("UPDATE tasks SET status='failed',error='model unavailable' WHERE parent_id=?",(t['id'],));self.engine.resume_consultations(c)
  self.assertEqual(self.get(t['id'])['kind'],'work_resume')
  prompts=[];self.engine.run_model=lambda t,p,s:(prompts.append(p) or result());self.engine.execute(self.get(t['id']))
  self.assertIn('model unavailable',prompts[0])
 def test_disabled_and_cancelled_do_not_spawn(self):
  t=self.task()
  with app.connect() as c:app.set_setting(c,'peer_learning',False)
  def disabled(t,p,s):
   self.assertNotIn('consultations',s['properties']);return result(consultations=[{'role':'finance','question':'q'}])
  self.engine.run_model=disabled;self.engine.execute(t)
  with app.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM exchanges').fetchone()[0],0)
  t=self.task()
  with app.connect() as c:app.set_setting(c,'peer_learning',True);c.execute("UPDATE tasks SET status='cancelled' WHERE id=?",(t['id'],))
  self.engine.run_model=lambda *args:result(consultations=[{'role':'finance','question':'q'}]);self.engine.execute(t)
  with app.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM exchanges').fetchone()[0],0)
 def test_restart_preserves_wait_and_lessons(self):
  t=self.task();self.engine.run_model=lambda *args:result(consultations=[{'role':'product','question':'q'}]);self.engine.execute(t)
  app.init();self.assertEqual(self.get(t['id'])['status'],'consulting')
  with app.connect() as c:self.assertEqual(len(app.learning.replies(c,t['id'])),1)

if __name__=='__main__':unittest.main()
