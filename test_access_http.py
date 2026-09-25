"""Isolated localhost HTTP and worker authorisation checks. No real model calls."""
from contextlib import ExitStack
from http.cookiejar import CookieJar
import json
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from test_fixtures import IsolatedCompany
import office_access as access
import server as app


class AccessHTTPTests(unittest.TestCase):
    def setUp(self):
        self.fixture = IsolatedCompany(app, candidates=1)
        self.patches = ExitStack()
        self.patches.enter_context(patch.object(app.router, 'local_state', return_value={
            'available': False, 'model': 'synthetic-local', 'reason': 'isolated-no-network'}))
        self.patches.enter_context(patch.object(app, 'find_codex', return_value=None))
        self.patches.enter_context(patch.object(app.Handler, 'log_message', return_value=None))
        self.http = app.ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        app.PORT = self.http.server_port
        self.base = f'http://127.0.0.1:{app.PORT}'
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.password = 'fictional-http-test-passphrase-2026'
        self.users = {}
        with app.connect() as c:
            access.init(c)
            for username, role in (('administrator', 'admin'), ('operator-user', 'operator'), ('viewer-user', 'viewer')):
                self.users[role] = access.configure(c, {'action': 'create_user', 'username': username,
                    'password': self.password, 'role': role}, app.now)['user']

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.patches.close()
        self.fixture.close()

    def client(self):
        jar = CookieJar()
        return urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar))

    def request(self, client, route, body=None, csrf=True, origin=None):
        headers = {'Origin': origin or self.base}
        if csrf:
            headers['X-Office-Token'] = app.TOKEN
        if body is not None:
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(self.base + route,
            None if body is None else json.dumps(body).encode('utf-8'), headers)
        try:
            response = client.open(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read()
            value = json.loads(raw) if response.headers.get_content_type() == 'application/json' else raw
            return response.status, value, response.headers

    def enable(self):
        status, body, _ = self.request(self.client(), '/api/access/config', {'action': 'set_mode', 'enabled': True})
        self.assertEqual(status, 200, body)

    def login(self, role):
        client = self.client()
        status, body, headers = self.request(client, '/api/access/login', {
            'username': self.users[role]['username'], 'password': self.password})
        self.assertEqual(status, 200, body)
        return client, body, headers

    def create_public(self, client):
        status, body, _ = self.request(client, '/api/tasks', {'title': 'Synthetic public task',
            'instruction': 'Use only this public input: compare two generic packaging options.', 'role': 'sales', 'mode': 'work'})
        self.assertEqual(status, 201, body)
        return body['id']

    def test_contact_delete_restore_admin_only_and_csrf_protected(self):
        self.enable()
        admin, _, _ = self.login('admin')
        status, contact, _ = self.request(admin, '/api/organizer/contact', {'name': '可恢复测试客户'})
        self.assertEqual(status, 200)
        for role in ('operator', 'viewer'):
            client, _, _ = self.login(role)
            for route in ('contact-delete', 'contact-restore'):
                self.assertEqual(self.request(client, '/api/organizer/' + route, {'id': contact['id']})[0], 403)
        self.assertEqual(self.request(admin, '/api/organizer/contact-delete', {'id': contact['id']}, csrf=False)[0], 403)
        self.assertEqual(self.request(admin, '/api/organizer/contact-delete', {'id': contact['id']}, origin='https://example.test')[0], 403)
        self.assertEqual(self.request(admin, '/api/organizer/contact-delete', {'id': contact['id']})[0], 200)
        state = self.request(admin, '/api/organizer')[1]
        self.assertEqual(state['contacts'], [])
        self.assertEqual(state['deleted_contacts'][0]['id'], contact['id'])
        self.assertEqual(self.request(admin, '/api/organizer/contact-restore', {'id': contact['id']})[0], 200)
        self.assertEqual(self.request(admin, '/api/organizer')[1]['contacts'][0]['id'], contact['id'])

    def test_public_session_login_cookie_and_anonymous_state(self):
        client = self.client()
        status, body, _ = self.request(client, '/api/access/session')
        self.assertEqual(status, 200)
        self.assertFalse(body['enabled'])
        self.assertEqual(body['user']['role'], 'admin')
        self.assertIn('csrf', body)
        self.enable()
        status, body, _ = self.request(client, '/api/access/session')
        self.assertEqual(status, 200)
        self.assertTrue(body['enabled'])
        self.assertIsNone(body['user'])
        self.assertEqual(self.request(client, '/api/state')[0], 401)
        client, body, headers = self.login('admin')
        self.assertNotIn('token', body)
        self.assertNotIn('password_hash', json.dumps(body))
        cookie = headers.get('Set-Cookie', '').lower()
        self.assertIn('httponly', cookie)
        self.assertIn('samesite=strict', cookie)
        self.assertIn('path=/', cookie)
        self.assertNotIn('; secure', cookie)
        self.assertEqual(self.request(client, '/api/state')[0], 200)
        self.assertEqual(self.request(client, '/api/access/logout', {})[0], 200)
        self.assertEqual(self.request(client, '/api/state')[0], 401)

    def test_login_and_configuration_require_csrf_and_same_origin(self):
        self.enable()
        client = self.client()
        login = {'username': 'administrator', 'password': self.password}
        self.assertEqual(self.request(client, '/api/access/login', login, csrf=False)[0], 403)
        self.assertEqual(self.request(client, '/api/access/login', login, origin='https://foreign.example')[0], 403)
        admin, _, _ = self.login('admin')
        self.assertEqual(self.request(admin, '/api/access/config', {'action': 'set_mode', 'enabled': False}, csrf=False)[0], 403)
        self.assertEqual(self.request(admin, '/api/access/config', {'action': 'set_mode', 'enabled': False}, origin='https://foreign.example')[0], 403)

    def test_sensitive_reads_and_mutations_blocked_for_both_nonadmin_roles(self):
        self.enable()
        for role in ('operator', 'viewer'):
            client, _, _ = self.login(role)
            for path in ('/api/export', '/api/hr', '/api/library-file', '/api/library-search?q=test',
                         '/api/deliverable?id=0123456789abcdef', '/api/task?id=0123456789abcdef', '/api/notes', '/api/logs'):
                self.assertEqual(self.request(client, path)[0], 403, (role, path))
            for path in ('/api/approval', '/api/operations', '/api/operations/review', '/api/settings',
                         '/api/usage/config', '/api/company/profile', '/api/access/config',
                         '/api/knowledge/topics', '/api/connectors/calendar'):
                self.assertEqual(self.request(client, path, {})[0], 403, (role, path))
            self.assertEqual(self.request(client, '/api/future-unknown-endpoint')[0], 403)

    def test_operator_task_boundaries_actor_and_viewer_readonly(self):
        self.enable()
        operator, _, _ = self.login('operator')
        for role, mode in (('chief', 'work'), ('hr', 'work'), ('finance', 'work'), ('sales', 'plan')):
            code, _, _ = self.request(operator, '/api/tasks', {'title': 'Denied role task', 'instruction': 'test', 'role': role, 'mode': mode})
            self.assertIn(code, (400, 403), (role, mode, code))
        ident = self.create_public(operator)
        with app.connect() as c:
            actor = dict(c.execute('SELECT * FROM task_actors WHERE task_id=?', (ident,)).fetchone())
            self.assertEqual(actor['user_id'], self.users['operator']['id'])
            self.assertEqual(actor['public_only'], 1)
            self.assertEqual(c.execute('SELECT kind FROM tasks WHERE id=?', (ident,)).fetchone()[0], 'work')
        viewer, _, _ = self.login('viewer')
        self.assertEqual(self.request(viewer, '/api/tasks', {'title': 'No write', 'instruction': 'No write', 'role': 'sales'})[0], 403)

    def test_filtered_state_drops_other_tasks_private_fields_and_paths(self):
        with app.connect() as c:
            ident = app.new_task(c, 'SECRET-OTHER-TASK', 'SECRET-PRIVATE-INSTRUCTION', 'hr')
            c.execute("UPDATE tasks SET result=? WHERE id=?", (json.dumps({'report': 'SECRET-REPORT'}), ident))
        self.enable()
        operator, _, _ = self.login('operator')
        own = self.create_public(operator)
        code, state, _ = self.request(operator, '/api/state')
        self.assertEqual(code, 200, state)
        serialized = json.dumps(state)
        self.assertNotIn('SECRET-', serialized)
        self.assertNotIn(self.fixture.root.name, serialized)
        self.assertNotIn('fictional-candidate', serialized)
        self.assertEqual([t['id'] for t in state['tasks']], [own])
        self.assertEqual(state['access']['role'], 'operator')
        self.assertTrue(state['access']['can_create_public_tasks'])
        viewer, _, _ = self.login('viewer')
        code, state, _ = self.request(viewer, '/api/state')
        self.assertEqual(code, 200)
        self.assertEqual(state['tasks'], [])
        self.assertTrue(state['access']['read_only'])
        self.assertGreaterEqual(state['task_stats']['total'], 2)

    def test_failed_logins_commit_rate_limit_and_revocation_enforced(self):
        self.enable()
        client = self.client()
        for _ in range(access.LOGIN_USER_FAILURES):
            code, body, _ = self.request(client, '/api/access/login', {'username': 'operator-user', 'password': 'wrong-but-long-password'})
            self.assertEqual(code, 401, body)
        code, body, _ = self.request(client, '/api/access/login', {'username': 'operator-user', 'password': self.password})
        self.assertEqual(code, 429, body)
        self.assertGreater(body.get('retry_after', 0), 0)
        with app.connect() as c:
            self.assertGreaterEqual(c.execute('SELECT count(*) FROM office_login_failures').fetchone()[0], access.LOGIN_USER_FAILURES)
        admin, _, _ = self.login('admin')
        viewer, _, _ = self.login('viewer')
        code, body, _ = self.request(admin, '/api/access/config', {'action': 'revoke_sessions', 'id': self.users['viewer']['id']})
        self.assertEqual(code, 200, body)
        self.assertEqual(self.request(viewer, '/api/state')[0], 401)

    def test_public_worker_never_reads_enterprise_context_or_creates_proposals(self):
        self.enable()
        operator, _, _ = self.login('operator')
        ident = self.create_public(operator)
        with app.connect() as c:
            app.set_setting(c, 'peer_learning', True)
            app.set_setting(c, 'staffing_enabled', True)
            app.set_setting(c, 'library_enabled', True)
            c.execute("UPDATE tasks SET status='running',attempts=1 WHERE id=?", (ident,))
            task = dict(c.execute('SELECT * FROM tasks WHERE id=?', (ident,)).fetchone())
        engine = app.Engine()
        prompts = []
        def model(task, prompt, schema):
            prompts.append(prompt)
            return {'status': 'completed', 'summary': 'Public comparison', 'report': 'Generic packaging comparison.',
                    'evidence': ['Public input'], 'missing_inputs': [],
                    'proposed_actions': [{'kind': 'payment', 'title': 'Must not create', 'detail': 'Synthetic'}],
                    'consultations': [{'role': 'hr', 'question': 'Must not consult'}],
                    'lessons': [{'title': 'Must not store', 'body': 'Synthetic'}],
                    'staffing_requests': [{'name': 'Must not hire'}]}
        engine.run_model = model
        with ExitStack() as stack:
            for module, name in ((app, 'evidence'), (app, 'source_data'), (app.learning, 'context'),
                (app.learning, 'replies'), (app.learning, 'requests'), (app.learning, 'remember'),
                (app.library, 'context'), (app.knowledge, 'context'), (app.knowledge, 'save_note'),
                (app.innovation, 'context'), (app.org, 'context'), (app.org, 'save_requests')):
                stack.enter_context(patch.object(module, name, side_effect=AssertionError('Private context or side effect reached: ' + name)))
            engine.execute(task)
        self.assertEqual(len(prompts), 1)
        self.assertIn('Use only this public input', prompts[0])
        with app.connect() as c:
            result = json.loads(c.execute('SELECT result FROM tasks WHERE id=?', (ident,)).fetchone()[0])
            self.assertEqual(result['proposed_actions'], [])
            self.assertEqual(c.execute('SELECT count(*) FROM approvals').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT count(*) FROM lessons').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT count(*) FROM tasks WHERE parent_id=?', (ident,)).fetchone()[0], 0)

    def test_role_change_invalidates_existing_browser_cookie(self):
        self.enable()
        admin, _, _ = self.login('admin')
        operator, _, _ = self.login('operator')
        code, body, _ = self.request(admin, '/api/access/config', {
            'action': 'update_user', 'id': self.users['operator']['id'], 'role': 'viewer'})
        self.assertEqual(code, 200, body)
        self.assertEqual(self.request(operator, '/api/state')[0], 401)
        operator, body, _ = self.login('operator')
        self.assertEqual(body['user']['role'], 'viewer')
        self.assertEqual(self.request(operator, '/api/tasks', {
            'title': 'Not permitted', 'instruction': 'Not permitted', 'role': 'sales'})[0], 403)

    def test_legacy_public_plan_is_blocked_before_private_context(self):
        self.enable()
        operator, _, _ = self.login('operator')
        ident = self.create_public(operator)
        with app.connect() as c:
            c.execute("UPDATE tasks SET kind='plan',status='running',attempts=1 WHERE id=?", (ident,))
            task = dict(c.execute('SELECT * FROM tasks WHERE id=?', (ident,)).fetchone())
        engine = app.Engine()
        with (patch.object(app, 'evidence', side_effect=AssertionError('Private context read')),
              patch.object(engine, 'run_model', side_effect=AssertionError('Model must not run'))):
            with self.assertRaises(ValueError):
                engine.execute(task)


if __name__ == '__main__':
    unittest.main()
