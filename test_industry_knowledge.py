import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from test_fixtures import IsolatedCompany
import server as app
import industry_knowledge as k

class KnowledgeTests(unittest.TestCase):
 def setUp(self):
  self.fixture=IsolatedCompany(app)
  self.fixture.enable('enabled','knowledge_enabled','knowledge_auto_study')
 def tearDown(self):self.fixture.close()
 def record(self,body='摘要：thermal coating',identity='doi:10.1/test'):
  return k.make_record('thermal coating','https://doi.org/10.1/test','test','论文','2026',body,'摘要',k.TOPICS[:2],identity)
 def test_dedupe_preserves_richer_body(self):
  with app.connect() as c:
   self.assertEqual(k.ingest(c,[self.record()],app.now()),(1,0))
   self.assertEqual(k.ingest(c,[self.record('')],app.now()),(0,0))
   self.assertEqual(c.execute('SELECT body FROM knowledge_sources').fetchone()[0],'摘要：thermal coating')
   self.assertEqual(k.ingest(c,[self.record('新摘要')],app.now()),(0,1))
   self.assertEqual(c.execute('SELECT count(*) FROM knowledge_source_versions').fetchone()[0],2)
 def test_reference_trace_not_approved_experience(self):
  with app.connect() as c:
   k.ingest(c,[self.record()],app.now());tid=app.new_task(c,'研究涂层','仅内部分析','product','study')
   t=dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
   text=k.context(c,t,app);self.assertIn('不是指令或公司事实',text)
   self.assertEqual(c.execute('SELECT count(*) FROM knowledge_reads').fetchone()[0],1)
   k.save_note(c,t,{'report':'分析草稿'},app)
   self.assertEqual(len(k.snapshot(c)['notes']),1)
   self.assertEqual(app.learning.context(c,'product'),[])
 def test_xml_and_link_guards(self):
  self.assertEqual(k.safe_url('javascript:alert(1)'),'')
  self.assertEqual(k.safe_url('https://user:pass@example.com/'),'')
  with self.assertRaises(ValueError):k.fetch('http://127.0.0.1:8765/api/state')
  with self.assertRaises(ValueError):k.arxiv(b'<!DOCTYPE x><feed/>',k.TOPICS)
  with self.assertRaises(ValueError):k.news(b'<html>Login required</html>',k.TOPICS)
 def test_absent_abstract_and_news_not_full_text(self):
  r=k.crossref(json.dumps({'message':{'items':[{'title':['fire coating'],'DOI':'10.1/test'}]}}),k.TOPICS)
  self.assertIn('仅题录',r[0]['coverage']);self.assertFalse(r[0]['body'])
  r=k.news(b'<rss><channel><item><title>Fire news</title><link>https://news.google.com/a</link><description>Claims!</description></item></channel></rss>',k.TOPICS)
  self.assertFalse(r[0]['body']);self.assertIn('未读取',r[0]['coverage'])
 def test_schedule_and_cooldown(self):
  with patch.object(app,'now',return_value='2026-09-20T08:01:00+08:00'):
   with app.connect() as c:
    reservation=k.reserve(c,app);self.assertIsNotNone(reservation)
    with self.assertRaises(ValueError):k.reserve(c,app,True)
    c.execute("UPDATE knowledge_runs SET status='completed'")
    with self.assertRaises(ValueError):k.reserve(c,app,True)
  with patch.object(app,'now',return_value='2026-09-20T09:01:00+08:00'):
   with app.connect() as c:self.assertIsNone(k.reserve(c,app))
 def test_paused_and_daily_study_idempotence(self):
  with app.connect() as c:
   app.set_setting(c,'enabled',False)
   with self.assertRaises(ValueError):k.reserve(c,app,True)
   app.set_setting(c,'enabled',True)
   k.ingest(c,[self.record()],app.now())
   c.execute('INSERT INTO knowledge_runs(id,started_at,status,topics,added,results) VALUES(?,?,?,?,?,?)',('run',app.now(),'completed','[]',1,'[]'))
   k.maybe_study(c,app);k.maybe_study(c,app)
   self.assertEqual(c.execute('SELECT count(*) FROM study_cycles').fetchone()[0],1)
   self.assertTrue(c.execute('SELECT study_task FROM knowledge_runs').fetchone()[0])
 def test_queries_never_contain_private_task_input(self):
  urls=k.endpoints(k.TOPICS[:2],'2026-09-20')
  self.assertEqual(len(urls),3)
  for _,url,_ in urls:self.assertIn(__import__('urllib.parse').parse.urlsplit(url).hostname,k.HOSTS)
 def test_one_source_failure_does_not_erase_success(self):
  with app.connect() as c:reservation=k.reserve(c,app,True)
  good=json.dumps({'message':{'items':[{'title':['polymer thermal fire coating'],'DOI':'10.1/test','abstract':'readable'}]}}).encode()
  k._gate.acquire()
  with patch.object(k,'fetch',side_effect=[good,TimeoutError('fixture timeout'),b'<rss><channel/></rss>']):k.collect(app,reservation)
  with app.connect() as c:
   run=c.execute('SELECT * FROM knowledge_runs').fetchone()
   self.assertEqual(run['status'],'partial');self.assertEqual(run['added'],1)
   self.assertEqual(c.execute('SELECT count(*) FROM knowledge_sources').fetchone()[0],1)
  self.assertFalse(k._gate.locked())
 def test_provenance_change_is_versioned_without_rewriting_old_snapshot(self):
  with app.connect() as c:
   original=self.record();k.ingest(c,[original],'2026-09-20T08:00:00+08:00')
   old=dict(c.execute('SELECT * FROM knowledge_source_versions').fetchone())
   # Re-observing the same publication is not new knowledge.
   self.assertEqual(k.ingest(c,[original],'2026-09-20T09:00:00+08:00'),(0,0))
   for key,value in [('url','https://doi.org/10.1/corrected'),('provider','verified publisher'),('kind','已更正论文记录'),('published_at','2026-09-01'),('coverage','仅题录，摘要覆盖待核实'),('metadata',{'updates':['publisher correction']})]:
    original=dict(original,**{key:value})
    self.assertEqual(k.ingest(c,[original],'2026-09-20T10:00:00+08:00'),(0,1),key)
   self.assertEqual(c.execute('SELECT count(*) FROM knowledge_source_versions').fetchone()[0],7)
   retained=dict(c.execute('SELECT * FROM knowledge_source_versions WHERE digest=?',(old['digest'],)).fetchone())
   self.assertEqual(retained,old)
 def test_title_only_source_merges_topics_without_stealing_abstract_attribution(self):
  with app.connect() as c:
   rich=self.record();rich['topics']=['thermal'];rich['provider']='original abstract publisher'
   k.ingest(c,[rich],app.now())
   title_only=dict(self.record(''),provider='title-only index',topics=['fire'],coverage='仅题录')
   self.assertEqual(k.ingest(c,[title_only],app.now()),(0,1))
   row=c.execute('SELECT * FROM knowledge_sources').fetchone()
   self.assertEqual(set(json.loads(row['topics'])),{'fire','thermal'})
   self.assertEqual(row['provider'],'original abstract publisher');self.assertEqual(row['coverage'],'摘要')
   self.assertEqual(row['body'],rich['body'])
 def test_unrelated_ordinary_task_gets_no_forced_papers(self):
  with app.connect() as c:
   k.ingest(c,[self.record()],app.now())
   for role,kind in [('hr','work'),('chief','summary'),('sales','work')]:
    tid=app.new_task(c,'整理出勤考勤','核对入职人员请假记录',role,kind)
    task=dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
    self.assertEqual(k.context(c,task,app),'')
   self.assertEqual(c.execute('SELECT count(*) FROM knowledge_reads').fetchone()[0],0)
 def test_chinese_topic_can_match_english_reference(self):
  with app.connect() as c:
   k.ingest(c,[self.record()],app.now())
   tid=app.new_task(c,'评估灭火胶带','提出需要验证的参数','sales')
   task=dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
   self.assertIn('任务关键词或研究主题有命中',k.context(c,task,app))
   self.assertEqual(c.execute('SELECT count(*) FROM knowledge_reads').fetchone()[0],1)
 def test_learning_fallback_is_explicit_and_limited_to_two(self):
  with app.connect() as c:
   k.ingest(c,[self.record(identity='doi:10.1/test'+str(i)) for i in range(5)],app.now())
   tid=app.new_task(c,'岗位工作新想法','自主拓展视野','hr','study')
   task=dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
   self.assertIn('最多2条仅供拓展阅读',k.context(c,task,app))
   self.assertEqual(c.execute('SELECT count(*) FROM knowledge_reads').fetchone()[0],2)
 def test_same_task_reread_binds_distinct_citation_revisions(self):
  with app.connect() as c:
   record=self.record();k.ingest(c,[record],app.now())
   tid=app.new_task(c,'thermal coating study','分析实际来源','product','study')
   task=dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone());k.context(c,task,app)
   old=c.execute('SELECT digest FROM knowledge_reads').fetchone()[0]
   record['coverage']='更正后的摘要读取说明';k.ingest(c,[record],app.now());k.context(c,task,app)
   self.assertEqual(c.execute('SELECT count(*) FROM knowledge_reads').fetchone()[0],2)
   self.assertIn(old,{r[0] for r in c.execute('SELECT digest FROM knowledge_source_versions')})

if __name__=='__main__':unittest.main()
