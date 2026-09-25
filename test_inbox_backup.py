"""Real upload -> snapshot -> new-directory restore; no live data or models."""
import base64
import hashlib
import io
import json
import sqlite3
import unittest
import zipfile
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

import inbox_backup
import office_organizer
import portability
import restore_pilot
import server as app
from test_fixtures import IsolatedCompany


class InboxBackupTests(unittest.TestCase):
    def setUp(self):
        self.fixture = IsolatedCompany(app)
        self.root = self.fixture.root
        self.original = '虚构客户会议记录\n待办：确认项目需求与会前资料。'.encode()
        with app.connect() as c:
            self.upload = office_organizer.handle(c, app, 'upload', dict(name='会前资料.txt', data=base64.b64encode(self.original).decode()))
            # An avatar does not invoke OCR or face identification.
            self.avatar = office_organizer.handle(c, app, 'upload', dict(name='avatar.png', purpose='avatar', data=base64.b64encode(b'\x89PNG\r\n\x1a\nsynthetic').decode()))
            self.contact = office_organizer.handle(c, app, 'contact', dict(name='虚构客户', company='示例公司', avatar=self.avatar['id'], card=self.upload['id']))
            office_organizer.handle(c, app, 'interaction', dict(contact_id=self.contact['id'], body='需要安排会前资料审核'))
        self.target = self.root / 'moved-company' / 'runtime'
        self.target.parent.mkdir()
        self.path = self.root / 'export.zip'

    def tearDown(self):
        self.fixture.close()

    def export(self):
        raw = app.build_export()
        self.path.write_bytes(raw)
        return raw

    def restore(self):
        return restore_pilot.restore(self.path, self.target, code_root=self.root / 'new-code')

    def rewrite(self, edit):
        with zipfile.ZipFile(io.BytesIO(self.export())) as z:
            files = {n: z.read(n) for n in z.namelist()}
        edit(files)
        with zipfile.ZipFile(self.path, 'w') as z:
            for name, raw in files.items():
                z.writestr(name, raw)

    def test_upload_contact_avatar_todos_and_interaction_survive_move(self):
        # Ignore OCR scratch files and loose, unregistered files.
        (app.DATA / 'inbox' / 'scratch.ocr.json').write_text('{}')
        with zipfile.ZipFile(io.BytesIO(self.export())) as z:
            self.assertNotIn('inbox/scratch.ocr.json', z.namelist())
            m = json.loads(z.read('backup-manifest.json'))
            self.assertEqual(m['format_version'], 3)
            self.assertEqual(m['uploaded_attachment_count'], 2)
            for table, count in [('office_contacts', 1), ('office_inbox', 2), ('office_interactions', 1), ('office_todos', 2)]:
                self.assertEqual(m['record_counts'][table], count)
                self.assertEqual(len(json.loads(z.read('portable/' + table + '.json'))), count)
                self.assertIn('portable/' + table + '.csv', z.namelist())
            portability.verify_files(m, {n: z.read(n) for n in z.namelist()})
        result = self.restore()
        self.assertEqual(result['uploaded_attachments'], dict(included=2, missing=[], complete=True))
        with closing(sqlite3.connect(self.target / 'office.sqlite3')) as c:
            rows = c.execute('SELECT path,hash FROM office_inbox').fetchall()
            for path, digest in rows:
                self.assertEqual(Path(path).parent, self.target / 'inbox')
                self.assertEqual(hashlib.sha256(Path(path).read_bytes()).hexdigest(), digest)
            payload = json.loads(c.execute('SELECT payload FROM office_contacts').fetchone()[0])
            self.assertEqual(payload['avatar'], self.avatar['id'])
            self.assertEqual(payload['card'], self.upload['id'])
            self.assertEqual(c.execute("SELECT value FROM settings WHERE key='enabled'").fetchone()[0], 'false')

    def test_changed_and_missing_original_fail_export(self):
        path = app.DATA / 'inbox' / (self.upload['id'] + '.txt')
        path.write_text('changed')
        with self.assertRaisesRegex(ValueError, '哈希不一致'):
            app.build_export()
        path.unlink()
        with self.assertRaisesRegex(ValueError, '缺失'):
            app.build_export()

    def test_trash_survives_backup_and_new_directory_restore(self):
        with app.connect() as c:
            office_organizer.handle(c, app, 'contact-delete', dict(id=self.contact['id']))
        with zipfile.ZipFile(io.BytesIO(self.export())) as z:
            rows = json.loads(z.read('portable/office_contact_trash.json'))
            self.assertEqual(rows[0]['contact_id'], self.contact['id'])
        self.restore()
        with closing(sqlite3.connect(self.target / 'office.sqlite3')) as c, c:
            c.row_factory = sqlite3.Row
            before = office_organizer.snapshot(c)
            self.assertEqual(before['contacts'], [])
            self.assertEqual(before['deleted_contacts'][0]['id'], self.contact['id'])
            office_organizer.handle(c, app, 'contact-restore', dict(id=self.contact['id']))
            after = office_organizer.snapshot(c)
            self.assertEqual(after['contacts'][0]['avatar'], self.avatar['id'])
            self.assertEqual(len(after['interactions']), 1)
            self.assertEqual(len(after['todos']), 2)
    def test_outside_path_and_attachment_size_limit_rejected(self):
        with app.connect() as c:
            c.execute('UPDATE office_inbox SET path=? WHERE id=?', (str(self.root / (self.upload['id'] + '.txt')), self.upload['id']))
        with self.assertRaisesRegex(ValueError, '不属于'):
            app.build_export()
        with app.connect() as c:
            c.execute('UPDATE office_inbox SET path=? WHERE id=?', (str(app.DATA / 'inbox' / (self.upload['id'] + '.txt')), self.upload['id']))
        with patch.object(inbox_backup, 'MAX_ATTACHMENT', 2), self.assertRaises(ValueError):
            app.build_export()

    def test_tampered_missing_extra_and_traversal_fail_without_publishing(self):
        name = 'inbox/' + self.upload['id'] + '.txt'
        def rehash(files):
            m = json.loads(files['backup-manifest.json'])
            m['files'] = {n: dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()) for n, raw in files.items() if n != 'backup-manifest.json'}
            files['backup-manifest.json'] = json.dumps(m).encode()
        def missing_with_new_manifest(files):
            files.pop(name)
            rehash(files)
        def altered_with_new_manifest(files):
            files[name] = b'tampered'
            rehash(files)
        for edit in [lambda f: f.__setitem__(name, b'bad'), missing_with_new_manifest,
                     altered_with_new_manifest, lambda f: f.__setitem__('inbox/../escape.txt', b'bad'),
                     lambda f: f.__setitem__('inbox/' + 'a'*32 + '.exe', b'bad')]:
            with self.subTest(edit=edit):
                self.rewrite(edit)
                with self.assertRaises(restore_pilot.RestoreError):
                    self.restore()
                self.assertFalse(self.target.exists())
                self.assertFalse(list(self.target.parent.glob('.ai-office-restore-*')))

    def test_legacy_without_uploads_has_explicit_missing_warning(self):
        def legacy(files):
            for name in list(files):
                if name.startswith('inbox/'):
                    files.pop(name)
            files['backup-manifest.json'] = json.dumps(dict(version='0.3.1-pilot.1', credentials_included=False)).encode()
        self.rewrite(legacy)
        result = self.restore()
        self.assertFalse(result['uploaded_attachments']['complete'])
        self.assertEqual(len(result['uploaded_attachments']['missing']), 2)
        with closing(sqlite3.connect(self.target / 'office.sqlite3')) as c:
            for path, warning in c.execute('SELECT path,warning FROM office_inbox'):
                self.assertEqual(Path(path).parent, self.target / 'inbox')
                self.assertIn('旧版备份', warning)


if __name__ == '__main__':
    unittest.main()
