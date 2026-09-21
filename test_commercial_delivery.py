"""New-computer simulation in temporary directories; no live data/model calls."""
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import build_pilot_package as package
import portability
import preflight
import restore_pilot
import upgrade_pilot


class CommercialDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ai-office-delivery-test-')
        self.base = Path(self.temp.name).resolve()
        self.source = self.base / 'source'
        self.library = self.base / 'library'
        self.source.mkdir()
        self.library.mkdir()
        self.db = self.base / 'office.sqlite3'
        c = sqlite3.connect(self.db)
        c.executescript('''CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
          CREATE TABLE tasks(id TEXT PRIMARY KEY,role TEXT,status TEXT,instruction TEXT);
          CREATE TABLE events(id INTEGER PRIMARY KEY,task_id TEXT,kind TEXT);
          CREATE TABLE approvals(id TEXT PRIMARY KEY,task_id TEXT,status TEXT);
          CREATE TABLE candidate_notes(candidate_id TEXT PRIMARY KEY);
          CREATE TABLE notes(id TEXT PRIMARY KEY,body TEXT);''')
        profile = dict(profile_id='a' * 32, status='ready', company_name='隔离安装虚构企业',
                       source_root=str(self.source), library_root=str(self.library))
        c.execute('INSERT INTO settings VALUES(?,?)', ('company_profile', json.dumps(profile)))
        c.execute('INSERT INTO settings VALUES(?,?)', ('connector_imap_password', 'fake-private-string'))
        c.execute("INSERT INTO settings VALUES('enabled','true')")
        c.execute("INSERT INTO tasks VALUES('t1','sales','done','=HYPERLINK(\"https://example.test\")')")
        c.execute("INSERT INTO notes VALUES('n1','synthetic note')")
        c.commit()
        c.close()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(self.db, 'office.sqlite3')
            z.writestr('backup-manifest.json', json.dumps(dict(version='0.2.0-pilot.1', credentials_included=False)))
            z.writestr('deliverables/example.md', '# synthetic deliverable')
        self.old_raw = buf.getvalue()

    def tearDown(self):
        self.temp.cleanup()

    def export(self):
        return portability.enrich_backup(self.old_raw, app_version='0.2.0-pilot.1')

    def unpack_package(self, folder, *, office_3d=False):
        target = self.base / (folder + '.zip')
        result = package.build(target, office_3d=office_3d)
        with zipfile.ZipFile(target) as z:
            z.extractall(self.base / folder)
        return self.base / folder / '企业AI团队工作台', result

    def test_portable_counts_csv_formula_safety_and_credentials_removed(self):
        raw = self.export()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            manifest = json.loads(z.read('backup-manifest.json'))
            self.assertEqual(manifest['format_version'], 2)
            self.assertEqual(manifest['record_counts']['tasks'], 1)
            portability.verify_files(manifest, {name: z.read(name) for name in z.namelist()})
            self.assertEqual(json.loads(z.read('portable/tasks.json'))[0]['instruction'][0], '=')
            self.assertIn("'=HYPERLINK", z.read('portable/tasks.csv').decode('utf-8-sig'))
            self.assertNotIn('portable/settings.json', z.namelist())
            self.assertNotIn(b'fake-private-string', z.read('office.sqlite3'))
            checklist = json.loads(z.read('source-backup-checklist.json'))
            self.assertFalse(checklist['originals_included'])
            self.assertEqual(checklist['directories'][0]['source_path'], str(self.source))
        self.assertIn(b'fake-private-string', self.db.read_bytes())

    def test_export_restore_roundtrip_keeps_automation_off(self):
        backup = self.base / 'portable.zip'
        backup.write_bytes(self.export())
        target = self.base / 'new-machine-data'
        code = self.base / 'new-machine-code'
        code.mkdir()
        result = restore_pilot.restore(backup, target, code_root=code)
        self.assertEqual(result['backup_format'], 2)
        self.assertFalse(result['legacy_integrity_unverified'])
        c = sqlite3.connect(target / 'office.sqlite3')
        try:
            self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT value FROM settings WHERE key='enabled'").fetchone()[0], 'false')
            self.assertIsNone(c.execute("SELECT value FROM settings WHERE key='connector_imap_password'").fetchone())
        finally:
            c.close()

    def test_local_accounts_sessions_and_login_digests_are_not_migrated(self):
        import office_access
        c=sqlite3.connect(self.db)
        try:
            office_access.init(c)
            c.execute("INSERT INTO office_users VALUES('u','synthetic','合成管理员','admin',1,'pbkdf2',1,'fake-auth-salt','fake-auth-hash','2026-09-21','2026-09-21')")
            c.execute("INSERT INTO office_sessions VALUES('fake-session-digest','u',1,9,NULL)")
            c.execute("INSERT INTO office_login_failures(username_hash,created_at) VALUES('fake-login-digest',1)")
            c.execute('UPDATE office_access_config SET enabled=1')
            c.commit()
        finally:
            c.close()
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(self.db,'office.sqlite3')
            z.writestr('backup-manifest.json',json.dumps({'version':'0.2.0-pilot.1','credentials_included':False}))
        raw_old=buf.getvalue()
        raw_new=portability.enrich_backup(raw_old)
        with zipfile.ZipFile(io.BytesIO(raw_new)) as z:
            for forbidden in (b'fake-auth-hash',b'fake-auth-salt',b'fake-session-digest',b'fake-login-digest'):
                self.assertNotIn(forbidden,z.read('office.sqlite3'))
            self.assertNotIn('portable/office_users.json',z.namelist())
        for label,raw in [('legacy',raw_old),('current',raw_new)]:
            backup=self.base/(label+'.zip')
            backup.write_bytes(raw)
            target=self.base/(label+'-restore')
            restore_pilot.restore(backup,target,code_root=self.base/'code')
            c=sqlite3.connect(target/'office.sqlite3')
            try:
                for table in ('office_users','office_sessions','office_login_failures'):
                    self.assertEqual(c.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
                self.assertEqual(c.execute('SELECT enabled FROM office_access_config').fetchone()[0],0)
            finally:
                c.close()
            self.assertNotIn(b'fake-auth-hash',(target/'office.sqlite3').read_bytes())
        self.assertIn(b'fake-auth-hash',self.db.read_bytes())

    def test_tampered_or_future_backup_rejected_before_any_publish(self):
        raw = self.export()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files = {name: z.read(name) for name in z.namelist()}
        target = self.base / 'rejected'
        backup = self.base / 'bad.zip'
        for kind in ('tampered', 'future_format', 'future_version', 'missing_entry'):
            modified = dict(files)
            m = json.loads(modified['backup-manifest.json'])
            if kind == 'tampered':
                modified['portable/tasks.json'] = b'[]'
            elif kind == 'future_format':
                m['format_version'] = 99
            elif kind == 'future_version':
                m['version'] = '99.0.0'
            else:
                modified.pop('portable/tasks.csv')
            modified['backup-manifest.json'] = json.dumps(m).encode()
            with zipfile.ZipFile(backup, 'w') as z:
                for name, data in modified.items():
                    z.writestr(name, data)
            with self.subTest(kind=kind), self.assertRaises(restore_pilot.RestoreError):
                restore_pilot.restore(backup, target, code_root=self.base / 'code')
            self.assertFalse(target.exists())
            with self.assertRaises(ValueError):
                portability.enrich_backup(backup.read_bytes())

    def test_default_release_contains_real_runtime_assets_and_licenses(self):
        code, result = self.unpack_package('3d', office_3d=True)
        verified = preflight.verify_release(code)
        self.assertTrue(result['office_3d'])
        self.assertTrue(verified['office_3d'])
        self.assertTrue((code / 'dist/office3d.html').is_file())
        self.assertEqual(len(list((code / 'dist/3d/models/humans').rglob('*.glb'))), 2)
        self.assertEqual(len(list((code / 'dist/3d/models/humans').rglob('*.png'))), 6)
        self.assertFalse(list(code.rglob('*.fbx')))
        self.assertFalse(list(code.rglob('Xbot*')))
        self.assertFalse(list(code.rglob('*.sqlite3')))
        self.assertTrue((code / 'dist/3d/models/humans/LICENSE-Microsoft-Rocketbox.txt').exists())
        self.assertTrue((code / 'portability.py').is_file())
        self.assertTrue((code / 'upgrade_pilot.py').is_file())
        (code / 'dist/3d/scene-config.js').write_text('tampered')
        with self.assertRaisesRegex(ValueError, '丢失或已修改'):
            preflight.verify_release(code)

    def test_without_3d_release_and_preflight_port_failure(self):
        code, result = self.unpack_package('list')
        self.assertFalse(result['office_3d'])
        self.assertFalse((code / 'dist/3d').exists())
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            port = occupied.getsockname()[1]
            report = preflight.check(root=code, data=self.base / 'empty-data', port=port, skip_dependencies=True, require_manifest=True)
        self.assertFalse(report['ok'])
        self.assertEqual(next(x for x in report['checks'] if x['name'] == 'port_available')['status'], 'fail')
        self.assertFalse((self.base / 'empty-data').exists())

    def test_upgrade_prepares_independent_copies_and_keeps_originals(self):
        old_code, _ = self.unpack_package('old')
        new_code, _ = self.unpack_package('new')
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        backup = self.base / 'before-upgrade.zip'
        backup.write_bytes(self.export())
        workspace = self.base / 'upgrade-review'
        result = upgrade_pilot.prepare(old_code, new_code, backup, workspace)
        self.assertEqual(result['status'], 'ready_for_review')
        self.assertFalse(result['live_instance_changed'])
        self.assertEqual(before, hashlib.sha256(self.db.read_bytes()).hexdigest())
        for prefix in ('candidate', 'rollback'):
            preflight.verify_release(workspace / (prefix + '-code'))
            c = sqlite3.connect(workspace / (prefix + '-data') / 'office.sqlite3')
            try:
                self.assertEqual(c.execute("SELECT value FROM settings WHERE key='enabled'").fetchone()[0], 'false')
                self.assertEqual(c.execute('SELECT count(*) FROM tasks').fetchone()[0], 1)
            finally:
                c.close()
        with self.assertRaises(ValueError):
            upgrade_pilot.prepare(old_code, new_code, backup, workspace)

    def test_extracted_release_initializes_a_new_company_without_developer_files(self):
        code, _ = self.unpack_package('independent-install', office_3d=True)
        runtime = self.base / 'installed-data'
        env = dict(os.environ, AI_OFFICE_DATA=str(runtime), PYTHONIOENCODING='utf-8')
        env.pop('PYTHONPATH', None)
        script = '''import json, pathlib, server as app, company_profile
app.init()
base=pathlib.Path(app.DATA).parent
with app.connect() as c:
 company_profile.configure(c,app,dict(action='initialize',company_name='独立安装虚构企业',industry='工业品',admin_name='隔离管理员',source_root=str(base/'new-ledger'),library_root=str(base/'library')))
 profile=json.loads(c.execute("SELECT value FROM settings WHERE key='company_profile'").fetchone()[0])
 assert profile['company_name']=='独立安装虚构企业'
 assert c.execute('SELECT count(*) FROM tasks').fetchone()[0]==0
 assert c.execute("SELECT value FROM settings WHERE key='enabled'").fetchone()[0]=='false'
raw=app.build_export()
from portability import enrich_backup
(base/'installed-export.zip').write_bytes(enrich_backup(raw))
print(json.dumps(dict(ok=True,office_3d=app.EDITION['office_3d'],version=app.VERSION)))
'''
        result = subprocess.run([sys.executable, '-c', script], cwd=code, env=env,
                                capture_output=True, text=True, encoding='utf-8', timeout=30,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['office_3d'])
        restored = restore_pilot.restore(self.base / 'installed-export.zip', self.base / 'installed-restore', code_root=code)
        self.assertEqual(restored['company_name'], '独立安装虚构企业')
        self.assertTrue(restored['restore_pending'])


if __name__ == '__main__':
    unittest.main()
