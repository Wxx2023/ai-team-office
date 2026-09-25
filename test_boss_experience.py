"""Executive triage invariants on isolated, fictional company data."""
import json
import unittest
from unittest.mock import patch
import server as app
from test_fixtures import IsolatedCompany


class BossExperienceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = IsolatedCompany(app)

    def tearDown(self):
        self.fixture.close()

    def action(self,c,kind='internal',task_kind='work',source='董事长',detail='整理内部技术资料。'):
        tid=app.new_task(c,'来源','内部资料','product',task_kind,source=source)
        a=dict(kind=kind,title='技术方案',detail=detail)
        c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?",(json.dumps(dict(report='交付',proposed_actions=[a])),tid))
        t=dict(c.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone())
        return app.governance.proposal(c,app,t,a)

    def test_learning_is_separate_but_real_business_origin_wins(self):
        with app.connect() as c:
            a=self.action(c,task_kind='study',source='公司自主学习')
            self.assertTrue(app.governance.decisions(c,app)['groups'][0]['learning_only'])
            b=self.action(c)
            self.assertEqual(a,b)
            self.assertFalse(app.governance.decisions(c,app)['groups'][0]['learning_only'])

    def test_external_action_never_hidden_in_learning(self):
        with app.connect() as c:
            self.action(c,kind='payment',task_kind='study',source='公司自主学习')
            self.assertFalse(app.governance.decisions(c,app)['groups'][0]['learning_only'])

    def test_snooze_expires_without_changing_approval(self):
        with app.connect() as c,patch.object(app,'now',return_value='2026-09-25T10:00:00+08:00'):
            a=self.action(c)
            g=app.governance.decisions(c,app)['groups'][0]
            app.governance.decide(c,app,dict(id=g['id'],content_hash=g['content_hash'],action='defer',resume_at='2026-09-26T09:00:00+08:00'))
            self.assertTrue(app.governance.decisions(c,app)['groups'][0]['deferred'])
            with patch.object(app,'now',return_value='2026-09-26T09:00:01+08:00'):
                self.assertFalse(app.governance.decisions(c,app)['groups'][0]['deferred'])
            self.assertEqual(c.execute('SELECT status FROM approvals WHERE id=?',(a,)).fetchone()[0],'pending')

    def test_snooze_invalid_dates_and_changed_hash_rejected(self):
        with app.connect() as c,patch.object(app,'now',return_value='2026-09-25T10:00:00+08:00'):
            self.action(c);g=app.governance.decisions(c,app)['groups'][0]
            for date in ['tomorrow','2026-09-26T09:00:00','2025-01-01T00:00:00+08:00','2030-01-01T00:00:00+08:00']:
                with self.assertRaises(ValueError):app.governance.decide(c,app,dict(id=g['id'],content_hash=g['content_hash'],action='defer',resume_at=date))
            with self.assertRaises(ValueError):app.governance.decide(c,app,dict(id=g['id'],content_hash='stale',action='defer'))

    def test_only_formatting_duplicates_are_combined(self):
        with app.connect() as c:
            a=self.action(c,detail='项目A v1 设备 15万元')
            b=self.action(c,detail='项目A  v1\n设备 15万元')
            self.assertEqual(a,b)
            for text in ['项目B v1 设备 15万元','项目A v2 设备 15万元','项目A v1 设备 100万元']:
                self.assertNotEqual(a,self.action(c,detail=text))

    def test_enterprise_secondary_name_and_roots_preserved(self):
        with app.connect() as c:
            before=app.company_profile.public(c,app)
            app.company_profile.configure(c,app,dict(action='metadata',company_name='测试企业',company_secondary_name='测试集团',industry='合成测试',admin_name='管理员'))
            after=app.company_profile.public(c,app)
            self.assertEqual(after['company_secondary_name'],'测试集团')
            self.assertEqual(after['source_root'],before['source_root'])
            self.assertEqual(after['profile_id'],before['profile_id'])

if __name__=='__main__':unittest.main()
