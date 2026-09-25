"""Local single-instance accounts, exact API permissions and revocable sessions.

Default mode remains the existing localhost administrator. This module does not
enable LAN access, implement tenant isolation, filter response bodies, or replace
the server's Origin/CSRF checks. Call configure only behind administrator checks.
"""
import hashlib
import hmac
import math
import re
import secrets
import unicodedata
from copy import deepcopy
from datetime import datetime, timezone

ROLES = ('admin', 'operator', 'viewer')
PASSWORD_ITERATIONS = 600000
SESSION_SECONDS = 8 * 60 * 60
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_USER_FAILURES = 5
LOGIN_GLOBAL_FAILURES = 30
COOKIE_NAME = 'office_session'

# These GET endpoints require the server's role-aware sanitisation before use.
SHARED_READ = frozenset(('/api/state', '/api/access/session'))
SENSITIVE_READ = frozenset(('/api/mobile/devices','/api/organizer','/api/organizer/file','/api/export', '/api/hr', '/api/candidates', '/api/library-file',
    '/api/library-search', '/api/deliverable', '/api/notes', '/api/logs', '/api/access',
    '/api/connectors/status', '/api/connectors/items', '/api/governance/records',
    '/api/health', '/api/knowledge-search'))
OPERATOR_WRITE = frozenset(('/api/tasks',))
SHARED_WRITE = frozenset(('/api/access/logout',))
ADMIN_WRITE = frozenset(('/api/mobile/invites','/api/mobile/revoke','/api/mobile/config','/api/organizer/contact-delete','/api/organizer/contact-restore','/api/organizer/upload','/api/organizer/contact','/api/organizer/interaction','/api/organizer/category','/api/organizer/todo','/api/jev/status', '/api/jev/recommend', '/api/company/profile', '/api/usage/config', '/api/settings',
    '/api/governance/triage', '/api/governance/assign', '/api/governance/record',
    '/api/governance/policy', '/api/governance/task-policy', '/api/operations/from-approval',
    '/api/operations/review', '/api/operations/update', '/api/lesson', '/api/lesson-review',
    '/api/approvals-batch', '/api/local-model', '/api/meeting', '/api/study-cycle',
    '/api/knowledge-collect', '/api/company-idea', '/api/task-action', '/api/approval',
    '/api/candidate', '/api/connectors/config', '/api/connectors/sync', '/api/access/config',
    '/api/operations', '/api/notes', '/api/discussions', '/api/business-drafts',
    '/api/knowledge/topics', '/api/connectors/calendar'))


def init(c):
    c.executescript('''
    CREATE TABLE IF NOT EXISTS office_access_config(
      id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER NOT NULL DEFAULT 0,updated_at TEXT);
    INSERT OR IGNORE INTO office_access_config(id,enabled) VALUES(1,0);
    CREATE TABLE IF NOT EXISTS office_users(
      id TEXT PRIMARY KEY,username TEXT UNIQUE NOT NULL,display_name TEXT NOT NULL,
      role TEXT NOT NULL CHECK(role IN ('admin','operator','viewer')),active INTEGER NOT NULL DEFAULT 1,
      password_algorithm TEXT NOT NULL,password_iterations INTEGER NOT NULL,
      password_salt TEXT NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS office_sessions(
      token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,created_at REAL NOT NULL,expires_at REAL NOT NULL,
      revoked_at REAL,FOREIGN KEY(user_id) REFERENCES office_users(id));
    CREATE INDEX IF NOT EXISTS office_session_user ON office_sessions(user_id);
    CREATE TABLE IF NOT EXISTS office_login_failures(
      id INTEGER PRIMARY KEY,username_hash TEXT NOT NULL,created_at REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS office_login_failure_time ON office_login_failures(created_at);
    CREATE INDEX IF NOT EXISTS office_login_failure_user ON office_login_failures(username_hash,created_at);
    ''')


