"""Business governance regression checks, isolated synthetic company only."""
import json
import unittest
from unittest.mock import patch

import server as app
import office_governance as gov
import office_operations as operations
import model_policy
from test_fixtures import IsolatedCompany


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = IsolatedCompany(app)

    def tearDown(self):
        self.fixture.close()

    def proposal(self, c, *, title='材料验证计划', detail='整理有来源的内部测试资料。', role='product', kind='internal'):
        task_id = app.new_task(c, '合成来源任务', '仅用于隔离验证', role)
        action = dict(kind=kind, title=title, detail=detail)
        c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?", (json.dumps(dict(
            report='合成内部分析', proposed_actions=[action])), task_id))
        task = dict(c.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone())
        return gov.proposal(c, app, task, action), task_id

    def assignment(self, c, approval_id, **extra):
        row = c.execute('SELECT * FROM approvals WHERE id=?', (approval_id,)).fetchone()
        return dict(approval_id=approval_id, content_hash=gov.approval_hash(c, row), **extra)

    def test_exact_duplicate_reuses_proposal_and_different_body_stays_separate(self):
        with app.connect() as c:
            first, t1 = self.proposal(c)
            duplicate, t2 = self.proposal(c, role='sales')
            different, _ = self.proposal(c, detail='另一份需要核实的打样方案。')
            self.assertEqual(first, duplicate)
            self.assertNotEqual(first, different)
            self.assertEqual(c.execute('SELECT count(*) FROM approval_sources WHERE approval_id=?', (first,)).fetchone()[0], 2)
            snap = gov.decisions(c, app)
            self.assertEqual(snap['pending_items'], 2)
            self.assertEqual(len(snap['groups']), 1)
            self.assertTrue(snap['groups'][0]['has_differences'])
            self.assertEqual(len(snap['groups'][0]['items']), 2)
            separate, _ = self.proposal(c, title='其他客户验证计划')
            self.assertEqual(len(gov.decisions(c, app)['groups']), 2)
            with self.assertRaises(ValueError):
                gov.proposal(c, app, {'id': t1}, dict(kind='internal', title='长方案', detail='a' * 8001))

    def test_information_triage_is_not_mistaken_for_payment_authorization(self):
        cases = [
            ('补齐收款凭证', 'payment', 'information'), ('核验付款记录', 'payment', 'information'),
            ('客户合同归档', 'contract', 'information'), ('项目说明待补', 'internal', 'information'),
            ('核对成本与税额', 'quote', 'information'), ('批准支付5000元并归档凭证', 'payment', 'decision'),
            ('付款5000元', 'payment', 'decision'), ('补齐付款5000元的历史记录', 'payment', 'information'),
        ]
        for title, kind, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(gov.category(dict(title=title, detail='合成说明', kind=kind)), expected)
        self.assertEqual(gov.category(dict(title='补齐采购资料', detail='另请批准支付5000元。', kind='payment')), 'decision')

    def test_related_topics_preserve_each_kind_source_and_independent_action(self):
        with app.connect() as c:
            first, _ = self.proposal(c, title='甲方项目合同归档', kind='contract')
            second, _ = self.proposal(c, title='乙方客户签约材料核验', kind='internal')
            self.proposal(c, title='核对招聘岗位条件', kind='hiring')
            before = [tuple(r) for r in c.execute('SELECT * FROM approvals ORDER BY id')]
            snap = gov.decisions(c, app)
            self.assertEqual(snap['pending_items'], 3)
            self.assertEqual(len(snap['groups']), 3)
            contracts = next(g for g in snap['topic_groups'] if g['topic'] == 'contracts')
            self.assertEqual(contracts['count'], 2);self.assertEqual(contracts['group_count'], 2)
            self.assertEqual(set(contracts['kinds']), {'contract', 'internal'})
            items = [a for group in contracts['groups'] for a in group['items']]
            self.assertEqual({a['id'] for a in items}, {first, second})
            self.assertTrue(all(a['approval_hash'] and a['topic_reason'] for a in items))
            self.assertIn('不认定为重复', contracts['explanation'])
            self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM approvals ORDER BY id')], before)
            self.assertEqual(c.execute('SELECT count(*) FROM decision_notes').fetchone()[0], 0)

    def test_focus_deduplicates_topics_prefers_latest_current_and_never_promotes_stale(self):
        with app.connect() as c:
            current, _ = self.proposal(c, title='新版宣传发布权限', kind='external_message')
            older, _ = self.proposal(c, title='旧版推送权限确认', kind='external_message')
            stale, stale_task = self.proposal(c, title='最新外发方案待核', kind='external_message')
            c.execute("UPDATE tasks SET status='failed' WHERE id=?", (stale_task,))
            for ident, day in ((current, 21), (older, 20), (stale, 22)):
                c.execute('UPDATE approvals SET created_at=? WHERE id=?', ('2026-09-%02dT10:00:00+08:00' % day, ident))
            for title in ('批准招聘岗位条件', '研发实验安排', '确认代理政策', '确认资金预算', '确认报价成本', '合同签署方案'):
                self.proposal(c, title=title)
            snap = gov.decisions(c, app)
            self.assertEqual(len(snap['focus']), 5)
            self.assertEqual(len({g['topic'] for g in snap['focus']}), 5)
            publish = next(g for g in snap['topic_groups'] if g['topic'] == 'publishing')
            representative = next(g for g in snap['groups'] if g['id'] == publish['representative_group_id'])
            self.assertEqual(representative['representative_id'], current)
            stale_group = next(g for g in snap['groups'] if g['items'][0]['id'] == stale)
            self.assertFalse(stale_group['source_current']);self.assertFalse(stale_group['can_decide'])
            self.assertEqual(stale_group['source_label'], '来源待复核')
            self.assertIn('来源待复核', stale_group['next_step'])

    def test_all_stale_focus_points_to_source_review_and_does_not_change_hashes(self):
        with app.connect() as c:
            approval, task_id = self.proposal(c, title='测试验证方案')
            c.execute("UPDATE tasks SET status='failed' WHERE id=?", (task_id,))
            snap = gov.decisions(c, app);group = snap['groups'][0]
            self.assertEqual(snap['focus'][0]['id'], group['id'])
            self.assertFalse(group['can_decide']);self.assertEqual(group['source_label'], '来源待复核')
            self.assertEqual(group['content_hash'], gov._hash([[a['id'], a['approval_hash']] for a in group['items']]))
            self.assertEqual(group['id'], gov._hash(['internal', gov._title('测试验证方案')])[:20])
            self.assertEqual(c.execute('SELECT status FROM approvals WHERE id=?', (approval,)).fetchone()[0], 'pending')

    def test_generic_topic_rules_have_title_priority_and_literal_entity_hints(self):
        ident, label, reason = gov.topic(dict(title='核对招聘岗位条件', detail='还有发布权限、代理政策和报价等事项。', kind='internal'))
        self.assertEqual(ident, 'recruitment');self.assertEqual(label, '招聘条件');self.assertIn('标题', reason)
        self.assertEqual(gov.entity_hint('补齐甲地代理商资料'), '甲地代理商')
        self.assertEqual(gov.entity_hint('【测试客户乙】合同归档'), '测试客户乙')
        self.assertEqual(gov.entity_hint('核验付款记录'), '')
        self.assertEqual(gov.topic(dict(title='新增研发AI专员申请', detail='', kind='internal'))[0], 'staffing')

    def test_source_content_change_invalidates_triage_and_assignment_hash(self):
        with app.connect() as c:
            approval, task_id = self.proposal(c)
            group = gov.decisions(c, app)['groups'][0]
            command = dict(id=group['id'], content_hash=group['content_hash'], action='defer')
            old_assignment = self.assignment(c, approval)
            gov.decide(c, app, command)
            self.assertTrue(gov.decisions(c, app)['groups'][0]['deferred'])
            result = json.loads(c.execute('SELECT result FROM tasks WHERE id=?', (task_id,)).fetchone()[0])
            result['report'] = '来源正文已重写，仍然处于完成状态'
            c.execute('UPDATE tasks SET result=? WHERE id=?', (json.dumps(result), task_id))
            self.assertFalse(gov.decisions(c, app)['groups'][0]['deferred'])
            with self.assertRaises(ValueError):
                gov.decide(c, app, command)
            with self.assertRaises(ValueError):
                gov.approve_and_assign(c, app, old_assignment)
            self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 0)

    def test_approve_assign_rolls_back_creation_and_approval_on_policy_failure(self):
        with app.connect() as c:
            approval, _ = self.proposal(c)
            command = self.assignment(c, approval)
            before = c.execute('SELECT count(*) FROM tasks').fetchone()[0]
            with patch.object(gov, '_bind_assignment_policies', side_effect=ValueError('模拟来源限制失败')):
                with self.assertRaises(ValueError):
                    gov.approve_and_assign(c, app, command)
            self.assertEqual(c.execute('SELECT status FROM approvals WHERE id=?', (approval,)).fetchone()[0], 'pending')
            self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], before)
            self.assertFalse(c.execute("SELECT 1 FROM events WHERE kind='operation_created'").fetchone())

    def test_approve_assign_validates_current_source_and_preserves_model_restriction(self):
        with app.connect() as c:
            approval, origin = self.proposal(c)
            gov.save_task_policy(c, origin, {'local_only': True})
            assigned = gov.approve_and_assign(c, app, self.assignment(c, approval))
            task = dict(c.execute('SELECT * FROM tasks WHERE id=?', (assigned['task_id'],)).fetchone())
            own, sources = gov.task_policies(c, task, [])
            self.assertEqual(model_policy.resolve({'model_policy': own, 'source_policies': sources})['allowed_providers'], ['local'])
            again = gov.approve_and_assign(c, app, self.assignment(c, approval))
            self.assertFalse(again['created'])
            self.assertEqual(again['task_id'], assigned['task_id'])
            c.execute("UPDATE tasks SET result='{}' WHERE id=?", (origin,))
            with self.assertRaises(ValueError):
                gov.approve_and_assign(c, app, self.assignment(c, approval))

    def test_merged_hr_source_cannot_be_assigned_to_unrelated_department(self):
        with app.connect() as c:
            approval, _ = self.proposal(c, role='sales')
            merged, hr = self.proposal(c, role='hr')
            self.assertEqual(merged, approval)
            gov.save_task_policy(c, hr, {'allowed_providers': ['local']})
            with self.assertRaises(ValueError):
                gov.approve_and_assign(c, app, self.assignment(c, approval, owner='sales'))
            self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 0)
            c.execute("UPDATE approvals SET status='approved_pending_manual_execution' WHERE id=?", (approval,))
            result = gov.assign_approved(c, app, dict(approval_id=approval, owner='chief'))
            task = dict(c.execute('SELECT * FROM tasks WHERE id=?', (result['task_id'],)).fetchone())
            own, sources = gov.task_policies(c, task, [])
            self.assertEqual(model_policy.resolve({'model_policy': own, 'source_policies': sources})['allowed_providers'], ['local'])

    def test_chief_restatement_with_hr_source_cannot_launder_department_access(self):
        with app.connect() as c:
            approval, origin = self.proposal(c, role='chief', detail='合成敏感招聘信息，仅用于隔离验证。')
            gov._remember_source(c, origin, {'id': 'hr', 'local_only': True})
            before = c.execute('SELECT count(*) FROM tasks').fetchone()[0]
            with self.assertRaisesRegex(ValueError, '人事来源'):
                gov.approve_and_assign(c, app, self.assignment(c, approval, owner='sales'))
            self.assertEqual(c.execute('SELECT status FROM approvals WHERE id=?', (approval,)).fetchone()[0], 'pending')
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], before)
            self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 0)
            self.assertFalse(c.execute("SELECT 1 FROM events WHERE kind='operation_created'").fetchone())
            allowed = gov.approve_and_assign(c, app, self.assignment(c, approval, owner='hr'))
            self.assertTrue(allowed['created'])

    def test_hr_ancestor_descendant_and_retained_task_reference_block_cross_department(self):
        for relation in ('ancestor', 'descendant', 'retained_task_reference'):
            with self.subTest(relation=relation), app.connect() as c:
                approval, origin = self.proposal(c, role='chief', title='合成来源检查 ' + relation)
                hr = app.new_task(c, '合成人事来源', '不能转入跨部门任务', 'hr')
                if relation == 'ancestor':
                    c.execute('UPDATE tasks SET parent_id=? WHERE id=?', (hr, origin))
                elif relation == 'descendant':
                    c.execute('UPDATE tasks SET parent_id=? WHERE id=?', (origin, hr))
                else:
                    gov._remember_source(c, origin, {'id': 'task-policy:' + hr, 'local_only': True})
                before = c.execute('SELECT count(*) FROM tasks').fetchone()[0]
                with self.assertRaisesRegex(ValueError, '人事来源'):
                    gov.approve_and_assign(c, app, self.assignment(c, approval, owner='product'))
                self.assertEqual(c.execute('SELECT status FROM approvals WHERE id=?', (approval,)).fetchone()[0], 'pending')
                self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], before)
                self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 0)

    def test_hr_approved_assignment_reproposal_preserves_origin_boundary(self):
        with app.connect() as c:
            approval, _ = self.proposal(c, role='hr', title='合成人事内部方案')
            assigned = gov.approve_and_assign(c, app, self.assignment(c, approval, owner='chief'))
            chief_task = assigned['task_id']
            # Legacy operations may have no copied policy metadata. Their trusted
            # source_approval relationship still establishes HR provenance.
            c.execute('DELETE FROM task_source_policies WHERE task_id=?', (chief_task,))
            action = dict(kind='internal', title='合成幕僚长转述方案', detail='合成内容，不得通过转述绕过人事权限。')
            c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?", (
                json.dumps(dict(report='合成转述报告', proposed_actions=[action])), chief_task))
            task = dict(c.execute('SELECT * FROM tasks WHERE id=?', (chief_task,)).fetchone())
            reproposal = gov.proposal(c, app, task, action)
            before = c.execute('SELECT count(*) FROM tasks').fetchone()[0]
            with self.assertRaisesRegex(ValueError, '人事来源'):
                gov.approve_and_assign(c, app, self.assignment(c, reproposal, owner='sales'))
            self.assertEqual(c.execute('SELECT status FROM approvals WHERE id=?', (reproposal,)).fetchone()[0], 'pending')
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], before)
            self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 1)

    def test_non_hr_provenance_cycles_terminate_and_missing_origin_blocks_transfer(self):
        with app.connect() as c:
            approval, origin = self.proposal(c, role='chief', title='合成常规业务方案')
            child = app.new_task(c, '合成研发来源', '公开合成输入', 'product', parent=origin)
            c.execute('UPDATE tasks SET parent_id=? WHERE id=?', (child, origin))
            allowed = gov.approve_and_assign(c, app, self.assignment(c, approval, owner='sales'))
            self.assertTrue(allowed['created'])
            approval, origin = self.proposal(c, role='chief', title='合成缺失来源方案')
            gov._remember_source(c, origin, {'id': 'task-policy:missing-synthetic-task', 'local_only': True})
            with self.assertRaisesRegex(ValueError, '来源缺失'):
                gov.approve_and_assign(c, app, self.assignment(c, approval, owner='sales'))
            self.assertEqual(c.execute('SELECT status FROM approvals WHERE id=?', (approval,)).fetchone()[0], 'pending')

    def test_record_confirmation_versions_permissions_and_trusted_actor(self):
        with app.connect() as c:
            payload = dict(source='合成报告 r1', evidence='隔离测试依据', claim='合成参数', allowed_roles='product， chief,product')
            with self.assertRaises(ValueError):
                gov.save_record(c, app, dict(kind='product', title='灭火胶带', status='confirmed', payload={'claim': '没有来源'}))
            with self.assertRaises(ValueError):
                gov.save_record(c, app, dict(kind='product', title='灭火胶带', payload={'allowed_roles': 'unknown-role'}))
            with patch.object(app, 'current_actor', return_value='trusted-admin-id', create=True):
                first = gov.save_record(c, app, dict(kind='product', title='灭火胶带', status='confirmed', payload=payload, actor='spoofed-body'))
            self.assertEqual(gov.context(c, 'sales', '灭火胶带'), [])
            self.assertEqual(gov.context(c, 'product', '灭火胶带')[0]['version'], 1)
            self.assertEqual(gov.records(c)[0]['payload']['allowed_roles'], 'product,chief')
            self.assertEqual(c.execute('SELECT actor FROM business_record_versions').fetchone()[0], 'trusted-admin-id')
            for version in (0, True, '1'):
                with self.assertRaises(ValueError):
                    gov.save_record(c, app, dict(id=first['id'], expected_version=version, kind='product', title='灭火胶带', payload=payload))
            second = gov.save_record(c, app, dict(id=first['id'], expected_version=1, kind='product', title='灭火胶带', status='retired', payload=payload))
            self.assertEqual(second['version'], 2)
            self.assertEqual(gov.context(c, 'product', '灭火胶带'), [])
            self.assertEqual(len(gov.records(c)[0]['history']), 2)

    def test_business_reserve_and_priority_block_background_monopoly(self):
        with app.connect() as c:
            learning = app.new_task(c, '学习', '合成任务', 'research', 'study', source='每日自主学习')
            meeting = app.new_task(c, '开会', '合成任务', 'product', 'meeting_report', source='每日AI例会')
            business = app.new_task(c, '客户准备', '合成任务', 'sales')
            cfg = dict(daily_limit=3, business_reserved_calls=1)
            # Two background starts exhaust its share but not the reserved slot.
            app.event(c, learning, 'research', 'started', '合成学习启动')
            app.event(c, meeting, 'product', 'started', '合成例会启动')
            self.assertEqual(gov.select_next(c, app, cfg)['id'], business)
            c.execute("UPDATE tasks SET status='completed' WHERE id=?", (business,))
            self.assertIsNone(gov.select_next(c, app, cfg))
            c.execute("UPDATE tasks SET status='queued' WHERE id=?", (business,))
            app.event(c, business, 'sales', 'started', '合成业务启动')
            self.assertIsNone(gov.select_next(c, app, cfg))

    def test_zero_daily_limit_allows_business_and_background_after_usage(self):
        with app.connect() as c:
            meeting = app.new_task(c, '测试不限次数', '合成任务', 'product', 'meeting_report', source='每日AI例会')
            for _ in range(65):app.event(c, meeting, 'product', 'started', '合成调用')
            self.assertEqual(gov.select_next(c, app, dict(daily_limit=0))['id'], meeting)

    def test_normal_business_precedes_high_priority_background_and_lanes_are_fair(self):
        with app.connect() as c:
            item = operations.create(c, app, dict(title='合成学习高优先', owner='research', instruction='合成',
                deliverable='合成', acceptance='合成', priority='high'))
            c.execute("UPDATE tasks SET kind='study' WHERE id=?", (item['task_id'],))
            business = app.new_task(c, '普通业务', '合成', 'sales')
            self.assertEqual(gov.select_next(c, app, dict(daily_limit=30))['id'], business)
            c.execute("UPDATE tasks SET status='completed' WHERE id=?", (business,))
            c.execute("UPDATE operation_items SET priority='normal' WHERE id=?", (item['id'],))
            meeting = app.new_task(c, '会议', '合成', 'product', 'meeting_report', source='每日AI例会')
            app.event(c, item['task_id'], 'research', 'started', '合成学习启动')
            self.assertEqual(gov.select_next(c, app, dict(daily_limit=30))['id'], meeting)

    def test_task_policy_ancestry_summary_and_cycle_keep_restrictions(self):
        with app.connect() as c:
            parent = app.new_task(c, '汇总', '合成', 'chief')
            child = app.new_task(c, '研究', '合成', 'product', parent=parent)
            gov.save_task_policy(c, child, {'local_only': True})
            summary = dict(c.execute('SELECT * FROM tasks WHERE id=?', (parent,)).fetchone())
            own, sources = gov.task_policies(c, summary, [])
            self.assertEqual(model_policy.resolve({'model_policy': own, 'source_policies': sources})['allowed_providers'], ['local'])
            grandchild = app.new_task(c, '子研究', '合成', 'research', parent=child)
            gov.save_task_policy(c, grandchild, {'allowed_providers': ['codex', 'deepseek', 'local']})
            row = dict(c.execute('SELECT * FROM tasks WHERE id=?', (grandchild,)).fetchone())
            own, sources = gov.task_policies(c, row, [])
            self.assertEqual(model_policy.resolve({'model_policy': own, 'source_policies': sources})['allowed_providers'], ['local'])
            c.execute('UPDATE tasks SET parent_id=? WHERE id=?', (grandchild, parent))
            own, sources = gov.task_policies(c, summary, [])
            self.assertEqual(model_policy.resolve({'model_policy': own, 'source_policies': sources})['allowed_providers'], ['local'])


if __name__ == '__main__':
    unittest.main()
