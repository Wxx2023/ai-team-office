"""Portable business records and verifiable backup metadata. No model/network calls.

The input is the application's disposable, credential-sanitized ZIP snapshot.
Original documents and credentials are never loaded. The ZIP still contains
private business records, including candidate records, and is not a public file.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
import inbox_backup

APP_VERSION = '0.4.0-dev.1'
BACKUP_FORMAT = 3
BUSINESS_TABLES = frozenset(('tasks', 'events', 'approvals', 'candidate_notes', 'notes',
    'ai_staff', 'staff_requests', 'office_meetings', 'meeting_versions', 'meeting_inputs',
    'operation_items', 'operation_reviews', 'lessons', 'lesson_approvals', 'exchanges',
    'study_cycles', 'company_ideas', 'knowledge_sources', 'knowledge_runs', 'knowledge_reads',
    'knowledge_notes', 'knowledge_source_versions', 'usage_prices', 'usage_attempts',
    'decision_items', 'decision_sources', 'decision_events', 'product_evidence',
    'connector_messages', 'connector_runs', 'connector_items', 'connector_sync_runs',
    'connector_calendar_imports', 'connector_calendar_events',
    'business_facts', 'business_workflows', 'workflow_steps', 'model_evaluations',
    'approval_sources', 'decision_notes', 'business_records', 'business_record_versions',
    'task_controls', 'task_policy_details', 'task_source_policies', 'task_actors',
    'office_contacts', 'office_inbox', 'office_todos', 'office_interactions', 'office_contact_trash', 'mobile_audit'))
LIBRARY_TABLES = frozenset(('library_files', 'library_chunks', 'library_reads'))
SENSITIVE = re.compile(r'api[_-]?key|secret|password|credential|(?:^|_)token(?:$|_)', re.I)


def strip_instance_credentials(c):
    """Only call on a disposable backup/restore DB: commits and vacuums it.

    Login identities and session digests are machine-instance credentials too.
    Historical task actor IDs remain business audit records, not login grants.
    """
    c.execute('PRAGMA trusted_schema=OFF')
    c.execute('PRAGMA secure_delete=ON')
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'settings' in tables:
        for (key,) in c.execute('SELECT key FROM settings').fetchall():
            if SENSITIVE.search(key):
                c.execute('DELETE FROM settings WHERE key=?', (key,))
    for name in ('office_sessions', 'office_login_failures', 'office_users',
                 'mobile_invites', 'mobile_bindings', 'mobile_sessions', 'mobile_attempts', 'mobile_requests'):
        if name in tables:
            c.execute('DELETE FROM "' + name + '"')
    if 'office_access_config' in tables:
        c.execute('UPDATE office_access_config SET enabled=0')
    c.commit()
    c.execute('VACUUM')
    c.execute('PRAGMA wal_checkpoint(TRUNCATE)')


def _json(value):
    return json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')


def version_tuple(version):
    match = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)(?:-[A-Za-z0-9.-]+)?', str(version))
    if not match:
        raise ValueError('版本号格式无效')
    return tuple(int(x) for x in match.groups())


def check_compatibility(manifest, *, reader_version=APP_VERSION):
    """Legacy manifests are supported, newer formats/apps require a newer reader."""
    if not isinstance(manifest, dict) or manifest.get('credentials_included') is not False:
        raise ValueError('备份清单未确认排除凭据')
    fmt = manifest.get('format_version', 1)
    if type(fmt) is not int or not 1 <= fmt <= BACKUP_FORMAT:
        raise ValueError('备份格式版本不兼容，请使用对应或更新版本恢复工具')
    if manifest.get('version') and version_tuple(manifest['version']) > version_tuple(reader_version):
        raise ValueError('备份来自较新版本，请使用对应或更新版本程序；禁止直接降级数据库')
    if fmt >= 2:
        files = manifest.get('files')
        if not isinstance(files, dict) or not files or 'office.sqlite3' not in files:
            raise ValueError('新版备份缺少文件校验清单')
        if any(not isinstance(v, dict) or type(v.get('bytes')) is not int or v['bytes'] < 0
               or not re.fullmatch(r'[0-9a-f]{64}', str(v.get('sha256', ''))) for v in files.values()):
            raise ValueError('新版备份文件校验清单无效')
    if fmt >= 3 and manifest.get('uploaded_attachments_included') is not True:
        raise ValueError('新版备份未确认上传附件完整性')
    return {'format_version': fmt, 'legacy_unverified': fmt == 1}


def verify_files(manifest, files):
    """Hash integrity is not a publisher signature. Restore only trusted exports."""
    if manifest.get('format_version', 1) < 2:
        return
    expected = manifest['files']
    actual = set(files) - {'backup-manifest.json'}
    if set(expected) != actual:
        raise ValueError('备份文件集合与清单不一致')
    for name in actual:
        raw = files[name]
        if len(raw) != expected[name]['bytes'] or hashlib.sha256(raw).hexdigest() != expected[name]['sha256']:
            raise ValueError('备份内容校验失败：' + name)


def _cell(value):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    text = str(value)
    # CSV is for spreadsheet interchange. Exact originals remain in JSON.
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')) else text


def _records(path, table_names):
    c = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    try:
        c.execute('PRAGMA trusted_schema=OFF')
        present = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        rows = {}
        for table in sorted(present & table_names):
            columns = [r[1] for r in c.execute('PRAGMA table_info("' + table + '")') if not SENSITIVE.search(r[1])]
            if not columns:
                continue
            values = []
            for row in c.execute('SELECT ' + ','.join('"' + col + '"' for col in columns) + ' FROM "' + table + '"'):
                values.append({key: (value.hex() if isinstance(value, bytes) else value) for key, value in dict(row).items()})
            rows[table] = {'columns': columns, 'records': values}
        profile = {}
        if 'settings' in present:
            row = c.execute("SELECT value FROM settings WHERE key='company_profile'").fetchone()
            if row:
                value = json.loads(row[0])
                if isinstance(value, dict):
                    profile = {k: value.get(k, '') for k in ('profile_id', 'company_name', 'source_root', 'library_root')}
        return rows, profile, sorted(present - table_names - {'settings', 'sqlite_sequence'})
    finally:
        c.close()


def enrich_backup(raw_zip, *, app_version=APP_VERSION, inbox_root=None):
    """Return an enriched self-contained ZIP; does not touch the running database."""
    version_tuple(app_version)
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as z:
        # Share the restore allowlist/limits to avoid expanding arbitrary archives.
        from restore_pilot import _entries, _check_db
        _entries(z)
        incoming = {i.filename: z.read(i) for i in z.infolist()}
        if 'backup-manifest.json' in incoming:
            previous = json.loads(incoming['backup-manifest.json'])
            check_compatibility(previous)
            verify_files(previous, incoming)
        files = {name: raw for name, raw in incoming.items()
                 if name != 'backup-manifest.json' and not name.startswith('portable/')
                 and name != 'source-backup-checklist.json'}
    with tempfile.TemporaryDirectory(prefix='ai-office-portable-') as temp:
        base = Path(temp)
        tables, profile, skipped = {}, {}, {}
        for name, allowed in (('office.sqlite3', BUSINESS_TABLES), ('company-library.sqlite3', LIBRARY_TABLES)):
            if name not in files:
                continue
            path = base / name
            path.write_bytes(files[name])
            _check_db(path)
            if name == 'office.sqlite3':
                # Defense in depth for future secret settings in the disposable copy.
                c = sqlite3.connect(path)
                try:
                    strip_instance_credentials(c)
                finally:
                    c.close()
                files[name] = path.read_bytes()
                if inbox_root is not None:
                    files.update(inbox_backup.collect(path, inbox_root))
                attachments, _ = inbox_backup.verify(path, files)
            read, current_profile, omitted = _records(path, allowed)
            tables.update(read)
            profile.update(current_profile)
            skipped[name] = omitted
    counts = {}
    for table, value in tables.items():
        rows = value['records']
        files['portable/' + table + '.json'] = _json(rows)
        text = io.StringIO(newline='')
        writer = csv.writer(text)
        writer.writerow(value['columns'])
        for row in rows:
            writer.writerow([_cell(row.get(key)) for key in value['columns']])
        files['portable/' + table + '.csv'] = ('\ufeff' + text.getvalue()).encode('utf-8')
        counts[table] = len(rows)
    indexed = tables.get('library_files', {}).get('records', [])
    checklist = dict(originals_included=False, profile_id=profile.get('profile_id'),
        directories=[dict(kind=key, source_path=profile.get(key, ''), action='另行备份后在新电脑显式映射')
                     for key in ('source_root', 'library_root')],
        indexed_files=[{key: item.get(key) for key in ('rel', 'size', 'sha', 'present', 'status')} for item in indexed],
        unindexed_files='本清单仅依据资料索引；目录内未建档文件、授权文件与外部附件也须另行检查备份。')
    files['source-backup-checklist.json'] = _json(checklist)
    files['portable/README.txt'] = ('JSON保留原始字段值；CSV对公式前缀增加单引号，防止表格自动执行。\n'
        '不包含设置表、凭据存储和模型运行提示归档。未纳入通用转换的表列在清单中，原始数据库仍保留它们。\n'
        '本备份包含企业内部资料；自行写入业务文稿的敏感信息不能自动保证识别，请限权保管。\n').encode('utf-8')
    manifest = dict(format_version=BACKUP_FORMAT, version=app_version,
        exported_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), credentials_included=False,
        runs_included=False, external_sources_included=False, record_counts=counts,
        uploaded_attachments_included=True, uploaded_attachment_count=len(attachments),
        database_tables_not_in_portable=skipped, integrity='sha256-not-a-signature',
        files={name: dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()) for name, raw in sorted(files.items())})
    files['backup-manifest.json'] = _json(manifest)
    result = io.BytesIO()
    with zipfile.ZipFile(result, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, raw in sorted(files.items()):
            z.writestr(name, raw)
    # Never return an export that our restore limits would reject.
    with zipfile.ZipFile(io.BytesIO(result.getvalue())) as z:
        _entries(z)
    return result.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description='将本产品业务备份补充为带 JSON/CSV 和校验清单的可迁移备份，不读密钥或调用模型。')
    parser.add_argument('backup', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    raw = enrich_backup(args.backup.read_bytes())
    with args.out.open('xb') as output:
        output.write(raw)
    print(json.dumps({'path': str(args.out.resolve()), 'bytes': len(raw)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