def _time(now):
    value = now() if callable(now) else now
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError('时间必须包含时区')
    return value.timestamp(), value.isoformat()


def _username(value):
    if not isinstance(value, str):
        raise ValueError('用户名应为3至64个字母、数字或._@-字符')
    value = unicodedata.normalize('NFKC', value.strip()).casefold()
    if not re.fullmatch(r'[\w][\w.@-]{2,63}', value):
        raise ValueError('用户名应为3至64个字母、数字或._@-字符')
    return value


def _password(value):
    if not _valid_password_length(value):
        raise ValueError('密码至少12个字符，最多1024个字符；请使用独立长密码')
    return value


def _valid_password_length(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 1024:
        return False
    try:
        return len(value.encode('utf-8')) <= 4096
    except UnicodeError:
        return False


def _display(value, username):
    if value is None:
        return username
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 80 or any(ord(ch) < 32 for ch in value):
        raise ValueError('显示名称应为1至80个字符')
    return value.strip()


def _public(row):
    return {key: row[key] for key in ('id', 'username', 'display_name', 'role', 'active', 'created_at', 'updated_at')}


def _hash_password(password, salt, iterations=PASSWORD_ITERATIONS):
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), iterations).hex()


def _enabled(c):
    row = c.execute('SELECT enabled FROM office_access_config WHERE id=1').fetchone()
    return bool(row and row[0])


def configure(c, body, now):
    """Administrative mutation. Caller must authorise and commit its transaction.

    Actions: create_user{username,password,role,display_name?};
    update_user{id,role?,active?,password?,display_name?}; set_mode{enabled:bool};
    revoke_sessions{id}. The last active administrator cannot be removed.
    """
    if not isinstance(body, dict):
        raise ValueError('账号设置必须为对象')
    action = body.get('action')
    keys = {'create_user': {'action', 'username', 'password', 'role', 'display_name'},
            'update_user': {'action', 'id', 'role', 'active', 'password', 'display_name'},
            'set_mode': {'action', 'enabled'}, 'revoke_sessions': {'action', 'id'}}
    if action not in keys or set(body) - keys[action]:
        raise ValueError('账号设置操作或字段无效')
    timestamp, iso = _time(now)
    if action == 'set_mode':
        enabled = body.get('enabled')
        if not isinstance(enabled, bool):
            raise ValueError('多人模式必须为布尔值')
        if enabled and not c.execute("SELECT 1 FROM office_users WHERE active=1 AND role='admin' LIMIT 1").fetchone():
            raise ValueError('先创建至少一位管理员，再启用多人模式')
        c.execute('UPDATE office_access_config SET enabled=?,updated_at=? WHERE id=1', (int(enabled), iso))
        # Switching trust modes expires all old sessions; require a fresh login.
        c.execute('UPDATE office_sessions SET revoked_at=? WHERE revoked_at IS NULL', (timestamp,))
        return {'ok': True, 'enabled': enabled, 'requires_login': enabled}
    if action == 'create_user':
        username, password = _username(body.get('username')), _password(body.get('password'))
        role = body.get('role')
        if role not in ROLES:
            raise ValueError('角色必须为admin、operator或viewer')
        display = _display(body.get('display_name'), username)
        if c.execute('SELECT 1 FROM office_users WHERE username=?', (username,)).fetchone():
            raise ValueError('该用户名已经存在')
        salt, ident = secrets.token_hex(32), secrets.token_hex(16)
        digest = _hash_password(password, salt)
        c.execute('INSERT INTO office_users VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                  (ident, username, display, role, 1, 'pbkdf2_sha256', PASSWORD_ITERATIONS, salt, digest, iso, iso))
        return {'ok': True, 'user': _public(c.execute('SELECT * FROM office_users WHERE id=?', (ident,)).fetchone())}
    ident = body.get('id')
    if not isinstance(ident, str):
        raise ValueError('用户编号无效')
    row = c.execute('SELECT * FROM office_users WHERE id=?', (ident,)).fetchone()
    if not row:
        raise ValueError('用户不存在')
    if action == 'revoke_sessions':
        count = c.execute('UPDATE office_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL', (timestamp, ident)).rowcount
        return {'ok': True, 'revoked_sessions': count}
    role, active = body.get('role', row['role']), body.get('active', bool(row['active']))
    if role not in ROLES or not isinstance(active, bool):
        raise ValueError('用户角色或启用状态无效')
    if row['role'] == 'admin' and row['active'] and (role != 'admin' or not active):
        others = c.execute("SELECT count(*) FROM office_users WHERE role='admin' AND active=1 AND id!=?", (ident,)).fetchone()[0]
        if not others:
            raise ValueError('不能停用或降级最后一位管理员')
    display = _display(body.get('display_name', row['display_name']), row['username'])
    salt, digest, iterations = row['password_salt'], row['password_hash'], row['password_iterations']
    if 'password' in body:
        password = _password(body['password'])
        salt, iterations = secrets.token_hex(32), PASSWORD_ITERATIONS
        digest = _hash_password(password, salt, iterations)
    c.execute('UPDATE office_users SET role=?,active=?,display_name=?,password_salt=?,password_hash=?,password_iterations=?,updated_at=? WHERE id=?',
              (role, int(active), display, salt, digest, iterations, iso, ident))
    # Password changes, demotions and disabling never leave old authority alive.
    if 'password' in body or role != row['role'] or active != bool(row['active']):
        c.execute('UPDATE office_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL', (timestamp, ident))
    return {'ok': True, 'user': _public(c.execute('SELECT * FROM office_users WHERE id=?', (ident,)).fetchone())}


def _token_hash(token):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43,128}', token):
        return None
    return hashlib.sha256(token.encode('ascii')).hexdigest()


