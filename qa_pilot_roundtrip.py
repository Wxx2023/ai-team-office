"""Real isolated HTTP/worker/export/restore roundtrip with MOCKED model inference.

All business files, credentials and prices are fictional test fixtures. No live
company database or model endpoint is used. Own child processes are hidden and
always terminated. This validates plumbing, not model reasoning quality.
"""
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
FIXTURE_KEY = 'sk-fictional-roundtrip-credential-not-a-real-api-key'
RESULT = dict(status='completed', summary='模拟接口交付：虚构公司资料核对',
    report='【隔离验收模拟响应】A1：事实：虚构公司已建立空台账。资料缺口：项目负责人尚未录入。建议：先补齐项目目标和负责人。此文为固定测试样本，不代表真实模型推理质量。',
    missing_inputs=['虚构项目的负责人尚未录入'], evidence=['隔离测试固定响应，非经营事实'], proposed_actions=[],
    evidence_ids=[], acceptance_checks=[{'id': 'A1', 'status': 'met'}], policy_version='')
MODEL_CALLS = []


class MockDeepSeek(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != '/chat/completions' or self.headers.get('Authorization') != 'Bearer ' + FIXTURE_KEY:
            self.send_response(403)
            self.end_headers()
            return
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        MODEL_CALLS.append({'model': body.get('model'), 'message_count': len(body.get('messages', [])),
                            'request_json_mode': body.get('response_format') == {'type': 'json_object'}})
        answer = {'id': 'fictional-local-http-fixture', 'model': 'deepseek-flash',
            'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant',
                'content': json.dumps(RESULT, ensure_ascii=False)}}],
            'usage': {'prompt_tokens': 1200, 'prompt_cache_hit_tokens': 200,
                      'completion_tokens': 300, 'total_tokens': 1500}}
        raw = json.dumps(answer, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def unused_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class Instance:
    def __init__(self, data, log):
        self.data = data
        self.port = unused_port()
        self.base = f'http://127.0.0.1:{self.port}'
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.token = None
        env = os.environ.copy()
        env.update(AI_OFFICE_DATA=str(data), AI_OFFICE_PORT=str(self.port), PYTHONIOENCODING='utf-8',
                   NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')
        self.log = log.open('w', encoding='utf-8')
        self.proc = subprocess.Popen([sys.executable, str(ROOT / 'server.py')], cwd=ROOT, env=env,
            stdout=self.log, stderr=self.log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        self.log.close()

    def request(self, path, body=None):
        headers = {}
        raw = None
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode('utf-8')
            headers = {'Content-Type': 'application/json', 'Origin': self.base, 'X-Office-Token': self.token or ''}
        req = urllib.request.Request(self.base + path, raw, headers)
        try:
            with self.opener.open(req, timeout=10) as response:
                payload = response.read()
                return json.loads(payload) if response.headers.get_content_type() == 'application/json' else payload
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode('utf-8', errors='replace').replace(FIXTURE_KEY, '[fixture credential]')
            raise AssertionError(f'{path} HTTP {exc.code}: {detail[:500]}') from None

    def ready(self):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise AssertionError('Isolated application exited during startup')
            try:
                health = self.request('/api/health')
                if health.get('ok'):
                    assert Path(health['instance_id']) == self.data.resolve(), 'Wrong instance data directory'
                    state = self.request('/api/state')
                    self.token = state['csrf']
                    return state
            except (OSError, urllib.error.URLError):
                pass
            time.sleep(0.2)
        raise AssertionError('Isolated application did not become ready')


def check(condition, label, checks):
    if not condition:
        raise AssertionError(label)
    checks.append(label)


def run(output):
    MODEL_CALLS.clear()
    output.parent.mkdir(parents=True, exist_ok=True)
    evidence = dict(passed=False, observed_at=datetime.now(timezone.utc).isoformat(),
        validation_scope='actual HTTP + subprocess worker + DPAPI + SQLite accounting + export + restore',
        inference='MOCKED localhost fixed-response DeepSeek-compatible endpoint; not model quality validation',
        external_model_calls=0, business_data='fictional temporary directories only', checks=[])
    checks = evidence['checks']
    instances = []
    mock = ThreadingHTTPServer(('127.0.0.1', 0), MockDeepSeek)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(prefix='ai-office-pilot-roundtrip-') as tmp:
            root = Path(tmp)
            data = root / 'runtime'
            library = root / 'company-documents'
            library.mkdir()
            (library / '虚构企业资料.md').write_text('# 虚构企业\n此目录仅用于本机隔离验收，不含真实客户。\n', 'utf-8')
            try:
                instance = Instance(data, output.parent / 'roundtrip-server.log')
                instances.append(instance)
                state = instance.ready()
                check(not state['company']['initialized'] and not state['settings']['enabled'],
                      'fresh instance starts uninitialized with worker paused', checks)
                instance.request('/api/company/profile', dict(action='initialize',
                    company_name='隔离验收虚构设备公司', industry='虚构工业设备', admin_name='测试管理员',
                    source_root=str(root / 'ledger'), library_root=str(library)))
                instance.request('/api/settings', dict(deepseek_api_key=FIXTURE_KEY,
                    deepseek_base_url=f'http://127.0.0.1:{mock.server_port}', provider='deepseek',
                    deepseek_model='deepseek-flash', auto_retry=0, auto_fallback=False, local_fallback=False))
                instance.request('/api/usage/config', {'prices': [dict(provider='deepseek', model='deepseek-flash',
                    currency='CNY', effective_date='2000-01-01', input_per_million=10,
                    cached_input_per_million=5, output_per_million=20)]})
                operation = instance.request('/api/operations', dict(title='隔离模拟验收任务', owner='project',
                    instruction='只核对虚构空台账并给出资料缺口。此任务用于模拟接口验收。',
                    deliverable='固定模拟核对报告', acceptance='报告注明模拟响应、事实和缺口', priority='high'))
                instance.request('/api/settings', {'enabled': True})
                start = time.monotonic()
                deadline = start + 45
                final_item = None
                while time.monotonic() < deadline:
                    state = instance.request('/api/state')
                    final_item = next((x for x in state['operations']['items'] if x['id'] == operation['id']), None)
                    task = next((x for x in state['tasks'] if x['id'] == operation['task_id']), None)
                    evidence['worker_diagnostics'] = {
                        'operation_status': final_item.get('status') if final_item else None,
                        'task_status': task.get('status') if task else None,
                        'task_error': task.get('error') if task else None,
                        'engine_health': state['engine'].get('health'),
                        'engine_error': state['engine'].get('last_error'),
                        'blocked_until': state['engine'].get('blocked_until'),
                    }
                    if final_item and final_item['status'] == 'awaiting_review':
                        break
                    if final_item and final_item['status'] == 'failed':
                        raise AssertionError('Isolated worker task failed: ' + str(final_item.get('error', ''))[:300])
                    if state['engine'].get('blocked_until'):
                        raise AssertionError('Isolated worker unexpectedly paused routing: ' + str(state['engine'].get('last_error', ''))[:500])
                    time.sleep(0.25)
                check(final_item is not None and final_item['status'] == 'awaiting_review',
                      'real worker completed task and waited for explicit acceptance', checks)
                quality = (task.get('result') or {}).get('_quality', {})
                check(quality.get('acceptance_items') == [{'id': 'A1', 'text': '报告注明模拟响应、事实和缺口'}]
                      and quality.get('semantic_verified') is False and quality.get('automatic_acceptance') is False,
                      'real worker persists task-bound quality checks without automatic acceptance', checks)
                check(not any(item['code'] == 'quality_field_missing' for item in quality.get('findings', [])),
                      'mocked model honors current required delivery schema', checks)
                evidence['quality_fixture'] = quality
                evidence['delivery_seconds'] = round(time.monotonic() - start, 2)
                instance.request('/api/operations/review', dict(id=operation['id'], action='accept',
                    expected_result_hash=final_item['result_hash'], note='仅验收模拟接口链路，不评价真实智能质量'))
                instance.request('/api/settings', {'enabled': False})
                state = instance.request('/api/state')
                accepted = next(x for x in state['operations']['items'] if x['id'] == operation['id'])
                check(accepted['status'] == 'accepted', 'hash-bound explicit acceptance persisted', checks)
                check(FIXTURE_KEY not in json.dumps(state), 'public HTTP state contains no fixture credential', checks)
                check(len(MODEL_CALLS) == 1, 'exactly one localhost mocked inference call', checks)
                usage = state['usage']['recent_attempts'][0]
                check(usage['status'] == 'completed' and usage['input_tokens'] == 1200
                      and usage['cached_input_tokens'] == 200 and usage['output_tokens'] == 300
                      and usage['total_tokens'] == 1500,
                      'provider-reported fixture token counters persisted', checks)
                check(usage['cost_status'] == 'estimated' and abs(usage['estimated_cost_cny'] - 0.017) < 1e-9,
                      'fixture price estimate equals CNY 0.017', checks)
                evidence['usage_fixture'] = {key: usage[key] for key in ('provider', 'model', 'status',
                    'input_tokens', 'cached_input_tokens', 'output_tokens', 'total_tokens',
                    'cost_status', 'estimated_cost_cny')}
                with closing(sqlite3.connect(data / 'office.sqlite3')) as db:
                    value = db.execute("SELECT value FROM settings WHERE key='deepseek_api_key'").fetchone()[0]
                    check(json.loads(value) == '', 'live isolated database stores an empty credential setting', checks)
                protected = data / 'protected' / 'credentials.dpapi.json'
                check(protected.exists() and FIXTURE_KEY.encode() not in protected.read_bytes(),
                      'credential encrypted by real current-user Windows DPAPI', checks)
                backup = instance.request('/api/export')
                backup_path = root / 'business-backup.zip'
                backup_path.write_bytes(backup)
                with zipfile.ZipFile(io.BytesIO(backup)) as archive:
                    check(not any('protected' in name or name.startswith('runs/') for name in archive.namelist()),
                          'ordinary export excludes protected credentials and run archives', checks)
                    check(FIXTURE_KEY.encode() not in archive.read('office.sqlite3'),
                          'exported SQLite file has no fixture credential bytes', checks)
                    check(json.loads(archive.read('backup-manifest.json'))['credentials_included'] is False,
                          'export manifest records credentials excluded', checks)
                    evidence['backup_members'] = archive.namelist()
                instance.close()
                instances.remove(instance)
                if (ROOT / 'restore_pilot.py').exists():
                    import restore_pilot
                    target = root / 'restored-runtime'
                    restored = restore_pilot.restore(backup_path, target, code_root=ROOT)
                    check(restored['credentials_restored'] is False and restored['automation_enabled'] is False,
                          'restore reports credentials absent and automations disabled', checks)
                    restored_instance = Instance(target, output.parent / 'roundtrip-restored-server.log')
                    instances.append(restored_instance)
                    restored_state = restored_instance.ready()
                    for key in restore_pilot.AUTOMATION_KEYS:
                        check(restored_state['settings'][key] is False, 'restored setting disabled: ' + key, checks)
                    check(not restored_state['model']['key_configured'] and not (target / 'protected').exists(),
                          'restored startup has no DPAPI credential or key', checks)
                    restored_op = next(x for x in restored_state['operations']['items'] if x['id'] == operation['id'])
                    check(restored_op['status'] == 'accepted' and restored_op['result_hash'] == accepted['result_hash'],
                          'restored accepted operation and exact result hash survive restart', checks)
                    check(restored_state['usage']['recent_attempts'][0]['estimated_cost_cny'] == usage['estimated_cost_cny'],
                          'restored usage evidence and estimate preserved', checks)
                    evidence['restore'] = {'tested': True, 'startup_verified': True, 'automations_disabled': True,
                        'credentials_restored': False, 'accepted_operation_preserved': True}
                else:
                    evidence['restore'] = {'tested': False, 'reason': 'restore module not yet available'}
                check(len(MODEL_CALLS) == 1, 'restored paused worker did not issue further inference calls', checks)
                evidence['mock_http_calls'] = MODEL_CALLS
                evidence['passed'] = True
            finally:
                for instance in reversed(instances):
                    instance.close()
                instances.clear()
    except Exception as exc:
        evidence['error'] = (type(exc).__name__ + ': ' + str(exc)).replace(FIXTURE_KEY, '[fixture credential]')[:1500]
        raise
    finally:
        mock.shutdown()
        mock.server_close()
        evidence['mock_http_calls'] = list(MODEL_CALLS)
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2).replace(FIXTURE_KEY, '[fixture credential]'), 'utf-8')
    return evidence


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '_archive' / 'commercial-pilot-20260920' / 'qa' / 'roundtrip.json')
    arguments = parser.parse_args()
    result = run(arguments.output)
    print(json.dumps({'passed': result['passed'], 'checks': len(result['checks']),
        'inference': result['inference'], 'mock_http_calls': len(result['mock_http_calls']),
        'restore': result['restore'], 'evidence_file': str(arguments.output.resolve())}, ensure_ascii=False))
