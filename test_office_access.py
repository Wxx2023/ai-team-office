"""Temporary in-memory account tests. Never enables accounts in a live instance."""
import json
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import office_access as access


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        access.init(self.db)
        self.time = datetime(2026, 9, 21, 8, tzinfo=timezone.utc)
        self.password = 'synthetic-test-passphrase-2026'

    def tearDown(self):
        self.db.close()

    def create(self, username='administrator', role='admin'):
        return access.configure(self.db, {'action': 'create_user', 'username': username,
                                         'password': self.password, 'role': role}, self.time)['user']

    def enable(self):
        access.configure(self.db, {'action': 'set_mode', 'enabled': True}, self.time)

    def login(self, username='administrator', password=None, at=None):
        return access.login(self.db, {'username': username, 'password': password or self.password}, at or self.time)

    def test_default_local_compatibility_and_no_preset_password(self):
        self.assertEqual(access.authenticate(self.db, None, self.time)['role'], 'admin')
        snap = access.snapshot(self.db)
        self.assertFalse(snap['enabled'])
        self.assertEqual(snap['users'], [])
        with self.assertRaisesRegex(ValueError, '管理员'):
            self.enable()

    def test_salted_password_and_only_token_hash_stored(self):
        first = self.create()
        self.create('second-admin')
        rows = [dict(r) for r in self.db.execute('SELECT * FROM office_users')]
        self.assertEqual(rows[0]['password_iterations'], 600000)
        self.assertEqual(rows[0]['password_algorithm'], 'pbkdf2_sha256')
        self.assertNotEqual(rows[0]['password_salt'], rows[1]['password_salt'])
        self.assertNotEqual(rows[0]['password_hash'], rows[1]['password_hash'])
        self.assertNotIn(self.password, json.dumps(rows))
        self.assertNotIn('password_hash', json.dumps(access.snapshot(self.db)))
        self.enable()
        result = self.login()
        self.assertTrue(result['ok'])
        stored = dict(self.db.execute('SELECT * FROM office_sessions').fetchone())
        self.assertNotEqual(stored['token_hash'], result['token'])
        self.assertNotIn(result['token'], json.dumps(stored))
        self.assertEqual(access.authenticate(self.db, result['token'], self.time)['id'], first['id'])
        self.assertTrue(result['cookie']['httponly'])
        self.assertEqual(result['cookie']['samesite'], 'Strict')
        self.assertFalse(result['cookie']['secure'])

    def test_session_expires_and_logout_is_idempotent(self):
        self.create(); self.enable()
        token = self.login()['token']
        self.assertIsNone(access.authenticate(self.db, token, self.time + timedelta(seconds=access.SESSION_SECONDS)))
        token = self.login()['token']
        self.assertEqual(access.logout(self.db, token)['cookie']['max_age'], 0)
        self.assertIsNone(access.authenticate(self.db, token, self.time))
        self.assertTrue(access.logout(self.db, token)['ok'])
        self.assertIsNone(access.authenticate(self.db, 'invented', self.time))

    def test_password_reset_and_user_disable_revoke_sessions(self):
        self.create()
        user = self.create('worker', 'operator'); self.enable()
        token = self.login('worker')['token']
        access.configure(self.db, {'action': 'update_user', 'id': user['id'], 'password': 'new-synthetic-password-2026'}, self.time)
        self.assertIsNone(access.authenticate(self.db, token, self.time))
        token = self.login('worker', 'new-synthetic-password-2026')['token']
        access.configure(self.db, {'action': 'update_user', 'id': user['id'], 'active': False}, self.time)
        self.assertIsNone(access.authenticate(self.db, token, self.time))
        self.assertFalse(self.login('worker', 'new-synthetic-password-2026')['ok'])

    def test_last_admin_protection_and_explicit_session_revocation(self):
        admin = self.create(); self.enable()
        for update in ({'active': False}, {'role': 'viewer'}):
            with self.assertRaisesRegex(ValueError, '最后'):
                access.configure(self.db, {'action': 'update_user', 'id': admin['id'], **update}, self.time)
        token = self.login()['token']
        access.configure(self.db, {'action': 'revoke_sessions', 'id': admin['id']}, self.time)
        self.assertIsNone(access.authenticate(self.db, token, self.time))
        self.create('other-admin')
        access.configure(self.db, {'action': 'update_user', 'id': admin['id'], 'role': 'viewer'}, self.time)
        self.assertEqual(self.login()['user']['role'], 'viewer')

    def test_login_failure_rate_limit_and_cooldown(self):
        self.create(); self.enable()
        for _ in range(access.LOGIN_USER_FAILURES):
            result = self.login(password='wrong-password-long-enough')
            self.assertFalse(result['ok'])
            self.assertEqual(result['retry_after'], 0)
        with patch.object(access, '_hash_password', side_effect=AssertionError('blocked login must skip expensive KDF')):
            blocked = self.login()
        self.assertGreater(blocked['retry_after'], 0)
        result = self.login(at=self.time + timedelta(seconds=access.LOGIN_WINDOW_SECONDS + 1))
        self.assertTrue(result['ok'])

    def test_unknown_user_same_response_and_global_limit(self):
        self.create(); self.enable()
        unknown = self.login('unknown-user')
        wrong = self.login(password='wrong-password-long-enough')
        self.assertEqual(unknown, wrong)
        timestamp = self.time.timestamp()
        for i in range(access.LOGIN_GLOBAL_FAILURES):
            self.db.execute('INSERT INTO office_login_failures(username_hash,created_at) VALUES(?,?)', (str(i), timestamp))
        self.assertGreater(self.login()['retry_after'], 0)

    def test_validation_and_normalized_duplicate_names(self):
        self.create('Admin.Name')
        with self.assertRaises(ValueError):
            self.create('admin.name')
        for body in ({'action': 'create_user', 'username': 'abc', 'password': 'short', 'role': 'admin'},
                     {'action': 'set_mode', 'enabled': 'true'},
                     {'action': 'create_user', 'username': 'abc', 'password': self.password, 'role': 'owner'},
                     {'action': 'set_mode', 'enabled': True, 'token': 'injected'}):
            with self.assertRaises(ValueError):
                access.configure(self.db, body, self.time)

    def test_exact_role_allowlists_and_unknown_paths_denied(self):
        self.assertTrue(access.authorize('operator', 'POST', '/api/tasks'))
        self.assertTrue(access.authorize('viewer', 'GET', '/api/state?cache=no'))
        for role in access.ROLES:
            for path in ('/api/settings/other', '/api/unreviewed-feature', '/api/%73tate', '/api/state/../export'):
                self.assertFalse(access.authorize(role, 'GET', path))
        for role in ('operator', 'viewer'):
            for path in access.SENSITIVE_READ:
                self.assertFalse(access.authorize(role, 'GET', path))
            for path in ('/api/approval', '/api/operations', '/api/operations/review', '/api/usage/config', '/api/access/config', '/api/notes'):
                self.assertFalse(access.authorize(role, 'POST', path))
        self.assertFalse(access.authorize('viewer', 'POST', '/api/tasks'))
        self.assertTrue(access.authorize('admin', 'POST', '/api/operations/review'))
        self.assertTrue(access.authorize('admin', 'GET', '/api/export'))
        self.assertFalse(access.authorize('admin', 'DELETE', '/api/tasks'))

    def sample_state(self):
        return {'company': {'company_name': 'Example', 'source_root': 'SECRET-PATH', 'initialized': True},
                'roles': [{'id': 'sales', 'name': 'Sales', 'color': '#000000', 'prompt': 'SECRET-PROMPT'}],
                'tasks': [{'id': 'mine', 'title': 'Public work', 'instruction': 'My public text', 'status': 'completed',
                           'result': {'report': 'Public report', '_routing': {'source': 'SECRET-PATH'}}, 'error': 'SECRET-PATH'},
                          {'id': 'other', 'title': 'SECRET-OTHER', 'result': {'report': 'SECRET-REPORT'}}],
                'task_stats': {'total': 2, 'by_status': {'completed': 2}},
                'engine': {'active_task': 'other', 'last_error': 'SECRET-ERROR', 'codex_path': 'SECRET-PATH'},
                'settings': {'enabled': True, 'library_root': 'SECRET-PATH', 'deepseek_api_key': 'SECRET-KEY'},
                'candidates': [{'name': 'SECRET-CANDIDATE'}], 'costs': {'amount': 'SECRET-COST'},
                'new_future_field': 'SECRET-FUTURE', 'csrf': 'csrf-test', 'usage': {'SECRET-PRICE': 100}}

    def test_operator_state_contains_only_owned_public_tasks_and_aggregate(self):
        source = self.sample_state()
        filtered = access.filter_state(source, {'id': 'worker', 'role': 'operator'}, ['mine'])
        raw = json.dumps(filtered)
        self.assertNotIn('SECRET-', raw)
        self.assertEqual([t['id'] for t in filtered['tasks']], ['mine'])
        self.assertEqual(filtered['tasks'][0]['result']['report'], 'Public report')
        self.assertEqual(filtered['task_stats']['total'], 2)
        self.assertTrue(filtered['access']['can_create_public_tasks'])
        self.assertIsNone(filtered['engine']['active_task'])
        self.assertIn('SECRET-FUTURE', json.dumps(source))

    def test_viewer_never_receives_task_bodies_even_with_owned_ids(self):
        filtered = access.filter_state(self.sample_state(), {'role': 'viewer'}, ['mine'])
        self.assertEqual(filtered['tasks'], [])
        self.assertTrue(filtered['access']['read_only'])
        self.assertNotIn('Public report', json.dumps(filtered))
        self.assertEqual(filtered['task_stats']['total'], 2)


if __name__ == '__main__':
    unittest.main()
