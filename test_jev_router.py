"""Isolated Jev routing, privacy boundaries, accounting and authority tests."""
import unittest
from unittest.mock import patch
import server as app
import jev_router as jev
import office_access
from test_fixtures import IsolatedCompany


class JevTests(unittest.TestCase):
    def setUp(self):
        self.fixture = IsolatedCompany(app)
        self.cfg = patch.object(app, 'settings', return_value={'typesafe_api_key': 'synthetic-key'})
        self.cfg.start()
        self.body = dict(instruction='请准备短视频选题。', public_input_confirmed=True)

    def tearDown(self):
        self.cfg.stop()
        self.fixture.close()

    def reply(self, payload, key):
        self.assertEqual(key, 'synthetic-key')
        self.assertEqual(payload['state'], self.body['instruction'])
        criteria = payload['questions']['owner']['criteria']
        return dict(model='jev-test', answers=dict(
            owner=dict(type='choice', choice='media', confidence=.95,
                       probabilities={k: 1.0 if k == 'media' else 0.0 for k in criteria}),
            urgency=dict(type='noul', noul=.2)), usage=dict(input_tokens=100, output_tokens=10))

    def test_recommendation_is_advisory_and_metered(self):
        with app.connect() as c:
            before = c.execute('SELECT count(*) FROM tasks').fetchone()[0]
        with patch.object(jev, 'request', side_effect=self.reply):
            result = jev.recommend(app, self.body)
        self.assertEqual(result['owner'], 'media')
        self.assertTrue(result['advisory_only'])
        self.assertFalse(result['review_required'])
        status = jev.status(app)
        self.assertEqual((status['today_calls'], status['input_tokens']), (1, 100))
        with app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], before)
        self.assertNotIn('typesafe_api_key', app.public_settings())

    def test_no_consent_no_key_and_local_only_do_not_call(self):
        with patch.object(jev, 'request') as call:
            with self.assertRaises(ValueError): jev.recommend(app, {'instruction': '测试'})
            for cfg in ({}, {'typesafe_api_key': 'synthetic-key', 'model_policy': {'local_only': True}}):
                with patch.object(app, 'settings', return_value=cfg), self.assertRaises(ValueError):
                    jev.recommend(app, self.body)
            call.assert_not_called()

    def test_failure_counts_and_daily_cap(self):
        with patch.object(jev, 'request', side_effect=ValueError('synthetic timeout')):
            with self.assertRaises(ValueError): jev.recommend(app, self.body)
        self.assertEqual(jev.status(app)['unknown_usage_calls'], 1)
        with app.connect() as c:
            for _ in range(29):
                c.execute('INSERT INTO jev_calls(created_at,status) VALUES(?,?)', (app.now(), 'failed'))
        with patch.object(jev, 'request') as call, self.assertRaises(ValueError):
            jev.recommend(app, self.body)
        call.assert_not_called()

    def test_invalid_response_never_becomes_owner(self):
        criteria = {'media': '内容', 'unsure': '澄清'}
        base = dict(model='test', answers=dict(owner=dict(type='choice', choice='media', confidence=.9,
                    probabilities={'media': .9, 'unsure': .1}), urgency=dict(type='noul', noul=.5)))
        for bad in ('administrator', None):
            base['answers']['owner']['choice'] = bad
            with self.assertRaises(ValueError): jev.validate(base, criteria)
        base['answers']['owner']['choice'] = 'media'
        base['answers']['owner']['confidence'] = float('nan')
        with self.assertRaises(ValueError): jev.validate(base, criteria)
        base['answers']['owner']['confidence'] = .3
        self.assertTrue(jev.validate(base, criteria)['review_required'])

    def test_administrator_only(self):
        for path in ('/api/jev/status', '/api/jev/recommend'):
            for role in ('viewer', 'operator'):
                self.assertFalse(office_access.authorize(role, 'POST', path))
            self.assertTrue(office_access.authorize('admin', 'POST', path))


if __name__ == '__main__': unittest.main()