def cookie_parameters(max_age=SESSION_SECONDS):
    return {'name': COOKIE_NAME, 'httponly': True, 'samesite': 'Strict',
            'path': '/', 'secure': False, 'max_age': int(max_age)}


def login(c, body, now):
    """Returns ok:false on failure so the caller can commit rate-limit evidence.

    Do not expose passwords/tokens in request logs. Token is returned once; only
    its SHA-256 hash is stored. Server must send a HttpOnly same-origin cookie.
    """
    timestamp, iso = _time(now)
    if not isinstance(body, dict):
        raise ValueError('登录请求必须为对象')
    if not _enabled(c):
        return {'ok': False, 'error': '多人模式尚未启用', 'retry_after': 0}
    try:
        username = _username(body.get('username'))
    except ValueError:
        username = '<invalid>'
    username_hash = hashlib.sha256(username.encode('utf-8')).hexdigest()
    threshold = timestamp - LOGIN_WINDOW_SECONDS
    c.execute('DELETE FROM office_login_failures WHERE created_at<=?', (threshold,))
    recent = c.execute('SELECT username_hash,created_at FROM office_login_failures WHERE created_at>? ORDER BY created_at', (threshold,)).fetchall()
    user_failures = [r for r in recent if r['username_hash'] == username_hash]
    blocked = recent if len(recent) >= LOGIN_GLOBAL_FAILURES else user_failures if len(user_failures) >= LOGIN_USER_FAILURES else []
    if blocked:
        return {'ok': False, 'error': '登录尝试过多，请稍后重试',
                'retry_after': max(1, math.ceil(blocked[0]['created_at'] + LOGIN_WINDOW_SECONDS - timestamp))}
    row = c.execute('SELECT * FROM office_users WHERE username=?', (username,)).fetchone()
    password = body.get('password')
    valid_length = _valid_password_length(password)
    # One bounded KDF also for unknown users/short invalid passwords.
    candidate = password if valid_length else '<invalid-password-placeholder>'
    salt = row['password_salt'] if row else '00' * 32
    iterations = row['password_iterations'] if row else PASSWORD_ITERATIONS
    if not isinstance(iterations, int) or not 100000 <= iterations <= 2000000:
        iterations = PASSWORD_ITERATIONS
        row = None
    digest = _hash_password(candidate, salt, iterations)
    stored_hash = row['password_hash'] if row else '00' * 32
    matched = hmac.compare_digest(digest, stored_hash)
    if not (row and row['active'] and row['password_algorithm'] == 'pbkdf2_sha256' and valid_length and matched):
        c.execute('INSERT INTO office_login_failures(username_hash,created_at) VALUES(?,?)', (username_hash, timestamp))
        return {'ok': False, 'error': '用户名或密码不正确', 'retry_after': 0}
    c.execute('DELETE FROM office_login_failures WHERE username_hash=?', (username_hash,))
    c.execute('DELETE FROM office_sessions WHERE expires_at<=?', (timestamp,))
    token = secrets.token_urlsafe(32)
    c.execute('INSERT INTO office_sessions VALUES(?,?,?,?,NULL)',
              (_token_hash(token), row['id'], timestamp, timestamp + SESSION_SECONDS))
    return {'ok': True, 'token': token, 'user': _public(row),
            'expires_at': datetime.fromtimestamp(timestamp + SESSION_SECONDS, timezone.utc).isoformat(),
            'cookie': cookie_parameters()}


