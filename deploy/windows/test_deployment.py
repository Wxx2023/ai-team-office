"""Synthetic deployment checks. Caddy integration is opt-in via CADDY_EXE."""
from contextlib import closing
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('prepare_instance', HERE / 'prepare_instance.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ai-office-deploy-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'instance'
        self.config = deploy.prepare(self.root, 'api.example.com', 8878)
        self.marker = self.root / deploy.MARKER

    def fixture(self):
        with closing(sqlite3.connect(self.root / 'data' / 'office.sqlite3')) as c:
            c.executescript('CREATE TABLE settings(key TEXT,value TEXT); CREATE TABLE office_access_config(id INTEGER,enabled INTEGER); CREATE TABLE office_users(role TEXT,active INTEGER);')
            profile = {'status': 'ready', 'profile_id': 'a' * 32}
            c.executemany('INSERT INTO settings VALUES(?,?)', [('company_profile', json.dumps(profile)),
                ('wechat_app_id', json.dumps('wx0123456789abcdef')), ('mobile_api_base', json.dumps('https://api.example.com'))])
            c.execute('INSERT INTO office_access_config VALUES(1,1)')
            c.execute("INSERT INTO office_users VALUES('admin',1)")
            c.commit()

    def test_prepare_is_clean_and_never_reuses(self):
        self.assertEqual(list((self.root / 'data').iterdir()), [])
        self.assertEqual(deploy.load_config(self.marker), self.config)
        with self.assertRaises(ValueError):
            deploy.prepare(self.root, 'api.example.com', 8878)

    def test_source_and_default_port_refused(self):
        for root in (deploy.SOURCE, deploy.SOURCE / 'cloud', deploy.SOURCE.parent):
            with self.subTest(root=str(root)), self.assertRaises(ValueError):
                deploy.safe_root(root)
        for port in (8765, 443, 65536, '8878', True):
            with self.subTest(port=port), self.assertRaises(ValueError):
                deploy.validate_config(dict(self.config, port=port))

    def test_injection_and_traversal_refused(self):
        for domain in ('https://api.example.com', 'api.example.com:443', 'api.example.com\nrespond OK', '*', 'localhost'):
            with self.subTest(domain=domain), self.assertRaises(ValueError):
                deploy.domain_name(domain)
        with self.assertRaises(ValueError):
            deploy.safe_root(self.root / '..' / 'other')
        with self.assertRaises(ValueError):
            deploy.validate_config(dict(self.config, unexpected='secret'))

    def test_symlink_refused(self):
        link = Path(self.temp.name) / 'linked'
        try:
            link.symlink_to(self.root, target_is_directory=True)
        except OSError:
            if os.name != 'nt':
                raise
            env = dict(os.environ, AI_OFFICE_TEST_LINK=str(link), AI_OFFICE_TEST_TARGET=str(self.root))
            created = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                '$ErrorActionPreference="Stop"; New-Item -ItemType Junction -Path $env:AI_OFFICE_TEST_LINK -Target $env:AI_OFFICE_TEST_TARGET | Out-Null'], env=env, capture_output=True)
            self.assertEqual(created.returncode, 0, 'Unable to create isolated test junction')
        with self.assertRaises(ValueError):
            deploy.safe_root(link)
        # Remove only the link entry, never recursively remove its target.
        if link.is_symlink():
            link.unlink()
        else:
            link.rmdir()

    def test_no_application_proxy_wildcard_or_pair(self):
        rendered = deploy.caddyfile(self.config)
        self.assertNotIn('auth/pair', rendered)
        self.assertNotIn('/api/mobile/v1/*', rendered)
        self.assertIn('admin off', rendered)
        self.assertIn('network_proxy none', rendered)
        self.assertIn('max_size 50000', rendered)
        self.assertIn('respond "Not found" 404', rendered)
        module_spec = importlib.util.spec_from_file_location('mobile_contract', deploy.SOURCE / 'office_mobile.py')
        mobile = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(mobile)
        self.assertEqual(set(deploy.READS), mobile.READS)
        self.assertEqual(set(deploy.WRITES), mobile.WRITES | {'auth/wechat'})

    def test_profile_binding_and_account_mode(self):
        self.fixture()
        bound = deploy.bind_profile(self.marker)
        self.assertEqual(bound['company_profile_id'], 'a' * 32)
        with self.assertRaises(ValueError):
            deploy.bind_profile(self.marker)
        with closing(sqlite3.connect(self.root / 'data' / 'office.sqlite3')) as c:
            c.execute('UPDATE office_access_config SET enabled=0')
            c.commit()
        with self.assertRaises(ValueError):
            deploy.inspect_database(bound)

    def test_missing_database_and_foreign_domain_refused(self):
        with self.assertRaises(ValueError):
            deploy.inspect_database(self.config)
        self.fixture()
        with self.assertRaises(ValueError):
            deploy.inspect_database(dict(self.config, domain='other.example.com'))

    def test_marker_cannot_point_elsewhere(self):
        copied = Path(self.temp.name) / 'config.json'
        copied.write_text(self.marker.read_text(encoding='utf-8'), encoding='utf-8')
        with self.assertRaises(ValueError):
            deploy.load_config(copied)


