"""Isolated mobile facade tests; no production records or real cloud calls."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid
from datetime import datetime, timezone, timedelta

import office_mobile as mobile


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


class MobileTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mobile-fictional-')
        self.db = Path(self.temp.name) / 'test.sqlite3'
        self.stamp = datetime(2026, 9, 25, 12, 0, tzinfo=timezone(timedelta(hours=8)))
        self.company_id = 'a' * 32
        self.app = SimpleNamespace(connect=self.connect, LOCK=threading.RLock(), now=lambda: self.stamp.isoformat(),
            TZ=self.stamp.tzinfo, uid=lambda: uuid.uuid4().hex[:16], DATA=Path(self.temp.name), ROOT=Path(self.temp.name),
            ROLEMAP={'chief': {'id': 'chief', 'name': '幕僚长', 'department': 'chief'}},
            settings=lambda: {}, REQUEST_CONTEXT=threading.local(), new_task=self.new_task,
            event=lambda c, task, role, kind, message: c.execute('INSERT INTO events(task_id,role,kind,message,created_at) VALUES(?,?,?,?,?)', (task, role, kind, message, self.app.now())))
        self.app.current_actor = lambda: getattr(self.app.REQUEST_CONTEXT, 'actor', 'desktop-admin')
        self.env = patch.dict(os.environ, {'AI_OFFICE_MOBILE_DEV': '1', 'WECHAT_APP_ID': '', 'WECHAT_APP_SECRET': ''})
        self.env.start()
        with self.connect() as c:
            c.executescript('''CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE tasks(id TEXT PRIMARY KEY,parent_id TEXT,role TEXT,title TEXT,instruction TEXT,kind TEXT,status TEXT,created_at TEXT,updated_at TEXT,result TEXT,error TEXT,source TEXT,attempts INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE events(id INTEGER PRIMARY KEY,task_id TEXT,role TEXT,kind TEXT,message TEXT,created_at TEXT);
            CREATE TABLE approvals(id TEXT PRIMARY KEY,task_id TEXT,kind TEXT,title TEXT,detail TEXT,status TEXT,created_at TEXT,decided_at TEXT);
            CREATE TABLE office_meetings(id TEXT PRIMARY KEY,day TEXT,phase TEXT,created_at TEXT,finished_at TEXT);''')
            self.set_company(c, self.company_id)
            mobile.init(c); mobile.operations.init(c); mobile.organizer.init(c); mobile.governance.init(c); mobile.learning.init(c)

    def tearDown(self):
        self.env.stop(); self.temp.cleanup()

    def connect(self):
        c = sqlite3.connect(self.db, factory=ClosingConnection)
        c.row_factory = sqlite3.Row
        return c

    def set_company(self, c, ident):
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', ('company_profile', json.dumps(dict(profile_id=ident, status='ready', company_name='虚构测试企业', admin_name='测试老板'))))

    def new_task(self, c, title, instruction, owner='chief', kind='work', **kwargs):
        ident = self.app.uid()
        c.execute('INSERT INTO tasks VALUES(?,NULL,?,?,?,?,?,?,?,NULL,NULL,?,0)', (ident, owner, title, instruction, kind, 'queued', self.app.now(), self.app.now(), kwargs.get('source', 'test')))
        return ident

    def invite(self, role='owner', mode='development'):
        with self.connect() as c:
            return mobile.create_invite(c, self.app, {'role': role, 'mode': mode}, 'fixture-admin')

    def call(self, route, b=None, token=None, method=None, peer='127.0.0.1', headers=None):
        h = dict(headers or {})
        if token:
            h['Authorization'] = 'Bearer ' + token
        return mobile.handle(self.app, method or ('POST' if b is not None else 'GET'), mobile.PREFIX + route, b or {}, h, peer)

    def login(self, role='owner'):
        invite = self.invite(role)
        status, result = self.call('auth/pair', {'invite_code': invite['invite_code'], 'device_name': '隔离测试设备'})
        self.assertEqual(status, 200, result)
        return result['token']

    def task_body(self, request_id='request-001'):
        return dict(client_request_id=request_id, title='测试内部交办', instruction='整理虚构会议摘要', owner='chief', deliverable='一页摘要', acceptance='标明来源', due_at='', priority='normal')

    def test_invite_and_token_are_hashed_and_admin_projection(self):
        invite = self.invite()
        status, login = self.call('auth/pair', {'invite_code': invite['invite_code']})
        self.assertEqual(status, 200)
        with self.connect() as c:
            serialized = json.dumps([dict(r) for table in mobile.CREDENTIAL_TABLES for r in c.execute('SELECT * FROM ' + table)])
            self.assertNotIn(invite['invite_code'], serialized); self.assertNotIn(login['token'], serialized)
            public = json.dumps(mobile.admin_snapshot(c, self.app))
            self.assertNotIn('hash', public); self.assertNotIn('openid', public)
        self.assertEqual(self.call('session', token=login['token'])[1]['user']['role'], 'owner')

    def test_invite_single_use_expired_revoked(self):
        invite = self.invite()
        self.assertEqual(self.call('auth/pair', {'invite_code': invite['invite_code']})[0], 200)
        self.assertEqual(self.call('auth/pair', {'invite_code': invite['invite_code']})[0], 401)
        invite = self.invite(); self.stamp += timedelta(minutes=6)
        self.assertEqual(self.call('auth/pair', {'invite_code': invite['invite_code']})[0], 401)
        invite = self.invite()
        with self.connect() as c:
            mobile.revoke(c, self.app, dict(id=invite['id'], kind='invite'), 'fixture-admin')
        self.assertEqual(self.call('auth/pair', {'invite_code': invite['invite_code']})[0], 401)

    def test_session_expiry_logout_revoke(self):
        token = self.login(); self.stamp += timedelta(days=1, seconds=1)
        self.assertEqual(self.call('overview', token=token)[0], 401)
        token = self.login()
        self.assertEqual(self.call('logout', {}, token)[0], 200)
        self.assertEqual(self.call('overview', token=token)[0], 401)
        token = self.login()
        with self.connect() as c:
            ident = c.execute('SELECT binding_id FROM mobile_sessions WHERE token_hash=?', (mobile._sha(token),)).fetchone()[0]
            mobile.revoke(c, self.app, {'id': ident}, 'fixture-admin')
        self.assertEqual(self.call('overview', token=token)[0], 401)

    def test_company_change_invalidates_session_and_invite(self):
        token, invite = self.login(), self.invite()
        with self.connect() as c:
            self.set_company(c, 'b' * 32)
        self.assertEqual(self.call('session', token=token)[0], 401)
        self.assertEqual(self.call('auth/pair', {'invite_code': invite['invite_code']})[0], 401)

    def test_development_mode_loopback_and_proxy_boundaries(self):
        invite = self.invite()
        for peer in ('192.168.0.5', '8.8.8.8'):
            self.assertEqual(self.call('auth/pair', {'invite_code': invite['invite_code']}, peer=peer)[0], 403)
        for key in ('Forwarded', 'X-Forwarded-For', 'X-Forwarded-Host'):
            self.assertEqual(self.call('auth/pair', {'invite_code': invite['invite_code']}, headers={key: 'proxy'})[0], 403)
        token = self.login()
        self.assertEqual(self.call('session', token=token, peer='10.0.0.1')[0], 403)
        self.assertEqual(self.call('session', token=token, headers={'X-Forwarded-For': '10.0.0.1'})[0], 403)
        with patch.dict(os.environ, {'AI_OFFICE_MOBILE_DEV': '0'}):
            self.assertEqual(self.call('session', token=token)[0], 403)
            self.assertEqual(self.call('auth/pair', {'invite_code': invite['invite_code']})[0], 403)

    def test_missing_wrong_bearer_cookie_query_and_origin(self):
        token = self.login()
        for headers in ({'Cookie': 'session=' + token}, {'X-Office-Token': token}, {'Authorization': token}):
            self.assertEqual(self.call('session', headers=headers)[0], 401)
        self.assertEqual(self.call('session?token=' + token, token=token)[0], 400)
        for origin in ('http://evil.test', 'https://servicewechat.com.evil.test', 'null'):
            self.assertEqual(self.call('session', token=token, headers={'Origin': origin})[0], 403)
        self.assertEqual(self.call('session', token=token, headers={'Origin': 'https://servicewechat.com'})[0], 200)

    def test_unknown_methods_and_endpoints(self):
        token = self.login()
        for route, method in [('export', 'GET'), ('settings', 'POST'), ('tasks', 'DELETE'), ('auth/pair', 'GET'), ('session', 'POST'), ('upload', 'POST')]:
            self.assertEqual(self.call(route, {}, token, method=method)[0], 404)

    def test_failed_login_and_token_attempts_are_rate_limited(self):
        for _ in range(12):
            self.assertEqual(self.call('auth/pair', {'invite_code': 'x' * 32})[0], 401)
        self.assertEqual(self.call('auth/pair', {'invite_code': 'x' * 32})[0], 429)
        for _ in range(30):
            self.assertEqual(self.call('overview')[0], 401)
        self.assertEqual(self.call('overview')[0], 429)
        self.stamp += timedelta(minutes=6)
        self.assertEqual(self.call('overview')[0], 401)

    def test_owner_create_deduplicates_and_conflict_rejects(self):
        token = self.login(); body = self.task_body()
        status, result = self.call('tasks', body, token)
        self.assertEqual(status, 200, result)
        self.assertEqual(self.call('tasks', body, token), (200, result))
        self.assertEqual(self.call('tasks', dict(body, title='changed'), token)[0], 409)
        with self.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], 1)
            self.assertTrue(c.execute("SELECT actor FROM mobile_audit WHERE path='tasks' AND status=200").fetchone()[0].startswith('mobile:'))
        self.assertEqual(self.app.current_actor(), 'desktop-admin')

    def test_viewer_cannot_mutate_but_can_logout(self):
        token = self.login('viewer')
        for endpoint in mobile.WRITES - {'logout'}:
            self.assertEqual(self.call(endpoint, {}, token)[0], 403, endpoint)
        self.assertEqual(self.call('logout', {}, token)[0], 200)

    def test_contact_projection_and_recycle_bin(self):
        owner, viewer = self.login(), self.login('viewer')
        data = dict(name='虚构联系人', company='测试工厂', title='经理', phone='13800000000', email='private@example.test', notes='秘密商务记录', wechat='private-wechat', address='具体地址', province='广东', tags='隐私标签')
        status, created = self.call('contact', data, owner)
        self.assertEqual(status, 200)
        public = json.dumps(self.call('contacts', token=viewer)[1], ensure_ascii=False)
        for secret in ('13800000000', 'private@example.test', '秘密商务记录', 'private-wechat', '具体地址', '隐私标签'):
            self.assertNotIn(secret, public)
        self.assertEqual(self.call('contacts', token=owner)[1]['contacts'][0]['phone'], data['phone'])
        self.assertEqual(self.call('contact-delete', created, owner)[0], 200)
        self.assertEqual(self.call('contacts', token=viewer)[1]['contacts'], [])
        self.assertEqual(len(self.call('contacts', token=owner)[1]['deleted_contacts']), 1)
        self.assertEqual(self.call('contact-restore', created, owner)[0], 200)
        self.assertEqual(len(self.call('contacts', token=owner)[1]['contacts']), 1)

    def test_viewer_does_not_receive_reports_or_approvals(self):
        owner, viewer = self.login(), self.login('viewer')
        result = self.call('tasks', self.task_body(), owner)[1]
        with self.connect() as c:
            c.execute("UPDATE tasks SET title=?,result=?,status='completed' WHERE id=?", ('私密客户联系方式', json.dumps(dict(summary='秘密摘要', report='秘密客户材料')), result['task_id']))
        response = self.call('overview', token=viewer)[1]
        self.assertEqual(response['decisions'], [])
        self.assertNotIn('秘密', json.dumps(response, ensure_ascii=False))
        self.assertNotIn('私密', json.dumps(response, ensure_ascii=False))
        task = self.call('task?id=' + result['task_id'], token=viewer)[1]
        self.assertEqual(task['task']['report'], ''); self.assertIsNone(task['operation'])

    def test_review_bound_to_exact_result_hash(self):
        token = self.login(); result = self.call('tasks', self.task_body(), token)[1]
        with self.connect() as c:
            c.execute("UPDATE tasks SET result=?,status='completed' WHERE id=?", (json.dumps({'report': '可供人工验收的合成成果'}), result['task_id']))
            c.execute('INSERT INTO lesson_uses VALUES(?,?,?,?,?,?,?,?)', (result['task_id'], 'fixture-lesson', 'fixture-hash', 1, 'chief', self.app.now(), 1.0, 0))
        detail = self.call('task?id=' + result['task_id'], token=token)[1]
        self.assertEqual(detail['operation']['status'], 'awaiting_review')
        self.assertEqual(self.call('review', dict(id=result['id'], action='accept', expected_result_hash='wrong'), token)[0], 400)
        status, reviewed = self.call('review', dict(id=result['id'], action='accept', expected_result_hash=detail['operation']['result_hash']), token)
        self.assertEqual(status, 200, reviewed); self.assertEqual(reviewed['status'], 'accepted')
        with self.connect() as c:
            feedback = c.execute('SELECT * FROM lesson_feedback WHERE task_id=?', (result['task_id'],)).fetchone()
            self.assertEqual(feedback['outcome'], 'accepted')
            self.assertEqual(feedback['evidence_ref'], detail['operation']['result_hash'])

    def test_decisions_cannot_execute_external_actions(self):
        token = self.login()
        for action in ('approve', 'reject', 'payment', 'reopen'):
            self.assertEqual(self.call('decision', {'id': 'fake', 'action': action}, token)[0], 403)

    def test_long_report_cannot_be_accepted_from_excerpt_but_can_be_returned(self):
        token = self.login(); created = self.call('tasks', self.task_body(), token)[1]
        report = '合' * mobile.REPORT_LIMIT + '需要完整审阅的末尾内容'
        raw = json.dumps({'report': report})
        with self.connect() as c:
            c.execute("UPDATE tasks SET result=?,status='completed' WHERE id=?", (raw, created['task_id']))
        detail = self.call('task?id=' + created['task_id'], token=token)[1]
        self.assertTrue(detail['task']['report_truncated'])
        self.assertEqual(detail['task']['report_total_chars'], len(report))
        self.assertEqual(len(detail['task']['report']), mobile.REPORT_LIMIT)
        self.assertIn('阅读全文后验收', detail['task']['report_notice'])
        review = dict(id=created['id'], action='accept', expected_result_hash=detail['operation']['result_hash'])
        status, rejected = self.call('review', review, token)
        self.assertEqual(status, 409); self.assertEqual(rejected['code'], 'full_report_required')
        with self.connect() as c:
            self.assertNotEqual(c.execute('SELECT status FROM operation_items WHERE id=?', (created['id'],)).fetchone()[0], 'accepted')
            self.assertEqual(c.execute('SELECT count(*) FROM operation_reviews').fetchone()[0], 0)
        status, returned = self.call('review', dict(review, action='rework', note='请拆分成果并补充执行摘要'), token)
        self.assertEqual(status, 200); self.assertTrue(returned['reviewed_excerpt_only'])
        self.assertIn('依据手机显示的成果片段', returned['review_notice'])
        with self.connect() as c:
            self.assertEqual(c.execute('SELECT result FROM operation_reviews').fetchone()[0], raw)
            self.assertIn('未验收完整成果', c.execute("SELECT message FROM events WHERE kind='mobile_review_scope'").fetchone()[0])

    def test_report_at_mobile_limit_remains_fully_reviewable(self):
        token = self.login(); created = self.call('tasks', self.task_body(), token)[1]
        report = '合' * mobile.REPORT_LIMIT
        with self.connect() as c:
            c.execute("UPDATE tasks SET result=?,status='completed' WHERE id=?", (json.dumps({'report': report}), created['task_id']))
        detail = self.call('task?id=' + created['task_id'], token=token)[1]
        self.assertFalse(detail['task']['report_truncated']); self.assertEqual(detail['task']['report_notice'], '')
        self.assertEqual(detail['task']['report'], report)
        status, reviewed = self.call('review', dict(id=created['id'], action='accept', expected_result_hash=detail['operation']['result_hash']), token)
        self.assertEqual(status, 200); self.assertEqual(reviewed['status'], 'accepted')
        self.assertFalse(reviewed['reviewed_excerpt_only'])

    def test_review_counts_derive_empty_report_and_changed_accepted_result(self):
        token = self.login(); created = self.call('tasks', self.task_body(), token)[1]
        with self.connect() as c:
            c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?", (json.dumps({'summary': '只有摘要'}), created['task_id']))
        self.assertEqual(self.call('overview', token=token)[1]['counts']['review'], 0)
        self.assertEqual(self.call('task?id=' + created['task_id'], token=token)[1]['operation']['status'], 'waiting_input')
        result = json.dumps({'report': '第一版成果', 'evidence': ['虚构资料A', 'C:\\Users\\fictional\\private.pdf']})
        with self.connect() as c:
            c.execute('UPDATE tasks SET result=? WHERE id=?', (result, created['task_id']))
            c.execute("UPDATE operation_items SET status='accepted',accepted_hash=? WHERE id=?", (mobile.operations._hash(result), created['id']))
        self.assertEqual(self.call('overview', token=token)[1]['counts']['review'], 0)
        changed = json.dumps({'report': '第二版成果', 'evidence': ['虚构资料B']})
        with self.connect() as c:
            c.execute('UPDATE tasks SET result=? WHERE id=?', (changed, created['task_id']))
        overview = self.call('overview', token=token)[1]
        self.assertEqual(overview['counts']['review'], 1)
        self.assertEqual(overview['tasks'][0]['operation_status'], 'awaiting_review')
        detail = self.call('task?id=' + created['task_id'], token=token)[1]
        self.assertEqual(detail['operation']['status'], 'awaiting_review')
        self.assertEqual(detail['sources'][0], dict(title='虚构资料B', kind='report_reference', verified=False))

    def test_jev_is_explicit_and_readonly_default(self):
        token = self.login()
        with patch.object(mobile.jev_router, 'recommend', return_value={'owner': 'chief', 'advisory_only': True}) as provider:
            self.assertEqual(self.call('recommend', {'instruction': '公开测试描述'}, token)[0], 400)
            provider.assert_not_called()
            self.assertEqual(self.call('recommend', {'instruction': '公开测试描述', 'public_input_confirmed': True}, token)[0], 200)
            provider.assert_called_once()

    def test_wechat_unconfigured_does_not_consume_invite(self):
        invite = self.invite()
        self.assertEqual(self.call('auth/wechat', dict(code='test-code', invite_code=invite['invite_code']))[0], 503)
        self.assertEqual(self.call('auth/pair', dict(invite_code=invite['invite_code']))[0], 200)

    def test_wechat_failure_keeps_invite_and_errors_redact_provider_data(self):
        invite = self.invite()
        response = SimpleNamespace(read=lambda size: json.dumps({'errcode': 40029, 'errmsg': 'provider-secret-value'}).encode())
        class Response:
            def __enter__(self): return response
            def __exit__(self, *args): pass
        opener = SimpleNamespace(open=lambda *args, **kwargs: Response())
        with patch.dict(os.environ, {'WECHAT_APP_ID': 'wxfictional123', 'WECHAT_APP_SECRET': 'secret-fixture-value'}), patch.object(mobile.urllib.request, 'build_opener', return_value=opener):
            status, result = self.call('auth/wechat', dict(code='test-code', invite_code=invite['invite_code']))
        self.assertEqual(status, 401); self.assertNotIn('provider-secret-value', json.dumps(result))
        self.assertEqual(self.call('auth/pair', dict(invite_code=invite['invite_code']))[0], 200)

    def test_wechat_identity_relogin_revocation_and_app_scope(self):
        invite = self.invite(mode='wechat')
        with patch.object(mobile, '_wechat_identity', return_value=mobile._sha('fake-app:fake-openid')):
            status, first = self.call('auth/wechat', dict(code='first-code', invite_code=invite['invite_code']), peer='10.0.0.10')
            self.assertEqual(status, 200, first); self.assertFalse(first['development'])
            self.assertEqual(self.call('session', token=first['token'], peer='10.0.0.10')[0], 200)
            status, second = self.call('auth/wechat', dict(code='new-code'), peer='10.0.0.10')
            self.assertEqual(status, 200); self.assertNotEqual(first['token'], second['token'])
            with self.connect() as c:
                ident = c.execute('SELECT id FROM mobile_bindings').fetchone()[0]
                mobile.revoke(c, self.app, {'id': ident}, 'fixture-admin')
            self.assertEqual(self.call('auth/wechat', dict(code='newer-code'), peer='10.0.0.10')[0], 401)

    def test_wechat_reads_protected_configuration(self):
        self.app.settings = lambda: {'wechat_app_id': 'wxconfigured123'}
        self.app.secret_store = SimpleNamespace(load=lambda data, key: 'protected-secret-fixture')
        self.assertEqual(mobile._wechat_config(self.app), ('wxconfigured123', 'protected-secret-fixture'))

    def test_invite_mode_cannot_cross_login_paths(self):
        development, wechat = self.invite(), self.invite(mode='wechat')
        self.assertEqual(self.call('auth/pair', {'invite_code': wechat['invite_code']})[0], 403)
        with patch.object(mobile, '_wechat_identity', return_value=mobile._sha('fake-app:fake-openid')):
            self.assertEqual(self.call('auth/wechat', {'code': 'valid-code', 'invite_code': development['invite_code']})[0], 403)
            self.assertEqual(self.call('auth/wechat', {'code': 'new-code', 'invite_code': wechat['invite_code']})[0], 200)
        self.assertEqual(self.call('auth/pair', {'invite_code': development['invite_code']})[0], 200)

    def test_wechat_network_error_does_not_expose_secret(self):
        with patch.dict(os.environ, {'WECHAT_APP_ID': 'wxfictional123', 'WECHAT_APP_SECRET': 'secret-fixture-value'}), patch.object(mobile.urllib.request, 'build_opener', side_effect=OSError('secret-fixture-value')):
            status, result = self.call('auth/wechat', {'code': 'valid-code'})
        self.assertEqual(status, 502); self.assertNotIn('secret-fixture-value', json.dumps(result))

    def test_payload_size_and_paths_not_exposed(self):
        token = self.login()
        self.assertEqual(self.call('contact', {'name': 'x' * 25000}, token)[0], 400)
        self.assertEqual(mobile._clean('位置 C:\\Users\\fictional\\resume.pdf Bearer abc.def'), '位置 [本机路径] [敏感凭据]')
        self.assertEqual(self.call('task?id=missing', token=token)[0], 404)

    def test_meetings_separate_current_generation_from_last_submitted_speech(self):
        owner, viewer = self.login(), self.login('viewer')
        with self.connect() as c:
            meeting = self.new_task(c, '虚构例会', '测试', kind='meeting')
            c.execute('INSERT INTO office_meetings VALUES(?,?,?,?,NULL)', (meeting, self.app.now()[:10], 'discussion', self.app.now()))
            submitted = self.new_task(c, '已交汇报', '测试', kind='meeting_report')
            c.execute("UPDATE tasks SET parent_id=?,status='completed',result=? WHERE id=?", (meeting, json.dumps({'report': '已提交的真实测试汇报文本'}), submitted))
            running = self.new_task(c, '新讨论', '测试', kind='meeting_discuss')
            c.execute("UPDATE tasks SET parent_id=?,status='running' WHERE id=?", (meeting, running))
        team = self.call('team', token=owner)[1]
        self.assertEqual(team['now'], self.app.now())
        self.assertEqual(team['meetings'][0]['current_speaker'], '幕僚长')
        self.assertEqual(team['meetings'][0]['latest_report'], '已提交的真实测试汇报文本')
        self.assertNotIn('已提交的真实测试汇报文本', team['meetings'][0]['speech'])
        self.assertEqual(self.call('team', token=viewer)[1]['meetings'][0]['latest_report'], '')


if __name__ == '__main__':
    unittest.main()
