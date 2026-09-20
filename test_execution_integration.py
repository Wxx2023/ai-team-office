"""HTTP-to-worker acceptance workflow, isolated from live data and model calls."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch
from test_fixtures import IsolatedCompany
import server as app


class ExecutionIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = IsolatedCompany(app)
        cls.http = app.ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        app.PORT = cls.http.server_port
        cls.base = f'http://127.0.0.1:{app.PORT}'
        cls.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.fixture.close()

    def post(self, path, body, token=True, origin=None):
        headers = {'Content-Type': 'application/json'}
        if token: headers['X-Office-Token'] = app.TOKEN
        if origin: headers['Origin'] = origin
        request = urllib.request.Request(self.base + path, json.dumps(body).encode(), headers)
        try:
            with self.opener.open(request) as response: return response.status, json.load(response)
        except urllib.error.HTTPError as error: return error.code, json.load(error)

    def create(self):
        status, result = self.post('/api/operations', dict(title='内部执行验收测试', owner='project',
            instruction='准备核对清单', deliverable='核对清单及来源', acceptance='明确事实、缺口和下一步',
            priority='high'))
        self.assertEqual(status, 201, result)
        return result

    def execute(self, task_id):
        prompts = []
        engine = app.Engine()
        def model(task, prompt, schema):
            prompts.append(prompt)
            return dict(status='completed', summary='提交内部清单', report='事实：已登记；缺口：凭据待核；下一步：由负责人补充。',
                evidence=['隔离测试来源'], missing_inputs=[], proposed_actions=[], consultations=[], lessons=[])
        engine.run_model = model
        with app.connect() as c:
            c.execute("UPDATE tasks SET status='running',attempts=attempts+1 WHERE id=?", (task_id,))
            task = dict(c.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone())
        with patch.object(app, 'evidence', return_value='{}'):
            engine.execute(task)
        return prompts[0]

    def item(self, ident):
        with app.connect() as c:
            return next(x for x in app.operations.snapshot(c, app)['items'] if x['id'] == ident)

    def test_all_mutations_require_csrf(self):
        for path in ('/api/operations', '/api/operations/from-approval', '/api/operations/review', '/api/operations/update'):
            self.assertEqual(self.post(path, {}, token=False)[0], 403)
            self.assertEqual(self.post(path, {}, origin='https://outside.example')[0], 403)

    def test_create_worker_rework_accept_with_history(self):
        item = self.create()
        self.assertEqual(self.post('/api/operations/review', dict(id=item['id'], action='accept'))[0], 400)
        self.assertEqual(self.post('/api/operations/update', dict(id=item['id'], due_at='2026-09-22T09:00:00+08:00'))[0], 200)
        prompt = self.execute(item['task_id'])
        self.assertIn('执行中心当前交办安排', prompt)
        self.assertIn('2026-09-22T09:00:00+08:00', prompt)
        self.assertEqual(self.item(item['id'])['status'], 'awaiting_review')
        self.assertEqual(self.post('/api/operations/review', dict(id=item['id'], action='rework', note='补充分工', expected_result_hash=self.item(item['id'])['result_hash']))[0], 200)
        self.assertEqual(self.item(item['id'])['status'], 'queued')
        self.execute(item['task_id'])
        self.assertEqual(self.post('/api/operations/review', dict(id=item['id'], action='accept', expected_result_hash=self.item(item['id'])['result_hash']))[0], 200)
        final = self.item(item['id'])
        self.assertEqual(final['status'], 'accepted')
        self.assertEqual({r['action'] for r in final['reviews']}, {'rework', 'accept'})
        self.assertTrue((app.DATA / 'deliverables' / (item['task_id'] + '.md')).exists())

    def test_approved_external_is_never_queueable(self):
        with app.connect() as c:
            ident = app.uid()
            c.execute('INSERT INTO approvals VALUES(?,?,?,?,?,?,?,?)', (ident, None, 'payment', '付款', '外部付款', 'approved_pending_manual_execution', app.now(), app.now()))
        self.assertEqual(self.post('/api/operations/from-approval', dict(approval_id=ident))[0], 400)

    def test_all_non_hr_roles_get_current_business_updates_without_resumes(self):
        fixture = dict(source_updated_at='2026-09-20', confirmed_business_updates={'agency_policy': '外部口径已批准', 'project': '用户登记签约，凭据待核'},
            reference_collections=[dict(id='policy', approval_effectiveness_status='approved_user_reported')])
        with patch.object(app, 'source_data', return_value=fixture):
            for role in ('sales', 'agency', 'project', 'finance', 'media', 'product', 'research'):
                data = json.loads(app.evidence(role))
                self.assertEqual(data['当前已登记董事长口径']['business_updates'], fixture['confirmed_business_updates'])
                self.assertNotIn('candidates', data)
                self.assertNotIn('候选人简历正文', data)

    def test_disabled_queue_does_not_mark_generated_text_accepted(self):
        item = self.create()
        self.execute(item['task_id'])
        with app.connect() as c:
            app.set_setting(c, 'enabled', False)
            app.operations.sync(c, app)
        self.assertEqual(self.item(item['id'])['status'], 'awaiting_review')


if __name__ == '__main__': unittest.main()