@unittest.skipUnless(os.environ.get('CADDY_EXE'), 'Set CADDY_EXE to a verified official binary for loopback proxy tests')
class CaddyBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='ai-office-caddy-test-')
        cls.root = Path(cls.temp.name) / 'instance'
        cls.seen = []
        class SyntheticBackend(BaseHTTPRequestHandler):
            def do_GET(self):
                cls.seen.append((self.command, self.path, dict(self.headers)))
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                try:
                    self.wfile.write(b'{"fixture":true}')
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    # The body-limit negative test intentionally closes upstream.
                    pass
            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length', '0')))
                self.do_GET()
            def log_message(self, *args):
                pass
        cls.backend = ThreadingHTTPServer(('127.0.0.1', 0), SyntheticBackend)
        threading.Thread(target=cls.backend.serve_forever, daemon=True).start()
        with closing(socket.socket()) as s:
            s.bind(('127.0.0.1', 0))
            cls.port = s.getsockname()[1]
        config = deploy.prepare(cls.root, 'api.example.com', cls.backend.server_port)
        cls.file = cls.root / 'Caddyfile'
        cls.binary = os.environ['CADDY_EXE']
        production = subprocess.run([cls.binary, 'validate', '--config', str(cls.file), '--adapter', 'caddyfile'], capture_output=True, text=True, timeout=20)
        if production.returncode:
            raise AssertionError('Official Caddy rejected production config: ' + production.stderr)
        # Run exact handler rules, but only on ephemeral loopback HTTP, no ACME.
        text = deploy.caddyfile(config).replace('    admin off', '    admin off\n    auto_https off')
        text = text.replace('\napi.example.com {', '\nhttp://127.0.0.1:' + str(cls.port) + ' {')
        cls.file.write_text(text, encoding='utf-8')
        cls.process = subprocess.Popen([cls.binary, 'run', '--config', str(cls.file), '--adapter', 'caddyfile'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(('127.0.0.1', cls.port), timeout=.2):
                    break
            except OSError:
                time.sleep(.05)
        else:
            cls.tearDownClass()
            raise AssertionError('Isolated Caddy did not start')

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, 'process'):
            cls.process.terminate()
            cls.process.wait(timeout=10)
        cls.backend.shutdown()
        cls.backend.server_close()
        cls.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            response.read()
            return response.status
        finally:
            connection.close()

    def test_exact_allowed_methods_paths(self):
        for name in deploy.READS:
            with self.subTest(name=name):
                self.assertEqual(self.request('GET', '/api/mobile/v1/' + name), 200)
        for name in deploy.WRITES:
            with self.subTest(name=name):
                self.assertEqual(self.request('POST', '/api/mobile/v1/' + name, b'{}'), 200)

    def test_forbidden_routes_never_reach_backend(self):
        paths = ('/', '/api/state', '/api/export', '/api/mobile/devices', '/api/mobile/invites',
                 '/office3d.html', '/data/office.sqlite3', '/api/mobile/v1/auth/pair',
                 '/api/mobile/v1/session/', '/api/mobile/v1/unknown', '/api/mobile/v1/%2e%2e/state')
        before = len(self.seen)
        for path in paths:
            for method in ('GET', 'POST'):
                with self.subTest(path=path, method=method):
                    self.assertEqual(self.request(method, path, b'{}' if method == 'POST' else None), 404)
        for method, path in (('HEAD', '/api/mobile/v1/session'), ('OPTIONS', '/api/mobile/v1/session'),
                             ('POST', '/api/mobile/v1/overview'), ('GET', '/api/mobile/v1/tasks')):
            self.assertEqual(self.request(method, path), 404)
        self.assertEqual(len(self.seen), before)

    def test_admin_and_forwarding_headers_stripped(self):
        headers = {'Cookie': 'fictional', 'X-Office-Token': 'fictional', 'Authorization': 'Bearer fictional',
                   'Forwarded': 'for=127.0.0.1', 'X-Forwarded-For': '127.0.0.1',
                   'X-Forwarded-Host': 'localhost', 'X-Forwarded-Arbitrary': 'fake'}
        self.assertEqual(self.request('GET', '/api/mobile/v1/session', headers=headers), 200)
        received = {k.lower(): v for k, v in self.seen[-1][2].items()}
        self.assertEqual(received['host'], '127.0.0.1:' + str(self.backend.server_port))
        self.assertEqual(received.get('authorization'), 'Bearer fictional')
        for header in ('cookie', 'x-office-token', 'forwarded', 'x-forwarded-for', 'x-forwarded-host', 'x-forwarded-arbitrary'):
            self.assertNotIn(header, received)

    def test_oversized_body_is_rejected(self):
        self.assertEqual(self.request('POST', '/api/mobile/v1/tasks', b'x' * 50001), 413)


if __name__ == '__main__':
    unittest.main()
