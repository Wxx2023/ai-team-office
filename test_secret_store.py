"""Credential tests use temporary directories/databases; no production secrets."""
import base64
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import secret_store as store


class TestProtector:
    """Explicit reversible test double; it is never used by production defaults."""
    def protect(self, value):
        return b'test-only:' + bytes(x ^ 0xAD for x in value)

    def unprotect(self, value):
        if not value.startswith(b'test-only:'):
            raise RuntimeError('test error must not escape')
        return bytes(x ^ 0xAD for x in value[10:])


class SecretStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name)
        self.crypt = TestProtector()
        self.c = sqlite3.connect(self.data / 'source.sqlite3')
        self.c.execute('CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        self.secret = 'sk-isolated-test-secret-credential-never-real-1234'

    def tearDown(self):
        self.c.close()
        self.temp.cleanup()

    def old_key(self, secret=None):
        self.c.execute('INSERT OR REPLACE INTO settings VALUES(?, ?)',
                       ('deepseek_api_key', json.dumps(self.secret if secret is None else secret)))
        self.c.commit()

    def test_roundtrip_clear_and_no_plaintext_files(self):
        store.save(self.data, 'deepseek_api_key', self.secret, protector=self.crypt)
        self.assertEqual(store.load(self.data, 'deepseek_api_key', protector=self.crypt), self.secret)
        self.assertNotIn(self.secret.encode(), store.path(self.data).read_bytes())
        self.assertEqual(list(store.path(self.data).parent.glob('*.tmp')), [])
        store.save(self.data, 'deepseek_api_key', '', protector=self.crypt)
        self.assertEqual(store.load(self.data, 'deepseek_api_key', protector=self.crypt), '')

    def test_migration_verifies_before_clearing_and_is_idempotent(self):
        self.old_key()
        result = store.migrate(self.c, self.data, protector=self.crypt)
        self.c.commit()
        self.assertEqual(result['migrated'], ['deepseek_api_key'])
        self.assertFalse(result['history_cleanup_guaranteed'])
        self.assertEqual(json.loads(self.c.execute('SELECT value FROM settings').fetchone()[0]), '')
        self.assertEqual(store.load(self.data, 'deepseek_api_key', protector=self.crypt), self.secret)
        before = store.path(self.data).read_bytes()
        self.assertEqual(store.migrate(self.c, self.data, protector=self.crypt)['migrated'], [])
        self.assertEqual(store.path(self.data).read_bytes(), before)

    def test_failed_encryption_preserves_legacy_key_and_does_not_leak_error(self):
        self.old_key()
        class Broken(TestProtector):
            def protect(inner, raw):
                raise RuntimeError(raw.decode())
        with self.assertRaises(store.SecretStoreError) as caught:
            store.migrate(self.c, self.data, protector=Broken())
        self.assertNotIn(self.secret, str(caught.exception))
        self.assertEqual(json.loads(self.c.execute('SELECT value FROM settings').fetchone()[0]), self.secret)
        self.assertFalse(store.path(self.data).exists())

    def test_failed_roundtrip_does_not_replace_prior_ciphertext(self):
        store.save(self.data, 'deepseek_api_key', self.secret, protector=self.crypt)
        before = store.path(self.data).read_bytes()
        class Broken(TestProtector):
            def protect(inner, value):
                return b'test-only:bad-roundtrip'
        with self.assertRaises(store.SecretStoreError):
            store.save(self.data, 'deepseek_api_key', 'replacement', protector=Broken())
        self.assertEqual(store.path(self.data).read_bytes(), before)
        self.assertEqual(store.load(self.data, 'deepseek_api_key', protector=self.crypt), self.secret)

    def test_failed_atomic_write_preserves_prior_ciphertext(self):
        store.save(self.data, 'deepseek_api_key', self.secret, protector=self.crypt)
        before = store.path(self.data).read_bytes()
        with patch.object(store, '_atomic_write', side_effect=OSError(self.secret)):
            with self.assertRaises(store.SecretStoreError) as caught:
                store.save(self.data, 'deepseek_api_key', 'replacement', protector=self.crypt)
        self.assertNotIn(self.secret, str(caught.exception))
        self.assertEqual(store.path(self.data).read_bytes(), before)

    def test_readback_corruption_restores_previous_ciphertext(self):
        store.save(self.data, 'deepseek_api_key', self.secret, protector=self.crypt)
        before = store.path(self.data).read_bytes()
        original_write = store._atomic_write
        writes = []
        def damaged_once(p, raw):
            writes.append(p)
            original_write(p, b'{broken' if len(writes) == 1 else raw)
        with patch.object(store, '_atomic_write', side_effect=damaged_once):
            with self.assertRaises(store.SecretStoreError):
                store.save(self.data, 'deepseek_api_key', 'replacement', protector=self.crypt)
        self.assertEqual(store.path(self.data).read_bytes(), before)
        self.assertEqual(store.load(self.data, 'deepseek_api_key', protector=self.crypt), self.secret)

    def test_corrupt_or_wrong_user_store_fails_closed_even_with_empty_db(self):
        self.old_key('')
        store.path(self.data).parent.mkdir()
        store.path(self.data).write_text(json.dumps({'format': store._FORMAT,
            'keys': {'deepseek_api_key': base64.b64encode(b'wrong-user').decode()}}))
        with self.assertRaises(store.SecretStoreError):
            store.migrate(self.c, self.data, protector=self.crypt)
        state = store.status(self.data, protector=self.crypt)
        self.assertFalse(state['readable'])
        self.assertNotIn(self.secret, json.dumps(state))

    def test_malformed_store_is_not_silently_overwritten(self):
        store.path(self.data).parent.mkdir()
        store.path(self.data).write_text('malformed ' + self.secret)
        with self.assertRaises(store.SecretStoreError) as caught:
            store.save(self.data, 'deepseek_api_key', 'new', protector=self.crypt)
        self.assertNotIn(self.secret, str(caught.exception))
        self.assertEqual(store.path(self.data).read_text(), 'malformed ' + self.secret)

    def test_invalid_legacy_value_is_not_discarded(self):
        self.c.execute('INSERT INTO settings VALUES(?, ?)', ('deepseek_api_key', '{broken'))
        with self.assertRaises(store.SecretStoreError):
            store.migrate(self.c, self.data, protector=self.crypt)
        self.assertEqual(self.c.execute('SELECT value FROM settings').fetchone()[0], '{broken')

    def test_rollback_can_repeat_migration_without_key_loss(self):
        self.old_key()
        store.migrate(self.c, self.data, protector=self.crypt)
        self.c.rollback()
        self.assertEqual(json.loads(self.c.execute('SELECT value FROM settings').fetchone()[0]), self.secret)
        store.migrate(self.c, self.data, protector=self.crypt)
        self.c.commit()
        self.assertEqual(store.load(self.data, 'deepseek_api_key', protector=self.crypt), self.secret)

    def test_backup_copy_omits_secret_and_preserves_source(self):
        self.old_key()
        self.c.execute('INSERT INTO settings VALUES(?, ?)', ('daily_limit', '60'))
        self.c.commit()
        target = self.data / 'export.sqlite3'
        with closing(sqlite3.connect(target)) as copy:
            self.c.backup(copy)
            store.sanitize_backup(copy)
            self.assertIsNone(copy.execute('SELECT value FROM settings WHERE key=?', ('deepseek_api_key',)).fetchone())
            self.assertEqual(copy.execute('SELECT value FROM settings WHERE key=?', ('daily_limit',)).fetchone()[0], '60')
        self.assertNotIn(self.secret.encode(), target.read_bytes())
        self.assertEqual(json.loads(self.c.execute('SELECT value FROM settings WHERE key=?', ('deepseek_api_key',)).fetchone()[0]), self.secret)

    def test_public_status_never_returns_key_material(self):
        store.save(self.data, 'deepseek_api_key', self.secret, protector=self.crypt)
        state = store.status(self.data, protector=self.crypt)
        self.assertTrue(state['configured']['deepseek_api_key'])
        self.assertFalse(state['backup_included'])
        self.assertNotIn(self.secret, json.dumps(state))

    def test_non_windows_has_no_implicit_plaintext_fallback(self):
        with patch.object(store.os, 'name', 'posix'):
            with self.assertRaises(store.SecretStoreError):
                store.WindowsDPAPI()
        # Explicitly injecting a test protector remains possible on any OS.
        store.save(self.data, 'deepseek_api_key', self.secret, protector=self.crypt)

    def test_unknown_keys_and_non_string_values_rejected(self):
        with self.assertRaises(store.SecretStoreError):
            store.save(self.data, 'unknown', self.secret, protector=self.crypt)
        with self.assertRaises(store.SecretStoreError):
            store.save(self.data, 'deepseek_api_key', {'secret': self.secret}, protector=self.crypt)

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI requires Windows')
    def test_real_windows_dpapi_migration_roundtrip_and_backup(self):
        self.old_key()
        store.migrate(self.c, self.data)
        self.c.commit()
        self.assertEqual(store.load(self.data, 'deepseek_api_key'), self.secret)
        raw = store.path(self.data).read_bytes()
        self.assertNotIn(self.secret.encode(), raw)
        decoded_cipher = base64.b64decode(json.loads(raw)['keys']['deepseek_api_key'])
        self.assertNotIn(self.secret.encode(), decoded_cipher)
        backup = self.data / 'real-dpapi-export.sqlite3'
        with closing(sqlite3.connect(backup)) as target:
            self.c.backup(target)
            store.sanitize_backup(target)
        self.assertNotIn(self.secret.encode(), backup.read_bytes())
        self.assertTrue(store.status(self.data)['readable'])

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI requires Windows')
    def test_real_dpapi_tamper_fails_and_explicit_replacement_recovers(self):
        store.save(self.data, 'deepseek_api_key', self.secret)
        doc = json.loads(store.path(self.data).read_text('utf-8'))
        cipher = bytearray(base64.b64decode(doc['keys']['deepseek_api_key']))
        cipher[-1] ^= 0x01
        doc['keys']['deepseek_api_key'] = base64.b64encode(cipher).decode('ascii')
        store.path(self.data).write_text(json.dumps(doc), 'utf-8')
        with self.assertRaises(store.SecretStoreError):
            store.load(self.data, 'deepseek_api_key')
        self.assertFalse(store.status(self.data)['readable'])
        store.save(self.data, 'deepseek_api_key', 'sk-new-isolated-test')
        self.assertEqual(store.load(self.data, 'deepseek_api_key'), 'sk-new-isolated-test')


if __name__ == '__main__':
    unittest.main()
