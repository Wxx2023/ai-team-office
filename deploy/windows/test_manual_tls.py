"""Offline synthetic checks; no real certificates, listeners, accounts or tasks.

Keypair cases use a locally installed OpenSSL executable only to create disposable
self-signed fixtures. The deployed helper itself uses only the Python stdlib.
"""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('stage_manual_tls', HERE / 'stage_manual_tls.py')
manual = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manual)
deploy = manual.deployment_module(HERE)
OPENSSL = shutil.which('openssl') or (r'C:\Program Files\Git\usr\bin\openssl.exe' if Path(r'C:\Program Files\Git\usr\bin\openssl.exe').is_file() else None)


class ManualFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ai-office-manual-tls-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'instance'
        self.config = deploy.prepare(self.root, 'api.example.com', 8878)
        self.marker = self.root / deploy.MARKER
        self.original = self.root / 'Caddyfile'
        self.candidate = self.root / manual.CANDIDATE

    def stage(self):
        return manual.stage(self.marker, HERE)

    def check(self):
        return manual.check(self.marker, HERE)


class ManualTlsTests(ManualFixture):
    def test_pilot_package_contains_manual_switch_runtime_dependency(self):
        # Build only a temporary synthetic package. Other release assets are
        # placeholders; exercise the actual builder allowlist and ZIP output.
        sys.path.insert(0, str(deploy.SOURCE))
        try:
            import build_pilot_package as package
        finally:
            sys.path.pop(0)
        destination = Path(self.temp.name) / 'synthetic-release.zip'
        original_read = Path.read_bytes
        source = (HERE / 'stage_manual_tls.py').read_bytes()
        def fixture_bytes(path):
            if path == destination:
                return original_read(path)
            if path == HERE / 'stage_manual_tls.py':
                return source
            return b'# Synthetic release fixture\n'
        with patch.object(Path, 'read_bytes', fixture_bytes):
            package.build(destination, office_3d=False)
        with zipfile.ZipFile(destination) as archive:
            prefix = '\u4f01\u4e1aAI\u56e2\u961f\u5de5\u4f5c\u53f0/deploy/windows/'
            self.assertEqual(archive.read(prefix + 'stage_manual_tls.py'), source)
            for name in ('Register-InstanceTasks.ps1', 'Test-ServicePreflight.ps1', 'ServiceSetup.Common.ps1'):
                self.assertIn(prefix + name, archive.namelist())

    def test_stage_changes_only_two_lines_and_leaves_original_bytes(self):
        before = self.original.read_bytes()
        target, created = self.stage()
        self.assertTrue(created)
        self.assertEqual(target, self.candidate)
        self.assertEqual(self.original.read_bytes(), before)
        rendered = target.read_text(encoding='utf-8')
        cert = (self.root / manual.CERTIFICATE).as_posix()
        key = (self.root / manual.PRIVATE_KEY).as_posix()
        self.assertEqual(rendered.count('    auto_https disable_certs\n'), 1)
        tls = f'    tls "{cert}" "{key}"\n'
        self.assertEqual(rendered.count(tls), 1)
        self.assertEqual(rendered.replace('    auto_https disable_certs\n', '').replace(tls, ''), deploy.caddyfile(self.config))
        self.assertFalse((self.root / manual.PRIVATE_KEY).exists())
        self.assertFalse((self.root / 'certificates' / 'manual').exists())

    def test_identical_candidate_is_idempotent(self):
        self.stage()
        before = self.candidate.stat().st_mtime_ns
        self.assertEqual(self.stage(), (self.candidate, False))
        self.assertEqual(self.candidate.stat().st_mtime_ns, before)

    def test_existing_different_candidate_is_not_overwritten(self):
        self.candidate.write_text('unreviewed fixture', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'no file was overwritten'):
            self.stage()
        self.assertEqual(self.candidate.read_text(), 'unreviewed fixture')

    def test_original_modification_rejected_before_candidate_creation(self):
        self.original.write_text('unreviewed fixture', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Original Caddyfile differs'):
            self.stage()
        self.assertFalse(self.candidate.exists())

    def test_candidate_modification_and_missing_certificate_rejected(self):
        with self.assertRaises(ValueError):
            self.check()
        self.stage()
        with self.assertRaises(ValueError):
            self.check()
        self.candidate.write_text(self.candidate.read_text() + '\n:443 { respond unsafe }\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'deterministic allowed configuration'):
            self.check()

    def test_configuration_marker_cannot_be_copied_elsewhere(self):
        copied = Path(self.temp.name) / 'config.json'
        copied.write_bytes(self.marker.read_bytes())
        with self.assertRaisesRegex(ValueError, 'marker in its own instance'):
            manual.stage(copied, HERE)

    def test_paths_reject_traversal_escape_and_injection(self):
        for value in ('relative', self.root / '..' / 'outside', str(self.root) + '\n', str(self.root) + '"', str(self.root) + '*'):
            with self.subTest(value=str(value)), self.assertRaises(ValueError):
                manual.checked_path(value, required=False)
        with self.assertRaisesRegex(ValueError, 'leaves this instance'):
            manual.checked_path(Path(self.temp.name), root=self.root)
        if os.name == 'nt':
            for value in (str(self.marker) + ':stream', str(self.root) + '.', str(self.root) + ' ', r'\\host\share\file'):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    manual.checked_path(value, required=False)

    def test_hardlinked_candidate_and_private_key_rejected(self):
        outside = Path(self.temp.name) / 'outside.txt'
        outside.write_text('synthetic fixture', encoding='utf-8')
        os.link(outside, self.candidate)
        with self.assertRaisesRegex(ValueError, 'Hard-linked'):
            self.stage()
        self.candidate.unlink()
        self.stage()
        key = self.root / manual.PRIVATE_KEY
        key.parent.mkdir()
        os.link(outside, key)
        with self.assertRaisesRegex(ValueError, 'Hard-linked'):
            self.check()
        self.assertEqual(outside.read_text(), 'synthetic fixture')

    def test_junction_or_symlink_certificate_directory_rejected(self):
        outside = Path(self.temp.name) / 'outside'
        outside.mkdir()
        link = self.root / 'certificates' / 'manual'
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            if os.name != 'nt':
                raise
            env = dict(os.environ, AI_OFFICE_TEST_LINK=str(link), AI_OFFICE_TEST_TARGET=str(outside))
            result = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                '$ErrorActionPreference="Stop"; New-Item -ItemType Junction -Path $env:AI_OFFICE_TEST_LINK -Target $env:AI_OFFICE_TEST_TARGET | Out-Null'],
                env=env, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, 'Cannot create isolated test junction')
        try:
            with self.assertRaisesRegex(ValueError, 'Links and reparse'):
                self.stage()
            self.assertEqual(list(outside.iterdir()), [])
        finally:
            # Remove this verified temporary link entry only, never its target.
            link.unlink() if link.is_symlink() else link.rmdir()

    def test_ops_copy_uses_explicit_original_source_directory(self):
        ops = Path(self.temp.name) / 'ops'
        ops.mkdir()
        helper = ops / 'stage_manual_tls.py'
        shutil.copyfile(HERE / helper.name, helper)
        result = subprocess.run([sys.executable, '-B', str(helper), 'stage', '--config', str(self.marker),
            '--source-deployment-dir', str(HERE)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Original Caddyfile unchanged', result.stdout)
        self.assertTrue(self.candidate.is_file())


@unittest.skipUnless(OPENSSL, 'OpenSSL is needed only to generate disposable synthetic test certificates')
class KeypairTests(ManualFixture):
    @classmethod
    def setUpClass(cls):
        cls.pairs = tempfile.TemporaryDirectory(prefix='ai-office-fictional-keypair-')
        cls.addClassCleanup(cls.pairs.cleanup)
        for number in (1, 2):
            base = Path(cls.pairs.name) / str(number)
            base.mkdir()
            result = subprocess.run([OPENSSL, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                '-keyout', str(base / 'key.pem'), '-out', str(base / 'cert.pem'), '-days', '1',
                '-subj', '/CN=api.example.com', '-addext', 'subjectAltName=DNS:api.example.com'],
                capture_output=True, timeout=30)
            if result.returncode:
                raise AssertionError('Disposable fixture generation failed; no key material displayed')

    def install_pair(self, key_number=1):
        cert = self.root / manual.CERTIFICATE
        key = self.root / manual.PRIVATE_KEY
        cert.parent.mkdir()
        shutil.copyfile(Path(self.pairs.name) / '1' / 'cert.pem', cert)
        shutil.copyfile(Path(self.pairs.name) / str(key_number) / 'key.pem', key)

    def test_synthetic_selfsigned_pair_loads_without_public_trust_claim(self):
        self.stage()
        self.install_pair()
        self.assertEqual(self.check(), self.candidate)
        result = subprocess.run([sys.executable, '-B', str(HERE / 'stage_manual_tls.py'), 'check',
            '--config', str(self.marker), '--source-deployment-dir', str(HERE)],
            capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('public trust and revocation are NOT verified', result.stdout)
        self.assertNotIn('PRIVATE KEY', result.stdout + result.stderr)

    def test_mismatched_key_is_rejected_without_outputting_key(self):
        self.stage()
        self.install_pair(key_number=2)
        with self.assertRaisesRegex(ValueError, 'loading failed; no file contents'):
            self.check()

    def test_invalid_and_oversized_key_are_rejected(self):
        self.stage()
        self.install_pair()
        key = self.root / manual.PRIVATE_KEY
        key.write_text('synthetic-private-content-not-for-output', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, r'^Certificate/private-key loading failed; no file contents are displayed\.$'):
            self.check()
        key.write_bytes(b'x' * (128 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, 'size limit'):
            self.check()


if __name__ == '__main__':
    unittest.main()
