"""Local installation checks; no model calls, credential access, or downloads."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import socket
import sys
import tempfile
from pathlib import Path, PurePosixPath

DEPENDENCIES = {'openpyxl': '3.1.5', 'pypdfium2': '5.13.0'}


def verify_release(root, *, require_manifest=True):
    root = Path(root).resolve()
    manifest_path = root / 'release-manifest.json'
    if not manifest_path.is_file():
        if require_manifest:
            raise ValueError('缺少交付文件清单')
        return {'verified': False, 'reason': '源码目录没有发布清单'}
    content = json.loads(manifest_path.read_text('utf-8'))
    files = content.get('files')
    if not isinstance(files, dict) or not files or len(files) > 10000:
        raise ValueError('交付文件清单无效')
    for name, digest in files.items():
        path = PurePosixPath(name)
        if not name or path.is_absolute() or any(x in ('..', '') for x in path.parts) \
                or '\\' in name or ':' in name or not re.fullmatch(r'[0-9a-f]{64}', str(digest)):
            raise ValueError('交付清单包含无效路径或校验值')
        target = root.joinpath(*path.parts)
        if root not in target.resolve().parents or any(p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction())
                for p in (target, *target.parents) if p != root and root in p.parents):
            raise ValueError('交付文件不得通过链接访问外部路径')
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError('交付文件丢失或已修改：' + name)
    edition = json.loads((root / 'edition.json').read_text('utf-8'))
    if edition.get('version') != content.get('version'):
        raise ValueError('程序版本配置与发布清单不一致')
    if bool(edition.get('office_3d')) != bool(content.get('three_d_assets_included')):
        raise ValueError('版本配置与三维资源清单不一致')
    if edition.get('office_3d'):
        required = ['dist/office3d.html', 'dist/3d/office3d.js', 'dist/3d/vendor/LICENSE-threejs.txt',
                    'dist/3d/models/humans/LICENSE-Microsoft-Rocketbox.txt']
        if any(name not in files for name in required) or any('Xbot' in name or name.lower().endswith('.fbx') for name in files):
            raise ValueError('三维交付缺少入口/许可或包含未允许的旧模型/原始素材')
    return {'verified': True, 'version': content.get('version'), 'files': len(files),
            'office_3d': bool(edition.get('office_3d')), 'integrity': 'sha256-not-a-signature'}


def check(*, root=None, data=None, port=8765, skip_dependencies=False, require_manifest=False):
    root = Path(root or Path(__file__).resolve().parent).resolve()
    data = Path(data or os.environ.get('AI_OFFICE_DATA', str(root / 'data'))).resolve()
    checks = []
    def add(name, ok, detail, required=True):
        checks.append(dict(name=name, status='pass' if ok else ('fail' if required else 'warning'), detail=detail))
    add('python', sys.version_info >= (3, 11), platform.python_version() + '；要求 Python 3.11 或更高')
    add('windows', os.name == 'nt', platform.system() + '；凭据保存依赖 Windows 当前用户 DPAPI')
    add('data_directory', data != root and data not in root.parents, '数据目录不得是程序目录或其父目录')
    try:
        release = verify_release(root, require_manifest=require_manifest)
        add('release_integrity', release['verified'], release, required=require_manifest or release['verified'])
    except (OSError, ValueError, KeyError) as exc:
        add('release_integrity', False, str(exc))
    ancestor = data
    while not ancestor.exists() and ancestor != ancestor.parent:
        ancestor = ancestor.parent
    try:
        if not ancestor.is_dir():
            raise OSError('数据路径的现有父路径不是目录')
        with tempfile.TemporaryFile(dir=ancestor) as probe:
            probe.write(b'ai-office-preflight')
        add('data_writable', True, '数据路径的现有父目录可写')
        free = shutil.disk_usage(ancestor).free
        add('disk_space', free >= 1024 ** 3, {'free_bytes': free, 'recommended_bytes': 1024 ** 3}, required=False)
    except OSError:
        add('data_writable', False, '数据路径不可写或不存在可用父目录')
    try:
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError('端口应为 1024 至 65535')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', port))
        add('port_available', True, port)
    except (OSError, ValueError):
        add('port_available', False, '端口无效或已占用：' + str(port) + '；停止该实例或选择 AI_OFFICE_PORT')
    if not skip_dependencies:
        for package, wanted in DEPENDENCIES.items():
            try:
                installed = importlib.metadata.version(package)
                add('dependency_' + package, installed == wanted, {'installed': installed, 'required': wanted})
            except importlib.metadata.PackageNotFoundError:
                add('dependency_' + package, False, '运行安装依赖.cmd，缺少 ' + package + '==' + wanted)
    candidates = []
    for env in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
        base = os.environ.get(env)
        if base:
            candidates.extend(Path(base) / leaf for leaf in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe'))
    add('browser', any(p.is_file() for p in candidates), '需要 Edge 或 Chrome；WebGL 仍须在实际浏览器验收', required=False)
    return dict(ok=all(item['status'] != 'fail' for item in checks), checks=checks,
                limitations=['未联网验证模型服务或账号', '未在本检查执行 WebGL 渲染或读取公司原始资料'])


def main(argv=None):
    parser = argparse.ArgumentParser(description='安装环境与文件完整性预检，不发起联网/模型调用，不读取密钥。')
    parser.add_argument('--root', type=Path)
    parser.add_argument('--data', type=Path)
    parser.add_argument('--port', type=int, default=int(os.environ.get('AI_OFFICE_PORT', '8765')))
    parser.add_argument('--skip-dependencies', action='store_true', help='安装依赖前仅检查运行环境')
    parser.add_argument('--require-manifest', action='store_true', help='交付包要求存在并验证发布清单')
    parser.add_argument('--out', type=Path, help='可选：保存预检 JSON 报告')
    args = parser.parse_args(argv)
    report = check(root=args.root, data=args.data, port=args.port,
                   skip_dependencies=args.skip_dependencies, require_manifest=args.require_manifest)
    raw = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(raw, encoding='utf-8')
    print(raw)
    return 0 if report['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
