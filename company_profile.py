"""One-company-per-instance onboarding; no tenants, model calls, or imports.

Call init after all existing tables/default settings have been created. Mutations
must run under the application's lock and database transaction. Existing business
instances receive metadata only; their roots and runtime settings are preserved.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from pathlib import Path


PROFILE_KEY = 'company_profile'
AUTOMATION_KEYS = (
    'enabled', 'watch_sources', 'briefing_enabled', 'meeting_enabled',
    'innovation_enabled', 'knowledge_enabled', 'knowledge_auto_study',
    'library_enabled', 'peer_learning', 'staffing_enabled',
    'auto_fallback', 'local_fallback',
)
BUSINESS_TABLES = (
    'tasks', 'approvals', 'notes', 'candidate_notes', 'ai_staff',
    'staff_requests', 'office_meetings', 'meeting_versions', 'meeting_inputs',
    'operation_items', 'operation_reviews', 'lessons', 'consultations',
    'peer_messages', 'study_cycles', 'company_ideas', 'knowledge_sources',
    'knowledge_runs', 'knowledge_notes', 'knowledge_reads',
    'connector_messages', 'connector_calendar_imports', 'connector_calendar_events',
)


def _get(c, key, default=None):
    row = c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row[0])
    except (TypeError, ValueError):
        raise ValueError('公司配置记录损坏，请从备份恢复，不会自动重置实例') from None


def _put(c, key, value):
    c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)',
              (key, json.dumps(value, ensure_ascii=False)))


def _profile(c):
    value = _get(c, PROFILE_KEY)
    if value is None:
        return None
    if not isinstance(value, dict) or value.get('status') not in ('pending', 'ready', 'legacy') \
            or not re.fullmatch(r'[0-9a-f]{32}', str(value.get('profile_id', ''))):
        raise ValueError('公司初始化记录无效，请从备份恢复，不会重新初始化')
    return value


def has_business_records(c, app):
    """Read existence only, never task/customer/resume contents or secrets."""
    tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for name in BUSINESS_TABLES:
        if name in tables and c.execute('SELECT 1 FROM "' + name + '" LIMIT 1').fetchone():
            return True
    # A separately indexed library is also company data, even if no task ran yet.
    library_db = Path(app.DATA) / 'company-library.sqlite3'
    if library_db.is_file():
        try:
            db = sqlite3.connect(library_db.resolve().as_uri() + '?mode=ro', uri=True)
            try:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'library_files' in tables and db.execute('SELECT 1 FROM library_files LIMIT 1').fetchone():
                    return True
            finally:
                db.close()
        except sqlite3.Error:
            # An unreadable library must not be mistaken for an empty instance.
            raise ValueError('资料索引不可读取，无法确认空实例；请先修复或恢复备份') from None
    deliverables = Path(app.DATA) / 'deliverables'
    return deliverables.is_dir() and any(deliverables.iterdir())


def init(c, app):
    """Safe default for empty instances, metadata-only adoption for existing ones."""
    existing = _profile(c)
    if existing:
        return existing
    legacy = has_business_records(c, app)
    stamp = app.now()
    profile = dict(
        schema_version=1, profile_id=uuid.uuid4().hex,
        status='legacy' if legacy else 'pending',
        company_name='现有企业（待登记）' if legacy else '', industry='', admin_name='',
        source_root=str(Path(app.SOURCE).resolve()) if legacy else str((Path(app.DATA) / 'unconfigured-company').resolve()),
        library_root=str(_get(c, 'library_root', '') or '') if legacy else '',
        created_at=stamp, updated_at=stamp,
    )
    if not legacy:
        for key in AUTOMATION_KEYS:
            _put(c, key, False)
        _put(c, 'library_root', '')
        _put(c, 'source_root', profile['source_root'])
    _put(c, PROFILE_KEY, profile)
    return profile


def public(c, app):
    profile = _profile(c)
    if not profile:
        raise ValueError('公司初始化模块尚未启动')
    business = has_business_records(c, app)
    return dict(profile=profile, **profile,
                initialized=profile['status'] in ('ready', 'legacy'),
                can_initialize=profile['status'] == 'pending' and not business,
                has_business_records=business,
                deployment_mode='one_company_per_instance',
                roots_locked=profile['status'] != 'pending' or business)


def source_root(c, app):
    """Never fall back to this developer's company path for an empty instance."""
    profile = _profile(c)
    if not profile:
        raise ValueError('请先运行公司初始化模块')
    return Path(profile['source_root'])


def _text(payload, name, limit):
    value = payload.get(name)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit \
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f'{name}须为1—{limit}字文本，不能包含控制字符')
    return value.strip()


def _overlap(a, b):
    return a == b or a in b.parents or b in a.parents


def _directory(raw, label):
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 1000 \
            or any(ord(ch) < 32 for ch in raw):
        raise ValueError(label + '须为有效的绝对目录')
    path = Path(raw.strip()).expanduser()
    if not path.is_absolute():
        raise ValueError(label + '必须使用绝对路径')
    try:
        return path.resolve()
    except (OSError, ValueError):
        raise ValueError(label + '路径无法解析') from None


def _validate_roots(payload, app):
    source = _directory(payload.get('source_root'), '业务台账目录')
    library = _directory(payload.get('library_root'), '公司资料目录')
    if not library.is_dir():
        raise ValueError('公司资料目录必须已经存在且可访问')
    for path in (source, library):
        if any(_overlap(path, Path(root).resolve()) for root in (app.ROOT, app.DATA)):
            raise ValueError('公司目录不得包含或位于引擎代码、运行数据目录中')
    if _overlap(source, library):
        raise ValueError('业务台账目录与公司资料目录必须分开，不能相互包含')
    if source.exists() and (not source.is_dir() or any(source.iterdir())):
        raise ValueError('首次初始化的业务台账目录必须不存在或为空，不能覆盖已有文件')
    return source, library


