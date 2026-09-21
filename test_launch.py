"""Launcher identification with authenticated endpoints; no real server/models."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import launch


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='ai-office-launch-test-')
        self.data=Path(self.temp.name).resolve()/'company-data'
        self.health_status=200
        self.health={'service':'ai-office','instance_id':str(self.data)}
        self.session={'enabled':True,'user':None,'csrf':'public-csrf-fixture',
                      'instance_fingerprint':hashlib.sha256(str(self.data).encode('utf-8')).hexdigest()}
        self.requests=[]
        fixture=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                fixture.requests.append((self.path,self.headers.get('Cookie')))
                status=fixture.health_status if self.path=='/api/health' else 200
                value=fixture.health if self.path=='/api/health' else fixture.session
                body=json.dumps(value).encode('utf-8')
                self.send_response(status)
                if status in (301,302):self.send_header('Location','https://example.invalid/not-followed')
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        self.http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True)
        self.thread.start()
        self.patch=patch.multiple(launch,DATA=self.data,PORT=self.http.server_port,URL=f'http://127.0.0.1:{self.http.server_port}')
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.http.shutdown();self.http.server_close();self.thread.join(timeout=3)
        self.temp.cleanup()

    def test_normal_instance_identification_unchanged(self):
        self.assertTrue(launch.ready())
        self.health['instance_id']=str(self.data.parent/'other-company')
        self.assertFalse(launch.ready())
        self.assertTrue(all(path=='/api/health' for path,_ in self.requests))

    def test_account_mode_uses_public_fingerprint_without_credentials(self):
        self.health_status=401
        self.health={'error':'请登录此企业实例'}
        self.assertTrue(launch.ready())
        self.assertEqual([path for path,_ in self.requests],['/api/health','/api/access/session'])
        self.assertTrue(all(cookie is None for _,cookie in self.requests))
        self.assertFalse(self.data.exists())

    def test_wrong_or_legacy_identity_is_not_treated_as_ready(self):
        self.health_status=401
        for fingerprint in (None,'a'*64,123,''):
            with self.subTest(fingerprint=fingerprint):
                self.session['instance_fingerprint']=fingerprint
                self.assertFalse(launch.ready())
        self.session['instance_fingerprint']=hashlib.sha256(str(self.data).encode()).hexdigest()
        self.session['enabled']=False
        self.assertFalse(launch.ready())

    def test_other_errors_and_redirects_do_not_use_login_fallback(self):
        for status in (403,404,500,302):
            self.requests.clear()
            self.health_status=status
            self.assertFalse(launch.ready())
            self.assertEqual(len(self.requests),1)

    def test_already_running_account_instance_opens_browser_without_starting_duplicate(self):
        self.health_status=401
        with patch.object(launch.subprocess,'Popen') as spawn,patch.object(launch,'open_browser',return_value=True), \
             patch.object(launch.webbrowser,'open') as browser:
            launch.main()
        spawn.assert_not_called()
        browser.assert_called_once_with(launch.URL)

    def test_foreign_authenticated_instance_still_blocks_launch(self):
        self.health_status=401
        self.session['instance_fingerprint']='a'*64
        with patch.object(launch.subprocess,'Popen') as spawn,patch.object(launch.webbrowser,'open') as browser:
            with self.assertRaisesRegex(RuntimeError,'端口'):
                launch.main()
        spawn.assert_not_called();browser.assert_not_called()


class AuthenticatedApplicationLauncherTests(unittest.TestCase):
    def test_actual_handler_identifies_own_instance_while_health_stays_private(self):
        import server as app
        import office_access
        from test_fixtures import IsolatedCompany
        fixture=IsolatedCompany(app)
        http=None
        try:
            with app.connect() as c:
                office_access.configure(c,{'action':'create_user','username':'launch-fixture-admin',
                    'password':'fictional-launch-test-password-2026','role':'admin'},app.now)
                office_access.configure(c,{'action':'set_mode','enabled':True},app.now)
            http=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True)
            thread.start()
            base=f'http://127.0.0.1:{http.server_port}'
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with self.assertRaises(urllib.error.HTTPError) as error:
                opener.open(base+'/api/health',timeout=3)
            self.assertEqual(error.exception.code,401)
            with opener.open(base+'/api/access/session',timeout=3) as response:
                public=json.load(response)
            self.assertNotIn('instance_id',public)
            self.assertNotIn(str(app.DATA),json.dumps(public))
            self.assertIsNone(public['user'])
            with patch.multiple(launch,URL=base,PORT=http.server_port,DATA=app.DATA.resolve()):
                self.assertTrue(launch.ready())
                with patch.object(launch,'DATA',fixture.root/'foreign-data'):
                    self.assertFalse(launch.ready())
            with app.connect() as c:
                self.assertEqual(c.execute('SELECT count(*) FROM office_sessions').fetchone()[0],0)
        finally:
            if http:http.shutdown();http.server_close()
            fixture.close()


if __name__=='__main__':unittest.main()
