"""Per-attempt usage evidence and versioned estimates, never a provider invoice.

All counters come from provider responses. Unknown usage/prices stay NULL. Prices
are explicitly supplied by the customer; there are no bundled price assumptions.
"""
import json
import math
import uuid
from datetime import datetime, timedelta
from pathlib import Path

PROVIDERS = ('deepseek', 'codex', 'local')
COUNTERS = ('input_tokens', 'cached_input_tokens', 'output_tokens', 'total_tokens')
LIMIT_NOTE = '按已取得用量和已配置单价估算；缺失用量、未配置价格、在途调用及供应商其他费用不在总额内，不能作为账单或硬性总费用上限。'
DEFAULT_CONFIG = {'account_mode': 'customer_byok', 'daily_estimate_cap_cny': None,
                  'task_estimate_cap_cny': None, 'unknown_cost_policy': 'allow',
                  'codex_subscription_monthly_estimate_cny': None}


def init(c):
    c.executescript('''
    CREATE TABLE IF NOT EXISTS usage_prices(
      id TEXT PRIMARY KEY,provider TEXT NOT NULL,model TEXT NOT NULL,currency TEXT NOT NULL,
      effective_date TEXT NOT NULL,input_per_million REAL NOT NULL,
      cached_input_per_million REAL NOT NULL,output_per_million REAL NOT NULL,created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS usage_price_lookup ON usage_prices(provider,model,effective_date);
    CREATE TABLE IF NOT EXISTS usage_attempts(
      attempt_id INTEGER PRIMARY KEY,task_id TEXT NOT NULL,provider TEXT NOT NULL,model TEXT,
      started_at TEXT NOT NULL,ended_at TEXT,elapsed_ms INTEGER,status TEXT NOT NULL,
      input_tokens INTEGER,cached_input_tokens INTEGER,output_tokens INTEGER,total_tokens INTEGER,
      usage_status TEXT NOT NULL DEFAULT 'unknown',usage_json TEXT,
      price_version TEXT,estimated_cost_cny REAL,cost_status TEXT NOT NULL DEFAULT 'unknown',detail TEXT);
    CREATE INDEX IF NOT EXISTS usage_attempt_dates ON usage_attempts(started_at);
    ''')
    c.execute('INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)',
              ('usage_metering', json.dumps(DEFAULT_CONFIG)))


def config(c):
    r = c.execute("SELECT value FROM settings WHERE key='usage_metering'").fetchone()
    return {**DEFAULT_CONFIG, **(json.loads(r[0]) if r else {})}


def recover_interrupted(c, app):
    """Call once on service startup, not on routine snapshots or requests.
    ended_at is the recovery detection time; elapsed runtime remains unknown.
    """
    return c.execute("UPDATE usage_attempts SET status='interrupted',ended_at=?,detail=? WHERE status='running' AND ended_at IS NULL",
                     (app.now(), '服务重启时发现未结束的尝试；结束时间为恢复检测时间，实际耗时及未保存用量未知。')).rowcount


