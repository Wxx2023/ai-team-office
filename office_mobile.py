"""Explicitly paired mobile facade; separate credentials and a narrow business API.

One company per instance. Call desktop administration functions only after the
existing desktop administrator/CSRF checks. Bearer credentials never authorize
desktop routes; this module never accepts desktop cookies/tokens.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta

import company_profile
import office_governance as governance
import office_operations as operations
import office_organizer as organizer
import jev_router
import team_learning as learning

PREFIX = '/api/mobile/v1/'
CREDENTIAL_TABLES = ('mobile_invites', 'mobile_bindings', 'mobile_sessions', 'mobile_attempts')
READS = {'overview', 'team', 'contacts', 'task', 'session'}
WRITES = {'tasks', 'review', 'decision', 'contact', 'contact-delete', 'contact-restore', 'interaction', 'recommend', 'logout'}
AUTH = {'auth/pair', 'auth/wechat'}
ACTIVE = ('queued', 'running', 'delegated', 'consulting', 'learning', 'meeting')
REPORT_LIMIT = 30000


class Fault(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def init(c):
    c.executescript('''
    CREATE TABLE IF NOT EXISTS mobile_invites(
      id TEXT PRIMARY KEY, code_hash TEXT UNIQUE NOT NULL, company_id TEXT NOT NULL,
      role TEXT NOT NULL, mode TEXT NOT NULL DEFAULT 'wechat', created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
      used_at TEXT, revoked_at TEXT, actor TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS mobile_bindings(
      id TEXT PRIMARY KEY, company_id TEXT NOT NULL, identity_hash TEXT NOT NULL,
      role TEXT NOT NULL, device_name TEXT NOT NULL, development INTEGER NOT NULL,
      created_at TEXT NOT NULL, revoked_at TEXT, UNIQUE(company_id,identity_hash));
    CREATE TABLE IF NOT EXISTS mobile_sessions(
      id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL, binding_id TEXT NOT NULL,
      company_id TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
      revoked_at TEXT);
    CREATE TABLE IF NOT EXISTS mobile_attempts(
      bucket TEXT PRIMARY KEY, window_at TEXT NOT NULL, count INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS mobile_requests(
      company_id TEXT NOT NULL, binding_id TEXT NOT NULL, request_id TEXT NOT NULL,
      path TEXT NOT NULL, request_hash TEXT NOT NULL, response TEXT NOT NULL,
      created_at TEXT NOT NULL, PRIMARY KEY(company_id,binding_id,request_id));
    CREATE TABLE IF NOT EXISTS mobile_audit(
      id INTEGER PRIMARY KEY, actor TEXT NOT NULL, path TEXT NOT NULL,
      status INTEGER NOT NULL, created_at TEXT NOT NULL);
    ''')
    # Initial development snapshots may predate explicit mode binding.
    if 'mode' not in {r[1] for r in c.execute('PRAGMA table_info(mobile_invites)')}:
        c.execute("ALTER TABLE mobile_invites ADD COLUMN mode TEXT NOT NULL DEFAULT 'wechat'")


def _sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _time(value):
    return datetime.fromisoformat(value)


def _future(app, seconds):
    return (_time(app.now()) + timedelta(seconds=seconds)).isoformat(timespec='seconds')


def _company(c, app):
    profile = company_profile._profile(c)
    if not profile or profile['status'] not in ('ready', 'legacy'):
        raise Fault(409, 'company_not_ready', '请先在电脑端完成企业初始化')
    return {'name': profile['company_name'], 'admin_name': profile['admin_name'], 'profile_id': profile['profile_id']}


def _device(b):
    value = b.get('device_name', '微信设备')
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 60 or any(ord(ch) < 32 for ch in value):
        raise Fault(400, 'invalid_device', '设备名称须为1—60字')
    return value.strip()


def _audit(c, app, actor, path, status):
    c.execute('INSERT INTO mobile_audit(actor,path,status,created_at) VALUES(?,?,?,?)', (actor, path, status, app.now()))


def admin_snapshot(c, app):
    company = _company(c, app)
    cid = company['profile_id']
    bindings = [dict(r) for r in c.execute('SELECT id,role,device_name,development,created_at,revoked_at FROM mobile_bindings WHERE company_id=? ORDER BY created_at DESC LIMIT 100', (cid,))]
    for binding in bindings:
        binding['mode'] = 'development' if binding['development'] else 'wechat'
    appid, secret = _wechat_config(app)
    return dict(company=company, development_enabled=os.environ.get('AI_OFFICE_MOBILE_DEV') == '1',
        wechat_configured=bool(appid and secret),
        invites=[dict(r) for r in c.execute('SELECT id,role,mode,created_at,expires_at,used_at,revoked_at FROM mobile_invites WHERE company_id=? ORDER BY created_at DESC LIMIT 50', (cid,))],
        bindings=bindings,
        sessions=[dict(r) for r in c.execute('SELECT id,binding_id,created_at,expires_at,revoked_at FROM mobile_sessions WHERE company_id=? ORDER BY created_at DESC LIMIT 100', (cid,))])


def create_invite(c, app, b, actor):
    company = _company(c, app)
    role = b.get('role', 'viewer')
    if role not in ('owner', 'viewer'):
        raise ValueError('手机权限只能选择 owner 或 viewer')
    mode = b.get('mode', 'wechat')
    if mode not in ('development', 'wechat'):
        raise ValueError('手机绑定方式只能选择 wechat 或 development')
    if mode == 'development' and os.environ.get('AI_OFFICE_MOBILE_DEV') != '1':
        raise ValueError('请先显式开启本机小程序开发模式')
    code, ident, expires = secrets.token_urlsafe(24), uuid.uuid4().hex, _future(app, 300)
    c.execute('INSERT INTO mobile_invites(id,code_hash,company_id,role,mode,created_at,expires_at,actor) VALUES(?,?,?,?,?,?,?,?)',
        (ident, _sha(code), company['profile_id'], role, mode, app.now(), expires, str(actor)[:100]))
    _audit(c, app, str(actor)[:100], 'admin/invite', 201)
    return dict(id=ident, invite_code=code, role=role, expires_at=expires, single_use=True,
        mode=mode)


def revoke(c, app, b, actor):
    cid = _company(c, app)['profile_id']
    kind, ident = b.get('kind', 'binding'), b.get('id')
    tables = {'invite': 'mobile_invites', 'binding': 'mobile_bindings', 'session': 'mobile_sessions'}
    if kind not in tables or not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{32}', ident):
        raise ValueError('无效的手机授权记录')
    table = tables[kind]
    if not c.execute('SELECT 1 FROM ' + table + ' WHERE id=? AND company_id=?', (ident, cid)).fetchone():
        raise ValueError('手机授权记录不存在')
    c.execute('UPDATE ' + table + ' SET revoked_at=COALESCE(revoked_at,?) WHERE id=? AND company_id=?', (app.now(), ident, cid))
    if kind == 'binding':
        c.execute('UPDATE mobile_sessions SET revoked_at=COALESCE(revoked_at,?) WHERE binding_id=? AND company_id=?', (app.now(), ident, cid))
    _audit(c, app, str(actor)[:100], 'admin/revoke/' + kind, 200)
    return {'ok': True}


def _loopback(peer):
    try:
        return ipaddress.ip_address(peer).is_loopback
    except ValueError:
        return False


def _origin(headers):
    origin = headers.get('origin', '')
    if not origin:
        return
    # Mini Program Referer is not a security credential. A browser Origin must
    # nevertheless be the exact WeChat service origin, never a suffix match.
    if origin != 'https://servicewechat.com':
        raise Fault(403, 'origin_denied', '手机接口不接受此网页来源')


def _limit(c, app, peer, family='login', maximum=12):
    bucket = _sha(family + ':' + str(peer))
    old = c.execute('SELECT * FROM mobile_attempts WHERE bucket=?', (bucket,)).fetchone()
    current = _time(app.now())
    if old and (current - _time(old['window_at'])).total_seconds() < 300:
        if old['count'] >= maximum:
            raise Fault(429, 'rate_limited', '尝试过于频繁，请5分钟后再试')
        c.execute('UPDATE mobile_attempts SET count=count+1 WHERE bucket=?', (bucket,))
    else:
        c.execute('INSERT OR REPLACE INTO mobile_attempts VALUES(?,?,1)', (bucket, app.now()))
    c.execute('DELETE FROM mobile_attempts WHERE window_at<?', ((current - timedelta(hours=1)).isoformat(timespec='seconds'),))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _wechat_config(app):
    appid = os.environ.get('WECHAT_APP_ID') or app.settings().get('wechat_app_id', '')
    secret = os.environ.get('WECHAT_APP_SECRET', '')
    if not secret and getattr(app, 'secret_store', None):
        secret = app.secret_store.load(app.DATA, 'wechat_app_secret') or ''
    return appid, secret


def _wechat_identity(app, code):
    appid, secret = _wechat_config(app)
    if not appid or not secret:
        raise Fault(503, 'wechat_unconfigured', '微信登录尚未配置，请管理员在服务端配置 AppID 和 AppSecret')
    if not re.fullmatch(r'wx[0-9A-Za-z]{6,64}', appid):
        raise Fault(503, 'wechat_unconfigured', '服务端微信 AppID 配置无效')
    if not isinstance(code, str) or not 1 <= len(code) <= 256 or any(ord(ch) < 33 for ch in code):
        raise Fault(400, 'invalid_wechat_code', '微信登录凭证无效，请重新登录')
    url = 'https://api.weixin.qq.com/sns/jscode2session?' + urllib.parse.urlencode(dict(appid=appid, secret=secret, js_code=code, grant_type='authorization_code'))
    try:
        with urllib.request.build_opener(_NoRedirect()).open(url, timeout=8) as response:
            raw = response.read(16385)
        if len(raw) > 16384:
            raise ValueError()
        result = json.loads(raw)
    except (OSError, ValueError, TypeError):
        raise Fault(502, 'wechat_unavailable', '微信登录服务暂不可用，请稍后重试') from None
    if not isinstance(result, dict) or result.get('errcode') not in (None, 0) or not isinstance(result.get('openid'), str) or not 1 <= len(result['openid']) <= 256:
        raise Fault(401, 'wechat_login_failed', '微信登录凭证已失效或验证失败，请重新登录')
    # Never retain or return openid/session_key; identity is app-scoped.
    return _sha(appid + ':' + result['openid'])


def _invite(c, app, code, cid):
    if not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}', code):
        raise Fault(401, 'invite_invalid', '绑定码无效、已使用或已过期，请在电脑端重新生成')
    row = c.execute('SELECT * FROM mobile_invites WHERE code_hash=? AND company_id=?', (_sha(code), cid)).fetchone()
    if not row or row['used_at'] or row['revoked_at'] or _time(row['expires_at']) <= _time(app.now()):
        raise Fault(401, 'invite_invalid', '绑定码无效、已使用或已过期，请在电脑端重新生成')
    return row


def _login(c, app, b, identity, development):
    company, device = _company(c, app), _device(b)
    cid = company['profile_id']
    binding = c.execute('SELECT * FROM mobile_bindings WHERE identity_hash=? AND company_id=?', (identity, cid)).fetchone()
    code = b.get('invite_code')
    if code:
        invite = _invite(c, app, code, cid)
        if invite['mode'] != ('development' if development else 'wechat'):
            raise Fault(403, 'invite_mode_mismatch', '绑定码方式不匹配，请使用管理员指定的登录方式')
        if binding:
            c.execute('UPDATE mobile_bindings SET role=?,device_name=?,revoked_at=NULL WHERE id=?', (invite['role'], device, binding['id']))
            c.execute('UPDATE mobile_sessions SET revoked_at=COALESCE(revoked_at,?) WHERE binding_id=?', (app.now(), binding['id']))
            binding_id = binding['id']
        else:
            binding_id = uuid.uuid4().hex
            c.execute('INSERT INTO mobile_bindings VALUES(?,?,?,?,?,?,?,NULL)', (binding_id, cid, identity, invite['role'], device, int(development), app.now()))
        c.execute('UPDATE mobile_invites SET used_at=? WHERE id=?', (app.now(), invite['id']))
        binding = c.execute('SELECT * FROM mobile_bindings WHERE id=?', (binding_id,)).fetchone()
    elif not binding or binding['revoked_at']:
        raise Fault(401, 'pairing_required', '此微信尚未绑定当前企业，请输入电脑端一次性绑定码')
    token, ident, expires = secrets.token_urlsafe(32), uuid.uuid4().hex, _future(app, 86400)
    c.execute('INSERT INTO mobile_sessions VALUES(?,?,?,?,?,?,NULL)', (ident, _sha(token), binding['id'], cid, app.now(), expires))
    return dict(token=token, **_session_data(app, company, binding, expires))


def _session_data(app, company, binding, expires):
    owner = binding['role'] == 'owner'
    return dict(company=company, user=dict(role=binding['role'], device_name=binding['device_name']), expires_at=expires,
        capabilities=dict(write=owner, jev=owner and bool(app.settings().get('typesafe_api_key'))), development=bool(binding['development']))


def _authenticate(c, app, headers, peer):
    value = headers.get('authorization', '')
    if not re.fullmatch(r'Bearer [A-Za-z0-9_-]{43}', value):
        _limit(c, app, peer, 'token', 30)
        raise Fault(401, 'session_invalid', '手机会话已失效，请重新登录')
    row = c.execute('''SELECT s.id AS session_id,s.company_id,s.expires_at,s.revoked_at AS session_revoked,
      b.* FROM mobile_sessions s JOIN mobile_bindings b ON b.id=s.binding_id WHERE s.token_hash=?''', (_sha(value[7:]),)).fetchone()
    company = _company(c, app)
    if not row or row['company_id'] != company['profile_id'] or row['session_revoked'] or row['revoked_at'] or _time(row['expires_at']) <= _time(app.now()):
        _limit(c, app, peer, 'token', 30)
        raise Fault(401, 'session_invalid', '手机会话已失效，请重新登录')
    forwarded = any(k == 'forwarded' or k.startswith('x-forwarded-') for k in headers)
    if row['development'] and (os.environ.get('AI_OFFICE_MOBILE_DEV') != '1' or not _loopback(peer) or forwarded):
        raise Fault(403, 'development_local_only', '开发配对会话仅限本机开发模式使用')
    return row, company


def _clean(value, limit=6000):
    text = str(value or '')[:limit]
    text = re.sub(r'(?i)(?:[A-Z]:[\\/]|file://|/Users/|/home/)[^\s<>"\']+', '[本机路径]', text)
    text = re.sub(r'(?i)(?:Bearer\s+[\w.-]+|(?:api[_ -]?key|secret|session_key)\s*[:=]\s*[^\s,;]+)', '[敏感凭据]', text)
    return text


def _json(value):
    try:
        data = json.loads(value or '{}')
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def _tasks(c, owner):
    rows = c.execute('''SELECT t.id,t.title,t.status,t.role,t.updated_at,t.result,
      o.id AS operation_id,o.status AS operation_status,o.accepted_hash
      FROM tasks t LEFT JOIN operation_items o ON o.task_id=t.id ORDER BY t.updated_at DESC LIMIT 100''').fetchall()
    return [dict(id=r['id'], title=_clean(r['title'], 160) if owner else '团队任务', status=r['status'], role=r['role'], updated_at=r['updated_at'],
        summary=_clean(_json(r['result']).get('summary'), 1200) if owner else '', operation_id=r['operation_id'] if owner else None,
        result_hash=operations._hash(r['result']) if owner else '',
        operation_status=operations._mapped(dict(task_status=r['status'], result=r['result'], status=r['operation_status'], accepted_hash=r['accepted_hash'])) if r['operation_id'] else None) for r in rows]


def _meetings(c, app, owner):
    out = []
    for r in c.execute('SELECT m.id,m.phase,t.title FROM office_meetings m JOIN tasks t ON t.id=m.id ORDER BY m.created_at DESC LIMIT 5'):
        speaker = c.execute("SELECT role,result,status FROM tasks WHERE (parent_id=? OR id=?) AND status='running' ORDER BY updated_at DESC LIMIT 1", (r['id'], r['id'])).fetchone()
        submitted = c.execute("SELECT role,result,updated_at FROM tasks WHERE parent_id=? AND kind IN ('meeting_report','meeting_discuss') AND status IN ('completed','needs_review','waiting_input') AND result IS NOT NULL ORDER BY updated_at DESC LIMIT 1", (r['id'],)).fetchone() if owner else None
        # The engine publishes complete reports, not token streaming. Never
        # mistake a previous completed report for somebody currently speaking.
        out.append(dict(id=r['id'], title=_clean(r['title'], 160) if owner else '团队会议', status=r['phase'],
            current_speaker=app.ROLEMAP.get(speaker['role'], {}).get('name', speaker['role']) if speaker else '',
            speech='正在组织发言，完成后形成记录' if speaker else '当前没有员工正在生成发言',
            latest_speaker=app.ROLEMAP.get(submitted['role'], {}).get('name', submitted['role']) if submitted else '',
            latest_report=_clean(_json(submitted['result']).get('report'), 10000) if submitted else '',
            latest_report_at=submitted['updated_at'] if submitted else ''))
    return out


def _decisions(c, app):
    return [dict(id=g['id'], title=_clean(g['title'], 160), detail=_clean('\n\n'.join(a['detail'] or '' for a in g['items']), 8000),
        content_hash=g['content_hash'], category=g['category'], actionable=g['category'] in ('notice', 'information'),
        deferred=g['deferred']) for g in governance.decisions(c, app)['groups'][:100]]


def _read(c, app, route, query, binding, company):
    owner = binding['role'] == 'owner'
    if route == 'session':
        return _session_data(app, company, binding, binding['expires_at'])
    if route == 'contacts':
        # Read the fields needed by mobile directly, never inbox text/path or
        # attachments. Viewer deliberately omits free-form notes and tags too.
        fields = organizer.FIELDS if owner else ('name', 'company', 'title', 'province')
        contacts, deleted = [], []
        for row in c.execute('SELECT c.id,c.payload,c.updated_at,t.deleted_at FROM office_contacts c LEFT JOIN office_contact_trash t ON t.contact_id=c.id ORDER BY c.updated_at DESC LIMIT 300'):
            if row['deleted_at'] and not owner:
                continue
            data = _json(row['payload'])
            item = dict(id=row['id'], updated_at=row['updated_at'], **{k: _clean(data.get(k), 4000 if k == 'notes' else 400) for k in fields})
            if row['deleted_at']:
                item['deleted_at'] = row['deleted_at']; deleted.append(item)
            else:
                contacts.append(item)
        todos = [dict(r) for r in c.execute('''SELECT id,title,owner,due,status,created_at FROM office_todos d WHERE NOT EXISTS
          (SELECT 1 FROM office_interactions i JOIN office_contact_trash t ON t.contact_id=i.contact_id WHERE i.id=d.source_id)
          ORDER BY created_at DESC LIMIT 100''')] if owner else []
        files = [dict(r) for r in c.execute('SELECT id,name,category,created_at FROM office_inbox ORDER BY created_at DESC LIMIT 100')] if owner else []
        return dict(contacts=contacts, deleted_contacts=deleted, todos=todos, files=files)
    if route == 'task':
        ident = query.get('id', [''])[0]
        row = c.execute('SELECT id,title,status,role,updated_at,result FROM tasks WHERE id=?', (ident,)).fetchone()
        if not row:
            raise Fault(404, 'task_missing', '任务不存在')
        result = _json(row['result'])
        report = result.get('report') if isinstance(result.get('report'), str) else ''
        report_truncated = owner and len(report) > REPORT_LIMIT
        report_notice = ('手机仅展示前%d字（完整原稿%d字）。请回电脑阅读全文后验收；也可明确依据当前片段退回补充。' % (REPORT_LIMIT, len(report))) if report_truncated else ''
        task = dict(id=row['id'], title=_clean(row['title'], 160) if owner else '团队任务', status=row['status'], role=row['role'], updated_at=row['updated_at'],
            report=_clean(report, REPORT_LIMIT) if owner else '', report_truncated=report_truncated,
            report_total_chars=len(report) if owner else 0, report_notice=report_notice,
            summary=_clean(result.get('summary'), 1200) if owner else '')
        operation = c.execute('SELECT id,status,deliverable,acceptance,accepted_hash FROM operation_items WHERE task_id=?', (ident,)).fetchone() if owner else None
        projected = None
        if operation:
            projected = dict(id=operation['id'], status=operations._mapped(dict(operation, result=row['result'], task_status=row['status'])),
                result_hash=operations._hash(row['result']), deliverable=_clean(operation['deliverable']), acceptance=_clean(operation['acceptance']))
        evidence = result.get('evidence', [])
        sources = [dict(title=_clean(item, 600), kind='report_reference', verified=False)
                   for item in evidence[:30] if isinstance(item, str) and item.strip()] if owner and isinstance(evidence, list) else []
        return dict(task=task, operation=projected, sources=sources,
            sources_note='来源为成果中实际列出的引用，尚未在手机端独立核验' if sources else '本次成果未列出可展示的引用来源')
    tasks, meetings = _tasks(c, owner), _meetings(c, app, owner)
    if route == 'team':
        roles = []
        for ident, role in app.ROLEMAP.items():
            task = next((t for t in tasks if t['role'] == ident and t['status'] in ACTIVE), None)
            roles.append(dict(id=ident, name=role['name'], status=task['status'] if task else 'idle', task_title=task['title'] if task else '暂无正在执行的任务'))
        return dict(roles=roles, meetings=meetings, now=app.now())
    decisions = _decisions(c, app) if owner else []
    operation_rows = c.execute('SELECT o.status,o.accepted_hash,t.status AS task_status,t.result FROM operation_items o JOIN tasks t ON t.id=o.task_id').fetchall()
    counts = dict(review=sum(operations._mapped(dict(r)) == 'awaiting_review' for r in operation_rows),
        running=c.execute("SELECT count(*) FROM tasks WHERE status IN ('queued','running','delegated','consulting','learning','meeting')").fetchone()[0],
        waiting=c.execute("SELECT count(*) FROM tasks WHERE status='waiting_input'").fetchone()[0],
        delivered=c.execute("SELECT count(*) FROM tasks WHERE status IN ('completed','needs_review')").fetchone()[0])
    counts['review'] += len([d for d in decisions if not d['deferred']])
    return dict(company=company, now=app.now(), counts=counts, decisions=decisions, tasks=tasks, meetings=meetings)


def _write(c, app, route, b, binding):
    if route == 'logout':
        c.execute('UPDATE mobile_sessions SET revoked_at=? WHERE id=?', (app.now(), binding['session_id']))
        return {'ok': True}
    if binding['role'] != 'owner':
        raise Fault(403, 'read_only', '此手机只有查看权限，请联系管理员调整授权')
    if route == 'tasks':
        request_id = b.get('client_request_id')
        if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,80}', request_id):
            raise Fault(400, 'request_id_required', '请提供有效的 client_request_id 以防重复交办')
        payload = {k: v for k, v in b.items() if k != 'client_request_id'}
        digest = _sha(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        row = c.execute('SELECT * FROM mobile_requests WHERE company_id=? AND binding_id=? AND request_id=?', (binding['company_id'], binding['id'], request_id)).fetchone()
        if row:
            if row['path'] != route or row['request_hash'] != digest:
                raise Fault(409, 'request_conflict', '同一提交标识的内容已变化，请新建提交')
            return json.loads(row['response'])
        out = operations.create(c, app, payload)
        c.execute('INSERT INTO mobile_requests VALUES(?,?,?,?,?,?,?)', (binding['company_id'], binding['id'], request_id, route, digest, json.dumps(out), app.now()))
        return out
    if route == 'review':
        current = operations._get(c, b.get('id'))
        report = _json(current['result']).get('report')
        excerpt_only = isinstance(report, str) and len(report) > REPORT_LIMIT
        if b.get('action') == 'accept' and excerpt_only:
            raise Fault(409, 'full_report_required', '手机仅展示成果片段，请回电脑阅读全文后验收')
        result = operations.review(c, app, b)
        task_id = c.execute('SELECT task_id FROM operation_items WHERE id=?', (b['id'],)).fetchone()[0]
        learning.record_outcome(c, task_id, 'accepted' if b['action'] == 'accept' else 'rework', app.now,
            feedback=b.get('note', ''), evidence_ref=b.get('expected_result_hash', ''))
        result['reviewed_excerpt_only'] = excerpt_only
        result['review_notice'] = '已依据手机显示的成果片段退回补充；完整原稿保留在验收历史中。' if excerpt_only else ''
        if excerpt_only:
            app.event(c, task_id, current['owner'], 'mobile_review_scope',
                '手机仅展示前%d字（完整原稿%d字），董事长依据片段退回补充，未验收完整成果。' % (REPORT_LIMIT, len(report)))
        return result
    if route == 'decision':
        if b.get('action') not in ('acknowledge', 'defer'):
            raise Fault(403, 'desktop_decision_required', '手机当前仅支持知悉与暂缓整理；正式审批请在电脑端处理')
        group = next((g for g in governance.decisions(c, app)['groups'] if g['id'] == b.get('id')), None)
        if not group or group['category'] not in ('notice', 'information'):
            raise Fault(403, 'desktop_decision_required', '此事项需要在电脑端核对具体方案后处理')
        return governance.decide(c, app, b)
    return organizer.handle(c, app, route, b)


def handle(app, method, path, body, headers, peer):
    """Return (HTTP status, JSON object). HTTP adapter must disable response cache."""
    actor, audit_path = 'mobile-anonymous', 'unknown'
    context = getattr(app, 'REQUEST_CONTEXT', None)
    previous_actor = getattr(context, 'actor', None) if context else None
    try:
        parts = urllib.parse.urlsplit(path)
        route = parts.path[len(PREFIX):] if parts.path.startswith(PREFIX) else ''
        audit_path = route if route in READS | WRITES | AUTH else 'unknown'
        query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
        if parts.scheme or parts.netloc or (query and (route != 'task' or set(query) != {'id'} or len(query['id']) != 1)):
            raise Fault(400, 'query_denied', '手机接口不接受这些 URL 参数')
        if not ((method == 'GET' and route in READS) or (method == 'POST' and route in WRITES | AUTH)):
            raise Fault(404, 'endpoint_missing', '手机接口不存在')
        if not isinstance(body, dict) or len(json.dumps(body, ensure_ascii=False)) > 24000:
            raise Fault(400, 'invalid_body', '请求内容无效或过长')
        headers = {str(k).lower(): str(v) for k, v in headers.items()}
        _origin(headers)
        if route in AUTH:
            with app.LOCK, app.connect() as c:
                _limit(c, app, peer)
            if route == 'auth/pair':
                forwarded = any(k == 'forwarded' or k.startswith('x-forwarded-') for k in headers)
                if os.environ.get('AI_OFFICE_MOBILE_DEV') != '1' or not _loopback(peer) or forwarded:
                    raise Fault(403, 'development_disabled', '开发配对只允许本机显式开启的开发模式')
                if not body.get('invite_code'):
                    raise Fault(401, 'invite_required', '请输入电脑端一次性绑定码')
                identity, development = _sha('development:' + uuid.uuid4().hex), True
            else:
                identity, development = _wechat_identity(app, body.get('code')), False
            with app.LOCK, app.connect() as c:
                result = _login(c, app, body, identity, development)
                _audit(c, app, 'mobile-login', audit_path, 200)
            return 200, result
        with app.LOCK, app.connect() as c:
            # Authentication errors are caught before leaving this transaction so
            # failed bearer attempts actually persist the limiter counters.
            try:
                binding, company = _authenticate(c, app, headers, peer)
            except Fault as exc:
                _audit(c, app, actor, audit_path, exc.status)
                return exc.status, dict(error=exc.message, code=exc.code)
            actor = 'mobile:' + binding['id']
            if context:
                context.actor = actor
            if route == 'recommend':
                if binding['role'] != 'owner':
                    raise Fault(403, 'read_only', '此手机只有查看权限')
                if body.get('public_input_confirmed') is not True:
                    raise Fault(400, 'cloud_confirmation_required', '请明确确认本次交办描述可以发送至 TypeSafe 云端')
            else:
                # An outer transaction keeps operations.create's savepoint and
                # the idempotency record atomic even if the process stops.
                if method == 'POST' and route == 'tasks' and not c.in_transaction:
                    c.execute('BEGIN IMMEDIATE')
                result = _read(c, app, route, query, binding, company) if method == 'GET' else _write(c, app, route, body, binding)
                _audit(c, app, actor, audit_path, 200)
                return 200, result
        # Jev owns its transactions and may wait on the network: no open mobile
        # transaction or global lock is retained during the cloud request.
        result = jev_router.recommend(app, body)
        with app.LOCK, app.connect() as c:
            _audit(c, app, actor, audit_path, 200)
        return 200, result
    except (Fault, ValueError) as exc:
        status = exc.status if isinstance(exc, Fault) else 400
        message = exc.message if isinstance(exc, Fault) else _clean(str(exc), 300)
        with app.LOCK, app.connect() as c:
            _audit(c, app, actor, audit_path, status)
        return status, dict(error=message, code=exc.code if isinstance(exc, Fault) else 'invalid_request')
    finally:
        if context:
            if previous_actor is None:
                if hasattr(context, 'actor'):
                    del context.actor
            else:
                context.actor = previous_actor