def authenticate(c, token, now):
    if not _enabled(c):
        return {'id': 'local-admin', 'username': 'local-admin', 'display_name': '本机管理员',
                'role': 'admin', 'active': True, 'local_mode': True}
    timestamp, _ = _time(now)
    digest = _token_hash(token)
    if not digest:
        return None
    row = c.execute('''SELECT u.* FROM office_sessions s JOIN office_users u ON u.id=s.user_id
                       WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>? AND u.active=1''',
                    (digest, timestamp)).fetchone()
    return _public(row) if row else None


def logout(c, token):
    digest = _token_hash(token)
    if digest:
        c.execute('DELETE FROM office_sessions WHERE token_hash=?', (digest,))
    return {'ok': True, 'cookie': cookie_parameters(0)}


def snapshot(c):
    users = [_public(r) for r in c.execute('SELECT * FROM office_users ORDER BY created_at,id')]
    return {'enabled': _enabled(c), 'users': users,
            'has_admin': any(u['active'] and u['role'] == 'admin' for u in users),
            'roles': list(ROLES), 'session_seconds': SESSION_SECONDS,
            'scope': '本机单企业实例的账号权限；不包含多租户隔离、部门级资料权限或公网部署能力。'}


def authorize(role, method, path):
    """Exact endpoint allowlist. Body/resource rules and redaction are additional.

    Login is deliberately not authorised here: the server handles its public
    route with same-origin protection and login() rate limits. Apply this gate to
    API requests, not the server's already constrained static asset delivery.
    """
    if role not in ROLES or not isinstance(path, str) or not isinstance(method, str):
        return False
    path = path.split('?', 1)[0]
    if '#' in path or '%' in path or '\\' in path:
        return False
    if method in ('GET', 'HEAD'):
        return path in SHARED_READ or role == 'admin' and path in SENSITIVE_READ
    if method == 'POST':
        return path in SHARED_WRITE or role in ('admin', 'operator') and path in OPERATOR_WRITE or role == 'admin' and path in ADMIN_WRITE
    return False


