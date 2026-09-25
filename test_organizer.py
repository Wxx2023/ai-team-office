import unittest,sqlite3,tempfile,base64
from pathlib import Path
from types import SimpleNamespace
import office_organizer as o
import company_library
class OrganizerTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.c=sqlite3.connect(':memory:');self.c.row_factory=sqlite3.Row;self.app=SimpleNamespace(DATA=Path(self.tmp.name),ROOT=Path.cwd(),library=company_library,now=lambda:'2026-09-25T12:00:00+08:00');o.init(self.c)
 def tearDown(self):self.c.close();self.tmp.cleanup()
 def test_upload_dedupe_draft_and_contact(self):
  b=dict(name='会议.txt',data=base64.b64encode('需要跟进样品确认。'.encode()).decode());r=o.handle(self.c,self.app,'upload',b);self.assertEqual(r['category'],'会议记录');self.assertTrue(o.handle(self.c,self.app,'upload',b)['duplicate']);self.assertEqual(len(o.snapshot(self.c)['todos']),1)
  c=o.handle(self.c,self.app,'contact',dict(name='测试客户',company='测试公司'));o.handle(self.c,self.app,'interaction',dict(contact_id=c['id'],body='请周五确认图纸'));self.assertEqual(len(o.snapshot(self.c)['todos']),2)
 def test_reject_and_suggestions(self):
  with self.assertRaises(ValueError):o.handle(self.c,self.app,'upload',dict(name='a.exe',data='YQ=='))
  with self.assertRaises(ValueError):o.handle(self.c,self.app,'contact',dict(name=''))
  self.assertEqual(o.suggest('姓名：张三\n电话 13800138000')['name'],'张三')
 def test_delete_exact_id_restore_and_preserve_shared_files(self):
  f=o.handle(self.c,self.app,'upload',dict(name='头像.png',purpose='avatar',data=base64.b64encode(b'\x89PNG\r\n\x1a\nfixture').decode()))
  one=o.handle(self.c,self.app,'contact',dict(name='同名测试客户',avatar=f['id']))['id']
  two=o.handle(self.c,self.app,'contact',dict(name='同名测试客户',avatar=f['id']))['id']
  o.handle(self.c,self.app,'interaction',dict(contact_id=one,body='需要确认样品'))
  o.handle(self.c,self.app,'interaction',dict(contact_id=two,body='需要提交资料'))
  before=o.snapshot(self.c)
  for _ in range(2):o.handle(self.c,self.app,'contact-delete',dict(id=one))
  s=o.snapshot(self.c)
  self.assertEqual([x['id'] for x in s['contacts']],[two])
  self.assertEqual([x['id'] for x in s['deleted_contacts']],[one])
  self.assertEqual(len(s['interactions']),1);self.assertEqual(len(s['todos']),1)
  self.assertTrue((self.app.DATA/'inbox'/(f['id']+'.png')).exists())
  self.assertEqual(s['deleted_contacts'][0]['avatar'],f['id'])
  for _ in range(2):o.handle(self.c,self.app,'contact-restore',dict(id=one))
  after=o.snapshot(self.c)
  self.assertEqual(after['contacts'],before['contacts']);self.assertEqual(after['interactions'],before['interactions']);self.assertEqual(after['todos'],before['todos']);self.assertEqual(after['deleted_contacts'],[])
 def test_trash_blocks_stale_edit_interaction_and_todo_changes(self):
  ident=o.handle(self.c,self.app,'contact',dict(name='原姓名'))['id']
  o.handle(self.c,self.app,'interaction',dict(contact_id=ident,body='需要确认资料'))
  todo=o.snapshot(self.c)['todos'][0]
  o.handle(self.c,self.app,'contact-delete',dict(id=ident))
  for action,body in [('contact',dict(id=ident,name='过期编辑')),('interaction',dict(contact_id=ident,body='新沟通')),('todo',dict(id=todo['id'],status='done'))]:
   with self.subTest(action=action),self.assertRaisesRegex(ValueError,'回收站'):o.handle(self.c,self.app,action,body)
  self.assertEqual(o.snapshot(self.c)['deleted_contacts'][0]['name'],'原姓名')
 def test_missing_and_invalid_contact_cannot_be_deleted_or_restored(self):
  for action in ['contact-delete','contact-restore']:
   for ident in ['a'*32,'../x','',None,123]:
    with self.subTest(action=action,ident=ident),self.assertRaises(ValueError):o.handle(self.c,self.app,action,dict(id=ident))
if __name__=='__main__':unittest.main()

class OrganizerIntegration(unittest.TestCase):
 def test_long_document_queues_bounded_analysis_and_permissions(self):
  import server as app
  from test_fixtures import IsolatedCompany
  from office_access import authorize
  fixture=IsolatedCompany(app)
  try:
   with app.connect() as c:
    r=o.handle(c,app,'upload',dict(name='研发记录.txt',data=base64.b64encode(('需要确认研发样品。'*1500).encode()).decode()))
    t=c.execute('SELECT role,instruction FROM tasks WHERE id=?',(r['task_id'],)).fetchone()
    self.assertEqual(t['role'],'product');self.assertLessEqual(len(t['instruction']),10000)
   self.assertTrue(authorize('admin','POST','/api/organizer/upload'))
   self.assertFalse(authorize('operator','GET','/api/organizer'))
   self.assertFalse(authorize('operator','POST','/api/organizer/contact'))
  finally:fixture.close()
