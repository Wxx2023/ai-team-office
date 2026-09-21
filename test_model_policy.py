"""All inference functions are mocked. Temporary SQLite only; no live business IO."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import model_policy as policy
import model_router as router
import usage_metering as meter
import delivery_quality as quality
import evaluate_offline
import test_usage_metering as fixtures


class PolicyTests(unittest.TestCase):
    def test_source_and_task_intersection_does_not_broaden(self):
        plan = policy.plan(['codex', 'deepseek', 'local'],
                           {'model_policy': {'allowed_providers': ['codex', 'local']},
                            'source_policies': [{'id': 'HR', 'local_only': True}]},
                           {'model_policy': {'allowed_providers': ['deepseek', 'local']}})
        self.assertEqual(plan['candidates'], ['local'])
        self.assertEqual(plan['policy']['source_ids'], ['HR'])

    def test_conflicting_sources_produce_empty_plan(self):
        p = policy.plan(['codex', 'deepseek', 'local'], {'source_policies': [
            {'allowed_providers': ['codex']}, {'local_only': True}]})
        self.assertEqual(p['candidates'], [])

    def test_invalid_policy_stops_instead_of_defaulting_open(self):
        for bad in ({'allowed_providers': 'local'}, {'local_only': 'true'}, {'allowed_providers': ['public-free']},
                    {'required_provider': 'unknown'}, {'complexity': 'invented'}):
            with self.assertRaises(policy.PolicyError):
                policy.resolve({'model_policy': bad})

    def test_complex_local_requires_opt_in_and_source_can_deny(self):
        task = {'model_policy': {'complexity': 'complex'}}
        self.assertEqual(policy.plan(['local'], task)['candidates'], [])
        task['model_policy']['allow_complex_local'] = True
        self.assertEqual(policy.plan(['local'], task)['candidates'], ['local'])
        task['source_policies'] = [{'allow_complex_local': False}]
        self.assertEqual(policy.plan(['local'], task)['candidates'], [])

    def test_long_input_clipping_explicit_and_full_context_blocks(self):
        p = policy.resolve()
        self.assertTrue(policy.assess('local', p, 19000)['limitations'])
        p = policy.resolve({'model_policy': {'require_full_context': True}})
        self.assertFalse(policy.assess('local', p, 19000)['allowed'])
        self.assertTrue(policy.assess('local', p, 18000)['allowed'])

    def test_fixed_offline_cases(self):
        report = evaluate_offline.run_cases()
        self.assertTrue(report['passed'], report)
        self.assertEqual(report['case_count'], 8)
        self.assertFalse(report['semantic_verified'])


class RoutingPolicyTests(unittest.TestCase):
    setUp = fixtures.MeteringTests.setUp
    tearDown = fixtures.MeteringTests.tearDown
    price = fixtures.MeteringTests.price
    finish = fixtures.MeteringTests.finish

    def test_local_source_never_sends_to_cloud_and_metadata_persists(self):
        cloud = Mock(side_effect=AssertionError('cloud forbidden'))
        task = dict(self.task, source_policies=[{'id': 'private-file', 'local_only': True}])
        with patch.object(router, 'local_run', return_value={'ok': True}) as local:
            wrapped = router.run_with_metadata(SimpleNamespace(run_deepseek=cloud), self.app, task, self.rd, 'x'*19000, {}, self.cfg)
        cloud.assert_not_called()
        local.assert_called_once()
        self.assertEqual(wrapped['routing']['actual_backend'], 'local')
        self.assertIn('中段资料未覆盖', ' '.join(wrapped['routing']['limitations']))
        self.assertFalse(wrapped['routing']['semantic_verified'])
        self.assertEqual(wrapped['result'], {'ok': True})

    def test_required_unavailable_backend_does_not_fallback(self):
        task = dict(self.task, model_policy={'required_provider': 'deepseek'})
        cloud = Mock(side_effect=RuntimeError('unavailable'))
        with patch.object(router, 'local_run') as local:
            with self.assertRaises(self.app.QuotaError):
                router.run(SimpleNamespace(run_deepseek=cloud), self.app, task, self.rd, 'x', {}, self.cfg)
        local.assert_not_called()
        self.assertEqual(router.routing_metadata(self.rd)['status'], 'unavailable')

    def test_policy_block_records_no_attempt_and_no_model_call(self):
        task = dict(self.task, model_policy={'local_only': True, 'require_full_context': True})
        with patch.object(router, 'local_run') as local:
            with self.assertRaises(router.PolicyError):
                router.run(SimpleNamespace(), self.app, task, self.rd, 'x'*19000, {}, self.cfg)
        local.assert_not_called()
        with self.app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM usage_attempts').fetchone()[0], 0)

    def test_unknown_cost_defaults_allow_but_strict_configuration_pauses_cloud(self):
        with self.app.connect() as c:
            self.assertIsNone(meter.budget_check(c, self.app, 'deepseek', 'test-model'))
            meter.save_config(c, self.app, {'unknown_cost_policy': 'pause_cloud'})
            self.assertIsNotNone(meter.budget_check(c, self.app, 'deepseek', 'test-model'))
            self.assertIsNone(meter.budget_check(c, self.app, 'local', router.LOCAL_MODEL))
            self.price(c)
            self.assertIsNone(meter.budget_check(c, self.app, 'deepseek', 'test-model'))
            self.finish(c, 100, {})
            self.assertIsNotNone(meter.budget_check(c, self.app, 'deepseek', 'test-model'))

    def test_retry_cost_task_summary_and_subscription_separated(self):
        with self.app.connect() as c:
            self.price(c)
            self.finish(c, 1, {'input_tokens': 1000000, 'cached_input_tokens': 0, 'output_tokens': 0}, 'failed')
            self.finish(c, 2, {'input_tokens': 100, 'output_tokens': 20}, provider='codex', model='synthetic')
            meter.save_config(c, self.app, {'codex_subscription_monthly_estimate_cny': 150,
                                          'task_estimate_cap_cny': 1})
            summary = meter.task_summary(c, 'task')
            self.assertEqual(summary['known_estimated_cost_cny'], 2)
            self.assertEqual((summary['cost_unknown'], summary['subscription_attempts']), (1, 1))
            self.assertFalse(summary['cost_complete'])
            self.assertFalse(summary['subscription_included_in_task_cost'])
            self.assertIsNotNone(meter.budget_check(c, self.app, 'deepseek', 'test-model', 'task'))
            snap = meter.snapshot(c, self.app)
            self.assertEqual(snap['subscription_estimate']['monthly_estimate_cny'], 150)
            self.assertEqual(snap['task_summaries'][0]['attempt_ids'], [1, 2])

    def test_codex_token_price_rejected_and_config_atomic(self):
        with self.app.connect() as c:
            with self.assertRaisesRegex(ValueError, '订阅'):
                self.price(c, provider='codex')
            with self.assertRaises(ValueError):
                meter.save_config(c, self.app, {'unknown_cost_policy': 'free'})
            self.assertEqual(meter.config(c)['unknown_cost_policy'], 'allow')


class QualityTests(unittest.TestCase):
    def test_empty_inputs_never_claim_verified(self):
        result = quality.evaluate({})
        self.assertEqual(result['status'], 'not_checked')
        self.assertFalse(result['semantic_verified'])
        self.assertFalse(result['automatic_acceptance'])

    def test_arithmetic_division_zero_invalid_and_decimal_exact(self):
        q = quality.evaluate({}, {'calculations': [
            {'operation': 'add', 'operands': ['0.1', '0.2'], 'expected': '0.3'},
            {'operation': 'divide', 'operands': [1, 0], 'expected': 1},
            {'operation': 'add', 'operands': ['NaN'], 'expected': 1}]})
        self.assertEqual([f['code'] for f in q['findings']], ['calculation_invalid', 'calculation_invalid'])

    def test_known_ids_and_coverage_do_not_prove_semantics(self):
        q = quality.evaluate({'evidence_ids': ['DOC-A'], 'acceptance_checks': [{'id': 'A1', 'status': 'passed'}]},
                             {'evidence_ids': ['DOC-A'], 'required_acceptance_ids': ['A1']})
        self.assertEqual(q['status'], 'checks_passed')
        self.assertFalse(q['semantic_verified'])
        self.assertFalse(q['automatic_acceptance'])
        self.assertEqual(q['coverage']['represented'], 1)


if __name__ == '__main__':
    unittest.main()