def _money(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1e9:
        raise ValueError(label + '必须为非负有限数值')
    return float(value)


def save_config(c, app, body):
    """Config API: {daily_estimate_cap_cny: number|null, prices: [{provider,model,
    effective_date: YYYY-MM-DD,currency:'CNY',input_per_million,
    cached_input_per_million,output_per_million}]}. Every price is a new version.
    No API keys are accepted or returned here; use the existing secret settings.
    """
    if not isinstance(body, dict) or set(body) - {*DEFAULT_CONFIG, 'prices'}:
        raise ValueError('用量设置字段无效')
    cfg = config(c)
    if 'account_mode' in body and body['account_mode'] != 'customer_byok':
        raise ValueError('商业试点仅支持客户自有模型账户（BYOK）')
    if 'daily_estimate_cap_cny' in body:
        cap = body['daily_estimate_cap_cny']
        cfg['daily_estimate_cap_cny'] = None if cap is None else _money(cap, '每日已知估算额阈值')
    for key, label in (('task_estimate_cap_cny', '单任务已知估算额阈值'),
                       ('codex_subscription_monthly_estimate_cny', 'Codex每月订阅估算')):
        if key in body:
            cfg[key] = None if body[key] is None else _money(body[key], label)
    if 'unknown_cost_policy' in body:
        if body['unknown_cost_policy'] not in ('allow', 'pause_cloud'):
            raise ValueError('未知费用策略必须为allow或pause_cloud')
        cfg['unknown_cost_policy'] = body['unknown_cost_policy']
    prices = body.get('prices', [])
    if not isinstance(prices, list) or len(prices) > 30:
        raise ValueError('价格版本应为不超过30项的数组')
    valid = []
    for p in prices:
        if not isinstance(p, dict) or p.get('provider') not in PROVIDERS or p.get('currency', 'CNY') != 'CNY':
            raise ValueError('供应商或币种无效，仅支持CNY')
        if p['provider'] == 'codex':
            raise ValueError('本项目Codex使用登录订阅账户，不能按API token价格计算；请单独填写每月订阅估算')
        if set(p) - {'provider', 'model', 'currency', 'effective_date', 'input_per_million', 'cached_input_per_million', 'output_per_million'}:
            raise ValueError('价格字段无效')
        model = p.get('model')
        if not isinstance(model, str) or not 1 <= len(model.strip()) <= 120:
            raise ValueError('必须填写准确模型名称')
        date = p.get('effective_date')
        try:
            if datetime.strptime(date, '%Y-%m-%d').strftime('%Y-%m-%d') != date:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError('价格生效日期格式必须为YYYY-MM-DD') from None
        rates = [_money(p.get(k), k) for k in ('input_per_million', 'cached_input_per_million', 'output_per_million')]
        valid.append((uuid.uuid4().hex, p['provider'], model.strip(), 'CNY', date, *rates, app.now()))
    for row in valid:
        c.execute('INSERT INTO usage_prices VALUES(?,?,?,?,?,?,?,?,?)', row)
    c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', ('usage_metering', json.dumps(cfg)))
    return {'config': cfg, 'price_versions_added': len(valid), 'limit_note': LIMIT_NOTE}


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 2**53 else None


def _normalize(provider, payload):
    source = payload if isinstance(payload, dict) else {}
    usage = source.get('usage', {}) if provider != 'local' else source
    usage = usage if isinstance(usage, dict) else {}
    if provider == 'deepseek':
        keys = ('prompt_tokens', 'prompt_cache_hit_tokens', 'completion_tokens', 'total_tokens')
    elif provider == 'codex':
        keys = ('input_tokens', 'cached_input_tokens', 'output_tokens', 'total_tokens')
    else:
        keys = ('prompt_eval_count', 'prompt_eval_cached_count', 'eval_count', 'total_tokens')
    counts = dict(zip(COUNTERS, (_int(usage.get(k)) for k in keys)))
    # Preserve actual counters only; do not infer zero cache hits or invented totals.
    numeric = {k: v for k, v in usage.items() if _int(v) is not None}
    model = source.get('model')
    return {'model': model if isinstance(model, str) and model else None,
            **counts, 'raw_usage': numeric}


def capture_payload(rd, provider, payload):
    """Call immediately after receiving JSON, before validating model content."""
    data = _normalize(provider, payload)
    (Path(rd) / ('meter-' + provider + '.json')).write_text(json.dumps(data), encoding='utf-8')


def capture_model(rd, provider, model):
    if isinstance(model, str) and model:
        (Path(rd) / ('meter-model-' + provider + '.json')).write_text(json.dumps({'model': model}), encoding='utf-8')


def artifact_stamp(rd, provider):
    names = ['meter-' + provider + '.json', 'meter-model-' + provider + '.json',
             {'deepseek': 'response.json', 'codex': 'events.jsonl', 'local': 'local-response.json'}[provider]]
    out = {}
    for name in names:
        try:
            st = (Path(rd) / name).stat()
            out[name] = (st.st_mtime_ns, st.st_size)
        except OSError:
            out[name] = None
    return out


def read_usage(rd, provider, before=None):
    """Only read artifacts changed by this attempt; never charge old retry files."""
    before = before or {}
    after = artifact_stamp(rd, provider)
    def read(name):
        if after.get(name) is None or (name in before and before[name] == after[name]):
            return None
        try:
            return json.loads((Path(rd) / name).read_text('utf-8'))
        except (OSError, ValueError):
            return None
    captured = read('meter-' + provider + '.json')
    data = captured if isinstance(captured, dict) else None
    if data is None and provider in ('deepseek', 'local'):
        data = _normalize(provider, read('response.json' if provider == 'deepseek' else 'local-response.json'))
    elif data is None and provider == 'codex':
        values = []
        if after.get('events.jsonl') is not None and before.get('events.jsonl') != after['events.jsonl']:
            try:
                with (Path(rd) / 'events.jsonl').open(encoding='utf-8') as f:
                    for line in f:
                        try:
                            e = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(e, dict) and e.get('type') == 'turn.completed':
                            values.append(_normalize(provider, e))
            except OSError:
                pass
        data = {k: sum(v[k] for v in values) if values and all(v[k] is not None for v in values) else None for k in COUNTERS}
        data.update(model=None, raw_usage={'completed_turn_count': len(values)})
    data = data or _normalize(provider, {})
    meta = read('meter-model-' + provider + '.json')
    if not data.get('model') and isinstance(meta, dict):
        data['model'] = meta.get('model')
    return data


def begin(c, app, attempt_id, task_id, provider, model):
    c.execute('INSERT INTO usage_attempts(attempt_id,task_id,provider,model,started_at,status) VALUES(?,?,?,?,?,?)',
              (attempt_id, task_id, provider, model, app.now(), 'running'))


def finish(c, app, attempt_id, status, elapsed_ms, usage, detail=''):
    if status not in ('completed', 'failed', 'cancelled'):
        raise ValueError('无效的调用结束状态')
    r = c.execute('SELECT * FROM usage_attempts WHERE attempt_id=?', (attempt_id,)).fetchone()
    if not r or r['ended_at']:
        return
    model = usage.get('model') or r['model']
    counts = {k: _int(usage.get(k)) for k in COUNTERS}
    inp, cache, out = (counts[k] for k in COUNTERS[:3])
    complete = inp is not None and out is not None
    invalid = (inp is not None and cache is not None and cache > inp)
    usage_status = 'invalid' if invalid else 'reported' if complete else 'partial' if any(v is not None for v in counts.values()) else 'unknown'
    price = c.execute('SELECT * FROM usage_prices WHERE provider=? AND model=? AND effective_date<=? ORDER BY effective_date DESC,created_at DESC,rowid DESC LIMIT 1',
                      (r['provider'], model, r['started_at'][:10])).fetchone()
    cost = None
    if r['provider'] == 'codex':
        # Token counters from the CLI do not imply token-billed API charges.
        price = None
        cost_status = 'subscription_not_per_call'
    elif not complete or invalid:
        cost_status = 'usage_unknown' if not invalid else 'usage_invalid'
    elif price is None:
        cost_status = 'price_missing'
    elif cache is None and price['input_per_million'] != price['cached_input_per_million']:
        cost_status = 'cache_usage_unknown'
    else:
        cost = ((inp - (cache or 0)) * price['input_per_million'] + (cache or 0) * price['cached_input_per_million'] + out * price['output_per_million']) / 1e6
        cost_status = 'estimated'
    c.execute('''UPDATE usage_attempts SET model=?,ended_at=?,elapsed_ms=?,status=?,
      input_tokens=?,cached_input_tokens=?,output_tokens=?,total_tokens=?,usage_status=?,usage_json=?,
      price_version=?,estimated_cost_cny=?,cost_status=?,detail=? WHERE attempt_id=?''',
      (model, app.now(), max(0, int(elapsed_ms)), status, *(counts[k] for k in COUNTERS), usage_status,
       json.dumps(usage.get('raw_usage', {})), price['id'] if price else None, cost, cost_status, detail[:600], attempt_id))


def _summary(c, since, until):
    rows = [dict(r) for r in c.execute('SELECT * FROM usage_attempts WHERE started_at>=? AND started_at<?', (since, until))]
    return _rows_summary(rows)


def _rows_summary(rows):
    # Old token-price estimates for a subscription must not be presented as API spend.
    priced = [r for r in rows if r['estimated_cost_cny'] is not None and r['provider'] != 'codex']
    return {'attempts': len(rows), 'success': sum(r['status'] == 'completed' for r in rows),
            'failed': sum(r['status'] == 'failed' for r in rows), 'cancelled': sum(r['status'] == 'cancelled' for r in rows),
            'running': sum(r['status'] == 'running' for r in rows),
            'interrupted': sum(r['status'] == 'interrupted' for r in rows),
            'usage_missing': sum(r['usage_status'] != 'reported' for r in rows),
            'price_missing': sum(r['price_version'] is None for r in rows),
            'cost_unknown': len(rows) - len(priced), 'costed_attempts': len(priced),
            'subscription_attempts': sum(r['provider'] == 'codex' for r in rows),
            'legacy_subscription_token_estimates_excluded': sum(r['provider'] == 'codex' and r['estimated_cost_cny'] is not None for r in rows),
            'cost_complete': bool(rows) and len(priced) == len(rows),
            'known_estimated_cost_cny': round(sum(r['estimated_cost_cny'] for r in priced), 8) if priced else None,
            'reported_input_tokens': sum(r['input_tokens'] for r in rows if r['input_tokens'] is not None) if any(r['input_tokens'] is not None for r in rows) else None,
            'reported_output_tokens': sum(r['output_tokens'] for r in rows if r['output_tokens'] is not None) if any(r['output_tokens'] is not None for r in rows) else None}


def task_summary(c, task_id):
    """All attempts/retries for a task, with unknown costs never replaced by zero."""
    rows = [dict(r) for r in c.execute('SELECT * FROM usage_attempts WHERE task_id=? ORDER BY attempt_id', (task_id,))]
    return {'task_id': task_id, **_rows_summary(rows),
            'actual_backends': list(dict.fromkeys(r['provider'] for r in rows)),
            'attempt_ids': [r['attempt_id'] for r in rows],
            'subscription_included_in_task_cost': False}


def task_summaries(c, limit=100):
    limit = max(1, min(500, int(limit)))
    groups = {}
    query = '''WITH recent AS (SELECT task_id,MAX(attempt_id) AS last_id FROM usage_attempts
               GROUP BY task_id ORDER BY last_id DESC LIMIT ?)
               SELECT u.* FROM usage_attempts u JOIN recent r ON u.task_id=r.task_id
               ORDER BY r.last_id DESC,u.attempt_id'''
    for r in c.execute(query, (limit,)):
        groups.setdefault(r['task_id'], []).append(dict(r))
    return [{'task_id': tid, **_rows_summary(rows),
             'actual_backends': list(dict.fromkeys(r['provider'] for r in rows)),
             'attempt_ids': [r['attempt_id'] for r in rows], 'subscription_included_in_task_cost': False}
            for tid, rows in groups.items()]


def price_status(c, app, provider, model=None):
    """Visible status for a configured backend. Never invent default market prices."""
    if provider == 'codex':
        return {'provider': provider, 'model': model, 'status': 'subscription_not_per_call',
                'monthly_estimate_cny': config(c)['codex_subscription_monthly_estimate_cny'],
                'note': '登录订阅账户，token计数不代表API账单；月费估算单独展示，不分摊到任务或每日阈值。'}
    row = c.execute('SELECT * FROM usage_prices WHERE provider=? AND model=? AND effective_date<=? '
                    'ORDER BY effective_date DESC,created_at DESC,rowid DESC LIMIT 1',
                    (provider, model, app.now()[:10])).fetchone()
    return {'provider': provider, 'model': model, 'status': 'configured' if row else 'price_missing',
            'price_version': row['id'] if row else None,
            'note': '按客户填写价格和实际用量估算。' if row else '未配置匹配模型的价格，费用未知，不代表免费。'}


def snapshot(c, app):
    today = datetime.fromisoformat(app.now()).date()
    tomorrow = str(today + timedelta(days=1))
    return {'config': config(c), 'today': _summary(c, str(today), tomorrow),
            'last_30_days': _summary(c, str(today - timedelta(days=29)), tomorrow),
            'this_month': _summary(c, str(today.replace(day=1)), tomorrow),
            'prices': [dict(r) for r in c.execute('SELECT * FROM usage_prices ORDER BY created_at DESC,rowid DESC LIMIT 100')],
            'recent_attempts': [dict(r) for r in c.execute('SELECT * FROM usage_attempts ORDER BY attempt_id DESC LIMIT 100')],
            'task_summaries': task_summaries(c),
            'subscription_estimate': price_status(c, app, 'codex'),
            'unknown_cost_policy_note': '费用未知仍允许已授权调用。' if config(c)['unknown_cost_policy'] == 'allow' else '费用未知时暂停云端调用；本地仍受资料权限和能力要求约束。',
            'currency': 'CNY', 'limit_note': LIMIT_NOTE,
            'billing_note': '这是调用证据与自设价格的估算；Codex订阅、硬件电费和供应商账单须独立核对。历史未计量调用不会补造用量。'}


def budget_check(c, app, provider, model=None, task_id=None):
    """Stops further cloud attempts after known estimate reaches configured cap.
    Local inference remains an escape hatch; no claim of a hard invoice cap.
    """
    cfg = config(c)
    cap = cfg.get('daily_estimate_cap_cny')
    if provider == 'local':
        return None
    today = datetime.fromisoformat(app.now()).date()
    summary = _summary(c, str(today), str(today + timedelta(days=1)))
    known = summary['known_estimated_cost_cny']
    if cap and known is not None and known >= cap:
        return '今日已知模型估算额已达到配置阈值，暂停后续云端尝试；本地模型仍可用。' + LIMIT_NOTE
    task_cap = cfg.get('task_estimate_cap_cny')
    if task_id and task_cap:
        task_known = task_summary(c, task_id)['known_estimated_cost_cny']
        if task_known is not None and task_known >= task_cap:
            return '本任务累计已知估算额达到阈值，暂停后续云端尝试；失败重试已计入。' + LIMIT_NOTE
    if cfg.get('unknown_cost_policy') == 'pause_cloud':
        status = price_status(c, app, provider, model)
        unknown_cloud = c.execute('SELECT count(*) FROM usage_attempts WHERE started_at>=? AND started_at<? '
                                  "AND provider!='local' AND estimated_cost_cny IS NULL", (str(today), str(today + timedelta(days=1)))).fetchone()[0]
        if status['status'] != 'configured' or unknown_cloud:
            return '已启用未知费用暂停策略：模型缺少可按调用估算的价格，或今日云端尝试含未知费用；等待核对或明确调整策略。'
    return None