def _skeleton(profile):
    stamp = profile['updated_at']
    return {
        '工作台.json': dict(schema_version=1, company_name=profile['company_name'], updated_at=stamp,
                          projects=[], meetings=[], actions=[], reference_collections=[],
                          chairman_business_supplement={}, funding_use_proposal={}, latest_briefing=None),
        '人事/候选人台账.json': dict(updated_at=stamp, candidates=[], status='尚未连接或导入人事资料'),
        '经营数据/收款台账.json': dict(updated_at=stamp, receipts=[], status='尚未录入；空台账不代表核验无收款'),
        '经营数据/产品成本价.json': dict(updated_at=stamp, items=[], status='尚未录入产品成本'),
        '代理体系/最新代理体系口径.md': '# 公司合作政策\n\n尚未录入或批准合作政策，请由管理员提供适用资料。\n',
    }


def _write_skeleton(source, profile):
    """Exclusive writes only. Roll back only files/directories created here."""
    files, directories = [], []
    try:
        for relative, content in _skeleton(profile).items():
            destination = source / relative
            missing = []
            parent = destination.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            for directory in reversed(missing):
                directory.mkdir()
                directories.append(directory)
            text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2) + '\n'
            with destination.open('x', encoding='utf-8') as output:
                files.append(destination)
                output.write(text)
        return files, directories
    except Exception:
        _cleanup(files, directories)
        raise


def _cleanup(files, directories):
    for path in reversed(files):
        try:
            path.unlink()
        except OSError:
            pass
    for path in reversed(directories):
        try:
            path.rmdir()  # Never recursive: unrelated files survive a concurrent write.
        except OSError:
            pass


def configure(c, app, payload):
    if not isinstance(payload, dict):
        raise ValueError('公司设置必须为对象')
    if payload.get('action') == 'confirm_restore':
        return confirm_restore(c, app, payload)
    allowed = {'action', 'profile_id', 'company_name', 'industry', 'admin_name', 'source_root', 'library_root', 'company_secondary_name'}
    if set(payload) - allowed:
        raise ValueError('公司设置包含不支持的字段')
    profile = _profile(c)
    if not profile:
        raise ValueError('公司初始化模块尚未启动')
    if 'profile_id' in payload and payload['profile_id'] != profile['profile_id']:
        raise ValueError('公司实例编号不匹配，请刷新后重试')
    metadata = {key: _text(payload, key, limit) for key, limit in (
        ('company_name', 100), ('industry', 80), ('admin_name', 80))}
    if 'company_secondary_name' in payload:
        secondary = payload['company_secondary_name']
        if not isinstance(secondary,str) or len(secondary)>100 or any(ord(ch)<32 for ch in secondary):
            raise ValueError('企业副名称须为100字以内文本')
        metadata['company_secondary_name']=secondary.strip()
    action = payload.get('action', 'initialize')
    if profile['status'] in ('legacy', 'ready'):
        if action != 'metadata':
            raise ValueError('现有企业实例不能重新初始化；只能明确更新公司基本信息')
        for key in ('source_root', 'library_root'):
            if key in payload and payload[key] != profile[key]:
                raise ValueError('已配置企业不能更换资料根目录，请另建独立实例')
        profile.update(metadata, updated_at=app.now())
        _put(c, PROFILE_KEY, profile)
        return dict(ok=True, initialized=False, metadata_updated=True, company=public(c, app))
    if action != 'initialize':
        raise ValueError('空实例需要先完成公司初始化')
    if has_business_records(c, app):
        raise ValueError('实例已有业务记录，不能再初始化或更换企业资料')
    source, library = _validate_roots(payload, app)
    profile.update(metadata, status='ready', source_root=str(source), library_root=str(library), updated_at=app.now())
    files, directories = _write_skeleton(source, profile)
    try:
        for key in AUTOMATION_KEYS:
            _put(c, key, False)
        _put(c, 'library_root', str(library))
        _put(c, 'source_root', str(source))
        _put(c, PROFILE_KEY, profile)
    except Exception:
        _cleanup(files, directories)
        raise
    return dict(ok=True, initialized=True, metadata_updated=False, company=public(c, app))


def confirm_restore(c, app, payload):
    """Acknowledge restored source mapping; does not enable work or restore keys."""
    if set(payload) - {'action', 'profile_id', 'sources_verified'}:
        raise ValueError('恢复核对只接受实例编号与明确的资料核对确认')
    profile = _profile(c)
    if not profile or profile['status'] not in ('ready', 'legacy'):
        raise ValueError('没有可核对的已配置企业恢复记录')
    if payload.get('sources_verified') is not True:
        raise ValueError('请先核对原始业务台账与公司资料目录，并明确确认')
    if 'profile_id' in payload and payload['profile_id'] != profile['profile_id']:
        raise ValueError('公司实例编号不匹配，请刷新后重试')
    roots = [_directory(profile.get(key), key) for key in ('source_root', 'library_root')]
    if any(not p.is_dir() for p in roots):
        raise ValueError('恢复的资料目录不存在；请用恢复工具重新映射后再确认')
    if _overlap(*roots) or any(_overlap(p, Path(r).resolve()) for p in roots for r in (app.ROOT, app.DATA)):
        raise ValueError('恢复目录不得重叠，也不得包含或位于引擎代码、运行数据目录中')
    profile['restore_pending'] = False
    profile['restore_verified_at'] = app.now()
    profile['updated_at'] = app.now()
    _put(c, PROFILE_KEY, profile)
    _put(c, 'restore_pending', False)
    return dict(ok=True, restore_confirmed=True, company=public(c, app))
