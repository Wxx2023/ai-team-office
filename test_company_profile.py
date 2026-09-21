"""Onboarding tests use temporary folders and existence-only database fixtures."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import company_profile as profile


class CompanyProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / 'engine'
        self.data = self.root / 'data'
        self.data.mkdir(parents=True)
        self.legacy = self.base / 'original-company'
        self.legacy.mkdir()
        self.library = self.base / 'new-library'
        self.library.mkdir()
        self.source = self.base / 'new-ledgers'
        self.app = SimpleNamespace(ROOT=self.root, DATA=self.data, SOURCE=self.legacy,
                                   now=lambda: '2026-09-20T15:00:00+08:00')
        self.c = sqlite3.connect(':memory:')
        self.c.row_factory = sqlite3.Row
        self.c.executescript('''CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE tasks(id TEXT PRIMARY KEY); CREATE TABLE notes(id TEXT);
            CREATE TABLE approvals(id TEXT); CREATE TABLE ai_staff(id TEXT);''')
        for key in profile.AUTOMATION_KEYS:
            self.put(key, True)
        self.put('library_root', str(self.legacy))
        self.put('daily_limit', 23)

    def tearDown(self):
        self.c.close()
        self.temp.cleanup()

    def put(self, key, value):
        self.c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, json.dumps(value)))

    def get(self, key):
        return json.loads(self.c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()[0])

    def payload(self, **changes):
        value = dict(action='initialize', company_name='虚构制造有限公司', industry='新材料与工业品',
                     admin_name='试点管理员', library_root=str(self.library), source_root=str(self.source))
        value.update(changes)
        return value

    def initialize(self):
        profile.init(self.c, self.app)
        return profile.configure(self.c, self.app, self.payload())

    def test_fresh_instance_disables_automation_without_inheriting_company(self):
        p = profile.init(self.c, self.app)
        self.assertEqual(p['status'], 'pending')
        self.assertNotEqual(profile.source_root(self.c, self.app), self.legacy)
        self.assertEqual(profile.source_root(self.c, self.app), self.data / 'unconfigured-company')
        self.assertEqual(self.get('library_root'), '')
        self.assertEqual(self.get('daily_limit'), 23)
        self.assertTrue(all(self.get(k) is False for k in profile.AUTOMATION_KEYS))
        self.assertFalse(self.source.exists())
        self.assertTrue(profile.public(self.c, self.app)['can_initialize'])

    def test_legacy_records_preserve_every_runtime_setting_and_sources(self):
        self.c.execute("INSERT INTO tasks VALUES('synthetic')")
        before = dict(self.c.execute('SELECT key,value FROM settings'))
        p = profile.init(self.c, self.app)
        after = dict(self.c.execute('SELECT key,value FROM settings'))
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(p['status'], 'legacy')
        self.assertEqual(profile.source_root(self.c, self.app), self.legacy)
        self.assertFalse(profile.public(self.c, self.app)['can_initialize'])
        with self.assertRaises(ValueError):
            profile.configure(self.c, self.app, self.payload())

    def test_idempotent_init_does_not_disable_existing_enabled_instance(self):
        self.initialize()
        self.put('enabled', True)
        before = self.get(profile.PROFILE_KEY)
        profile.init(self.c, self.app)
        self.assertEqual(self.get(profile.PROFILE_KEY), before)
        self.assertTrue(self.get('enabled'))

    def test_initialize_writes_empty_generic_skeleton_and_keeps_original_untouched(self):
        sentinel = self.legacy / 'private.txt'
        sentinel.write_text('unchanged', encoding='utf-8')
        result = self.initialize()
        p = result['company']['profile']
        self.assertTrue(result['initialized'])
        self.assertEqual(p['status'], 'ready')
        self.assertRegex(p['profile_id'], r'^[0-9a-f]{32}$')
        self.assertEqual(profile.source_root(self.c, self.app), self.source)
        board = json.loads((self.source / '工作台.json').read_text('utf-8'))
        self.assertEqual(board['projects'], [])
        self.assertEqual(board['company_name'], '虚构制造有限公司')
        self.assertEqual(json.loads((self.source / '经营数据/产品成本价.json').read_text('utf-8'))['items'], [])
        self.assertEqual(sentinel.read_text('utf-8'), 'unchanged')
        self.assertEqual(list(self.library.iterdir()), [])
        self.assertTrue(all(self.get(k) is False for k in profile.AUTOMATION_KEYS))

    def test_initialization_is_single_use_and_metadata_is_explicit(self):
        self.initialize()
        self.put('enabled', True)
        original_id = self.get(profile.PROFILE_KEY)['profile_id']
        with self.assertRaises(ValueError):
            profile.configure(self.c, self.app, self.payload())
        result = profile.configure(self.c, self.app, dict(action='metadata', company_name='名称更新',
            industry='工业服务', admin_name='新管理员', profile_id=original_id))
        self.assertTrue(result['metadata_updated'])
        self.assertEqual(result['company']['profile_id'], original_id)
        self.assertTrue(self.get('enabled'))
        self.assertEqual(profile.source_root(self.c, self.app), self.source)

    def test_ready_instance_cannot_swap_roots_even_without_tasks(self):
        self.initialize()
        for key in ('source_root', 'library_root'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                profile.configure(self.c, self.app, self.payload(action='metadata', **{key: str(self.base / 'elsewhere')}))

    def test_legacy_metadata_update_keeps_roots(self):
        self.c.execute("INSERT INTO notes VALUES('synthetic')")
        profile.init(self.c, self.app)
        result = profile.configure(self.c, self.app, dict(action='metadata', company_name='企业登记名称',
            industry='新材料', admin_name='管理员'))
        self.assertEqual(result['company']['status'], 'legacy')
        self.assertEqual(result['company']['source_root'], str(self.legacy))
        self.assertTrue(self.get('enabled'))

    def test_reject_nonempty_source_without_modifying_any_file(self):
        profile.init(self.c, self.app)
        self.source.mkdir()
        sentinel = self.source / 'preserve.txt'
        sentinel.write_text('do not replace', encoding='utf-8')
        with self.assertRaises(ValueError):
            profile.configure(self.c, self.app, self.payload())
        self.assertEqual(list(self.source.iterdir()), [sentinel])
        self.assertEqual(self.get(profile.PROFILE_KEY)['status'], 'pending')

    def test_paths_require_existing_library_absolute_and_non_overlapping_roots(self):
        profile.init(self.c, self.app)
        cases = [dict(library_root='relative'), dict(source_root='relative'),
                 dict(library_root=str(self.base / 'absent')), dict(library_root=str(self.root)),
                 dict(library_root=str(self.data)), dict(library_root=str(self.base)),
                 dict(source_root=str(self.root / 'ledgers')), dict(source_root=str(self.data / 'ledgers')),
                 dict(source_root=str(self.library)), dict(source_root=str(self.library / 'ledgers'))]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                profile.configure(self.c, self.app, self.payload(**case))
        self.assertFalse(self.source.exists())

    def test_metadata_validation_rejects_control_fields_and_mismatched_id(self):
        profile.init(self.c, self.app)
        cases = [dict(company_name=''), dict(company_name='x' * 101), dict(industry='\n'),
                 dict(admin_name='admin\x00'), dict(profile_id='other-company'), dict(enabled=True)]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                profile.configure(self.c, self.app, self.payload(**case))
        self.assertFalse(self.source.exists())

    def test_new_business_record_blocks_pending_initialization(self):
        profile.init(self.c, self.app)
        self.c.execute("INSERT INTO approvals VALUES('synthetic')")
        self.assertFalse(profile.public(self.c, self.app)['can_initialize'])
        with self.assertRaises(ValueError):
            profile.configure(self.c, self.app, self.payload())
        self.assertFalse(self.source.exists())

    def test_connector_business_records_are_not_mistaken_for_empty_instance(self):
        profile.init(self.c, self.app)
        for table in ('connector_messages', 'connector_calendar_imports', 'connector_calendar_events'):
            with self.subTest(table=table):
                self.c.execute('CREATE TABLE '+table+'(id TEXT)')
                self.c.execute('INSERT INTO '+table+' VALUES(?)', ('synthetic',))
                self.assertTrue(profile.has_business_records(self.c, self.app))
                self.assertFalse(profile.public(self.c, self.app)['can_initialize'])
                with self.assertRaises(ValueError):
                    profile.configure(self.c, self.app, self.payload())
                self.c.execute('DELETE FROM '+table)
        self.assertFalse(self.source.exists())

    def test_indexed_library_or_existing_deliverable_is_business_data(self):
        db = sqlite3.connect(self.data / 'company-library.sqlite3')
        db.execute('CREATE TABLE library_files(id TEXT)')
        db.execute("INSERT INTO library_files VALUES('synthetic')")
        db.commit()
        db.close()
        self.assertTrue(profile.has_business_records(self.c, self.app))
        (self.data / 'company-library.sqlite3').unlink()
        (self.data / 'deliverables').mkdir()
        (self.data / 'deliverables' / 'synthetic.md').touch()
        self.assertTrue(profile.has_business_records(self.c, self.app))

    def test_corrupt_profile_or_library_is_not_silently_reset(self):
        self.put(profile.PROFILE_KEY, {'status': 'ready'})
        with self.assertRaises(ValueError):
            profile.init(self.c, self.app)
        self.c.execute('DELETE FROM settings WHERE key=?', (profile.PROFILE_KEY,))
        (self.data / 'company-library.sqlite3').write_bytes(b'not a database')
        with self.assertRaises(ValueError):
            profile.init(self.c, self.app)
        self.assertTrue(self.get('enabled'))

    def test_partial_skeleton_failure_cleans_only_its_created_files(self):
        profile.init(self.c, self.app)
        original = Path.open
        def broken(path, *args, **kwargs):
            if path.name == '收款台账.json':
                raise OSError('simulated disk failure')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'open', broken), self.assertRaises(OSError):
            profile.configure(self.c, self.app, self.payload())
        self.assertFalse(self.source.exists())
        self.assertEqual(self.get(profile.PROFILE_KEY)['status'], 'pending')


if __name__ == '__main__':
    unittest.main()
