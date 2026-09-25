"""Allowlist, confidentiality and tamper checks over fictional source fixtures."""
import hashlib
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import build_miniprogram_package as package


class MiniprogramPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mini-package-fixture-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'source'
        self.root.mkdir()
        self.dest = Path(self.temp.name) / 'package.zip'
        self.root_patch = patch.object(package, 'ROOT', self.root)
        self.root_patch.start(); self.addCleanup(self.root_patch.stop)
        for name in package.ROOT_FILES:
            self.write('miniprogram/' + name, b'{}' if name.endswith('.json') else b'// fictional development source\n')
        self.write('miniprogram/pages/today/index.js', b'Page({});')
        self.write('miniprogram/pages/today/index.wxml', '<view>虚构界面</view>'.encode())
        self.write('miniprogram/utils/api.js', b'module.exports={};')
        for name in package.DOCS:
            self.write('docs/miniprogram/' + name, b'# Fictional development instructions\n')

    def write(self, name, raw):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(raw)
        return file

    def read_members(self):
        with zipfile.ZipFile(self.dest) as archive:
            return {item.filename: archive.read(item) for item in archive.infolist()}

    def rewritten(self, values):
        other = Path(self.temp.name) / 'modified.zip'
        with zipfile.ZipFile(other, 'x', zipfile.ZIP_DEFLATED) as archive:
            for name, value in values.items():
                archive.writestr(name, value)
        return other

    def test_expected_sources_docs_and_manifest_match(self):
        result = package.build(self.dest)
        values = self.read_members()
        manifest = json.loads(values[package.ARCHIVE_ROOT + '/release-manifest.json'])
        self.assertEqual(manifest['version'], package.APP_VERSION)
        self.assertFalse(manifest['contains_credentials']); self.assertFalse(manifest['backend_included'])
        self.assertEqual(result['files'], len(values)); self.assertEqual(result['verified_files'], len(values) - 1)
        for name, digest in manifest['files'].items():
            self.assertEqual(hashlib.sha256(values[package.ARCHIVE_ROOT + '/' + name]).hexdigest(), digest)
        self.assertEqual(result, package.verify_package(self.dest))

    def test_private_configs_tests_dependencies_and_runtime_excluded(self):
        # Build a synthetic credential marker; never store a real credential.
        private = b"sk-" + b"A" * 40
        for name in ('project.private.config.json', 'config.local.js', 'tests/fixture.js', 'node_modules/dependency/main.js', 'pages/today/tests/private.js', 'utils/config.local.js', 'utils/debug.test.js', 'utils/.env.js', 'utils/node_modules/private.js', 'assets/runtime/private.json'):
            self.write('miniprogram/' + name, private)
        self.write('data/private.json', private)
        self.write('docs/miniprogram/PRIVATE.md', private)
        package.build(self.dest)
        values = self.read_members()
        self.assertFalse(any(private in raw for raw in values.values()))

    def test_credentials_in_allowed_text_abort_before_zip(self):
        self.write('miniprogram/utils/keys.js', b'const key="sk-' + b'A' * 30 + b'";')
        with self.assertRaisesRegex(ValueError, '密钥'):
            package.build(self.dest)
        self.assertFalse(self.dest.exists())

    def test_images_are_allowlisted_binary_and_not_text_scanned(self):
        image = b'\x89PNG\r\n\x1a\n' + b'sk-' + b'A' * 30
        self.write('miniprogram/assets/illustration.png', image)
        package.build(self.dest)
        self.assertEqual(self.read_members()[package.ARCHIVE_ROOT + '/miniprogram/assets/illustration.png'], image)

    def test_existing_output_is_never_overwritten(self):
        self.dest.write_bytes(b'keep original')
        with self.assertRaises(FileExistsError):
            package.build(self.dest)
        self.assertEqual(self.dest.read_bytes(), b'keep original')

    def test_source_symlink_rejected(self):
        linked = self.root / 'miniprogram/utils/linked.js'
        try:
            linked.symlink_to(self.root / 'miniprogram/app.js')
        except OSError:
            # Some Windows hosts lack symlink permission; assert detection of the
            # corresponding reparse-point lstat flag instead of silently skipping.
            original = Path.lstat
            from types import SimpleNamespace
            def linked_stat(path, *args, **kwargs):
                if path == linked:
                    return SimpleNamespace(st_mode=0o100644, st_file_attributes=0x400)
                return original(path, *args, **kwargs)
            linked.write_text('fake link fixture', encoding='utf-8')
            with patch.object(Path, 'lstat', linked_stat):
                with self.assertRaisesRegex(ValueError, '符号链接'):
                    package.build(self.dest)
        else:
            with self.assertRaisesRegex(ValueError, '符号链接'):
                package.build(self.dest)

    def test_dangerous_paths_are_rejected(self):
        for name in ('../secret.js', '/root/app.js', 'miniprogram/../secret.js', 'miniprogram//app.js', 'C:/private.json', 'miniprogram\\private.js', './miniprogram/app.js'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                package.safe_name(name)
        package.build(self.dest)
        values = self.read_members(); values[package.ARCHIVE_ROOT + '/../private.js'] = b'unsafe'
        with self.assertRaises(ValueError):
            package.verify_package(self.rewritten(values))

    def test_changed_hash_extra_file_and_manifest_omission_rejected(self):
        package.build(self.dest)
        original = self.read_members()
        values = dict(original); values[package.ARCHIVE_ROOT + '/miniprogram/app.js'] += b'changed'
        with self.assertRaisesRegex(ValueError, '校验失败'):
            package.verify_package(self.rewritten(values))
        (Path(self.temp.name) / 'modified.zip').unlink()
        values = dict(original); values[package.ARCHIVE_ROOT + '/miniprogram/utils/added.js'] = b'unlisted'
        with self.assertRaisesRegex(ValueError, '集合不一致'):
            package.verify_package(self.rewritten(values))
        (Path(self.temp.name) / 'modified.zip').unlink()
        values = dict(original); del values[package.ARCHIVE_ROOT + '/release-manifest.json']
        with self.assertRaisesRegex(ValueError, '清单缺失'):
            package.verify_package(self.rewritten(values))

    def test_missing_required_source_aborts(self):
        (self.root / 'miniprogram/app.json').unlink()
        with self.assertRaises(FileNotFoundError):
            package.build(self.dest)
        self.assertFalse(self.dest.exists())

    def test_received_archive_rejects_symlink_metadata(self):
        package.build(self.dest)
        values = self.read_members()
        other = Path(self.temp.name) / 'linked.zip'
        with zipfile.ZipFile(other, 'x') as archive:
            for name, raw in values.items():
                if name.endswith('/miniprogram/app.js'):
                    entry = zipfile.ZipInfo(name)
                    entry.create_system = 3
                    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                    archive.writestr(entry, raw)
                else:
                    archive.writestr(name, raw)
        with self.assertRaisesRegex(ValueError, '非普通文件'):
            package.verify_package(other)

    def test_received_archive_cannot_add_private_file_even_with_matching_hash(self):
        package.build(self.dest)
        values = self.read_members()
        manifest_name = package.ARCHIVE_ROOT + '/release-manifest.json'
        manifest = json.loads(values[manifest_name])
        private_name = 'miniprogram/project.private.config.json'
        raw = b'{"private":"do not ship"}'
        values[package.ARCHIVE_ROOT + '/' + private_name] = raw
        manifest['files'][private_name] = hashlib.sha256(raw).hexdigest()
        values[manifest_name] = json.dumps(manifest).encode()
        with self.assertRaisesRegex(ValueError, '非允许文件'):
            package.verify_package(self.rewritten(values))


if __name__ == '__main__':
    unittest.main()
