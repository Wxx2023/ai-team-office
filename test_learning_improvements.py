"""Pure temporary in-memory checks: no server, model, network or real company data."""
import json
import sqlite3
import unittest
import uuid
from urllib.parse import parse_qs,urlsplit
from unittest.mock import patch

import team_learning as learning
import lesson_review
import industry_knowledge as knowledge


class LearningImprovements(unittest.TestCase):
 def setUp(self):
  self.c=sqlite3.connect(':memory:');self.c.row_factory=sqlite3.Row
  self.c.executescript('''CREATE TABLE tasks(id TEXT PRIMARY KEY,title TEXT,role TEXT,status TEXT,result TEXT,instruction TEXT,attempts INTEGER,updated_at TEXT,error TEXT);
  CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);''')
  learning.init(self.c);knowledge.init(self.c)
  self.clock=0
 def tearDown(self):self.c.close()
 def now(self):
  self.clock+=1;return '2026-09-21T10:%02d:00+08:00'%self.clock
 def task(self,title='核对报价与成本',role='sales',instruction='核对税额及报价口径'):
  ident=uuid.uuid4().hex
  self.c.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?)',(ident,title,role,'completed','{"report":"synthetic output"}',instruction,1,self.now(),''))
  return dict(self.c.execute('SELECT * FROM tasks WHERE id=?',(ident,)).fetchone())
 def lesson(self,task=None,title='核对报价方法',body='适用条件：有成本原件。先核实税额再核算报价。局限：不推断缺失税率。'):
  task=task or self.task()
  learning.remember(self.c,task,{'lessons':[dict(title=title,body=body)]},lambda:uuid.uuid4().hex,self.now)
  return dict(self.c.execute('SELECT * FROM lessons WHERE task_id=? AND title=?',(task['id'],title)).fetchone())
 def approve(self,row):learning.decide(self.c,dict(id=row['id'],action='approve'),self.now)

 def test_changed_body_creates_revision_preserves_old_approval_and_requires_review(self):
  task=self.task();row=self.lesson(task);self.approve(row)
  original=learning.history(self.c,row['id'])[0]
  updated=self.lesson(task,body='适用条件：先核实采购发票与税额。局限：运费和售后成本需单独列明。')
  self.assertEqual(updated['id'],row['id']);self.assertEqual(updated['status'],'pending')
  self.assertEqual(learning.context(self.c,'sales'),[])
  revisions=learning.history(self.c,row['id'])
  self.assertEqual([r['revision'] for r in revisions],[2,1]);self.assertEqual(revisions[1],original)
  self.assertEqual(self.c.execute('SELECT count(*) FROM lesson_approvals').fetchone()[0],1)
  review=learning.snapshot(self.c)['review'][0]
  self.assertIn('-'+row['body'],review['revision_diff']);self.assertIn('运费',review['revision_diff'])
  with self.assertRaisesRegex(ValueError,'已变化'):
   learning.decide(self.c,dict(id=row['id'],action='approve',expected_hash=original['content_hash']),self.now)
  self.approve(updated)
  self.assertEqual(self.c.execute('SELECT count(*) FROM lesson_approvals').fetchone()[0],2)

 def test_unchanged_and_retired_methods_are_not_reactivated(self):
  task=self.task();row=self.lesson(task);self.approve(row)
  self.lesson(task);self.assertEqual(len(learning.history(self.c,row['id'])),1)
  learning.decide(self.c,dict(id=row['id'],action='retire'),self.now)
  changed=self.lesson(task,body='适用条件：核对完整报价。局限：缺成本不能推测。')
  self.assertEqual(changed['status'],'retired');self.assertEqual(learning.context(self.c,'sales'),[])

 def test_old_relevant_method_beats_recent_irrelevant_methods_and_hr_never_leaks(self):
  relevant=self.lesson();self.approve(relevant)
  for i in range(12):self.approve(self.lesson(title='会场接待安排 '+str(i),body='适用条件：会议现场。准备桌椅与饮水。局限：消防通道保持畅通。'))
  self.approve(self.lesson(self.task(role='hr'),title='薪资核对报价方法'))
  selected=learning.context(self.c,'sales',task=self.task(),now=self.now)
  self.assertEqual([r['id'] for r in selected],[relevant['id']])
  self.assertEqual(learning.context(self.c,'sales',query='蔬菜种植温室病虫害'),[])

 def test_feedback_is_revision_bound_and_does_not_approve_new_drafts(self):
  row=self.lesson();self.approve(row);task=self.task()
  learning.context(self.c,'sales',task=task,now=self.now)
  learning.context(self.c,'sales',task=task,now=self.now)
  self.assertEqual(self.c.execute('SELECT count(*) FROM lesson_uses').fetchone()[0],1)
  self.assertEqual(learning.record_outcome(self.c,task['id'],'rework',self.now,'税额缺资料','review-1'),1)
  self.assertEqual(learning.record_outcome(self.c,task['id'],'rework',self.now,'税额缺资料','review-1'),0)
  self.c.execute('UPDATE tasks SET attempts=2 WHERE id=?',(task['id'],))
  # A new run without this method cannot credit an earlier run's supplied method.
  self.assertEqual(learning.record_outcome(self.c,task['id'],'accepted',self.now,'新交付','review-2'),0)
  learning.context(self.c,'sales',task=task,now=self.now)
  self.assertEqual(learning.record_outcome(self.c,task['id'],'accepted',self.now,'新交付','review-2'),1)
  new=self.lesson(title='新草稿',body='适用条件：复盘。局限：结论需核验。')
  self.assertEqual(new['status'],'pending')
  self.assertEqual(learning.snapshot(self.c)['lessons'][-1]['feedback_counts'],{'accepted':1,'rework':1})
  with self.assertRaises(ValueError):learning.record_outcome(self.c,task['id'],'accepted',self.now)

 def test_grouping_preserves_source_and_individual_pending_status(self):
  first=self.lesson();second=self.lesson(title='核对报价方法与边界',body='适用条件：有成本原件。先核实税额再核算报价。局限：不得复用旧采购价。')
  review=lesson_review.review(self.c);grouped=lesson_review.groups(review)
  self.assertEqual(sum(g['count'] for g in grouped),2)
  self.assertEqual({r['status'] for r in review},{'pending'})
  self.assertEqual({r['task_id'] for r in review},{first['task_id'],second['task_id']})
  self.assertTrue(all('topic_name' in r and 'duplicate_diff' in r for r in review))

 def test_reinitialization_keeps_history_and_approvals(self):
  row=self.lesson();self.approve(row);before=learning.history(self.c,row['id'])
  learning.init(self.c);learning.init(self.c)
  self.assertEqual(learning.history(self.c,row['id']),before)
  self.assertEqual(len(learning.context(self.c,'sales')),1)

 def configured(self):
  return dict(id='battery',name='电池回收',query='battery recycling',news='电池 回收',terms=['battery','recycling','电池','回收'],roles=['product','research'])
 def configure(self,topics=None,**kwargs):
  return knowledge.configure_topics(self.c,dict(topics=topics or [self.configured()],public_queries_confirmed=True,**kwargs),self.now)
 def test_custom_public_topics_used_by_all_providers_and_reset_preserves_defaults(self):
  self.assertEqual(knowledge.configured_topics(self.c),knowledge.TOPICS)
  rows=self.configure()
  urls=knowledge.endpoints(rows,'2026-09-21')
  self.assertIn('battery recycling',parse_qs(urlsplit(urls[0][1]).query)['query'][0])
  self.assertIn('battery recycling',parse_qs(urlsplit(urls[1][1]).query)['search_query'][0])
  self.assertIn('电池 回收',parse_qs(urlsplit(urls[2][1]).query)['q'][0])
  self.assertTrue(knowledge.snapshot(self.c)['topics_customized'])
  knowledge.configure_topics(self.c,dict(reset_defaults=True,public_queries_confirmed=True),self.now)
  self.assertEqual(knowledge.configured_topics(self.c),knowledge.TOPICS)
  self.assertFalse(knowledge.snapshot(self.c)['topics_customized'])

 def test_config_cannot_send_company_contacts_credentials_or_instructions(self):
  self.c.execute('INSERT INTO settings VALUES(?,?)',('company_profile',json.dumps(dict(company_name='测试私有公司名'))))
  for private in ('测试私有公司名 防火','contact@example.com','13700000000','C:\\secret\\合同.docx','sk-confidentialtoken','https://private.example.com','客户编号 123','秘密有限责任公司','battery" OR all:*'):
   with self.subTest(private=private),self.assertRaises(ValueError):
    self.configure([dict(self.configured(),query=private)])
  with self.assertRaises(ValueError):knowledge.configure_topics(self.c,dict(topics=[self.configured()]),self.now)
  self.assertEqual(knowledge.configured_topics(self.c),knowledge.TOPICS)

 def test_custom_role_and_bilingual_relevance(self):
  topic=self.configure()[0]
  record=knowledge.make_record('battery recycling','https://doi.org/10.1/example','fixture','论文','2026','battery process','摘要',[topic])
  knowledge.ingest(self.c,[record],self.now())
  results=knowledge.search(self.c,'product','电池回收',3)
  self.assertEqual(len(results),1)
  self.assertGreater(knowledge.relevance(results[0],'product','电池回收',knowledge.configured_topics(self.c))[0],0)
  with patch.object(knowledge,'fetch',side_effect=AssertionError('configuration must never fetch')):
   self.configure()


if __name__=='__main__':unittest.main()
