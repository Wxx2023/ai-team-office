"""Pilot HTTP security checks with isolated data and no model/connector calls."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
import zipfile

import server as app
import secret_store


class PilotSecurityTests(unittest.TestCase):
    def setUp(self):
        self.previous = app.DATA, app.DB, app.SOURCE, app.PORT, app.ROLES, app.ROLEMAP
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        app.DATA = self.root / 'runtime'
        app.DATA.mkdir()
        app.DB = app.DATA / 'test.sqlite3'
        app.init()
        self.http = app.ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        app.PORT = self.http.server_port
        self.base = f'http://127.0.0.1:{app.PORT}'
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.patches = [patch.object(app.router, 'local_state', return_value={
            'available': False, 'model': 'isolated-test', 'reason': 'isolated-test'}),
            patch.object(app, 'find_codex', return_value=None)]
        for p in self.patches:
            p.start()
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.key = 'sk-isolated-pilot-security-test-credential'

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        for p in reversed(self.patches):
            p.stop()
        app.DATA, app.DB, app.SOURCE, app.PORT, app.ROLES, app.ROLEMAP = self.previous
        self.temp.cleanup()

    def request(self, route, body=None, token=True, origin=None):
        headers = {}
        if token:
            headers['X-Office-Token'] = app.TOKEN
        if origin:
            headers['Origin'] = origin
        raw = None
        if body is not None:
            raw = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.base + route, raw, headers)
        try:
            with self.opener.open(req) as response:
                value = response.read()
                return response.status, json.loads(value) if response.headers.get_content_type() == 'application/json' else value
        except urllib.error.HTTPError as error:
            raw = error.read()
            try:
                result = json.loads(raw)
            except ValueError:
                result = raw.decode('utf-8', errors='replace')
            return error.code, result

    def initialize(self):
        library = self.root / 'company-documents'
        library.mkdir(exist_ok=True)
        result = self.request('/api/company/profile', dict(action='initialize',
            company_name='隔离验收虚构公司', industry='通用设备', admin_name='测试管理员',
            source_root=str(self.root / 'ledger'), library_root=str(library)))
        self.assertEqual(result[0], 200, result[1])
        return result[1]

    def test_mutations_require_token_and_same_origin(self):
        for route in ('/api/company/profile', '/api/usage/config', '/api/settings'):
            self.assertEqual(self.request(route, {}, token=False)[0], 403)
            self.assertEqual(self.request(route, {}, origin='https://outside.example')[0], 403)

    def test_uninitialized_instance_cannot_enable_or_run_tasks(self):
        for route, body in (
            ('/api/settings', {'enabled': True}),
            ('/api/tasks', {'title': '不可执行', 'instruction': '不可执行'}),
            ('/api/usage/config', {'daily_estimate_cap_cny': 10}),
            ('/api/meeting', {}), ('/api/local-model', {}), ('/api/knowledge-collect', {})):
            code, result = self.request(route, body)
            self.assertEqual(code, 400, (route, result))
        self.assertFalse(app.settings()['enabled'])
        with app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], 0)

    def test_initialization_is_separate_and_does_not_start_automation(self):
        self.initialize()
        self.assertEqual(app.SOURCE, self.root / 'ledger')
        self.assertEqual(json.loads((app.SOURCE / '工作台.json').read_text('utf-8'))['company_name'], '隔离验收虚构公司')
        cfg = app.settings()
        for key in app.company_profile.AUTOMATION_KEYS:
            self.assertFalse(cfg[key], key)
        self.assertEqual(self.request('/api/company/profile', dict(action='initialize',
            company_name='第二家公司', industry='行业', admin_name='人',
            source_root=str(self.root / 'other-ledger'), library_root=str(self.root / 'company-documents')))[0], 400)
        for field in ('company_profile', 'source_root', 'library_root'):
            self.assertEqual(self.request('/api/settings', {field: 'replacement'})[0], 400)

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI requires Windows')
    def test_invalid_combined_settings_do_not_partially_write_secret(self):
        self.initialize()
        code, result = self.request('/api/settings', {'deepseek_api_key': self.key, 'daily_limit': -1})
        self.assertEqual(code, 400, result)
        self.assertFalse(secret_store.path(app.DATA).exists())
        self.assertEqual(app.settings()['deepseek_api_key'], '')

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI requires Windows')
    def test_key_stays_out_of_database_state_and_export(self):
        self.initialize()
        self.assertEqual(self.request('/api/settings', {'deepseek_api_key': self.key})[0], 200)
        self.assertEqual(app.settings()['deepseek_api_key'], self.key)
        with app.connect() as c:
            self.assertEqual(json.loads(c.execute('SELECT value FROM settings WHERE key=?', ('deepseek_api_key',)).fetchone()[0]), '')
        code, state = self.request('/api/state')
        self.assertEqual(code, 200)
        self.assertTrue(state['settings']['deepseek_key_configured'])
        self.assertNotIn(self.key, json.dumps(state))
        self.assertNotIn(self.key.encode(), secret_store.path(app.DATA).read_bytes())
        # Inject an isolated legacy setting to verify export sanitization itself.
        with app.connect() as c:
            c.execute('UPDATE settings SET value=? WHERE key=?', (json.dumps(self.key), 'deepseek_api_key'))
        code, archive = self.request('/api/export')
        self.assertEqual(code, 200)
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertFalse(any('protected/' in name or 'credentials' in name for name in z.namelist()))
            self.assertNotIn(self.key.encode(), z.read('office.sqlite3'))
            dbcopy = self.root / 'backup-copy.sqlite3'
            dbcopy.write_bytes(z.read('office.sqlite3'))
            with closing(sqlite3.connect(dbcopy)) as c:
                self.assertIsNone(c.execute('SELECT value FROM settings WHERE key=?', ('deepseek_api_key',)).fetchone())
            self.assertFalse(json.loads(z.read('backup-manifest.json'))['credentials_included'])

    def test_usage_configuration_rejects_secret_and_partial_invalid_prices(self):
        self.initialize()
        self.assertEqual(self.request('/api/usage/config', {'deepseek_api_key': self.key})[0], 400)
        valid = dict(provider='deepseek', model='isolated-test', effective_date='2026-09-20',
                     input_per_million=1, cached_input_per_million=0.5, output_per_million=2)
        invalid = dict(valid, output_per_million=-1)
        self.assertEqual(self.request('/api/usage/config', {'daily_estimate_cap_cny': 20, 'prices': [valid, invalid]})[0], 400)
        with app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM usage_prices').fetchone()[0], 0)
            self.assertIsNone(app.usage_metering.config(c)['daily_estimate_cap_cny'])
        code, result = self.request('/api/usage/config', {'prices': [valid]})
        self.assertEqual(code, 200, result)
        self.assertEqual(result['price_versions_added'], 1)
        self.assertNotIn(self.key, json.dumps(result))

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI requires Windows')
    def test_scheduler_recognizes_encrypted_deepseek_only_credential(self):
        self.initialize()
        code, result = self.request('/api/settings', {'deepseek_api_key': self.key,
            'enabled': True, 'briefing_enabled': True, 'briefing_time': '00:00',
            'provider': 'deepseek', 'auto_fallback': False, 'local_fallback': False})
        self.assertEqual(code, 200, result)
        engine = app.Engine()
        engine.schedule()
        with app.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE source='每日晨报'").fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
