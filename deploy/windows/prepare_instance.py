"""Prepare a clean single-company Windows instance. No DNS/network mutations."""
from __future__ import annotations
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

SOURCE = Path(__file__).resolve().parents[2]
MARKER = '.ai-office-hosted-instance.json'
READS = ('overview', 'team', 'contacts', 'task', 'session')
WRITES = ('auth/wechat', 'tasks', 'review', 'decision', 'contact', 'contact-delete',
          'contact-restore', 'interaction', 'recommend', 'logout')


def safe_root(value):
    raw = Path(value)
    if not raw.is_absolute() or '..' in raw.parts or len(raw.parts) < 3:
        raise ValueError('Use an absolute dedicated instance directory, not a drive root.')
    if str(raw).startswith('\\\\'):
        raise ValueError('Network shares are not supported for SQLite/DPAPI storage.')
    for part in (raw, *raw.parents):
        if part.is_symlink() or (hasattr(part, 'is_junction') and part.is_junction()):
            raise ValueError('Links and junctions are not allowed in instance paths.')
    root = raw.resolve()
    if root == SOURCE or root in SOURCE.parents or SOURCE in root.parents:
        raise ValueError('The hosted instance must be outside the source/development tree.')
    return root


def domain_name(value):
    value = str(value).lower()
    if len(value) > 253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', value):
        raise ValueError('Use a public DNS hostname only, without a scheme, port or path.')
    return value


def validate_config(config):
    if not isinstance(config, dict) or set(config) != {'schema', 'domain', 'port', 'instance_root', 'company_profile_id'}:
        raise ValueError('Invalid deployment configuration fields.')
    if config['schema'] != 1:
        raise ValueError('Unsupported deployment configuration schema.')
    domain_name(config['domain'])
    port = config['port']
    if type(port) is not int or not 1024 <= port <= 65535 or port == 8765:
        raise ValueError('Choose a dedicated unprivileged backend port, never 8765.')
    safe_root(config['instance_root'])
    if config['company_profile_id'] and not re.fullmatch('[a-f0-9]{32}', config['company_profile_id']):
        raise ValueError('Invalid company profile ID.')
    return config


def load_config(path):
    path = Path(path)
    if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
        raise ValueError('Configuration must not be a link.')
    config = validate_config(json.loads(path.read_text(encoding='utf-8-sig')))
    root = safe_root(config['instance_root'])
    if path.resolve() != root / MARKER:
        raise ValueError('Configuration must be the marker in its own instance root.')
    return config


def caddyfile(config):
    validate_config(config)
    port, domain = config['port'], domain_name(config['domain'])
    storage = safe_root(safe_root(config['instance_root']) / 'certificates').as_posix()
    if any(c in storage for c in '\n\r"{}'):
        raise ValueError('Instance path contains unsupported Caddyfile characters.')
    read_paths = ' '.join('/api/mobile/v1/' + name for name in READS)
    write_paths = ' '.join('/api/mobile/v1/' + name for name in WRITES)
    proxy = f'''reverse_proxy 127.0.0.1:{port} {{
                header_up Host 127.0.0.1:{port}
                header_up -Cookie
                header_up -X-Office-Token
                header_up -Forwarded
                header_up -X-Forwarded-*
                header_down -Set-Cookie
                unhealthy_request_count 32
                transport http {{
                    dial_timeout 3s
                    response_header_timeout 35s
                    read_timeout 40s
                    write_timeout 15s
                    max_conns_per_host 32
                    network_proxy none
                }}
            }}'''
    return f'''# Generated; no secrets. Validate before starting. Do not add a catch-all proxy.
{{
    admin off
    persist_config off
    storage file_system {{
        root "{storage}"
    }}
    log {{
        # HTTP error entries can include request URLs; do not persist them.
        exclude http.log.error
    }}
    servers {{
        protocols h1 h2
        max_header_size 16KB
        timeouts {{
            read_header 10s
            read_body 15s
            write 50s
            idle 60s
        }}
    }}
}}

{domain} {{
    # No access logger: never record Authorization, login codes or URL queries.
    header {{
        -Server
        Cache-Control "no-store"
        X-Content-Type-Options "nosniff"
        Strict-Transport-Security "max-age=31536000"
    }}
    @mobile_reads {{
        method GET
        path {read_paths}
    }}
    @mobile_writes {{
        method POST
        path {write_paths}
    }}
    route {{
        request_body {{
            max_size 50000
        }}
        handle @mobile_reads {{
            {proxy}
        }}
        handle @mobile_writes {{
            {proxy}
        }}
        handle {{
            respond "Not found" 404
        }}
    }}
}}
'''


