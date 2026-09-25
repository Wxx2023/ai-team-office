"""Compile the native client with an installed WeChat toolchain; no live API calls."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent


def run(command, cwd):
    result = subprocess.run([str(value) for value in command], cwd=cwd, capture_output=True,
                            text=True, encoding='utf-8', errors='replace', timeout=60,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RuntimeError('编译或语法检查失败：' + '\n' + (result.stderr or result.stdout)[-3000:])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--node', default='node')
    parser.add_argument('--wechat-resources', type=Path, required=True,
                        help='开发者工具的 resources 目录')
    parser.add_argument('--out', type=Path, default=ROOT / 'artifacts' / 'miniprogram-check')
    args = parser.parse_args()
    project = ROOT / 'miniprogram'
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    config = json.loads((project / 'app.json').read_text('utf-8'))
    project_config = json.loads((project / 'project.config.json').read_text('utf-8'))
    for page in config['pages']:
        for suffix in ('.js', '.json', '.wxml'):
            if not (project / (page + suffix)).is_file():
                raise ValueError('页面缺少必要文件：' + page + suffix)
    for path in project.rglob('*.json'):
        if path.name == 'project.private.config.json' or 'node_modules' in path.parts:
            continue
        json.loads(path.read_text('utf-8'))
    scripts = [p for p in project.rglob('*.js') if not {'node_modules', 'tests'} & set(p.parts)]
    for path in scripts:
        run([args.node, '--check', path], project)
    compilers = args.wechat_resources / 'app.asar.unpacked' / 'node_modules' / 'wcc-exec'
    wxml = [p.relative_to(project).as_posix() for p in project.rglob('*.wxml')]
    wxss = [p.relative_to(project).as_posix() for p in project.rglob('*.wxss')]
    for binary, files, target in [('wcc.exe', wxml, 'wxml.js'), ('wcsc.exe', wxss, 'wxss.js')]:
        if not (compilers / binary).is_file():
            raise ValueError('未找到微信官方编译器：' + binary)
        run([compilers / binary, '-o', out / target, *files], project)
        if not (out / target).is_file() or not (out / target).stat().st_size:
            raise ValueError('微信编译器没有生成输出：' + target)
    report = dict(appid=project_config['appid'], pages=len(config['pages']),
                  javascript_files=len(scripts), wxml_files=len(wxml), wxss_files=len(wxss),
                  native_compile='passed', javascript_syntax='passed',
                  live_wechat_login_tested=False, real_device_tested=False,
                  cloud_deployed=False)
    (out / 'native-compile-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