def filter_state(state, user, owned_task_ids=()):
    """Construct a new response from an allowlist, not a fragile deletion list.

    owned_task_ids MUST come from the server's actor table, never the request.
    Operator results are safe only for tasks run with public user input alone;
    task creation and Engine context isolation must enforce that separately.
    """
    if user and user.get('role') == 'admin':
        return deepcopy(state)
    user = user if isinstance(user, dict) else {}
    role = user.get('role') if user.get('role') in ('operator', 'viewer') else 'viewer'
    state = state if isinstance(state, dict) else {}
    def pick(obj, names):
        return {key: deepcopy(obj[key]) for key in names if isinstance(obj, dict) and key in obj}
    def number(value):
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0
    source_roles = state.get('roles') if isinstance(state.get('roles'), list) else []
    roles = [pick(item, ('id', 'name', 'label', 'initial', 'color')) for item in source_roles if isinstance(item, dict)]
    owned = set(owned_task_ids) if role == 'operator' else set()
    tasks = []
    for task in state.get('tasks', []) if isinstance(state.get('tasks'), list) else []:
        if not isinstance(task, dict) or task.get('id') not in owned:
            continue
        safe = pick(task, ('id', 'title', 'instruction', 'role', 'kind', 'status', 'created_at', 'updated_at', 'attempts'))
        safe['source'] = '本人公开输入任务'
        if isinstance(task.get('result'), dict):
            safe['result'] = pick(task['result'], ('summary', 'report', 'status', 'missing_inputs', 'evidence'))
        else:
            safe['result'] = None
        if task.get('error'):
            safe['error'] = '任务尚未完成，请联系管理员检查运行记录。'
        tasks.append(safe)
    engine = state.get('engine') if isinstance(state.get('engine'), dict) else {}
    company = state.get('company', {})
    counts = state.get('task_stats', {})
    status_counts = counts.get('by_status', {}) if isinstance(counts, dict) else {}
    statuses = ('queued', 'running', 'delegated', 'consulting', 'learning', 'completed',
                'waiting_input', 'needs_review', 'failed', 'cancelled')
    task_stats = {'total': number(counts.get('total')) if isinstance(counts, dict) else 0,
                  'by_status': {s: number(status_counts.get(s)) for s in statuses} if isinstance(status_counts, dict) else {}}
    settings = state.get('settings', {})
    enabled = bool(settings.get('enabled')) if isinstance(settings, dict) else False
    safe = {
        'company': {'company_name': company.get('company_name', '') if isinstance(company, dict) else '',
                    'initialized': bool(company.get('initialized')) if isinstance(company, dict) else False},
        'roles': roles, 'tasks': tasks, 'task_stats': task_stats,
        'calls_today': number(state.get('calls_today')), 'deliverable_count': number(state.get('deliverable_count')),
        'settings': {'enabled': enabled, 'daily_limit': number(settings.get('daily_limit')) if isinstance(settings, dict) else 0,
                     'peer_learning': False, 'library_enabled': False, 'meeting_enabled': False},
        'engine': {'started_at': engine.get('started_at'), 'active_task': engine.get('active_task') if engine.get('active_task') in owned else None,
                   'daily_limit_reached': bool(engine.get('daily_limit_reached')), 'blocked_until': engine.get('blocked_until'),
                   'health': '值班中' if enabled else '暂停', 'last_error': None, 'block_reason': None},
        'product': pick(state.get('product'), ('version', 'edition', 'office_3d')),
        'access': {'enabled': True, 'role': role, 'user': pick(user, ('id', 'username', 'display_name', 'role')),
                   'read_only': role == 'viewer', 'can_create_public_tasks': role == 'operator',
                   'can_approve': False, 'can_configure': False, 'can_export': False,
                   'scope': '仅查看聚合运转状态；操作员可处理本人公开输入任务，不接入企业私有资料。'},
        'csrf': state.get('csrf'), 'now': state.get('now'),
        'projects': [], 'meetings': [], 'candidates': [], 'approvals': [], 'events': [],
        'board_notes': [], 'source_health': [], 'costs': {}, 'receipts': {}, 'funding': {},
        'library': {}, 'knowledge': {}, 'innovation': {}, 'collaboration': {}, 'organization': {},
        'operations': {}, 'governance': {}, 'connectors': {}, 'usage': {}, 'credentials': {},
        'model_router': {}, 'routing': {}, 'model': {}, 'schedule': {}}
    return safe
