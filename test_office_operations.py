import json
import tempfile
import unittest
from pathlib import Path

import server as app
import office_operations as operations


class OperationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = app.DATA, app.DB, app.ROLES, app.ROLEMAP
        app.DATA = Path(self.temp.name)
        app.DB = app.DATA / 'office.sqlite3'
        app.init()
        with app.connect() as c:
            operations.init(c)

    def tearDown(self):
        app.DATA, app.DB, app.ROLES, app.ROLEMAP = self.old
        self.temp.cleanup()

    def create(self, c, **extra):
        payload = dict(title='灭火胶带验证计划', owner='product', instruction='根据资料提出内部验证计划。',
                       deliverable='带来源和资料缺口的验证计划', acceptance='每项验证写明依据、责任和所需资料。')
        payload.update(extra)
        return operations.create(c, app, payload)

    def output(self, c, task_id, status='completed', report='计划正文：来源有缺口，不作产品承诺。'):
        c.execute('UPDATE tasks SET status=?,result=?,updated_at=? WHERE id=?',
                  (status, json.dumps(dict(report=report, summary='内部计划', evidence=[])), app.now(), task_id))

    def review(self, c, app, payload):
        current = next(row for row in operations.snapshot(c, app)['items'] if row['id'] == payload['id'])
        return operations.review(c, app, dict(payload, expected_result_hash=current['result_hash']))

    def approval(self, c, kind='internal', status='approved_pending_manual_execution', role='product'):
        task_id = app.new_task(c, '来源任务', '内部分析', role)
        ident = app.uid()
        c.execute('INSERT INTO approvals VALUES(?,?,?,?,?,?,?,?)',
                  (ident, task_id, kind, '验证计划', '整理测试资料，提交内部验证步骤。', status, app.now(), app.now()))
        c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?", (json.dumps(dict(
            report='内部验证方案', proposed_actions=[dict(kind=kind, title='验证计划', detail='整理测试资料，提交内部验证步骤。')])), task_id))
        return ident

    def test_completion_is_not_acceptance_and_accept_is_idempotent(self):
        with app.connect() as c:
            item = self.create(c)
            self.output(c, item['task_id'])
            operations.sync(c, app)
            snap = operations.snapshot(c, app)
            self.assertEqual(snap['counts']['awaiting_review'], 1)
            self.assertEqual(snap['counts']['accepted'], 0)
            for _ in range(2):
                self.review(c, app, dict(id=item['id'], action='accept', note='内容完整，确认本版'))
            self.assertEqual(c.execute('SELECT count(*) FROM operation_reviews').fetchone()[0], 1)
            self.assertEqual(operations.snapshot(c, app)['counts']['accepted'], 1)

    def test_approval_conversion_is_idempotent_and_keeps_source(self):
        with app.connect() as c:
            approval_id = self.approval(c)
            first = operations.from_approval(c, app, dict(approval_id=approval_id))
            second = operations.from_approval(c, app, dict(approval_id=approval_id))
            self.assertTrue(first['created'])
            self.assertFalse(second['created'])
            self.assertEqual(first['task_id'], second['task_id'])
            self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT source_approval FROM operation_items').fetchone()[0], approval_id)
            self.assertEqual(operations.snapshot(c, app)['approved_internal'], [])

    def test_external_and_unapproved_schemes_are_rejected(self):
        with app.connect() as c:
            for kind in ('external_message', 'quote', 'contract', 'hiring', 'payment', 'ai_staffing'):
                with self.assertRaises(ValueError):
                    operations.from_approval(c, app, dict(approval_id=self.approval(c, kind=kind)))
            with self.assertRaises(ValueError):
                operations.from_approval(c, app, dict(approval_id=self.approval(c, status='pending')))
            self.assertEqual(c.execute('SELECT count(*) FROM operation_items').fetchone()[0], 0)

    def test_rework_preserves_result_and_same_task_then_requires_new_acceptance(self):
        with app.connect() as c:
            item = self.create(c)
            self.output(c, item['task_id'])
            self.review(c, app, dict(id=item['id'], action='accept'))
            result = self.review(c, app, dict(id=item['id'], action='rework', note='补上验证依据与样本边界'))
            self.assertEqual(result['task_id'], item['task_id'])
            task = c.execute('SELECT * FROM tasks WHERE id=?', (item['task_id'],)).fetchone()
            self.assertEqual(task['status'], 'queued')
            self.assertIsNone(task['result'])
            self.assertIn('补上验证依据', task['instruction'])
            archived = c.execute("SELECT result FROM operation_reviews WHERE action='rework'").fetchone()[0]
            self.assertIn('report', json.loads(archived))
            self.output(c, item['task_id'], report='补充后的计划')
            operations.sync(c, app)
            self.assertEqual(operations.snapshot(c, app)['items'][0]['status'], 'awaiting_review')
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], 1)

    def test_failed_cancelled_waiting_can_rework_but_not_accept(self):
        with app.connect() as c:
            for status in ('failed', 'cancelled', 'waiting_input'):
                item = self.create(c)
                self.output(c, item['task_id'], status=status)
                operations.sync(c, app)
                with self.assertRaises(ValueError):
                    self.review(c, app, dict(id=item['id'], action='accept'))
                with self.assertRaises(ValueError):
                    self.review(c, app, dict(id=item['id'], action='rework', note=' '))
                self.assertEqual(self.review(c, app, dict(id=item['id'], action='rework', note='补充资料后继续'))['status'], 'queued')

    def test_running_not_reassigned_and_metadata_update_does_not_restart(self):
        with app.connect() as c:
            item = self.create(c)
            c.execute("UPDATE tasks SET status='running' WHERE id=?", (item['task_id'],))
            with self.assertRaises(ValueError):
                self.review(c, app, dict(id=item['id'], action='rework', note='现在重做'))
            with self.assertRaises(ValueError):
                operations.update(c, app, dict(id=item['id'], owner='sales'))
            operations.update(c, app, dict(id=item['id'], priority='high', due_at='2026-10-01'))
            self.assertEqual(c.execute('SELECT status FROM tasks').fetchone()[0], 'running')
            self.assertEqual(operations.snapshot(c, app)['items'][0]['due_at'], '2026-10-01T23:59:59+08:00')

    def test_changed_accepted_output_invalidates_current_acceptance(self):
        with app.connect() as c:
            item = self.create(c)
            self.output(c, item['task_id'])
            self.review(c, app, dict(id=item['id'], action='accept'))
            self.output(c, item['task_id'], report='完全不同的成果')
            operations.sync(c, app)
            row = operations.snapshot(c, app)['items'][0]
            self.assertEqual(row['status'], 'awaiting_review')
            self.assertEqual(len(row['reviews']), 1)
            self.assertIn('重新验收', row['review_note'])

    def test_actual_metrics_and_no_fabricated_source_count(self):
        with app.connect() as c:
            item = self.create(c)
            self.output(c, item['task_id'])
            fake = self.create(c, title='未交付任务')
            c.execute('INSERT INTO knowledge_reads VALUES(?,?,?,?,?)', (item['task_id'], 'source-a', 'product', 'digest', app.now()))
            c.execute('INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?)', ('lesson1', item['task_id'], 'product', '方法', '限定场景', 'pending', app.now(), app.now()))
            entry = next(row for row in operations.snapshot(c, app)['employees'] if row['id'] == 'product')
            self.assertEqual(entry['total_tasks'], 2)
            self.assertEqual(entry['delivered'], 1)
            self.assertEqual(entry['accepted'], 0)
            self.assertEqual(entry['sourced_tasks'], 1)
            self.assertEqual(entry['pending_lessons'], 1)
            self.assertEqual(entry['active_tasks'], 1)

    def test_hr_source_not_forwarded_to_sales(self):
        with app.connect() as c:
            approval_id = self.approval(c, role='hr')
            with self.assertRaises(ValueError):
                operations.from_approval(c, app, dict(approval_id=approval_id, owner='sales'))
            result = operations.from_approval(c, app, dict(approval_id=approval_id, owner='chief'))
            self.assertTrue(result['created'])

    def test_blank_report_not_accepted(self):
        with app.connect() as c:
            item = self.create(c)
            self.output(c, item['task_id'], report=' ')
            with self.assertRaises(ValueError):
                self.review(c, app, dict(id=item['id'], action='accept'))
            self.assertEqual(operations.snapshot(c, app)['items'][0]['status'], 'waiting_input')

    def test_obsolete_or_cancelled_source_approval_not_executed(self):
        with app.connect() as c:
            approval_id = self.approval(c)
            c.execute("UPDATE tasks SET status='cancelled' WHERE id=(SELECT task_id FROM approvals WHERE id=?)", (approval_id,))
            with self.assertRaises(ValueError):
                operations.from_approval(c, app, dict(approval_id=approval_id))
            c.execute("UPDATE tasks SET status='completed',result=? WHERE id=(SELECT task_id FROM approvals WHERE id=?)",
                      (json.dumps(dict(report='新稿', proposed_actions=[])), approval_id))
            with self.assertRaises(ValueError):
                operations.from_approval(c, app, dict(approval_id=approval_id))
            snap = operations.snapshot(c, app)
            self.assertEqual(len(snap['approved_internal']), 0)
            self.assertEqual(len(snap['blocked_internal']), 1)

    def test_retry_event_invalidates_old_approval_even_if_same_words_return(self):
        with app.connect() as c:
            approval_id = self.approval(c)
            task_id = c.execute('SELECT task_id FROM approvals WHERE id=?', (approval_id,)).fetchone()[0]
            app.event(c, task_id, 'product', 'retry', '董事长补充资料并重试')
            with self.assertRaises(ValueError):
                operations.from_approval(c, app, dict(approval_id=approval_id))

    def test_review_requires_exact_current_result_version(self):
        with app.connect() as c:
            item = self.create(c)
            self.output(c, item['task_id'])
            original = operations.snapshot(c, app)['items'][0]['result_hash']
            with self.assertRaises(ValueError):
                operations.review(c, app, dict(id=item['id'], action='accept'))
            self.output(c, item['task_id'], report='用户尚未查看的新成果')
            for action in ('accept', 'rework'):
                with self.assertRaises(ValueError):
                    operations.review(c, app, dict(id=item['id'], action=action,
                                      note='改进', expected_result_hash=original))
            self.assertEqual(c.execute('SELECT count(*) FROM operation_reviews').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
