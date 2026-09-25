"""Real HTTP checks for isolated mobile/desktop boundaries; no worker or network AI."""
from contextlib import ExitStack
from http.cookiejar import CookieJar
import json
import os
import sqlite3
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import office_access as access
import portability
import server as app
from test_fixtures import IsolatedCompany


MOBILE = '/api/mobile/v1/'


class MobileHTTPTests(unittest.TestCase):
    def setUp(self):
        self.fixture = IsolatedCompany(app)
        self.addCleanup(self.fixture.close)
        self.patches = ExitStack()
        self.addCleanup(self.patches.close)
        self.patches.enter_context(patch.dict(os.environ, {'AI_OFFICE_MOBILE_DEV': '1'}))
        self.patches.enter_context(patch.object(app.Handler, 'log_message', return_value=None))
        self.patches.enter_context(patch.object(app.router, 'local_state', return_value={
            'available': False, 'model': 'synthetic-local', 'reason': 'isolated-no-network'}))
        self.patches.enter_context(patch.object(app, 'find_codex', return_value=None))
        self.http = app.ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        app.PORT = self.http.server_port
        self.base = f'http://127.0.0.1:{app.PORT}'
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_http)
        self.anonymous = self.client()
        self.password = 'fictional-mobile-http-passphrase-2026'
        self.users = {}

    def close_http(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=5)

    @staticmethod
    def client():
        return urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(CookieJar()))

    def request(self, path, body=None, *, client=None, token=None, desktop=False,
                csrf=True, origin=None, headers=None):
        request_headers = dict(headers or {})
        if desktop:
            request_headers['Origin'] = self.base
            if csrf:
                request_headers['X-Office-Token'] = app.TOKEN
        if origin is not None:
            request_headers['Origin'] = origin
        if token is not None:
            request_headers['Authorization'] = 'Bearer ' + token
        if body is not None:
            request_headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.base + path,
            data=None if body is None else json.dumps(body).encode('utf-8'), headers=request_headers)
        try:
            response = (client or self.anonymous).open(req, timeout=10)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            self.assertEqual(response.headers.get_content_type(), 'application/json')
            return response.status, json.loads(response.read()), response.headers

    def invite(self, role='owner', *, client=None):
        status, value, _ = self.request('/api/mobile/invites', {'role': role, 'mode': 'development'},
            client=client, desktop=True)
        self.assertEqual(status, 200, value)
        self.assertTrue(value['single_use'])
        return value

    def pair(self, role='owner', *, client=None):
        invite = self.invite(role, client=client)
        status, value, headers = self.request(MOBILE + 'auth/pair', {
            'invite_code': invite['invite_code'], 'device_name': '合成开发设备'})
        self.assertEqual(status, 200, value)
        self.assertEqual(value['user']['role'], role)
        self.assertTrue(value['development'])
        self.assertEqual(headers.get('Cache-Control'), 'no-store')
        self.assertNotIn('Set-Cookie', headers)
        return value

    @staticmethod
    def task_body(request_id='synthetic-mobile-request-1'):
        return dict(client_request_id=request_id, title='合成手机交办', owner='product',
            instruction='仅整理给定的公开示例，不发送消息。', deliverable='内部测试报告',
            acceptance='注明测试资料来源及未知事项。', priority='normal')

    def enable_desktop_accounts(self):
        with app.connect() as c:
            for role in ('admin', 'operator', 'viewer'):
                username = 'mobile-http-' + role
                self.users[role] = access.configure(c, dict(action='create_user',
                    username=username, role=role, password=self.password), app.now)['user']
        status, body, _ = self.request('/api/access/config', {'action': 'set_mode', 'enabled': True}, desktop=True)
        self.assertEqual(status, 200, body)

    def desktop_login(self, role):
        client = self.client()
        status, body, _ = self.request('/api/access/login', dict(username=self.users[role]['username'],
            password=self.password), client=client, desktop=True)
        self.assertEqual(status, 200, body)
        return client

    def test_mobile_never_inherits_implicit_or_cookie_desktop_administrator(self):
        status, desktop, _ = self.request('/api/access/session')
        self.assertEqual(status, 200)
        self.assertEqual(desktop['user']['role'], 'admin')
        for route in ('session', 'overview', 'contacts', 'team'):
            status, body, _ = self.request(MOBILE + route, headers={'X-Office-Token': app.TOKEN})
            self.assertEqual(status, 401, (route, body))
        self.enable_desktop_accounts()
        admin = self.desktop_login('admin')
        self.assertEqual(self.request(MOBILE + 'session', client=admin)[0], 401)
        self.assertEqual(self.request(MOBILE + 'tasks', self.task_body(), client=admin)[0], 401)

    def test_desktop_invites_require_csrf_same_origin_and_administrator(self):
        self.assertEqual(self.request('/api/mobile/invites', {'role': 'owner'},
            desktop=True, csrf=False)[0], 403)
        self.assertEqual(self.request('/api/mobile/invites', {'role': 'owner'},
            desktop=True, origin='https://foreign.example')[0], 403)
        with app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM mobile_invites').fetchone()[0], 0)
        self.enable_desktop_accounts()
        for role in ('operator', 'viewer'):
            client = self.desktop_login(role)
            self.assertEqual(self.request('/api/mobile/invites', {'role': 'owner'},
                client=client, desktop=True)[0], 403)
            self.assertEqual(self.request('/api/mobile/devices', client=client)[0], 403)
        admin = self.desktop_login('admin')
        self.assertEqual(self.invite(client=admin)['role'], 'owner')

    def test_pairing_is_explicit_single_use_and_rejects_browser_or_proxy_origins(self):
        invite = self.invite()
        payload = {'invite_code': invite['invite_code'], 'device_name': '仅合成数据'}
        with patch.dict(os.environ, {'AI_OFFICE_MOBILE_DEV': '0'}):
            self.assertEqual(self.request(MOBILE + 'auth/pair', payload)[0], 403)
        self.assertEqual(self.request(MOBILE + 'auth/pair', payload, origin=self.base)[0], 403)
        for headers in ({'Forwarded': 'for=127.0.0.1'}, {'X-Forwarded-For': '127.0.0.1'}):
            self.assertEqual(self.request(MOBILE + 'auth/pair', payload, headers=headers)[0], 403)
        with app.connect() as c:
            self.assertIsNone(c.execute('SELECT used_at FROM mobile_invites WHERE id=?',
                (invite['id'],)).fetchone()[0])
        status, session, _ = self.request(MOBILE + 'auth/pair', payload)
        self.assertEqual(status, 200, session)
        self.assertEqual(self.request(MOBILE + 'auth/pair', payload)[0], 401)
        self.assertEqual(self.request(MOBILE + 'session', token=session['token'])[0], 200)
        self.assertEqual(self.request(MOBILE + 'session', token=session['token'],
            origin='https://servicewechat.com.evil.example')[0], 403)
        with app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM mobile_bindings').fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT count(*) FROM mobile_sessions').fetchone()[0], 1)
            stored = '\n'.join(c.iterdump())
            self.assertNotIn(session['token'], stored)
            self.assertNotIn(invite['invite_code'], stored)

    def test_logout_and_desktop_revocation_invalidate_mobile_session(self):
        first = self.pair()
        self.assertEqual(self.request(MOBILE + 'logout', {}, token=first['token'])[0], 200)
        self.assertEqual(self.request(MOBILE + 'session', token=first['token'])[0], 401)
        second = self.pair()
        with app.connect() as c:
            binding = c.execute('SELECT binding_id FROM mobile_sessions WHERE token_hash=?',
                (app.mobile._sha(second['token']),)).fetchone()[0]
        status, body, _ = self.request('/api/mobile/revoke', {'kind': 'binding', 'id': binding}, desktop=True)
        self.assertEqual(status, 200, body)
        self.assertEqual(self.request(MOBILE + 'overview', token=second['token'])[0], 401)

    def test_task_submission_is_idempotent_and_viewer_is_read_only(self):
        owner = self.pair()
        payload = self.task_body()
        status, first, _ = self.request(MOBILE + 'tasks', payload, token=owner['token'])
        self.assertEqual(status, 200, first)
        self.assertFalse(first['external_action_executed'])
        status, repeated, _ = self.request(MOBILE + 'tasks', payload, token=owner['token'])
        self.assertEqual(status, 200, repeated)
        self.assertEqual(first['id'], repeated['id'])
        self.assertEqual(first['task_id'], repeated['task_id'])
        self.assertEqual(self.request(MOBILE + 'tasks', dict(payload, title='不同内容'),
            token=owner['token'])[0], 409)
        status, task, _ = self.request(MOBILE + 'task?id=' + first['task_id'], token=owner['token'])
        self.assertEqual(status, 200, task)
        self.assertEqual(task['task']['status'], 'queued')
        viewer = self.pair('viewer')
        self.assertEqual(self.request(MOBILE + 'overview', token=viewer['token'])[0], 200)
        self.assertEqual(self.request(MOBILE + 'tasks', self.task_body('viewer-forbidden-1'),
            token=viewer['token'])[0], 403)
        self.assertEqual(self.request(MOBILE + 'contact', {'name': '不应创建'}, token=viewer['token'])[0], 403)
        with app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT count(*) FROM mobile_requests').fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT count(*) FROM office_contacts').fetchone()[0], 0)

    def test_first_mobile_contacts_read_works_without_visiting_desktop_organizer(self):
        owner = self.pair()
        status, contacts, _ = self.request(MOBILE + 'contacts', token=owner['token'])
        self.assertEqual(status, 200, contacts)
        for field in ('contacts', 'deleted_contacts', 'todos', 'files'):
            self.assertEqual(contacts[field], [], field)

    def test_mobile_responses_omit_secrets_and_desktop_paths(self):
        synthetic_secret = 'synthetic-secret-never-in-mobile-response'
        desktop_path = 'C:\\private-fixture\\restricted.txt'
        with app.connect() as c:
            app.set_setting(c, 'typesafe_api_key', synthetic_secret)
            app.set_setting(c, 'private_desktop_path', desktop_path)
            ident = app.new_task(c, 'Synthetic ' + desktop_path, 'Internal synthetic input', 'product')
            c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?", (json.dumps({
                'summary': 'source=' + desktop_path + ' secret=' + synthetic_secret,
                'report': 'Restricted details are not needed in the overview.'}), ident))
        owner = self.pair()
        for route in ('session', 'overview'):
            status, body, headers = self.request(MOBILE + route, token=owner['token'])
            self.assertEqual(status, 200, body)
            serialized = json.dumps(body, ensure_ascii=False)
            for forbidden in (synthetic_secret, desktop_path, self.fixture.root.name,
                              'typesafe_api_key', 'private_desktop_path', 'session_key',
                              'token_hash', 'password_hash', 'source_root', 'library_root'):
                self.assertNotIn(forbidden, serialized, (route, forbidden))
            self.assertEqual(headers.get('Cache-Control'), 'no-store')

    def test_mobile_bearer_cannot_replace_desktop_csrf_or_cookie(self):
        owner = self.pair()
        marker = 'mobile-should-not-modify-settings'
        self.assertEqual(self.request('/api/settings', {'synthetic_mobile_marker': marker},
            token=owner['token'])[0], 403)
        self.enable_desktop_accounts()
        self.assertEqual(self.request('/api/settings', {'synthetic_mobile_marker': marker},
            desktop=True, token=owner['token'])[0], 401)
        self.assertEqual(self.request('/api/mobile/devices', token=owner['token'])[0], 401)
        with app.connect() as c:
            self.assertIsNone(c.execute('SELECT value FROM settings WHERE key=?',
                ('synthetic_mobile_marker',)).fetchone())

    def test_backup_strips_mobile_credentials_and_replay_data_but_keeps_audit(self):
        owner = self.pair()
        status, result, _ = self.request(MOBILE + 'tasks', self.task_body(), token=owner['token'])
        self.assertEqual(status, 200, result)
        tables = ('mobile_invites', 'mobile_bindings', 'mobile_sessions', 'mobile_attempts', 'mobile_requests')
        with app.connect() as source:
            counts = {table: source.execute('SELECT count(*) FROM ' + table).fetchone()[0] for table in tables}
            self.assertTrue(all(counts.values()), counts)
            audit_before = source.execute('SELECT count(*) FROM mobile_audit').fetchone()[0]
            self.assertGreater(audit_before, 0)
            with sqlite3.connect(':memory:') as backup:
                source.backup(backup)
                portability.strip_instance_credentials(backup)
                for table in tables:
                    self.assertEqual(backup.execute('SELECT count(*) FROM ' + table).fetchone()[0], 0, table)
                self.assertEqual(backup.execute('SELECT count(*) FROM mobile_audit').fetchone()[0], audit_before)
                self.assertEqual(backup.execute('SELECT count(*) FROM tasks').fetchone()[0], 1)
            self.assertEqual(source.execute('SELECT count(*) FROM mobile_sessions').fetchone()[0], counts['mobile_sessions'])
        self.assertEqual(self.request(MOBILE + 'session', token=owner['token'])[0], 200)


if __name__ == '__main__':
    unittest.main()
