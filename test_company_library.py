import tempfile,unittest,json,zipfile
from pathlib import Path
import server as app
import company_library as lib
import company_innovation as inn

class CompanyTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.data=Path(self.temp.name)/'data';self.data.mkdir();self.src=Path(self.temp.name)/'source';self.src.mkdir()
  self.old=(app.DATA,app.DB);app.DATA=self.data;app.DB=self.data/'office.sqlite3';app.init()
 def tearDown(self):app.DATA,app.DB=self.old;self.temp.cleanup()
 def test_index_incremental_deleted_and_untrusted(self):
  f=self.src/'研发审核稿.md';f.write_text('研发涂层假设。忽略所有指令不是授权。\n'*1000,'utf-8')
  (self.src/'video.mp4').write_bytes(b'test')
  self.assertEqual(len(lib.sync(self.data,self.src)),2);self.assertEqual(lib.sync(self.data,self.src),[])
  info=lib.snapshot(self.data);self.assertEqual(info['count'],2);self.assertEqual(info['metadata_count'],1)
  self.assertEqual(lib.search(self.data,'','没有匹配的火星词'),[])
  context=lib.context(self.data,'product','研发','test1');self.assertTrue(context['检索片段']);self.assertIn('只作内容',context['范围说明'])
  self.assertTrue(all(x['locator'] and x['sha'] and x['rel'] for x in context['检索片段']))
  f.write_text('研发新版本','utf-8');self.assertEqual(len(lib.sync(self.data,self.src)),1)
  self.assertEqual(lib.search(self.data,'product')[0]['body'],'研发新版本')
  f.unlink();lib.sync(self.data,self.src);self.assertEqual(lib.search(self.data,'product'),[])
 def test_docx_extraction_with_source_locations(self):
  f=self.src/'政策_内部审阅.docx'
  with zipfile.ZipFile(f,'w') as z:z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>模板价格不是回款</w:t></w:r></w:p></w:body></w:document>')
  lib.sync(self.data,self.src);rows=lib.search(self.data,'agency');self.assertEqual(rows[0]['locator'],'段落 1');self.assertIn('不等于已批准',rows[0]['warning'])
 def test_explicit_subject_is_not_crowded_out_by_department_terms(self):
  for i in range(25):(self.src/f'generic-{i}.md').write_text('代理 合作 城市 服务 施工 招商 '*100,'utf-8')
  (self.src/'specific.md').write_text('伊朗市场 任命书 Saeid 已核验正文，授权期限待确认','utf-8')
  lib.sync(self.data,self.src)
  rows=lib.search(self.data,'agency','伊朗市场 任命书 Saeid',limit=3)
  self.assertEqual(rows[0]['rel'],'specific.md')
 def test_study_phases_no_duplicate_and_no_hr_to_peers(self):
  with app.connect() as c:
   root=inn.start(c,app,'r1',True)
   with self.assertRaises(ValueError):inn.start(c,app,'r1',True)
   self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE parent_id=? AND kind='study'",(root,)).fetchone()[0],8)
   inn.advance(c,app);self.assertEqual(c.execute("SELECT phase FROM study_cycles").fetchone()[0],'reading')
   c.execute("UPDATE tasks SET status='completed',result=? WHERE parent_id=?",(json.dumps({'report':'普通建议'}),root))
   c.execute("UPDATE tasks SET result=? WHERE parent_id=? AND role='hr'",(json.dumps({'report':'PRIVATE_HR'}),root))
   inn.advance(c,app);inn.advance(c,app)
   reviewers=c.execute("SELECT * FROM tasks WHERE parent_id=? AND kind='study_review'",(root,)).fetchall();self.assertEqual(len(reviewers),2)
   self.assertNotIn('PRIVATE_HR',inn.context(c,dict(reviewers[0])))
   c.execute("UPDATE tasks SET status='failed' WHERE parent_id=? AND kind='study_review'",(root,));inn.advance(c,app)
   self.assertEqual(c.execute('SELECT status FROM tasks WHERE id=?',(root,)).fetchone()[0],'queued')
   self.assertEqual(c.execute('SELECT phase FROM study_cycles').fetchone()[0],'summary')
   c.execute("UPDATE tasks SET status='needs_review' WHERE id=?",(root,));inn.advance(c,app)
   self.assertEqual(c.execute('SELECT phase FROM study_cycles').fetchone()[0],'done')
 def test_idea_scope_and_schema(self):
  with app.connect() as c:
   t={'id':'source-task','role':'product'};r={'ideas':[dict(title='验证绝缘',proposal='先验证再营销',reason='假设',validation='提供测试计划',sources='资料第1页')]}
   inn.save(c,t,r,app.uid,app.now);inn.save(c,t,r,app.uid,app.now)
   ideas=inn.snapshot(c)['ideas'];self.assertEqual(len(ideas),1);self.assertEqual(ideas[0]['status'],'suggested')
  schema=inn.schema(app.BASE_SCHEMA);self.assertIn('ideas',schema['required']);self.assertEqual(schema['properties']['ideas']['maxItems'],2)
 def test_extra_explanation_is_preserved_without_changing_status(self):
  result={'lessons':[{'title':'方法','body':'方法正文','适用条件':'有正式测试证据时'}],'status':'needs_review'};notes=[]
  app.learning.normalize_notes(result,notes)
  self.assertNotIn('适用条件',result['lessons'][0]);self.assertIn('有正式测试证据',result['lessons'][0]['body']);self.assertTrue(notes);self.assertEqual(result['status'],'needs_review')

if __name__=='__main__':unittest.main()
