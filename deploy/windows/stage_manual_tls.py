"""Stage/check one deterministic manual-TLS candidate; never start a listener.

Run from ops with --source-deployment-dir pointing to the reviewed application
deploy/windows directory. The frozen application's Caddyfile is never edited.
No certificate acquisition, dependency installation, DNS or task registration.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import ssl
import stat

DEFAULT_SOURCE = r'C:\AI-Office\app\deploy\windows'
CANDIDATE = 'Caddyfile.manual-tls'
CERTIFICATE = Path('certificates') / 'manual' / 'fullchain.pem'
PRIVATE_KEY = Path('certificates') / 'manual' / 'private.key'


def checked_path(value, *, root=None, required=True, file=False):
    """Check every existing component before resolution, including reparse points."""
    raw = os.fspath(value)
    path = Path(raw)
    if not path.is_absolute() or '..' in path.parts or raw.startswith('\\\\'):
        raise ValueError('Use an absolute local path without traversal.')
    if any(ord(c) < 32 or c in '"{}*?' for c in raw):
        raise ValueError('Unsupported deployment path characters.')
    if os.name == 'nt' and (':' in raw[2:] or any(p.endswith(('.', ' ')) for p in path.parts)):
        raise ValueError('Alternate streams and ambiguous Windows paths are not allowed.')
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            if required or part != path and file:
                raise ValueError('A required deployment path is missing.') from None
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Links and reparse points are not allowed.')
        if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
            raise ValueError('Hard-linked deployment or certificate files are not allowed.')
    resolved = path.resolve()
    if root is not None and not resolved.is_relative_to(Path(root).resolve()):
        raise ValueError('The path leaves this instance.')
    if required and (not resolved.is_file() if file else not resolved.exists()):
        raise ValueError('A required deployment file or directory is missing.')
    return resolved


def deployment_module(source_directory):
    source = checked_path(source_directory)
    if not source.is_dir():
        raise ValueError('The reviewed source deployment directory is required.')
    module_path = checked_path(source / 'prepare_instance.py', root=source, file=True)
    spec = importlib.util.spec_from_file_location('manual_tls_deployment_source', module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def expected_candidate(config_path, source_directory=DEFAULT_SOURCE):
    marker = checked_path(config_path, file=True)
    deploy = deployment_module(source_directory)
    config = deploy.load_config(marker)
    root = checked_path(deploy.safe_root(config['instance_root']))
    original = checked_path(root / 'Caddyfile', root=root, file=True)
    baseline = deploy.caddyfile(config)
    if original.read_text(encoding='utf-8') != baseline:
        raise ValueError('Original Caddyfile differs from the restricted generated configuration.')
    target = checked_path(root / CANDIDATE, root=root, required=False)
    certificate = checked_path(root / CERTIFICATE, root=root, required=False)
    private_key = checked_path(root / PRIVATE_KEY, root=root, required=False)
    global_anchor = '    admin off\n'
    site_anchor = '\n' + deploy.domain_name(config['domain']) + ' {\n'
    if baseline.count(global_anchor) != 1 or baseline.count(site_anchor) != 1:
        raise ValueError('Unsupported reviewed Caddyfile structure.')
    rendered = baseline.replace(global_anchor, global_anchor + '    auto_https disable_certs\n', 1)
    rendered = rendered.replace(site_anchor, site_anchor +
        f'    tls "{certificate.as_posix()}" "{private_key.as_posix()}"\n', 1)
    return root, target, certificate, private_key, rendered


def stage(config_path, source_directory=DEFAULT_SOURCE):
    root, target, _, _, rendered = expected_candidate(config_path, source_directory)
    # Exclusive creation avoids replacing either a previous candidate or a file
    # which appeared after preflight. Existing identical content is idempotent.
    try:
        output = target.open('x', encoding='utf-8', newline='\n')
    except FileExistsError:
        checked_path(target, root=root, file=True)
        if target.read_text(encoding='utf-8') != rendered:
            raise ValueError('An existing manual-TLS candidate differs; no file was overwritten.') from None
        return target, False
    with output:
        identity = os.fstat(output.fileno())
        try:
            output.write(rendered)
            output.flush()
            os.fsync(output.fileno())
        except Exception:
            # Leave a partial file for explicit review rather than remove a path
            # that another process might have replaced. A retry will fail closed.
            raise ValueError('Candidate write failed; review the partial candidate before retrying.') from None
    checked_path(target, root=root, file=True)
    current = target.stat()
    if (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino) or target.read_text(encoding='utf-8') != rendered:
        raise ValueError('Candidate changed during creation; review before use.')
    return target, True


def check(config_path, source_directory=DEFAULT_SOURCE):
    root, target, certificate, private_key, rendered = expected_candidate(config_path, source_directory)
    checked_path(target, root=root, file=True)
    if target.read_text(encoding='utf-8') != rendered:
        raise ValueError('Manual-TLS candidate differs from the deterministic allowed configuration.')
    for path, limit in ((certificate, 1024 * 1024), (private_key, 128 * 1024)):
        checked_path(path, root=root, file=True)
        if not 0 < path.stat().st_size <= limit:
            raise ValueError('Certificate/private-key file is empty or exceeds the size limit.')
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        # Never prompt for an encrypted-key password in an unattended preflight.
        context.load_cert_chain(str(certificate), str(private_key), password=lambda: b'')
    except (OSError, ValueError):
        raise ValueError('Certificate/private-key loading failed; no file contents are displayed.') from None
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('stage', 'check'))
    parser.add_argument('--config', required=True)
    parser.add_argument('--source-deployment-dir', default=DEFAULT_SOURCE)
    args = parser.parse_args()
    try:
        if args.command == 'stage':
            _, created = stage(args.config, args.source_deployment_dir)
            print('Manual-TLS candidate ' + ('created' if created else 'already matches') +
                  '. Original Caddyfile unchanged; certificate/keypair not checked. No listener or task started.')
        else:
            check(args.config, args.source_deployment_dir)
            print('Manual-TLS candidate and keypair load check passed. No listener or task started. '
                  'SAN/hostname, validity dates, public trust and revocation are NOT verified by this check.')
    except (OSError, ValueError, ImportError) as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
