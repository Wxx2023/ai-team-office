"""Build a source-only, allowlisted WeChat development ZIP; never ship runtime data."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import zipfile

from build_pilot_package import check_release_text
from portability import APP_VERSION

ROOT = Path(__file__).resolve().parent
ARCHIVE_ROOT = '企业AI团队小程序开发版'
ROOT_FILES = ('app.js', 'app.json', 'app.wxss', 'project.config.json', 'sitemap.json', 'README.md')
SOURCE_DIRS = ('pages', 'utils', 'components', 'assets')
DOCS = ('DEPLOYMENT.md', 'PLAN.md', 'WECHAT_SETUP.md', 'PRIVACY_RELEASE_CHECKLIST.md')
EXTENSIONS = frozenset(('.js', '.json', '.wxml', '.wxss', '.png', '.svg', '.jpg', '.webp'))
IMAGES = frozenset(('.png', '.svg', '.jpg', '.webp'))
EXCLUDED_DIRS = frozenset(('test', 'tests', '__tests__', 'node_modules', '__pycache__', 'data', 'runtime', 'artifacts', 'logs', 'coverage'))
EXCLUDED_FILES = frozenset(('project.private.config.json', 'config.local.js', 'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml'))
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_PACKAGE_BYTES = 100 * 1024 * 1024


def safe_name(name):
    """Archive names are canonical relative POSIX paths, on every host OS."""
    if not isinstance(name, str) or not name or '\\' in name or ':' in name or any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise ValueError('归档路径无效')
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ('', '.', '..') for part in name.split('/')) or path.as_posix() != name:
        raise ValueError('归档路径不得越界或包含空目录')
    return name


def _not_link(path):
    value = path.lstat()
    if stat.S_ISLNK(value.st_mode) or getattr(value, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
        raise ValueError('小程序发布源不得包含符号链接或目录联接：' + path.name)
    return value


def _path(root, relative, *, directory=False):
    safe_name(relative)
    current = root
    _not_link(current)
    for part in PurePosixPath(relative).parts:
        current = current / part
        _not_link(current)
    if not current.resolve().is_relative_to(root.resolve()):
        raise ValueError('小程序发布源路径越界')
    if directory and not current.is_dir():
        raise ValueError('小程序源目录缺失：' + relative)
    if not directory and not current.is_file():
        raise ValueError('小程序源文件缺失：' + relative)
    return current


def _skip_name(name):
    low = name.lower()
    return (low.startswith('.') or low in EXCLUDED_FILES or low.startswith('test_') or
            '.test.' in low or '.spec.' in low)


def allowed_source(name):
    """Used for both collecting local bytes and verifying a received ZIP."""
    safe_name(name)
    parts = PurePosixPath(name).parts
    if name in ('开始使用.md',):
        return True
    if len(parts) == 3 and parts[:2] == ('docs', 'miniprogram') and parts[2] in DOCS:
        return True
    if len(parts) == 2 and parts[0] == 'miniprogram' and parts[1] in ROOT_FILES:
        return True
    if len(parts) >= 3 and parts[0] == 'miniprogram' and parts[1] in SOURCE_DIRS:
        return (not any(_skip_name(part) for part in parts[2:]) and
                not any(part.lower() in EXCLUDED_DIRS for part in parts[2:-1]) and
                PurePosixPath(name).suffix.lower() in EXTENSIONS)
    return False


def _read(root, relative):
    path = _path(root, relative)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('发布文件过大：' + relative)
    raw = path.read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError('发布文件过大：' + relative)
    if path.suffix.lower() not in IMAGES:
        check_release_text(relative, raw)
    return raw


def _walk(root, relative):
    directory = _path(root, relative, directory=True)
    for entry in sorted(os.scandir(directory), key=lambda item: item.name):
        name = entry.name
        if _skip_name(name) or name.lower() in EXCLUDED_DIRS:
            continue
        _not_link(Path(entry.path))
        candidate = relative + '/' + name
        safe_name(candidate)
        if entry.is_dir(follow_symlinks=False):
            yield from _walk(root, candidate)
        elif entry.is_file(follow_symlinks=False) and allowed_source(candidate):
            yield candidate, _read(root, candidate)


def _guide():
    return (f'# 企业AI团队小程序开发版 {APP_VERSION}\n\n'
        '这是可导入微信开发者工具的开发源码包，尚未部署公网、完成真机联调或提交微信审核。\n\n'
        '1. 将完整 ZIP 解压到一个新的目录，微信开发者工具导入其中的 `miniprogram` 文件夹。\n'
        '2. 详细使用入口见 `miniprogram/README.md`；公开 AppID 可用于该小程序项目，使用者仍须具备相应开发权限。\n'
        '3. 本包只包含小程序源码、资源和部署说明，不包含 Python 后台。需要另配同版本的企业AI团队后台开发包。\n'
        '4. 在后台目录运行 `python run_mobile_dev.py` 可开启隔离的虚构联调实例，默认本机端口 8877；不会启动真实模型工作。'
        '电脑桌面现有 8765 实例无需重启或替换。\n'
        '5. 仅本机开发时使用开发绑定；真机或对外服务需另行部署 HTTPS 网关、配置微信合法域名和服务端密钥，并关闭开发绑定。'
        '具体步骤见 `docs/miniprogram/WECHAT_SETUP.md` 与 `DEPLOYMENT.md`。\n\n'
        '未包含真实客户、企业运行数据库、AppSecret、API Key、设备会话、邀请码或本机私有配置。'
        '公开 AppID、示例域名和文档中的规划不代表服务已经上线。\n'
        '`release-manifest.json` 列出除清单自身外每个文件的 SHA-256；发布校验同时检查 ZIP CRC 与完整文件集合。\n').encode('utf-8')


def verify_package(destination):
    destination = Path(destination)
    with zipfile.ZipFile(destination) as archive:
        items = archive.infolist()
        names = [item.filename for item in items]
        if len(names) != len(set(names)) or len({name.casefold() for name in names}) != len(names):
            raise ValueError('小程序压缩包存在重复文件')
        if sum(item.file_size for item in items) > MAX_PACKAGE_BYTES:
            raise ValueError('小程序压缩包解压内容过大')
        relative = {}
        for item in items:
            safe_name(item.filename)
            file_type = stat.S_IFMT(item.external_attr >> 16)
            if item.is_dir() or file_type not in (0, stat.S_IFREG) or item.file_size > MAX_FILE_BYTES:
                raise ValueError('小程序压缩包包含非普通文件或过大文件')
            if not item.filename.startswith(ARCHIVE_ROOT + '/'):
                raise ValueError('小程序压缩包根目录不正确')
            name = item.filename[len(ARCHIVE_ROOT) + 1:]
            if name != 'release-manifest.json' and not allowed_source(name):
                raise ValueError('小程序压缩包含非允许文件：' + name)
            relative[name] = item
        if archive.testzip():
            raise ValueError('小程序压缩包完整性检查失败')
        try:
            manifest = json.loads(archive.read(ARCHIVE_ROOT + '/release-manifest.json'))
        except (KeyError, ValueError):
            raise ValueError('小程序发布清单缺失或无效') from None
        if not isinstance(manifest, dict) or manifest.get('version') != APP_VERSION or manifest.get('contains_credentials') is not False or manifest.get('contains_customer_data') is not False:
            raise ValueError('小程序发布版本或数据范围声明不正确')
        hashes = manifest.get('files')
        if not isinstance(hashes, dict) or set(hashes) != set(relative) - {'release-manifest.json'}:
            raise ValueError('小程序发布清单文件集合不一致')
        required = {'miniprogram/' + name for name in ROOT_FILES} | {'docs/miniprogram/' + name for name in DOCS} | {'开始使用.md'}
        if not required <= set(hashes):
            raise ValueError('小程序压缩包缺少必要入口或说明')
        for name, digest in hashes.items():
            raw = archive.read(relative[name])
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError('小程序文件校验失败：' + name)
            if PurePosixPath(name).suffix.lower() not in IMAGES:
                check_release_text(name, raw)
    return dict(path=str(destination.resolve()), version=APP_VERSION, files=len(items), verified_files=len(hashes),
        bytes=destination.stat().st_size, sha256=hashlib.sha256(destination.read_bytes()).hexdigest())


def build(destination):
    root = ROOT.absolute()
    files = {'miniprogram/' + name: _read(root, 'miniprogram/' + name) for name in ROOT_FILES}
    for name in SOURCE_DIRS:
        relative = 'miniprogram/' + name
        if (root / relative).exists() or (root / relative).is_symlink():
            files.update(_walk(root, relative))
        elif name in ('pages', 'utils'):
            raise ValueError('小程序必需目录缺失：' + relative)
    for name in DOCS:
        relative = 'docs/miniprogram/' + name
        files[relative] = _read(root, relative)
    files['开始使用.md'] = _guide()
    check_release_text('开始使用.md', files['开始使用.md'])
    if len({name.casefold() for name in files}) != len(files):
        raise ValueError('小程序发布文件名大小写冲突')
    if sum(len(raw) for raw in files.values()) > MAX_PACKAGE_BYTES:
        raise ValueError('小程序发布源内容过大')
    manifest = dict(version=APP_VERSION, status='development_not_deployed', contains_customer_data=False,
        contains_credentials=False, backend_included=False,
        files={name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(files.items())})
    files['release-manifest.json'] = json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8')
    destination = Path(destination).absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    # The x mode intentionally refuses to replace an existing or linked output.
    with zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(files.items()):
            archive.writestr(ARCHIVE_ROOT + '/' + safe_name(name), raw)
    return verify_package(destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.out), ensure_ascii=False, indent=2))
