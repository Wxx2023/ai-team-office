"""Restore an AI Office export into an EMPTY independent DATA directory.

No server/model is started. All automation stays disabled until source paths are
checked in the UI. Original company documents are not included in an export.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
import inbox_backup

from company_profile import AUTOMATION_KEYS
from portability import APP_VERSION, check_compatibility, verify_files, strip_instance_credentials

MAX_ENTRIES = 10000
MAX_TOTAL = 512 * 1024 * 1024
MAX_DATABASE = 256 * 1024 * 1024
MAX_TEXT = 32 * 1024 * 1024
MAX_MARKDOWN = 4 * 1024 * 1024
MAX_RATIO = 500
ROOT_FILES = {'office.sqlite3', 'company-library.sqlite3', '任务清单.csv', '导出说明.txt', 'backup-manifest.json', 'source-backup-checklist.json'}
EXPECTED = {
    'office.sqlite3': {'settings': {'key', 'value'}, 'tasks': {'id', 'role', 'status', 'instruction'},
                       'events': {'id', 'task_id', 'kind'}, 'approvals': {'id', 'task_id', 'status'},
                       'candidate_notes': {'candidate_id'}, 'notes': {'id'}},
    'company-library.sqlite3': {'library_files': {'id', 'rel', 'path'},
                               'library_chunks': {'file_id', 'locator', 'body'}, 'library_meta': {'key', 'value'}},
}


class RestoreError(ValueError):
    pass


def _overlap(a, b):
    return a == b or a in b.parents or b in a.parents


def _path(value, label):
    p = Path(value).expanduser()
    if not p.is_absolute():
        raise RestoreError(label + '必须为绝对路径')
    for item in (p, *p.parents):
        if item.is_symlink() or (hasattr(item, 'is_junction') and item.is_junction()):
            raise RestoreError(label + '不可通过符号链接或目录联接')
    return p.resolve()


def _limit(name):
    if name.startswith('inbox/'):
        return inbox_backup.MAX_ATTACHMENT
    if name.endswith('.sqlite3'):
        return MAX_DATABASE
    if name.startswith('deliverables/'):
        return MAX_MARKDOWN
    return 4 * 1024 * 1024 if name == 'backup-manifest.json' else MAX_TEXT


def _entries(archive):
    entries = archive.infolist()
    if not entries or len(entries) > MAX_ENTRIES:
        raise RestoreError('备份条目数量为空或超过 10000 个上限')
    seen, total = set(), 0
    for item in entries:
        name = item.filename
        # Strict allowlist also rejects drive paths, ADS, backslashes and nesting.
        allowed = name in ROOT_FILES or bool(re.fullmatch(r'deliverables/[^/\\:.\x00-\x1f][^/\\:\x00-\x1f]*\.md', name)) \
            or bool(re.fullmatch(r'portable/(?:[a-z][a-z0-9_]*\.(?:json|csv)|README\.txt)', name)) \
            or bool(re.fullmatch(inbox_backup.ATTACHMENT_NAME, name))
        leaf = name.split('/')[-1]
        if not allowed or '..' in name.split('/') or leaf.endswith((' ', '.')) or item.is_dir():
            raise RestoreError('备份包含不允许的路径或文件')
        if re.match(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)', leaf, re.I):
            raise RestoreError('备份包含系统保留文件名')
        if name.casefold() in seen:
            raise RestoreError('备份包含重复或大小写冲突的条目')
        seen.add(name.casefold())
        mode = stat.S_IFMT(item.external_attr >> 16)
        if mode not in (0, stat.S_IFREG) or item.flag_bits & 1:
            raise RestoreError('不接受符号链接、特殊文件或加密 ZIP 条目')
        if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise RestoreError('只支持 STORE 或 DEFLATE 压缩的备份')
        total += item.file_size
        if item.file_size > _limit(name) or total > MAX_TOTAL:
            raise RestoreError('备份展开后超过单文件或总计 512 MiB 上限')
        if item.file_size and (not item.compress_size or item.file_size / item.compress_size > MAX_RATIO):
            raise RestoreError('备份压缩比例超过 500:1 上限')
    if 'office.sqlite3' not in seen:
        raise RestoreError('备份缺少 office.sqlite3')
    return entries


def _extract(archive, entries, staging):
    total = 0
    for item in entries:
        dest = staging / item.filename
        dest.parent.mkdir(exist_ok=True)
        count = 0
        with archive.open(item, 'r') as incoming, dest.open('xb') as outgoing:
            while True:
                chunk = incoming.read(65536)
                if not chunk:
                    break
                count += len(chunk)
                total += len(chunk)
                if count > _limit(item.filename) or count > item.file_size or total > MAX_TOTAL:
                    raise RestoreError('备份实际展开体积超出上限')
                outgoing.write(chunk)
        if count != item.file_size:
            raise RestoreError('备份条目长度不完整')


def _check_db(path):
    c = None
    try:
        c = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        with c:
            c.execute('PRAGMA trusted_schema=OFF')
            if c.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RestoreError(path.name + '完整性检查失败')
            if c.execute('PRAGMA foreign_key_check').fetchone():
                raise RestoreError(path.name + '外键检查失败')
            objects = c.execute('SELECT type,name,sql FROM sqlite_master').fetchall()
            if any(kind in ('trigger', 'view') or re.match(r'\s*CREATE\s+VIRTUAL\s+TABLE', sql or '', re.I)
                   for kind, _, sql in objects):
                raise RestoreError('当前版本备份不允许触发器、视图或虚拟表')
            tables = {name for kind, name, _ in objects if kind == 'table'}
            for name, required in EXPECTED[path.name].items():
                if name not in tables:
                    raise RestoreError(path.name + '缺少必需数据表：' + name)
                columns = {row[1] for row in c.execute('PRAGMA table_info("' + name + '")')}
                if not required <= columns:
                    raise RestoreError(path.name + '数据表字段不兼容：' + name)
    except sqlite3.Error:
        raise RestoreError(path.name + '不是可读取的有效 SQLite 备份') from None
    finally:
        if c is not None:
            c.close()


def _mapping(value, label, target, code):
    path = _path(value, label)
    if not path.is_dir():
        raise RestoreError(label + '必须为已另行恢复且存在的目录')
    if _overlap(path, target) or _overlap(path, code):
        raise RestoreError(label + '不得包含或位于引擎代码、目标 DATA 目录')
    return str(path)


def _prepare_database(staging, target, code, source_root, library_root):
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    db = sqlite3.connect(staging / 'office.sqlite3')
    try:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA secure_delete=ON')
        strip_instance_credentials(db)
        row = db.execute("SELECT value FROM settings WHERE key='company_profile'").fetchone()
        if row:
            try:
                profile = json.loads(row[0])
            except (ValueError, TypeError):
                raise RestoreError('备份公司初始化配置损坏') from None
            if not isinstance(profile, dict) or profile.get('status') not in ('ready', 'legacy') \
                    or not re.fullmatch(r'[0-9a-f]{32}', str(profile.get('profile_id', ''))):
                raise RestoreError('仅可恢复已配置企业的备份，或通过旧版根目录映射恢复')
        else:
            if not source_root or not library_root:
                raise RestoreError('旧版备份无企业配置，必须显式提供 --source-root 和 --library-root')
            profile = dict(schema_version=1, status='legacy', profile_id=uuid.uuid4().hex,
                           company_name='恢复企业（待登记）', industry='', admin_name='', created_at=stamp)
        for key, supplied in (('source_root', source_root), ('library_root', library_root)):
            if supplied:
                profile[key] = _mapping(supplied, key, target, code)
            elif not isinstance(profile.get(key), str) or not profile[key]:
                raise RestoreError('备份缺少资料根目录，请提供显式目录映射')
        # Existing mappings may not exist on the new computer: keep them pending.
        # Any unsafe overlap must still be rejected before starting this copy.
        roots = [Path(profile[k]) for k in ('source_root', 'library_root')]
        if any(not p.is_absolute() for p in roots) or _overlap(roots[0].resolve(), roots[1].resolve()) \
                or any(_overlap(p.resolve(), r) for p in roots for r in (target, code)):
            raise RestoreError('恢复后的公司资料目录重叠或不是安全的绝对路径')
        profile.update(restore_pending=True, restored_at=stamp, updated_at=stamp)
        # Strip known and future-looking credential settings without reading values.
        keys = [row[0] for row in db.execute('SELECT key FROM settings')]
        for key in keys:
            if re.search(r'api[_-]?key|secret|password|credential|(?:^|_)token(?:$|_)', key, re.I):
                db.execute('DELETE FROM settings WHERE key=?', (key,))
        values = {key: False for key in AUTOMATION_KEYS}
        values.update(restore_pending=True, company_profile=profile,
                      source_root=profile['source_root'], library_root=profile['library_root'])
        for key, value in values.items():
            db.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', (key, json.dumps(value, ensure_ascii=False)))
        db.commit()
        db.execute('PRAGMA journal_mode=DELETE')
        db.execute('VACUUM')
        db.commit()
    finally:
        db.close()
    library = staging / 'company-library.sqlite3'
    if library.exists() and library_root:
        c = sqlite3.connect(library)
        try:
            c.execute('PRAGMA trusted_schema=OFF')
            for ident, rel in c.execute('SELECT id,rel FROM library_files').fetchall():
                if not isinstance(rel, str) or '\\' in rel or ':' in rel or Path(rel).is_absolute() or '..' in Path(rel).parts:
                    raise RestoreError('备份资料索引存在不安全相对路径')
                mapped = (Path(profile['library_root']) / rel).resolve()
                if Path(profile['library_root']) not in mapped.parents:
                    raise RestoreError('备份资料索引路径超出新公司资料目录')
                c.execute('UPDATE library_files SET path=? WHERE id=?', (str(mapped), ident))
            c.execute("INSERT OR REPLACE INTO library_meta(key,value) VALUES('root',?)", (profile['library_root'],))
            c.commit()
        finally:
            c.close()
    return profile


def restore(archive_path, target_data, *, source_root=None, library_root=None, code_root=None):
    archive_path = _path(archive_path, '备份 ZIP')
    target = _path(target_data, '目标 DATA')
    code = _path(code_root or Path(__file__).resolve().parent, '引擎代码目录')
    if not archive_path.is_file() or not target.parent.is_dir():
        raise RestoreError('备份必须存在，目标 DATA 的父目录必须已存在')
    if target == code or target in code.parents:
        raise RestoreError('目标 DATA 不能是引擎代码目录或其上级')
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise RestoreError('目标 DATA 必须为全新或空目录，禁止覆盖已有实例')
    original_empty = target.exists()
    staging = Path(tempfile.mkdtemp(prefix='.ai-office-restore-', dir=target.parent)).resolve()
    moved = False
    try:
        with zipfile.ZipFile(archive_path, 'r') as archive:
            entries = _entries(archive)
            _extract(archive, entries, staging)
        manifest = staging / 'backup-manifest.json'
        compatibility = dict(format_version=1, legacy_unverified=True)
        if manifest.exists():
            try:
                content = json.loads(manifest.read_text('utf-8'))
            except (ValueError, UnicodeError):
                raise RestoreError('备份清单无效') from None
            if not isinstance(content, dict) or content.get('credentials_included') is not False:
                raise RestoreError('备份清单未确认凭据排除，拒绝恢复')
            try:
                compatibility = check_compatibility(content, reader_version=APP_VERSION)
                verify_files(content, {item.filename: (staging / item.filename).read_bytes() for item in entries})
            except ValueError as exc:
                raise RestoreError(str(exc)) from None
        for name in EXPECTED:
            if (staging / name).exists():
                _check_db(staging / name)
        try:
            attachments = inbox_backup.relocate(staging, target, complete=compatibility['format_version'] >= 3)
        except ValueError as exc:
            raise RestoreError(str(exc)) from None
        profile = _prepare_database(staging, target, code, source_root, library_root)
        for name in EXPECTED:
            if (staging / name).exists():
                _check_db(staging / name)
        if (staging / 'protected').exists():
            raise RestoreError('恢复内容不得包含受保护凭据')
        if target.exists():
            if not original_empty or any(target.iterdir()):
                raise RestoreError('目标目录状态已变化，停止恢复')
            target.rmdir()
        # Same parent/filesystem: publish the fully validated directory in one rename.
        os.rename(staging, target)
        moved = True
        return dict(ok=True, target_data=str(target), profile_id=profile['profile_id'],
                    company_name=profile.get('company_name', ''), restore_pending=True,
                    backup_format=compatibility['format_version'], legacy_integrity_unverified=compatibility['legacy_unverified'],
                    automation_enabled=False, credentials_restored=False,
                    uploaded_attachments=attachments,
                    source_root=profile['source_root'], library_root=profile['library_root'],
                    next_step='单独启动此 DATA 后核对资料路径并确认恢复；重新配置密钥，最后按需开启运行。')
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, sqlite3.Error, RuntimeError) as exc:
        if isinstance(exc, RestoreError):
            raise
        raise RestoreError('备份恢复未完成：' + type(exc).__name__) from None
    finally:
        if not moved and staging.exists():
            # This is the exact temporary directory created above, within target.parent.
            if staging.parent != target.parent or not staging.name.startswith('.ai-office-restore-'):
                raise RestoreError('临时目录边界核验失败，未执行清理')
            shutil.rmtree(staging)
        if not moved and original_empty and not target.exists():
            target.mkdir()


def main(argv=None):
    parser = argparse.ArgumentParser(description='将 AI 团队导出 ZIP 恢复到空的独立 DATA；不启动模型，不恢复密钥，全部自动运行关闭。',
        epilog='限制：最多10000条目、总展开512MiB、单数据库256MiB、单成果4MiB、压缩比500:1。原始公司资料须另行备份；恢复后在公司设置核对路径并确认，再重新配置密钥。')
    parser.add_argument('backup', help='备份 ZIP 绝对路径')
    parser.add_argument('--data', required=True, help='全新或空 DATA 目录绝对路径，其父目录须已存在')
    parser.add_argument('--source-root', help='可选：显式映射已经另行恢复的业务台账目录')
    parser.add_argument('--library-root', help='可选：显式映射已经另行恢复的公司原始资料目录')
    args = parser.parse_args(argv)
    try:
        result = restore(args.backup, args.data, source_root=args.source_root, library_root=args.library_root)
    except (RestoreError, ValueError) as exc:
        parser.exit(2, '恢复失败：' + str(exc) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
