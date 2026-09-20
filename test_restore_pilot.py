import io
import json
import sqlite3
import stat
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import company_profile
import restore_pilot as recovery


class RestorePilotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.code = self.base / 'engine'
        self.code.mkdir()
        self.source = self.base / 'source'
        self.source.mkdir()
        self.library = self.base / 'library'
        self.library.mkdir()
        self.target = self.base / 'restored-data'
        self.backup = self.base / 'backup.zip'
        self.db_path = self.base / 'fixture.sqlite3'
        self.c = sqlite3.connect(self.db_path)
        self.c.executescript('''CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE tasks(id TEXT PRIMARY KEY,role TEXT,status TEXT,instruction TEXT,parent_id TEXT REFERENCES tasks(id));
            CREATE TABLE events(id INTEGER PRIMARY KEY,task_id TEXT,kind TEXT);
            CREATE TABLE approvals(id TEXT PRIMARY KEY,task_id TEXT,status TEXT);
            CREATE TABLE candidate_notes(candidate_id TEXT PRIMARY KEY);
            CREATE TABLE notes(id TEXT PRIMARY KEY);''')
        self.profile = dict(profile_id='a' * 32, status='ready', company_name='恢复演练虚构企业',
                            industry='新材料', admin_name='测试管理员', source_root=str(self.source), library_root=str(self.library))
        self.c.execute('INSERT INTO settings VALUES(?,?)', ('company_profile', json.dumps(self.profile)))
        for key in company_profile.AUTOMATION_KEYS:
            self.c.execute('INSERT INTO settings VALUES(?,?)', (key, 'true'))
        self.c.execute('INSERT INTO settings VALUES(?,?)', ('deepseek_api_key', json.dumps('FAKE-SECRET-RESTORE-TEST')))
        self.c.commit()

    def tearDown(self):
        self.c.close()
        self.temp.cleanup()

    def archive(self, extras=(), manifest=True):
        self.c.commit()
        with zipfile.ZipFile(self.backup, 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(self.db_path, 'office.sqlite3')
            z.writestr('deliverables/1234567890abcdef.md', '# Synthetic deliverable\n')
            if manifest:
                z.writestr('backup-manifest.json', json.dumps({'credentials_included': False}))
            for name, value in extras:
                z.writestr(name, value)
        return self.backup

    def restore(self, **kw):
        return recovery.restore(self.backup, self.target, code_root=self.code, **kw)

    def assert_clean_failure(self, **kw):
        with self.assertRaises(recovery.RestoreError):
            self.restore(**kw)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.base.glob('.ai-office-restore-*')))

    def settings(self):
        c = sqlite3.connect(self.target / 'office.sqlite3')
        try:
            return {k: json.loads(v) for k, v in c.execute('SELECT key,value FROM settings')}
        finally:
            c.close()

    def test_valid_restore_disables_all_automation_and_removes_credentials(self):
        self.archive()
        result = self.restore()
        settings = self.settings()
        self.assertTrue(result['restore_pending'])
        self.assertTrue(settings['company_profile']['restore_pending'])
        self.assertNotIn('deepseek_api_key', settings)
        self.assertTrue(all(settings[k] is False for k in company_profile.AUTOMATION_KEYS))
        self.assertNotIn(b'FAKE-SECRET-RESTORE-TEST', (self.target / 'office.sqlite3').read_bytes())
        self.assertFalse((self.target / 'protected').exists())
        self.assertTrue((self.target / 'deliverables/1234567890abcdef.md').exists())
        self.assertFalse(list(self.base.glob('.ai-office-restore-*')))

    def test_existing_nonempty_target_is_never_overwritten(self):
        self.archive()
        self.target.mkdir()
        sentinel = self.target / 'keep.txt'
        sentinel.write_text('unchanged')
        with self.assertRaises(recovery.RestoreError):
            self.restore()
        self.assertEqual(sentinel.read_text(), 'unchanged')

    def test_existing_empty_target_works_and_invalid_backup_keeps_empty_dir(self):
        self.target.mkdir()
        self.archive([('../outside.txt', 'bad')])
        with self.assertRaises(recovery.RestoreError):
            self.restore()
        self.assertEqual(list(self.target.iterdir()), [])
        self.archive()
        self.restore()
        self.assertTrue((self.target / 'office.sqlite3').exists())

    def test_traversal_protected_directory_and_nonallowlisted_entries_fail_clean(self):
        for name in ('../escape.txt', '/absolute.md', 'deliverables/../escape.md',
                     'protected/credentials.dpapi.json', 'deliverables/x:y.md', 'deliverables/x\\y.md',
                     'deliverables/sub/x.md', 'deliverables/CON.md', 'other.sqlite3'):
            with self.subTest(name=name):
                self.archive([(name, 'bad')])
                self.assert_clean_failure()

    def test_duplicate_entries_are_rejected(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            self.archive([('office.sqlite3', b'duplicate')])
        self.assert_clean_failure()

    def test_zip_symlink_is_rejected(self):
        info = zipfile.ZipInfo('deliverables/link.md')
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.archive([(info, '../outside')])
        self.assert_clean_failure()

    def test_expansion_size_ratio_and_count_limits(self):
        self.archive()
        for key, value in (('MAX_TOTAL', 10), ('MAX_DATABASE', 10), ('MAX_ENTRIES', 1)):
            with self.subTest(key=key), patch.object(recovery, key, value):
                self.assert_clean_failure()
        self.archive([('deliverables/bomb.md', b'A' * 1000000)])
        self.assert_clean_failure()

    def test_corrupt_database_missing_table_foreign_key_fail_before_publish(self):
        self.c.execute('DROP TABLE notes')
        self.archive()
        self.assert_clean_failure()
        self.c.execute('CREATE TABLE notes(id TEXT)')
        self.c.execute("INSERT INTO tasks VALUES('t','chief','queued','synthetic','missing')")
        self.archive()
        self.assert_clean_failure()
        with zipfile.ZipFile(self.backup, 'w') as z:
            z.writestr('office.sqlite3', b'not-a-db')
        self.assert_clean_failure()

    def test_trigger_and_false_manifest_are_rejected(self):
        self.c.execute("CREATE TRIGGER side_effect AFTER DELETE ON settings BEGIN INSERT INTO notes VALUES('bad'); END")
        self.archive()
        self.assert_clean_failure()
        self.c.execute('DROP TRIGGER side_effect')
        self.archive([('backup-manifest.json', json.dumps({'credentials_included': True}))], manifest=False)
        self.assert_clean_failure()

    def test_old_backup_requires_explicit_roots(self):
        self.c.execute("DELETE FROM settings WHERE key='company_profile'")
        self.archive(manifest=False)
        self.assert_clean_failure()
        result = self.restore(source_root=self.source, library_root=self.library)
        self.assertTrue(result['restore_pending'])
        self.assertEqual(self.settings()['company_profile']['status'], 'legacy')

    def test_root_mapping_validated_and_changes_only_restored_copy(self):
        new_source, new_library = self.base / 'new-source', self.base / 'new-library'
        new_source.mkdir()
        new_library.mkdir()
        self.archive()
        self.assert_clean_failure(source_root=self.code)
        self.assert_clean_failure(library_root=self.target)
        self.assert_clean_failure(source_root=new_source, library_root=new_source)
        result = self.restore(source_root=new_source, library_root=new_library)
        self.assertEqual(result['source_root'], str(new_source))
        original = json.loads(self.c.execute("SELECT value FROM settings WHERE key='company_profile'").fetchone()[0])
        self.assertEqual(original['source_root'], str(self.source))

    def test_confirm_restore_requires_explicit_verification_and_keeps_switches_off(self):
        self.archive()
        self.restore()
        app = SimpleNamespace(ROOT=self.code, DATA=self.target, now=lambda: '2026-09-20T16:00:00+08:00')
        c = sqlite3.connect(self.target / 'office.sqlite3')
        try:
            with self.assertRaises(ValueError):
                company_profile.configure(c, app, {'action': 'confirm_restore'})
            with self.assertRaises(ValueError):
                company_profile.configure(c, app, {'action': 'confirm_restore', 'sources_verified': True, 'profile_id': 'wrong'})
            result = company_profile.configure(c, app, {'action': 'confirm_restore', 'sources_verified': True, 'profile_id': 'a' * 32})
            c.commit()
            self.assertTrue(result['restore_confirmed'])
        finally:
            c.close()
        settings = self.settings()
        self.assertFalse(settings['restore_pending'])
        self.assertFalse(settings['company_profile']['restore_pending'])
        self.assertTrue(all(settings[k] is False for k in company_profile.AUTOMATION_KEYS))

    def test_real_build_export_roundtrip_in_isolated_application(self):
        import server as app
        data = self.base / 'actual-export-data'
        data.mkdir()
        new_source = self.base / 'actual-source'
        with patch.multiple(app, DATA=data, DB=data / 'office.sqlite3', SOURCE=new_source):
            app.init()
            with app.connect() as c:
                company_profile.configure(c, app, dict(action='initialize', company_name='真实导出演练虚构企业',
                    industry='新材料', admin_name='管理员', source_root=str(new_source), library_root=str(self.library)))
            exported = app.build_export()
        self.backup.write_bytes(exported)
        result = self.restore()
        self.assertTrue(result['ok'])
        self.assertEqual(result['company_name'], '真实导出演练虚构企业')
        self.assertTrue((self.target / 'company-library.sqlite3').exists())
        self.assertFalse(self.settings()['enabled'])


if __name__ == '__main__':
    unittest.main()
