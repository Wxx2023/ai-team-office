"""Exercise the exact verifier embedded in the cloud PowerShell bootstrap."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).with_name('Bootstrap-TencentWindows.ps1').read_text(encoding='utf-8')
VERIFIER = SCRIPT.split("$verifySource = @'\n", 1)[1].split("\n'@", 1)[0]
OFFLINE_VERIFIER = SCRIPT.split("$verifyOffline = @'\n", 1)[1].split("\n'@", 1)[0]
OFFLINE_ZIP = Path(__file__).resolve().parents[2] / 'artifacts' / '云部署依赖-20260925' / 'ai-office-python313-win64-offline-deps-20260925.zip'
PREFIX = 'reviewed-source/'
REQUIRED = ('server.py', 'requirements.txt', 'secret_store.py', 'office_mobile.py',
            'deploy/windows/prepare_instance.py', 'deploy/windows/run_instance.py')


class BootstrapVerifierTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ai-office-bootstrap-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dest = self.root / 'app'
        self.zip = self.root / 'source.zip'

    def make(self, extra=None, remove=None, manifest_change=None, info=None):
        files = {n: b'# synthetic test fixture\n' for n in REQUIRED if n != remove}
        files.update(extra or {})
        manifest = {'version': 'fixture', 'contains_customer_data': False,
                    'contains_credentials': False,
                    'files': {n: hashlib.sha256(v).hexdigest() for n, v in files.items()}}
        if manifest_change:
            manifest_change(manifest)
        with zipfile.ZipFile(self.zip, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(PREFIX + name, data)
            z.writestr(PREFIX + 'release-manifest.json', json.dumps(manifest))
            if info:
                z.writestr(info, 'server.py')
        return hashlib.sha256(self.zip.read_bytes()).hexdigest()

    def run_verifier(self, expected, mode='check'):
        return subprocess.run([sys.executable, '-I', '-S', '-c', VERIFIER, str(self.zip),
                               expected, str(self.dest), mode], capture_output=True, text=True, timeout=10)

    def run_powershell(self, text, arguments=(), executable='powershell.exe'):
        if sys.platform != 'win32' or not shutil.which(executable):
            self.skipTest('Actual Windows PowerShell executable required')
        script = self.root / 'actual-powershell.ps1'
        script.write_text(text, encoding='utf-8-sig')
        env = dict(os.environ)
        if Path(executable).name.lower() == 'powershell.exe':
            # Do not inherit PowerShell 7's module search path into PowerShell 5.1.
            env['PSModulePath'] = str(Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/Modules') + ';' + str(Path(os.environ['ProgramFiles']) / 'WindowsPowerShell/Modules')
        return subprocess.run([executable, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script), *arguments],
                              env=env, capture_output=True, text=True, timeout=30)

    def full_check(self, extra=(), executable='powershell.exe'):
        digest = self.make()
        isolated = SCRIPT.replace('C:\\AI-Office', str(self.root / 'isolated-install'))
        return self.run_powershell(isolated, ('-SourceZip', str(self.zip), '-SourceSha256', digest,
                                            '-PythonPath', sys.executable, '-CheckOnly', *extra), executable)

    def test_powershell51_runtime_check_preserves_python_quotes(self):
        function = 'function Test-Python' + SCRIPT.split('function Test-Python', 1)[1].split('\nif (-not [Environment]', 1)[0]
        checked = self.run_powershell("if ($PSVersionTable.PSVersion.Major -ne 5) { throw 'PowerShell 5 required' }\n" + function +
            "\nif (-not (Test-Python '" + sys.executable.replace("'", "''") + "')) { throw 'Runtime rejected' }\n'RUNTIME_OK'")
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn('RUNTIME_OK', checked.stdout)

    def test_powershell51_source_verifier_preserves_quotes(self):
        digest = self.make()
        values = {'PythonPath': sys.executable, 'zipPath': str(self.zip), 'SourceSha256': digest,
                  'appDir': str(self.dest), 'verifyMode': 'check'}
        text = '\n'.join('$' + k + "='" + v.replace("'", "''") + "'" for k, v in values.items())
        invocation = next(line for line in SCRIPT.splitlines() if line.startswith('$verifySource |'))
        text += "\n$verifySource = @'\n" + VERIFIER + "\n'@\n" + invocation + '\nexit $LASTEXITCODE\n'
        checked = self.run_powershell(text)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn('"ok": true', checked.stdout)
        self.assertFalse(self.dest.exists())

    def test_powershell51_complete_checkonly_does_not_install(self):
        checked = self.full_check()
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn('Read-only package/runtime checks passed', checked.stdout)
        self.assertFalse((self.root / 'isolated-install').exists())

    def test_powershell7_complete_checkonly_does_not_install(self):
        checked = self.full_check(executable='pwsh.exe')
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertFalse((self.root / 'isolated-install').exists())

    def test_offline_parameters_must_be_paired(self):
        for extra in (('-OfflineDependenciesZip', str(self.zip)), ('-OfflineDependenciesSha256', '0' * 64)):
            with self.subTest(extra=extra[0]):
                checked = self.full_check(extra)
                self.assertNotEqual(checked.returncode, 0)
                self.assertIn('must be supplied together', checked.stderr)
                self.assertFalse((self.root / 'isolated-install').exists())

    def test_powershell51_offline_hash_mismatch_prevents_install(self):
        checked = self.full_check(('-OfflineDependenciesZip', str(self.zip), '-OfflineDependenciesSha256', '0' * 64))
        self.assertNotEqual(checked.returncode, 0)
        self.assertIn('Offline dependencies ZIP SHA256 mismatch', checked.stderr)
        self.assertFalse((self.root / 'isolated-install').exists())

    @unittest.skipUnless(OFFLINE_ZIP.is_file(), 'Verified offline archive is a local artifact, not source-controlled')
    def test_powershell51_complete_checkonly_with_reviewed_offline_archive(self):
        checked = self.full_check(('-OfflineDependenciesZip', str(OFFLINE_ZIP), '-OfflineDependenciesSha256', hashlib.sha256(OFFLINE_ZIP.read_bytes()).hexdigest()))
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn('"offline_files": 7', checked.stdout)
        self.assertIn('Read-only package/runtime checks passed', checked.stdout)
        self.assertFalse((self.root / 'isolated-install').exists())

    def test_check_is_read_only_and_extract_matches(self):
        digest = self.make()
        checked = self.run_verifier(digest)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertFalse(self.dest.exists())
        extracted = self.run_verifier(digest, 'extract')
        self.assertEqual(extracted.returncode, 0, extracted.stderr)
        self.assertEqual((self.dest / 'server.py').read_bytes(), b'# synthetic test fixture\n')
        refused = self.run_verifier(digest, 'extract')
        self.assertNotEqual(refused.returncode, 0)

    def test_bad_external_hash_rejected(self):
        self.make()
        self.assertNotEqual(self.run_verifier('0' * 64).returncode, 0)
        self.assertFalse(self.dest.exists())

    def test_manifest_digest_rejected(self):
        digest = self.make(manifest_change=lambda m: m['files'].__setitem__('server.py', '0' * 64))
        self.assertNotEqual(self.run_verifier(digest).returncode, 0)

    def test_private_data_declaration_rejected(self):
        digest = self.make(manifest_change=lambda m: m.__setitem__('contains_credentials', True))
        self.assertNotEqual(self.run_verifier(digest).returncode, 0)

    def test_paths_and_private_artifacts_rejected(self):
        for name in ('../escape.py', 'deep/../../escape.py', 'C:/escape.py', 'back\\slash.py',
                     'data/settings.json', 'protected/key.json', '.env.local', 'con.py',
                     'trailing./value.py', 'logs/private.txt', 'payload.exe', 'company.sqlite3',
                     'credentials.json', 'config.local.js', 'wildcard?.py'):
            with self.subTest(name=name):
                digest = self.make(extra={name: b'fixture'})
                self.assertNotEqual(self.run_verifier(digest).returncode, 0)
                self.assertFalse(self.dest.exists())

    def test_case_insensitive_collision_rejected(self):
        digest = self.make(extra={'Server.py': b'collision'})
        self.assertNotEqual(self.run_verifier(digest).returncode, 0)

    def test_zip_symlink_rejected(self):
        link = zipfile.ZipInfo(PREFIX + 'linked.py')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        digest = self.make(info=link)
        self.assertNotEqual(self.run_verifier(digest).returncode, 0)

    def test_missing_deployment_module_rejected(self):
        digest = self.make(remove='deploy/windows/run_instance.py')
        self.assertNotEqual(self.run_verifier(digest).returncode, 0)

    def test_powershell_syntax(self):
        if sys.platform != 'win32':
            self.skipTest('Windows PowerShell parser required')
        script = Path(__file__).with_name('Bootstrap-TencentWindows.ps1')
        import os
        env = dict(os.environ, AI_OFFICE_BOOTSTRAP_PARSE=str(script))
        checked = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
            '$t=$null;$e=$null;[System.Management.Automation.Language.Parser]::ParseFile($env:AI_OFFICE_BOOTSTRAP_PARSE,[ref]$t,[ref]$e)|Out-Null;if($e.Count){$e|ForEach-Object{$_.Message};exit 1}'],
            env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)


@unittest.skipUnless(OFFLINE_ZIP.is_file(), 'Verified offline archive is a local artifact, not source-controlled')
class OfflineArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ai-office-offline-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dest = self.root / 'offline'
        self.zip = self.root / 'offline.zip'
        with zipfile.ZipFile(OFFLINE_ZIP) as z:
            self.files = {name: z.read(name) for name in z.namelist()}

    def make(self, replacements=None, *, rebuild_sums=False, remove=None, extra_info=None):
        files = dict(self.files)
        files.update(replacements or {})
        if remove:
            files.pop(remove)
        if rebuild_sums:
            files['SHA256SUMS.txt'] = ''.join(hashlib.sha256(value).hexdigest() + '  ' + name + '\n' for name, value in sorted(files.items()) if name != 'SHA256SUMS.txt').encode()
        with zipfile.ZipFile(self.zip, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, value in files.items():
                if extra_info and name == extra_info.filename:
                    z.writestr(extra_info, value)
                else:
                    z.writestr(name, value)
        return hashlib.sha256(self.zip.read_bytes()).hexdigest()

    def run_verifier(self, digest, mode='check'):
        return subprocess.run([sys.executable, '-I', '-S', '-c', OFFLINE_VERIFIER, str(self.zip), digest, str(self.dest), mode],
                              capture_output=True, text=True, timeout=10)

    def test_official_archive_check_extract_and_no_overwrite(self):
        digest = self.make()
        checked = self.run_verifier(digest)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertFalse(self.dest.exists())
        extracted = self.run_verifier(digest, 'extract')
        self.assertEqual(extracted.returncode, 0, extracted.stderr)
        for name, value in self.files.items():
            self.assertEqual((self.dest / name).read_bytes(), value)
        self.assertNotEqual(self.run_verifier(digest, 'extract').returncode, 0)

    def test_external_hash_mismatch(self):
        self.make()
        self.assertNotEqual(self.run_verifier('0' * 64).returncode, 0)
        self.assertFalse(self.dest.exists())

    def test_unexpected_and_traversal_paths_rejected_before_extract(self):
        for name in ('../escape.py', 'wheels/unapproved.whl', 'credentials.json', 'wheels/../README.md'):
            with self.subTest(name=name):
                digest = self.make({name: b'unsafe'})
                checked = self.run_verifier(digest, 'extract')
                self.assertNotEqual(checked.returncode, 0)
                self.assertFalse(self.dest.exists())

    def test_missing_file_rejected(self):
        digest = self.make(remove='README.md')
        self.assertNotEqual(self.run_verifier(digest, 'extract').returncode, 0)
        self.assertFalse(self.dest.exists())

    def test_wheel_tampering_rejected_even_with_updated_manifest_sums(self):
        wheel = next(name for name in self.files if name.endswith('.whl'))
        digest = self.make({wheel: b'unreviewed bytes'}, rebuild_sums=True)
        checked = self.run_verifier(digest, 'extract')
        self.assertNotEqual(checked.returncode, 0)
        self.assertIn('Unreviewed wheel bytes', checked.stderr)
        self.assertFalse(self.dest.exists())

    def test_requirements_cannot_add_network_or_install_options(self):
        digest = self.make({'requirements-offline.txt': self.files['requirements-offline.txt'] + b'--extra-index-url https://example.invalid\n'}, rebuild_sums=True)
        checked = self.run_verifier(digest, 'extract')
        self.assertNotEqual(checked.returncode, 0)
        self.assertIn('without extra options', checked.stderr)
        self.assertFalse(self.dest.exists())

    def test_unofficial_source_manifest_rejected(self):
        manifest = json.loads(self.files['source-manifest.json'])
        manifest['files'][0]['source_url'] = 'https://example.invalid/wheel.whl'
        digest = self.make({'source-manifest.json': json.dumps(manifest).encode()}, rebuild_sums=True)
        self.assertNotEqual(self.run_verifier(digest, 'extract').returncode, 0)
        self.assertFalse(self.dest.exists())

    def test_zip_symlink_rejected(self):
        info = zipfile.ZipInfo('README.md')
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        digest = self.make(extra_info=info)
        self.assertNotEqual(self.run_verifier(digest, 'extract').returncode, 0)
        self.assertFalse(self.dest.exists())


if __name__ == '__main__':
    unittest.main()