def prepare(root, domain, port):
    root = safe_root(root)
    config = validate_config(dict(schema=1, domain=domain_name(domain), port=port,
                                  instance_root=str(root), company_profile_id=''))
    rendered = caddyfile(config)
    if root.exists():
        raise ValueError('Instance directory already exists; refusing to reuse or copy its data.')
    root.mkdir(parents=True, exist_ok=False)
    (root / 'data').mkdir()
    (root / 'certificates').mkdir()
    (root / MARKER).write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (root / 'Caddyfile').write_text(rendered, encoding='utf-8')
    return config


def inspect_database(config):
    """Read only metadata; never print business content, credentials or hashes."""
    root = safe_root(config['instance_root'])
    db = root / 'data' / 'office.sqlite3'
    safe_root(db.parent)
    if not db.is_file() or db.is_symlink():
        raise ValueError('Configure the clean instance locally first; database is missing.')
    try:
        with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as c:
            row = c.execute("SELECT value FROM settings WHERE key='company_profile'").fetchone()
            profile = json.loads(row[0]) if row else {}
            enabled = c.execute('SELECT enabled FROM office_access_config WHERE id=1').fetchone()
            admin = c.execute("SELECT 1 FROM office_users WHERE active=1 AND role='admin' LIMIT 1").fetchone()
            appid = c.execute("SELECT value FROM settings WHERE key='wechat_app_id'").fetchone()
            base = c.execute("SELECT value FROM settings WHERE key='mobile_api_base'").fetchone()
    except (sqlite3.Error, ValueError, TypeError):
        raise ValueError('Cannot read instance deployment metadata; configure the instance locally.') from None
    if profile.get('status') != 'ready' or not re.fullmatch('[a-f0-9]{32}', str(profile.get('profile_id', ''))):
        raise ValueError('Complete the dedicated company profile before deployment.')
    if not enabled or enabled[0] != 1 or not admin:
        raise ValueError('An active administrator and enabled company account mode are required.')
    if not appid or not re.fullmatch('wx[a-fA-F0-9]{16}', str(json.loads(appid[0]))):
        raise ValueError('Configure the WeChat AppID through the local administrator screen.')
    if not base or json.loads(base[0]) != 'https://' + config['domain']:
        raise ValueError('The configured mobile HTTPS address must match this deployment domain.')
    return profile['profile_id']


def bind_profile(path):
    config = load_config(path)
    if config['company_profile_id']:
        raise ValueError('Company is already bound; no automatic reassignment is allowed.')
    config['company_profile_id'] = inspect_database(config)
    Path(path).write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    new = sub.add_parser('prepare')
    new.add_argument('--instance-root', required=True)
    new.add_argument('--domain', required=True)
    new.add_argument('--port', type=int, default=8878)
    bind = sub.add_parser('bind-company')
    bind.add_argument('--config', required=True)
    check = sub.add_parser('check')
    check.add_argument('--config', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            config = prepare(args.instance_root, args.domain, args.port)
            print('Prepared clean instance; nothing started, no DNS changed. Configure locally next.')
        elif args.command == 'bind-company':
            bind_profile(args.config)
            print('Bound this configuration to the initialized company. Nothing started.')
        else:
            config = load_config(args.config)
            profile_id = inspect_database(config)
            if profile_id != config['company_profile_id']:
                raise ValueError('Company binding missing or changed; deployment refused.')
            actual = (safe_root(config['instance_root']) / 'Caddyfile').read_text(encoding='utf-8')
            if actual != caddyfile(config):
                raise ValueError('Caddyfile differs from the restricted generated configuration.')
            print('Metadata/configuration checks passed. Does not verify DNS, TLS, credentials or real login.')
    except (OSError, ValueError) as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
