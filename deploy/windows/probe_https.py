"""Read-only public boundary probe: no keys, login codes or business mutations."""
import argparse
import json
import urllib.error
import urllib.request
from prepare_instance import domain_name


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


CASES = (
    ('GET', '/', 404), ('GET', '/office3d.html', 404),
    ('GET', '/api/state', 404), ('GET', '/api/export', 404),
    ('GET', '/api/mobile/devices', 404), ('GET', '/data/office.sqlite3', 404),
    ('POST', '/api/mobile/v1/auth/pair', 404),
    ('GET', '/api/mobile/v1/auth/wechat', 404),
    ('POST', '/api/mobile/v1/overview', 404),
    ('GET', '/api/mobile/v1/session/', 404),
    ('GET', '/api/mobile/v1/session', 401),
)


def probe(domain):
    domain = domain_name(domain)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    results = []
    for method, path, expected in CASES:
        headers = {'Content-Type': 'application/json'}
        if path.endswith('/auth/pair'):
            headers.update({'X-Forwarded-For': '127.0.0.1', 'Forwarded': 'for=127.0.0.1'})
        req = urllib.request.Request('https://' + domain + path,
                                     data=b'{}' if method == 'POST' else None,
                                     headers=headers, method=method)
        try:
            with opener.open(req, timeout=15) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
        except OSError:
            status = 'network_or_tls_error'
        results.append({'method': method, 'path': path, 'expected': expected,
                        'actual': status, 'passed': status == expected})
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--domain', required=True)
    args = parser.parse_args()
    results = probe(args.domain)
    print(json.dumps({'checks': results, 'all_passed': all(r['passed'] for r in results),
                      'scope': 'TLS and unauthenticated boundary only; no real WeChat login or business flow tested'}, indent=2))
    raise SystemExit(0 if all(r['passed'] for r in results) else 1)
