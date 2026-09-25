"""Backup uploaded originals referenced by a database snapshot, never loose files."""
from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path, PureWindowsPath

MAX_ATTACHMENT = 8 * 1024 * 1024
ATTACHMENT_NAME = r'inbox/[0-9a-f]{32}\.(?:jpg|jpeg|png|webp|txt|md|pdf|docx|xlsx|pptx|csv)'


def inventory(database):
    with closing(sqlite3.connect(database)) as c:
        c.execute('PRAGMA trusted_schema=OFF')
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='office_inbox'").fetchone():
            return []
        rows = c.execute('SELECT id,path,hash FROM office_inbox ORDER BY id').fetchall()
    result = []
    for ident, path, digest in rows:
        # Old backups store absolute Windows paths. Only the validated generated
        # basename participates in restoring; never follow a backup's old path.
        leaf = PureWindowsPath(str(path)).name
        name = 'inbox/' + leaf
        if not re.fullmatch(ATTACHMENT_NAME, name) or leaf.split('.')[0] != ident \
                or not re.fullmatch(r'[0-9a-f]{64}', str(digest)):
            raise ValueError('上传附件记录的编号、路径或哈希无效')
        result.append(dict(id=ident, path=path, name=name, sha256=digest))
    return result


def checked_bytes(path, digest):
    if not path.is_file() or path.stat().st_size > MAX_ATTACHMENT:
        raise ValueError('上传附件缺失或超过 8 MiB，备份未完成：' + path.name)
    with path.open('rb') as stream:
        raw = stream.read(MAX_ATTACHMENT + 1)
    if not raw or len(raw) > MAX_ATTACHMENT or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('上传附件与记录的哈希不一致：' + path.name)
    return raw


def collect(database, root):
    """Require every snapshot record to have its original within this instance."""
    root = Path(root).absolute()
    files = {}
    for row in inventory(database):
        path = root / row['name'].split('/')[1]
        if any(p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction())
               for p in (path, *path.parents)) or Path(row['path']).resolve() != path.resolve():
            raise ValueError('上传附件路径不属于当前实例或通过链接访问')
        files[row['name']] = checked_bytes(path, row['sha256'])
    return files


def verify(database, files, *, complete=True):
    rows = inventory(database)
    names = {row['name'] for row in rows}
    present = {name for name in files if name.startswith('inbox/')}
    if present - names or (complete and names - present):
        raise ValueError('上传附件集合与数据库记录不一致，不能生成或恢复完整备份')
    for row in rows:
        if row['name'] in files:
            raw = files[row['name']]
            if not raw or len(raw) > MAX_ATTACHMENT or hashlib.sha256(raw).hexdigest() != row['sha256']:
                raise ValueError('上传附件内容与数据库哈希不一致：' + row['name'])
    return rows, sorted(names - present)


def relocate(staging, target, *, complete):
    database = staging / 'office.sqlite3'
    files = {str(p.relative_to(staging)).replace('\\', '/'): p.read_bytes()
             for p in (staging / 'inbox').glob('*')}
    rows, missing = verify(database, files, complete=complete)
    with closing(sqlite3.connect(database)) as c, c:
        c.execute('PRAGMA trusted_schema=OFF')
        for row in rows:
            c.execute('UPDATE office_inbox SET path=? WHERE id=?', (str(target / row['name']), row['id']))
            if row['name'] in missing:
                c.execute("UPDATE office_inbox SET warning=COALESCE(warning,'') || ? WHERE id=?",
                          ('；附件未包含在旧版备份中，请从原电脑补回，当前不可打开', row['id']))
    return dict(included=len(rows) - len(missing), missing=missing, complete=not missing)
