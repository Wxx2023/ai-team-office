"""Incremental meeting scheduling on fictional data only; no model calls."""
import json
import unittest
from unittest.mock import patch
from test_fixtures import IsolatedCompany
import office_org as org
import server as app


class MeetingAgendaTests(unittest.TestCase):
    def setUp(self):
        self.fixture = IsolatedCompany(app)
        with app.connect() as c:
            app.set_setting(c, 'meeting_enabled', False)

    def tearDown(self):
        self.fixture.close()

    def result(self):
        return json.dumps({'status': 'completed', 'summary': 'Synthetic', 'report': 'Synthetic role update',
                          'evidence': [], 'missing_inputs': [], 'proposed_actions': []})

    def test_no_topics_saves_short_minutes_and_no_child_model_tasks(self):
        with app.connect() as c:
            with patch.object(app.Engine, 'run_model', side_effect=AssertionError('No model calls')):
                root = org.start(c, app, '2000-01-01')
            state = org.snapshot(c, app)
            self.assertIsNone(state['active'])
            self.assertEqual(state['history'][0]['phase'], 'done')
            self.assertEqual(state['history'][0]['version'], 1)
            self.assertFalse(state['history'][0]['agenda']['has_topics'])
            result = json.loads(c.execute('SELECT result FROM tasks WHERE id=?', (root,)).fetchone()[0])
            self.assertFalse(result['model_called'])
            self.assertIn('无新增业务议题', result['summary'])
            self.assertEqual(c.execute('SELECT count(*) FROM tasks WHERE parent_id=?', (root,)).fetchone()[0], 0)
            self.assertEqual(org.start(c, app, '2000-01-01'), root)
            self.assertTrue((app.DATA / 'deliverables' / (root + '.md')).exists())

    def test_only_relevant_roles_and_at_most_two_manager_discussions(self):
        with app.connect() as c:
            app.new_task(c, 'Private sales title', 'Synthetic', 'sales')
            app.new_task(c, 'Private product title', 'Synthetic', 'product')
            root = org.start(c, app, '2000-01-01')
            roles = {r[0] for r in c.execute('SELECT role FROM tasks WHERE parent_id=?', (root,))}
            self.assertEqual(roles, {'sales', 'product'})
            raw = c.execute('SELECT payload FROM meeting_agendas WHERE meeting_id=?', (root,)).fetchone()[0]
            self.assertNotIn('Private ', raw)
            c.execute("UPDATE tasks SET status='completed',result=? WHERE parent_id=?", (self.result(), root))
            org.tick(c, app)
            discuss = [r[0] for r in c.execute("SELECT role FROM tasks WHERE parent_id=? AND kind='meeting_discuss'", (root,))]
            self.assertEqual(set(discuss), {'sales', 'product'})
            self.assertEqual(len(discuss), 2)

    def test_unrelated_or_failed_reports_skip_discussion_but_continue_minutes(self):
        with app.connect() as c:
            app.new_task(c, 'Project issue', 'Synthetic', 'project')
            root = org.start(c, app, '2000-01-01')
            c.execute("UPDATE tasks SET status='failed' WHERE parent_id=?", (root,))
            org.tick(c, app)
            self.assertEqual(c.execute('SELECT phase FROM office_meetings WHERE id=?', (root,)).fetchone()[0], 'minutes')
            self.assertEqual(c.execute('SELECT status FROM tasks WHERE id=?', (root,)).fetchone()[0], 'queued')
            self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE parent_id=? AND kind='meeting_discuss'", (root,)).fetchone()[0], 0)

    def test_background_learning_and_public_tasks_are_not_business_topics(self):
        with app.connect() as c:
            app.new_task(c, 'Study', 'Synthetic', 'product', 'study', source='公司自主学习')
            app.new_task(c, 'Study summary', 'Synthetic', 'chief', 'summary', source='公司自主学习')
            tid = app.new_task(c, 'Public work', 'Synthetic', 'sales')
            c.execute('INSERT INTO task_actors VALUES(?,?,?)', (tid, 'fake-user', 1))
            root = org.start(c, app, '2000-01-01')
            plan = org.snapshot(c, app)['history'][0]['agenda']
            self.assertFalse(plan['has_topics'])
            self.assertEqual(plan['selected_roles'], [])

    def test_completed_flag_without_actual_report_does_not_start_discussion(self):
        with app.connect() as c:
            app.new_task(c, 'Sales issue', 'Synthetic', 'sales')
            root = org.start(c, app, '2000-01-01')
            c.execute("UPDATE tasks SET status='completed',result='{}' WHERE parent_id=?", (root,))
            org.tick(c, app)
            self.assertEqual(c.execute('SELECT phase FROM office_meetings WHERE id=?', (root,)).fetchone()[0], 'minutes')
            self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE parent_id=? AND kind='meeting_discuss'", (root,)).fetchone()[0], 0)

    def test_new_note_without_department_queues_only_chief_minutes(self):
        with app.connect() as c:
            c.execute('INSERT INTO notes VALUES(?,?,?)', ('note-one', 'SECRET-PRIVATE-NOTE', app.now()))
            root = org.start(c, app, '2000-01-01')
            plan = org.snapshot(c, app)['active']['agenda']
            self.assertEqual(plan['counts']['notes'], 1)
            self.assertNotIn('SECRET', json.dumps(plan))
            self.assertEqual(c.execute('SELECT phase FROM office_meetings WHERE id=?', (root,)).fetchone()[0], 'minutes')
            self.assertEqual(c.execute('SELECT count(*) FROM tasks WHERE parent_id=?', (root,)).fetchone()[0], 0)

    def test_hr_agenda_contains_ids_only_and_is_excluded_from_cross_discussion(self):
        with app.connect() as c:
            app.new_task(c, 'SECRET-CANDIDATE-NAME', 'SECRET-RESUME', 'hr')
            app.new_task(c, 'Sales', 'Synthetic', 'sales')
            root = org.start(c, app, '2000-01-01')
            self.assertNotIn('SECRET', c.execute('SELECT payload FROM meeting_agendas WHERE meeting_id=?', (root,)).fetchone()[0])
            c.execute("UPDATE tasks SET status='completed',result=? WHERE parent_id=? AND role='hr'", (json.dumps({'report': 'SECRET-REPORT'}), root))
            c.execute("UPDATE tasks SET status='completed',result=? WHERE parent_id=? AND role='sales'", (self.result(), root))
            org.tick(c, app)
            task = dict(c.execute("SELECT * FROM tasks WHERE parent_id=? AND kind='meeting_discuss'", (root,)).fetchone())
            self.assertNotIn('SECRET', org.context(c, task, app))

    def test_last_cutoff_avoids_repeating_finished_task_at_same_timestamp(self):
        stamp = '2026-09-21T09:00:00+08:00'
        with patch.object(app, 'now', return_value=stamp), app.connect() as c:
            tid = app.new_task(c, 'Finished task', 'Synthetic', 'sales')
            c.execute("UPDATE tasks SET status='completed' WHERE id=?", (tid,))
            root = org.start(c, app, '2000-01-01')
            c.execute("UPDATE office_meetings SET phase='done',finished_at=? WHERE id=?", (stamp, root))
            following = org.start(c, app, '2000-01-02')
            plan = json.loads(c.execute('SELECT payload FROM meeting_agendas WHERE meeting_id=?', (following,)).fetchone()[0])
            self.assertEqual(plan['last_cutoff'], stamp)
            self.assertFalse(plan['has_topics'])

    def test_all_mode_keeps_full_roster(self):
        with app.connect() as c:
            app.set_setting(c, 'meeting_scope', 'all')
            root = org.start(c, app, '2000-01-01')
            count = c.execute('SELECT count(*) FROM tasks WHERE parent_id=?', (root,)).fetchone()[0]
            self.assertEqual(count, len(app.ROLES)-1)
            self.assertEqual(org.snapshot(c, app)['active']['agenda']['mode'], 'all')


if __name__ == '__main__':
    unittest.main()
