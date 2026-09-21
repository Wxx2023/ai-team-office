"""Synthetic IMAP responses only; never touches a real account or network."""
from contextlib import contextmanager
from email.message import EmailMessage
import json
from pathlib import Path
import sqlite3
import ssl
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import office_connectors as connector
import secret_store
from test_secret_store import TestProtector


class FakeIMAP:
 def __init__(self,messages,validity=b'100',fail_uid=None):
  self.messages=messages;self.validity=validity;self.calls=[];self.fail_uid=fail_uid
 def login(self,user,password):self.calls.append(('login',user));return 'OK',[b'authenticated']
 def select(self,folder,readonly=False):
  self.calls.append(('select',folder,readonly))
  if not readonly:raise AssertionError('must never select writable')
  return 'OK',[str(len(self.messages)).encode()]
 def response(self,name):self.calls.append(('response',name));return name,[self.validity]
 def uid(self,command,*args):
  self.calls.append(('uid',command,*args))
  if command=='search':return 'OK',[b' '.join(str(uid).encode() for uid in self.messages)]
  if command!='fetch':raise AssertionError('only search and fetch permitted')
  uid=int(args[0]);section=args[1]
  if uid==self.fail_uid:raise TimeoutError('untrusted server string with a secret')
  raw=self.messages[uid]
  if section=='(RFC822.SIZE)':return 'OK',[str(uid).encode()+b' (RFC822.SIZE '+str(len(raw)).encode()+b')']
  if section!='(BODY.PEEK[]<0.262144>)':raise AssertionError('must use bounded PEEK')
  prefix=raw[:connector.MAX_MESSAGE_BYTES]
  return 'OK',[(str(uid).encode()+b' (BODY[] {'+str(len(prefix)).encode()+b'}',prefix),b')']
 def logout(self):self.calls.append(('logout',));return 'BYE',[b'bye']


class ConnectorTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(prefix='office-connectors-fictional-');self.root=Path(self.temp.name)
  self.tick=0;self.app=SimpleNamespace(DATA=self.root,LOCK=threading.RLock(),now=self.now,connect=self.connect,ROLEMAP={'chief':{},'hr':{},'sales':{}})
  self.crypt=TestProtector()
  with self.connect() as c:
   c.execute('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT)');connector.init(c)
  self.load=secret_store.load;self.save=secret_store.save
  # save's verification calls the patched load with a protector keyword.
  self.load_patch=patch.object(secret_store,'load',side_effect=lambda data,key,**kw:self.load(data,key,protector=kw.get('protector',self.crypt)));self.load_patch.start()
  self.save_patch=patch.object(secret_store,'save',side_effect=lambda data,key,value:self.save(data,key,value,protector=self.crypt));self.save_patch.start()
 def tearDown(self):
  self.save_patch.stop();self.load_patch.stop();self.temp.cleanup()
 def now(self):
  self.tick+=1;return '2026-09-21T10:%02d:%02d+08:00'%((self.tick//60)%60,self.tick%60)
 @contextmanager
 def connect(self):
  c=sqlite3.connect(self.root/'synthetic.sqlite3');c.row_factory=sqlite3.Row
  try:
   with c:yield c
  finally:c.close()
 def configure(self,**kw):
  payload=dict(enabled=True,username='fictional@example.com',folder='INBOX',roles=['hr','chief'],password='synthetic-app-password',max_messages=20)
  payload.update(kw)
  with self.connect() as c:return connector.configure(c,self.app,payload)
 def mail(self,ident='one',body='材料检测岗位的招聘简历线索',attachment=True):
  msg=EmailMessage();msg['Message-ID']='<'+ident+'@example.com>';msg['Subject']='材料检测招聘';msg['From']='candidate@example.org';msg['To']='fictional@example.com';msg['Date']='Mon, 21 Sep 2026 09:00:00 +0800';msg.set_content(body)
  if attachment:msg.add_attachment(b'PRIVATE-ATTACHMENT-NEVER-STORED',maintype='application',subtype='pdf',filename='虚构简历.pdf')
  return msg.as_bytes()
 def sync_with(self,fake):
  with patch.object(connector.imaplib,'IMAP4_SSL',return_value=fake) as factory:
   state=connector.sync(self.app)
   call=factory.call_args
   if call:
    self.assertEqual(call.args,('imap.gmail.com',993));self.assertTrue(call.kwargs['ssl_context'].check_hostname);self.assertEqual(call.kwargs['ssl_context'].verify_mode,ssl.CERT_REQUIRED)
   return state

 def test_configuration_never_fetches_or_claims_checked_and_password_not_in_db(self):
  with patch.object(connector.imaplib,'IMAP4_SSL',side_effect=AssertionError('must not connect')):state=self.configure()
  self.assertEqual(state['status'],'not_connected');self.assertFalse(state['last_success'])
  with self.connect() as c:
   stored=c.execute('SELECT value FROM settings').fetchone()[0]
   self.assertNotIn('synthetic-app-password',stored);self.assertNotIn('password',stored)
  self.assertNotIn(b'synthetic-app-password',secret_store.path(self.root).read_bytes())

 def test_readonly_dedup_uid_scope_and_attachment_metadata(self):
  self.configure();fake=FakeIMAP({1:self.mail()});state=self.sync_with(fake)
  self.assertEqual(state['status'],'synced');self.assertEqual(state['added'],1);self.assertEqual(state['count'],1);self.assertTrue(state['last_success'])
  self.assertTrue(any(call[0]=='select' and call[2] is True for call in fake.calls))
  with self.connect() as c:
   row=dict(c.execute('SELECT * FROM connector_messages').fetchone())
   self.assertIn('材料检测',row['body']);self.assertNotIn('PRIVATE-ATTACHMENT',json.dumps(row))
   self.assertEqual(json.loads(row['attachments'])[0]['name'],'虚构简历.pdf')
   self.assertIn('未读取',connector.context(c,'hr','材料检测招聘'))
   self.assertEqual(connector.context(c,'sales','材料检测招聘'),'')
   self.assertEqual(connector.context(c,'chief','公司总结'),'')
  second=self.sync_with(FakeIMAP({1:self.mail()}));self.assertEqual(second['added'],0);self.assertEqual(second['count'],1)
  self.assertFalse(any(x[0]=='uid' and x[1] not in ('search','fetch') for x in fake.calls))

 def test_new_uids_processed_with_bounded_backlog(self):
  self.configure(max_messages=1)
  messages={1:self.mail('one'),2:self.mail('two'),3:self.mail('three')}
  first=self.sync_with(FakeIMAP(messages));self.assertEqual(first['count'],1);self.assertEqual(first['remaining'],2);self.assertEqual(first['last_uid'],1)
  second=self.sync_with(FakeIMAP(messages));self.assertEqual(second['count'],2);self.assertEqual(second['remaining'],1);self.assertEqual(second['last_uid'],2)

 def test_uidvalidity_reset_does_not_duplicate_existing_message_or_leak_old_records(self):
  self.configure();self.sync_with(FakeIMAP({10:self.mail('old'),11:self.mail('retired')}))
  second=self.sync_with(FakeIMAP({1:self.mail('old')},b'200'))
  self.assertEqual(second['count'],1);self.assertEqual(second['archive_count'],1);self.assertEqual(second['added'],0);self.assertEqual(second['last_uid'],1)
  with self.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM connector_messages').fetchone()[0],2)

 def test_authorization_failure_is_not_no_new_mail_and_never_leaks_server_text(self):
  self.configure();self.sync_with(FakeIMAP({1:self.mail()}))
  fake=FakeIMAP({});fake.login=lambda *a:(_ for _ in ()).throw(connector.imaplib.IMAP4.error('synthetic-app-password'))
  failure=self.sync_with(fake)
  self.assertEqual(failure['status'],'authorization_required');self.assertTrue(failure['last_success']);self.assertEqual(failure['count'],1)
  self.assertNotIn('synthetic-app-password',json.dumps(failure))

 def test_missing_password_and_disabled_do_not_connect(self):
  self.configure(clear_password=True)
  with patch.object(connector.imaplib,'IMAP4_SSL',side_effect=AssertionError('must not connect')):
   state=connector.sync(self.app);self.assertEqual(state['error_code'],'credentials_missing')
   with self.connect() as c:connector.configure(c,self.app,dict(enabled=False))
   with self.assertRaises(ValueError):connector.sync(self.app)
  self.assertFalse(connector._gate.locked())

 def test_partial_failure_preserves_committed_cursor_and_retry_finishes(self):
  self.configure();messages={1:self.mail('one'),2:self.mail('two')}
  first=self.sync_with(FakeIMAP(messages,fail_uid=2));self.assertEqual(first['status'],'failed');self.assertEqual(first['last_uid'],1);self.assertFalse(first['last_success'])
  second=self.sync_with(FakeIMAP(messages));self.assertEqual(second['status'],'synced');self.assertEqual(second['count'],2);self.assertEqual(second['added'],1)

 def test_scope_revocation_during_fetch_prevents_storage(self):
  self.configure();fake=FakeIMAP({1:self.mail()});original=fake.uid
  def fetch(command,*args):
   value=original(command,*args)
   if command=='fetch' and args[1].startswith('(BODY'):
    with self.connect() as c:connector.configure(c,self.app,dict(enabled=False))
   return value
  fake.uid=fetch;state=self.sync_with(fake)
  self.assertEqual(state['status'],'disabled');self.assertEqual(state['count'],0)
  self.assertEqual(state['runs'][0]['status'],'interrupted')

 def test_unsafe_hosts_folders_and_role_names_rejected(self):
  for bad in (dict(host='127.0.0.1'),dict(host='localhost'),dict(folder='INBOX\r\nSTORE'),dict(roles=['finance']),dict(max_messages=1000),dict(lookback_days=True)):
   with self.subTest(bad=bad),self.assertRaises(ValueError):self.configure(**bad)
  self.configure()
  with self.connect() as c:
   with self.assertRaisesRegex(ValueError,'更换邮箱'):connector.configure(c,self.app,dict(username='other@example.com'))

 def test_truncated_mail_is_explicit_and_mime_size_bounded(self):
  self.configure();fake=FakeIMAP({1:self.mail(body='材料检测'+'x'*350000,attachment=False)})
  self.sync_with(fake)
  with self.connect() as c:
   row=c.execute('SELECT * FROM connector_messages').fetchone();self.assertIn('截断',row['coverage']);self.assertLessEqual(len(row['body']),12000)

 def ics(self,title='招聘面试',extra='',start='DTSTART;TZID=Asia/Shanghai:20260922T090000',end='DTEND;TZID=Asia/Shanghai:20260922T100000'):
  return '\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','BEGIN:VEVENT','UID:synthetic-meeting',start,end,'SUMMARY:'+title,'LOCATION:虚构会议室',extra,'END:VEVENT','END:VCALENDAR'])

 def test_calendar_is_explicit_snapshot_with_roles_and_no_network(self):
  with patch.object(connector.imaplib,'IMAP4_SSL',side_effect=AssertionError('no network')),self.connect() as c:
   result=connector.import_calendar(c,self.app,dict(text=self.ics(),filename='fixture.ics',roles=['hr']))
   self.assertEqual(result['imported'],1)
   state=connector.calendar_snapshot(c,self.now)
   self.assertEqual(state['count'],1);self.assertEqual(state['events'][0]['start_at'],'2026-09-22T09:00:00+08:00')
   self.assertIn('招聘面试',connector.calendar_context(c,'hr','会议安排',now=self.now))
   self.assertEqual(connector.calendar_context(c,'sales','会议安排',now=self.now),'')
   self.assertEqual(connector.calendar_context(c,'hr','涂层成本核算',now=self.now),'')

 def test_calendar_reimport_uses_latest_snapshot_without_erasing_history(self):
  with self.connect() as c:
   connector.import_calendar(c,self.app,dict(text=self.ics(),filename='fixture.ics',roles=['hr']))
   connector.import_calendar(c,self.app,dict(text=self.ics(title='更正面试'),filename='fixture.ics',roles=['chief']))
   state=connector.calendar_snapshot(c,self.now)
   self.assertEqual(state['count'],1);self.assertEqual(state['events'][0]['title'],'更正面试')
   self.assertEqual(c.execute('SELECT count(*) FROM connector_calendar_events').fetchone()[0],2)
   self.assertEqual(connector.calendar_context(c,'hr','会议安排',now=self.now),'')

 def test_calendar_recurrence_cancelled_and_all_day_not_fabricated(self):
  with self.connect() as c:
   skipped=connector.import_calendar(c,self.app,dict(text=self.ics(extra='RRULE:FREQ=DAILY'),filename='recurring.ics',roles=['chief']))
   self.assertEqual(skipped['imported'],0);self.assertTrue(skipped['warnings'])
   connector.import_calendar(c,self.app,dict(text=self.ics(extra='STATUS:CANCELLED'),filename='cancelled.ics',roles=['chief']))
   self.assertEqual(connector.calendar_snapshot(c,self.now)['count'],0)
   connector.import_calendar(c,self.app,dict(text=self.ics(start='DTSTART;VALUE=DATE:20260923',end=''),filename='day.ics',roles=['chief']))
   day=connector.calendar_snapshot(c,self.now)['events'][0]
   self.assertTrue(day['all_day']);self.assertEqual(day['end_at'],'2026-09-24T00:00:00+08:00')

 def test_calendar_rejects_invalid_time_paths_and_incomplete_document(self):
  with self.connect() as c:
   for payload in (dict(text='BEGIN:VCALENDAR',filename='invalid.ics'),dict(text=self.ics(),filename='../private.ics'),dict(text=self.ics(end='DTEND:20260101T010000Z'),filename='invalid.ics')):
    with self.subTest(payload=payload),self.assertRaises(ValueError):connector.import_calendar(c,self.app,payload)
   self.assertEqual(c.execute('SELECT count(*) FROM connector_calendar_imports').fetchone()[0],0)


if __name__=='__main__':unittest.main()
