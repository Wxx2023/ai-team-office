"""Prepare reviewable upgrade/rollback copies; never switch or stop a live instance."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from portability import version_tuple, check_compatibility, verify_files
from preflight import verify_release
from restore_pilot import restore


def _overlap(a, b):
    return a == b or a in b.parents or b in a.parents


def _copy_release(source, target):
    info = verify_release(source)
    manifest = json.loads((source / 'release-manifest.json').read_text('utf-8'))
    target.mkdir()
    for name in [*manifest['files'], 'release-manifest.json']:
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, dest)
    verify_release(target)
    return info


def prepare(current_code, new_code, backup, workspace, *, source_root=None, library_root=None):
    paths = [Path(p).expanduser() for p in (current_code, new_code, backup, workspace)]
    if any(not p.is_absolute() for p in paths):
        raise ValueError('所有路径必须为绝对路径')
    for p in paths:
        if any(x.is_symlink() or (hasattr(x, 'is_junction') and x.is_junction()) for x in (p, *p.parents)):
            raise ValueError('升级准备路径不可通过符号链接或目录联接')
    current, new, backup, workspace = [p.resolve() for p in paths]
    if any(_overlap(workspace, p) for p in (current, new, backup)):
        raise ValueError('准备目录必须与旧程序、新程序和备份文件独立')
    if not workspace.parent.is_dir() or (workspace.exists() and (not workspace.is_dir() or any(workspace.iterdir()))):
        raise ValueError('准备目录必须全新或为空，且父目录已经存在')
    old_info, new_info = verify_release(current), verify_release(new)
    if version_tuple(new_info['version']) < version_tuple(old_info['version']):
        raise ValueError('升级目标版本比当前版本旧；回退应使用匹配的旧程序和升级前备份')
    source_raw = backup.read_bytes()
    with zipfile.ZipFile(io.BytesIO(source_raw)) as z:
        old_manifest = json.loads(z.read('backup-manifest.json'))
        check_compatibility(old_manifest, reader_version=old_info['version'])
        verify_files(old_manifest, {n: z.read(n) for n in z.namelist()})
    # Keep the exact pre-upgrade archive, including its original format version.
    # Re-enriching it would silently make a legacy backup unreadable by old tools.
    raw = source_raw
    workspace.mkdir(exist_ok=True)
    plan = {'status': 'preparing', 'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'current_version': old_info['version'], 'candidate_version': new_info['version'],
            'live_instance_changed': False, 'automation_enabled': False,
            'original_source_files_included': False, 'credentials_included': False}
    plan_path = workspace / 'upgrade-plan.json'
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        saved_backup = workspace / 'pre-upgrade-backup.zip'
        with saved_backup.open('xb') as stream:
            stream.write(raw)
        _copy_release(current, workspace / 'rollback-code')
        _copy_release(new, workspace / 'candidate-code')
        candidate = restore(saved_backup, workspace / 'candidate-data', code_root=workspace / 'candidate-code',
                            source_root=source_root, library_root=library_root)
        rollback = restore(saved_backup, workspace / 'rollback-data', code_root=workspace / 'rollback-code',
                           source_root=source_root, library_root=library_root)
        plan.update(status='ready_for_review', backup_sha256=hashlib.sha256(raw).hexdigest(),
                    candidate=candidate, rollback=rollback,
                    review_steps=[
                        '先另行备份 source-backup-checklist.json 列出的原始资料与台账；凭据在本机重新配置。',
                        '用独立端口启动 candidate-code，并把 AI_OFFICE_DATA 指向 candidate-data；核对企业、记录数量、成果、页面和资料目录。',
                        '验收通过后由管理员停止旧实例，再将日常启动入口切到新程序与 candidate-data；禁止两个实例同时自动处理同一公司资料。',
                        '需要回退时，先导出新版本期间新增业务并停止候选实例；使用 rollback-code 与 rollback-data 成套恢复。',
                        'rollback-data 是升级前时间点，升级后的新增或修改记录不会自动合并；评估数据差异后再确认回退。'],
                    checks={'candidate_restored_disabled': candidate['restore_pending'],
                            'rollback_restored_disabled': rollback['restore_pending']})
    except Exception as exc:
        plan.update(status='failed', error_type=type(exc).__name__,
                    next_step='保留本准备目录用于检查，运行实例未改动；修复后使用新的空目录重新准备。')
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
        raise
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description='准备升级及回退副本，输出检查计划；不覆盖运行目录、不启动模型、不自动切换。')
    parser.add_argument('--current-code', required=True)
    parser.add_argument('--new-code', required=True)
    parser.add_argument('--backup', required=True)
    parser.add_argument('--workspace', required=True)
    parser.add_argument('--source-root')
    parser.add_argument('--library-root')
    args = parser.parse_args(argv)
    try:
        result = prepare(args.current_code, args.new_code, args.backup, args.workspace,
                         source_root=args.source_root, library_root=args.library_root)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.exit(2, '准备未完成：' + str(exc) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
