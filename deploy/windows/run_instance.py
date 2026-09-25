"""Run only a separately prepared Windows company instance on loopback."""
import argparse
import os
from pathlib import Path
import sys
import threading
from http.server import ThreadingHTTPServer

from prepare_instance import SOURCE, inspect_database, load_config, safe_root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--setup', action='store_true', help='Local configuration server; automatic AI workers remain paused.')
    parser.add_argument('--check', action='store_true', help='Check production metadata and DPAPI as this user without starting a listener or workers.')
    args = parser.parse_args()
    if args.check and args.setup:
        parser.error('--check and --setup cannot be combined')
    config = load_config(args.config)
    if os.name != 'nt':
        parser.exit(1, 'Production credentials require Windows current-user DPAPI.\n')
    root = safe_root(config['instance_root'])
    data = root / 'data'
    safe_root(data)
    if not data.is_dir():
        parser.exit(1, 'Dedicated data directory is missing.\n')
    # Do not inherit the development machine's authentication shortcuts/config.
    os.environ['AI_OFFICE_DATA'] = str(data)
    os.environ['AI_OFFICE_PORT'] = str(config['port'])
    os.environ['AI_OFFICE_MOBILE_DEV'] = '0'
    for name in ('WECHAT_APP_ID', 'WECHAT_APP_SECRET'):
        os.environ.pop(name, None)
    sys.path.insert(0, str(SOURCE))
    import server as app
    if not args.setup:
        try:
            if inspect_database(config) != config['company_profile_id']:
                raise ValueError('Company binding missing or changed.')
            if not app.secret_store.load(data, 'wechat_app_secret'):
                raise ValueError('Configure the WeChat AppSecret as this same Windows service user.')
        except Exception:
            parser.exit(1, 'Production preflight failed: company/account/domain/DPAPI configuration requires local review.\n')
    if args.check:
        print('Production metadata and same-user WeChat DPAPI check passed. No listener or AI workers started.')
        return
    app.init()
    server = ThreadingHTTPServer(('127.0.0.1', config['port']), app.Handler)
    if not args.setup:
        threading.Thread(target=app.ENGINE.clock_loop, daemon=True, name='office-clock').start()
        threading.Thread(target=app.ENGINE.loop, daemon=True, name='office-worker').start()
    print('AI Office dedicated instance: http://127.0.0.1:' + str(config['port']) +
          (' (setup only; AI workers paused)' if args.setup else ' (production loopback)'), flush=True)
    try:
        server.serve_forever()
    finally:
        app.ENGINE.stop = True
        server.server_close()


if __name__ == '__main__':
    main()
