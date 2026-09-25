"""Decision triage, business evidence records and bounded queue scheduling.

Grouping is a view: it never approves, discards, or overwrites business facts.
"""
import hashlib
import json
import re
from datetime import datetime


def init(c):
    c.executescript('''
    CREATE TABLE IF NOT EXISTS approval_sources(approval_id TEXT,task_id TEXT,created_at TEXT,
      PRIMARY KEY(approval_id,task_id));
    CREATE TABLE IF NOT EXISTS decision_notes(id INTEGER PRIMARY KEY,group_id TEXT,
      action TEXT,note TEXT,content_hash TEXT,actor TEXT,created_at TEXT);
    CREATE TABLE IF NOT EXISTS business_records(id TEXT PRIMARY KEY,kind TEXT,title TEXT,
      payload TEXT,status TEXT,version INTEGER,created_at TEXT,updated_at TEXT);
    CREATE TABLE IF NOT EXISTS business_record_versions(id INTEGER PRIMARY KEY,record_id TEXT,
      version INTEGER,payload TEXT,title TEXT,status TEXT,actor TEXT,created_at TEXT);
    CREATE TABLE IF NOT EXISTS task_controls(task_id TEXT PRIMARY KEY,allowed_providers TEXT,
      local_only INTEGER NOT NULL DEFAULT 0,complexity TEXT NOT NULL DEFAULT 'standard');
    CREATE TABLE IF NOT EXISTS task_policy_details(task_id TEXT PRIMARY KEY,policy TEXT);
    CREATE TABLE IF NOT EXISTS task_source_policies(task_id TEXT,policy_hash TEXT,policy TEXT,
      PRIMARY KEY(task_id,policy_hash));
    ''')
    if 'resume_at' not in {r[1] for r in c.execute('PRAGMA table_info(decision_notes)')}:
        c.execute('ALTER TABLE decision_notes ADD COLUMN resume_at TEXT')


def save_task_policy(c, task_id, policy):
    import model_policy
    resolved = model_policy.resolve({'model_policy': policy})
    c.execute('INSERT OR REPLACE INTO task_controls VALUES(?,?,?,?)',
              (task_id, json.dumps(resolved['allowed_providers']), int(resolved['local_only']), resolved['complexity']))
    c.execute('INSERT OR REPLACE INTO task_policy_details VALUES(?,?)', (task_id, json.dumps(policy)))


def inherit_policy(c, task_id, parent):
    row = c.execute('SELECT policy FROM task_policy_details WHERE task_id=?', (parent,)).fetchone()
    if row:
        save_task_policy(c, task_id, json.loads(row[0]))
    own = _stored_task_policy(c, parent)
    if own:
        _remember_source(c, task_id, dict(own, id='task-policy:' + str(parent)))
    for r in c.execute('SELECT policy_hash,policy FROM task_source_policies WHERE task_id=?', (parent,)).fetchall():
        c.execute('INSERT OR IGNORE INTO task_source_policies VALUES(?,?,?)', (task_id, r[0], r[1]))


def _stored_task_policy(c, task_id):
    row = c.execute('SELECT policy FROM task_policy_details WHERE task_id=?', (task_id,)).fetchone()
    if row:
        return json.loads(row[0])
    legacy = c.execute('SELECT * FROM task_controls WHERE task_id=?', (task_id,)).fetchone()
    if legacy:
        return dict(allowed_providers=json.loads(legacy['allowed_providers']),
                    local_only=bool(legacy['local_only']), complexity=legacy['complexity'])
    return {}


def _remember_source(c, task_id, source):
    import model_policy
    model_policy.resolve({'source_policies': [source]})
    c.execute('INSERT OR IGNORE INTO task_source_policies VALUES(?,?,?)',
              (task_id, _hash(source), json.dumps(source, ensure_ascii=False)))


def task_policies(c, task, current_sources):
    """Preserve provenance restrictions through replies, summaries and retries."""
    import model_policy
    policy = _stored_task_policy(c, task['id'])
    # UNION deduplicates even malformed parent cycles. Ancestors constrain
    # delegation; descendants constrain their eventual summary and replies.
    ids = {r[0] for r in c.execute('WITH RECURSIVE tree(id) AS (SELECT id FROM tasks WHERE id=? UNION SELECT t.id FROM tasks t JOIN tree ON t.parent_id=tree.id) SELECT id FROM tree', (task['id'],))}
    ids.update(r[0] for r in c.execute('WITH RECURSIVE parents(id) AS (SELECT id FROM tasks WHERE id=? UNION SELECT t.parent_id FROM tasks t JOIN parents p ON t.id=p.id WHERE t.parent_id IS NOT NULL) SELECT id FROM parents', (task['id'],)))
    sources = list(current_sources)
    for ident in sorted(ids):
        sources += [json.loads(r[0]) for r in c.execute('SELECT policy FROM task_source_policies WHERE task_id=?', (ident,))]
        if ident != task['id']:
            related = _stored_task_policy(c, ident)
            if related:
                sources.append(dict(related, id='task-policy:' + str(ident)))
    model_policy.resolve({'model_policy': policy, 'source_policies': sources})
    unique = {_hash(p): p for p in sources}
    for digest, source in unique.items():
        _remember_source(c, task['id'], source)
    return policy, list(unique.values())


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _actor(app):
    return app.current_actor() if callable(getattr(app, 'current_actor', None)) else 'local-admin'


def _title(value):
    text = re.sub(r'[（(](?:待董事长审阅|待批准|待董事长答复|待审阅)[）)]', '', value or '')
    text = re.sub(r'^(?:请董事长审阅|提请审阅|审阅|请审阅)', '', text.strip())
    return re.sub(r'[\s\W_]+', '', text).lower()


TOPIC_RULES = (
    ('publishing', '发布权限', r'发布权限|发布授权|外发|对外发送|对外发布|发送权限|宣传|公示|推送|发布|文案'),
    ('staffing', '增员', r'增员|增设|扩编|新增.{0,8}(?:员工|专员|岗位)|AI.{0,8}(?:员工|专员).{0,5}申请'),
    ('receipts', '收款凭证', r'收款|回款|到账|流水|凭证|发票|缴费'),
    ('contracts', '合同归档', r'合同|签约|协议|法务|盖章|签署|归档'),
    ('funding', '资金计划', r'融资|资金|预算|投资|募资|拨款|批准支付|批准付款|付款.{0,12}(?:元|万)'),
    ('pricing', '报价成本', r'报价|价格|成本|毛利|税费|售价|优惠|折扣'),
    ('policy', '政策口径', r'政策|口径|代理体系|权益|授权边界|收费标准|城市名额|区域权限'),
    ('recruitment', '招聘条件', r'招聘|岗位说明|薪资|候选人|简历|用人|面试|录用|任职|JD'),
    ('technical', '技术验证', r'技术|测试|打样|验证|实验|试验|参数|性能|研发|检测|认证|样品'),
)
TOPIC_LABELS = {ident: label for ident, label, _ in TOPIC_RULES} | {'other': '其它'}


def _payment_authorization(text):
    # Explicit money execution is never demoted because supporting documents
    # are mentioned too. A request to verify a historical payment is different.
    return bool(re.search(r'(?:批准|审批|授权|同意|执行|安排|发起|立即).{0,8}(?:支付|付款|打款|转账)|(?:^|[：:，,；;\s])(?:支付|付款|打款|转账).{0,12}\d[\d,.，]*(?:元|万元|万)', text))


def category(a):
    title, detail = str(a['title']), str(a.get('detail') or '')
    if _payment_authorization(title):
        return 'decision'
    supplements = r'补录|补齐|补充(?:项|资料|说明|凭证|依据|证据|记录)|缺件|待补|归档|核验|核对|名单与议程确认'
    if re.search(supplements, title):
        # A titled information request with an explicit pay instruction in the
        # body still requires a decision. Merely mentioning a payment does not.
        if re.search(r'(?:请|须|需|建议|提请|现申请).{0,6}(?:批准|授权|执行).{0,6}(?:支付|付款|打款|转账)', detail):
            return 'decision'
        return 'information'
    if a['kind'] == 'internal' and ('仅供知悉' in title or '无需决策' in detail):
        return 'notice'
    return 'decision'


def topic(a):
    """Explainable related-intent labels, never an assertion of duplication."""
    title = str(a.get('title') or '')
    for ident, label, pattern in TOPIC_RULES:
        match = re.search(pattern, title, re.I)
        if match:
            return ident, label, '标题包含“' + match.group(0) + '”，按相关工作意图归组；不认定为重复方案。'
    fallback = {'external_message': 'publishing', 'quote': 'pricing', 'contract': 'contracts',
                'hiring': 'recruitment', 'payment': 'funding', 'ai_staffing': 'staffing'}
    if a.get('kind') in fallback:
        ident = fallback[a['kind']]
        return ident, TOPIC_LABELS[ident], '标题未命中通用主题，参考原方案类型归组；仍须逐条核对。'
    # Only a short fallback description is considered; title matches win.
    detail = str(a.get('detail') or '')[:320]
    for ident, label, pattern in TOPIC_RULES:
        match = re.search(pattern, detail, re.I)
        if match:
            return ident, label, '标题未命中，正文开头出现“' + match.group(0) + '”；仅作相关议题提示。'
    return 'other', '其它', '没有命中通用主题，保留原方案分别核对。'


def entity_hint(title):
    """Quote a title fragment; do not resolve or invent a customer identity."""
    text = str(title or '')
    quoted = re.search(r'[【《]([^】》]{1,35})[】》]', text)
    if quoted:
        return quoted.group(1)
    match = re.search(r'([\u4e00-\u9fffA-Za-z0-9·_-]{1,24}(?:客户|项目|代理商|生产基地))', text)
    if not match:
        return ''
    fragment = re.sub(r'^(?:(?:补齐|补录|整理|核验|核对|提交|确认|更新|审批|审核|建立|关于|建议|请|为|与|对))+', '', match.group(1))
    return fragment[:32]


def _recent(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, TypeError):
        return 0


def proposal(c, app, task, a):
    """Exact-content dedup only; new or conflicting details remain reviewable."""
    title, detail = a.get('title', ''), a.get('detail', '')
    if not isinstance(title, str) or not title.strip() or len(title) > 160 \
            or not isinstance(detail, str) or not detail.strip() or len(detail) > 8000:
        raise ValueError('方案标题应为1—160字，正文应为1—8000字；过长内容请拆分，不能静默截断归并')
    kind = a.get('kind')
    if kind not in ('external_message', 'quote', 'contract', 'hiring', 'payment', 'internal'):
        raise ValueError('不支持的动作类型')
    clean = lambda value: re.sub(r'\s+', ' ', value).strip()
    previous = next((row for row in c.execute("SELECT id,title,detail FROM approvals WHERE kind=? AND status='pending' ORDER BY created_at DESC", (kind,)) if clean(row['title']) == clean(title) and clean(row['detail']) == clean(detail)), None)
    ident = previous['id'] if previous else app.uid()
    if not previous:
        c.execute('INSERT INTO approvals VALUES(?,?,?,?,?,?,?,NULL)',
                  (ident, task['id'], kind, title, detail, 'pending', app.now()))
    c.execute('INSERT OR IGNORE INTO approval_sources VALUES(?,?,?)', (ident, task['id'], app.now()))
    return ident


def _approval_sources(c, approval):
    ids = {approval['task_id']}
    ids.update(r[0] for r in c.execute('SELECT task_id FROM approval_sources WHERE approval_id=?', (approval['id'],)))
    out = []
    for ident in sorted(x for x in ids if x is not None):
        row = c.execute('SELECT id,role,status,result,attempts,updated_at FROM tasks WHERE id=?', (ident,)).fetchone()
        if row:
            entry = dict(row)
            entry['result_hash'] = _hash(entry.pop('result'))
        else:
            entry = dict(id=ident, status='missing', result_hash='')
        out.append(entry)
    return out


def approval_hash(c, approval):
    return _hash([approval['id'], approval['kind'], approval['title'], approval['detail'], _approval_sources(c, approval)])


def decisions(c, app):
    groups = {}
    rows = c.execute("SELECT a.*,t.role,t.kind AS task_kind,t.source AS task_source,t.status AS task_status FROM approvals a LEFT JOIN tasks t ON t.id=a.task_id WHERE a.status='pending' ORDER BY a.created_at DESC,a.id").fetchall()
    for raw in rows:
        a = dict(raw)
        key = _hash([a['kind'], _title(a['title'])])[:20]
        g = groups.setdefault(key, {'id': key, 'title': a['title'], 'kind': a['kind'],
            'category': category(a), 'items': [], 'updated_at': a['created_at']})
        origins = c.execute('SELECT kind,source FROM tasks WHERE id=? OR id IN (SELECT task_id FROM approval_sources WHERE approval_id=?)',(a['task_id'],a['id'])).fetchall()
        a['learning_only'] = a['kind'] == 'internal' and bool(origins) and all(r['kind'] in ('study','study_review') or r['source'] in ('公司自主学习','员工互评') for r in origins)
        a['sources'] = [dict(r) for r in c.execute('SELECT task_id,created_at FROM approval_sources WHERE approval_id=?', (a['id'],))]
        a['approval_hash'] = approval_hash(c, a)
        if a['kind'] == 'internal':
            import office_operations
            a['source_current'] = not bool(office_operations._approval_problem(c, a))
        else:
            a['source_current'] = a['task_status'] in ('completed', 'needs_review', 'waiting_input')
        a['topic'], a['topic_label'], a['topic_reason'] = topic(a)
        a['entity_hint'] = entity_hint(a['title'])
        a['source_label'] = '来源当前可复核' if a['source_current'] else '来源待复核'
        a['can_decide'] = bool(a['source_current'] and category(a) == 'decision')
        g['items'].append(a)
    out = []
    for g in groups.values():
        g['learning_only'] = all(a['learning_only'] for a in g['items'])
        g['age_days'] = max(0, int((_recent(app.now()) - _recent(g['updated_at'])) / 86400)) if _recent(g['updated_at']) else 0
        g['count'] = len(g['items'])
        g['has_differences'] = len({a['detail'] for a in g['items']}) > 1
        g['category'] = min((category(a) for a in g['items']), key={'decision': 0, 'information': 1, 'notice': 2}.get)
        g['content_hash'] = _hash([[a['id'], a['approval_hash']] for a in g['items']])
        current = [a for a in g['items'] if a['source_current']]
        representative = max(current or g['items'], key=lambda a: _recent(a['created_at']))
        g['representative_id'] = representative['id']
        g['topic'], g['topic_label'], g['topic_reason'] = topic(representative)
        g['entity_hint'] = entity_hint(g['title'])
        g['source_current'] = bool(current)
        g['current_updated_at'] = representative['created_at'] if current else ''
        g['source_review_required'] = len(g['items']) - len(current)
        g['source_label'] = ('部分来源待复核' if g['source_review_required'] else '来源当前可复核') if current else '来源待复核'
        g['can_decide'] = any(a['can_decide'] for a in current)
        g['recommended_category'] = category(representative)
        g['owner'] = app.ROLEMAP.get(representative['role'], {}).get('name', '待指派')
        g['next_step'] = ('来源待复核：先更新来源与依据，再审阅具体方案' if not current else
                         '补齐所列资料后继续原任务' if g['recommended_category'] == 'information' else
                         '阅读变化，必要时补充说明' if g['recommended_category'] == 'notice' else '核对当前来源的具体方案后决定')
        note = c.execute('SELECT * FROM decision_notes WHERE group_id=? ORDER BY id DESC LIMIT 1', (g['id'],)).fetchone()
        g['note'] = dict(note) if note else None
        g['deferred'] = bool(note and note['action'] in ('defer', 'acknowledge') and note['content_hash'] == g['content_hash'] and (not note['resume_at'] or _recent(note['resume_at']) > _recent(app.now())))
        out.append(g)
    order = {'payment': 0, 'contract': 1, 'quote': 2, 'hiring': 3, 'ai_staffing': 4}
    out.sort(key=lambda g: (g['deferred'], g['learning_only'], not g['source_current'], g['category'] != 'decision', order.get(g['kind'], 5), -_recent(g['current_updated_at'] or g['updated_at'])))
    # The exact groups, hashes, source revisions and actions above remain
    # unchanged. Topic groups are a second navigation layer, not bulk approval.
    ranked = sorted((g for g in out if not g['deferred']), key=lambda g:
                    (not g['source_current'], not g['can_decide'], -_recent(g['current_updated_at'] or g['updated_at']), order.get(g['kind'], 5), g['id']))
    focus, used_topics = [], set()
    for group in ranked:
        if group['topic'] in used_topics:
            continue
        used_topics.add(group['topic']);focus.append(group)
        if len(focus) == 5:
            break
    topics = {}
    for group in out:
        key = group['topic']
        bucket = topics.setdefault(key, {'id': key, 'topic': key, 'title': group['topic_label'],
            'count': 0, 'group_count': 0, 'group_ids': [], 'groups': [], 'kinds': [], 'entity_hints': [],
            'decision_count': 0, 'information_count': 0, 'notice_count': 0, 'current_count': 0,
            'review_required_count': 0, 'active_count': 0,
            'explanation': '按公开通用工作意图查看相关议题；每份原方案保留类型、来源、版本和独立处理入口，不认定为重复，不自动合并或批准。'})
        bucket['count'] += group['count'];bucket['group_count'] += 1
        bucket['group_ids'].append(group['id']);bucket['groups'].append(group)
        if group['kind'] not in bucket['kinds']:bucket['kinds'].append(group['kind'])
        if group['entity_hint'] and group['entity_hint'] not in bucket['entity_hints']:bucket['entity_hints'].append(group['entity_hint'])
        bucket[group['category'] + '_count'] += group['count']
        bucket['review_required_count'] += group['source_review_required']
        bucket['current_count'] += group['count'] - group['source_review_required']
        if not group['deferred']:bucket['active_count'] += group['count']
    topic_groups = list(topics.values())
    topic_rank = {}
    for i, group in enumerate(ranked):
        topic_rank.setdefault(group['topic'], i)
    for bucket in topic_groups:
        representative = next((g for g in ranked if g['topic'] == bucket['id']), bucket['groups'][0])
        bucket['representative_group_id'] = representative['id']
        bucket['source_label'] = '来源待复核' if not bucket['current_count'] else '部分来源待复核' if bucket['review_required_count'] else '来源当前可复核'
    topic_groups.sort(key=lambda bucket: (not bucket['active_count'], topic_rank.get(bucket['id'], 999), -bucket['count'], bucket['id']))
    return {'groups': out, 'pending_items': len(rows), 'decision_groups': sum(g['category'] == 'decision' and not g['deferred'] for g in out),
        'information_groups': sum(g['category'] == 'information' and not g['deferred'] for g in out),
        'notice_groups': sum(g['category'] == 'notice' and not g['deferred'] for g in out),
        'grouped_duplicates': sum(g['count'] - 1 for g in out), 'focus': focus,
        'topic_groups': topic_groups, 'related_topics': len(topic_groups),
        'topic_grouping_notice': '主题只用于集中查看相关议题，不表示方案相同或可批量审批。'}


def decide(c, app, b):
    group = next((g for g in decisions(c, app)['groups'] if g['id'] == b.get('id')), None)
    if not group or b.get('content_hash') != group['content_hash']:
        raise ValueError('方案或来源状态已变化，请刷新核对后再处理')
    action = b.get('action')
    if action not in ('defer', 'acknowledge', 'reopen'):
        raise ValueError('此入口只整理审阅顺序；批准请使用具体方案入口')
    note = str(b.get('note') or '')[:2000]
    resume_at = b.get('resume_at')
    if resume_at is not None:
        try:
            parsed = datetime.fromisoformat(resume_at)
            if action != 'defer' or parsed.utcoffset() is None or not 0 < parsed.timestamp() - _recent(app.now()) <= 366*86400:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValueError('暂缓时间须为未来一年内的明确时区时间') from None
    c.execute('INSERT INTO decision_notes(group_id,action,note,content_hash,actor,created_at,resume_at) VALUES(?,?,?,?,?,?,?)',
              (group['id'], action, note, group['content_hash'], _actor(app), app.now(),resume_at))
    app.event(c, None, 'chief', 'decision_triage', '审阅整理：' + group['title'] + ' / ' + action)
    return {'ok': True, 'external_action_executed': False}


def _has_hr_provenance(c, app, task_id):
    """Follow real task/assignment links and retained source tags, not model prose.

    Chief summaries and approved assignments must not launder an HR origin.
    Read-only traversal is bounded and cycle-safe; unresolved provenance blocks
    cross-department transfer rather than silently dropping the restriction.
    """
    pending, seen = [task_id], set()
    while pending:
        ident = pending.pop()
        if ident in seen:
            continue
        if len(seen) >= 1000:
            raise ValueError('方案来源关联过多，无法完整核对岗位权限；请先缩小交办范围')
        seen.add(ident)
        row = c.execute('SELECT id,role,parent_id FROM tasks WHERE id=?', (ident,)).fetchone()
        if not row:
            raise ValueError('方案关联来源缺失，需核对来源权限后再交办')
        if app.ROLEMAP.get(row['role'], {}).get('department', row['role']) == 'hr':
            return True
        if row['parent_id']:
            pending.append(row['parent_id'])
        pending.extend(r[0] for r in c.execute('SELECT id FROM tasks WHERE parent_id=?', (ident,)))
        for policy_row in c.execute('SELECT policy FROM task_source_policies WHERE task_id=?', (ident,)):
            try:
                policy = json.loads(policy_row[0])
            except (TypeError, ValueError):
                raise ValueError('方案来源权限记录无效，请先核对') from None
            if not isinstance(policy, dict):
                raise ValueError('方案来源权限记录无效，请先核对')
            label = policy.get('id')
            if label == 'hr':
                return True
            if isinstance(label, str) and label.startswith('task-policy:'):
                pending.append(label[len('task-policy:'):])
        # Approved assignments have no parent_id. Their original approved
        # proposal is nevertheless a source, including merged proposal origins.
        for linked in c.execute('SELECT source_approval FROM operation_items WHERE task_id=? AND source_approval IS NOT NULL', (ident,)):
            origin = c.execute('SELECT task_id FROM approvals WHERE id=?', (linked[0],)).fetchone()
            if origin is None or not origin[0]:
                raise ValueError('已交办方案的原始来源缺失，请先核对权限')
            pending.append(origin[0])
            pending.extend(r[0] for r in c.execute('SELECT task_id FROM approval_sources WHERE approval_id=?', (linked[0],)) if r[0])
    return False


def _assignment_sources(c, app, approval, owner):
    sources = _approval_sources(c, approval)
    target = app.ROLEMAP.get(owner, {}).get('department', owner)
    for source in sources:
        role = source.get('role')
        department = app.ROLEMAP.get(role, {}).get('department', role)
        if target not in ('hr', 'chief') and (department == 'hr' or _has_hr_provenance(c, app, source['id'])):
            raise ValueError('归并或转述方案包含人事来源，只可交办给人事岗位或幕僚长；跨部门须另行准备经确认的脱敏资料')
    return sources


def _bind_assignment_policies(c, task_id, sources):
    for source in sources:
        source_id = source['id']
        source_task = c.execute('SELECT * FROM tasks WHERE id=?', (source_id,)).fetchone()
        if source_task is None:
            raise ValueError('交办来源任务不存在，停止交办')
        own, inherited = task_policies(c, dict(source_task), [])
        if own:
            inherited.append(dict(own, id='task-policy:' + source_id))
        for policy in inherited:
            _remember_source(c, task_id, policy)


def assign_approved(c, app, b):
    """Existing approved-only endpoint, with provenance binding in one transaction."""
    return _assign(c, app, b, approve=False)


def approve_and_assign(c, app, b):
    return _assign(c, app, b, approve=True)


def _assign(c, app, b, *, approve):
    import office_operations
    r = c.execute('SELECT * FROM approvals WHERE id=?', (b.get('approval_id', b.get('id')),)).fetchone()
    if not r or r['kind'] != 'internal':
        raise ValueError('只可批准并交办具体内部文稿方案')
    expected = approval_hash(c, r)
    if approve and b.get('content_hash') != expected:
        raise ValueError('方案版本已变化，请刷新核对')
    allowed = ('pending', 'approved', 'approved_pending_manual_execution') if approve else ('approved', 'approved_pending_manual_execution')
    if r['status'] not in allowed:
        raise ValueError('方案已退回或失效')
    if office_operations._approval_problem(c, r):
        raise ValueError('来源成果已变化，请先核对来源任务')
    source_role = c.execute('SELECT role FROM tasks WHERE id=?', (r['task_id'],)).fetchone()
    owner = b.get('owner') or (source_role[0] if source_role else 'chief')
    sources = _assignment_sources(c, app, r, owner)
    c.execute('SAVEPOINT approve_assign')
    try:
        if approve and r['status'] == 'pending':
            c.execute("UPDATE approvals SET status='approved_pending_manual_execution',decided_at=? WHERE id=?", (app.now(), r['id']))
        result = office_operations.from_approval(c, app, b)
        _bind_assignment_policies(c, result['task_id'], sources)
        c.execute('RELEASE approve_assign')
        return result
    except Exception:
        c.execute('ROLLBACK TO approve_assign'); c.execute('RELEASE approve_assign')
        raise


KINDS = ('product', 'customer', 'project', 'experiment', 'charter')


def save_record(c, app, b):
    kind, title = b.get('kind'), str(b.get('title') or '').strip()
    if kind not in KINDS or not 1 <= len(title) <= 160:
        raise ValueError('请选择业务记录类型并填写标题（最多160字）')
    payload = b.get('payload') or {}
    fields = ('owner', 'source', 'claim', 'conditions', 'limits', 'evidence', 'next_step', 'success_criteria', 'stop_condition', 'links', 'allowed_roles')
    if not isinstance(payload, dict) or any(k not in fields or not isinstance(v, str) or len(v) > 5000 for k, v in payload.items()):
        raise ValueError('业务记录字段格式不正确')
    payload = dict(payload)
    roles = [x.strip() for x in re.split(r'[,，]', payload.get('allowed_roles', '')) if x.strip()]
    if any(role not in app.ROLEMAP for role in roles):
        raise ValueError('可读岗位包含不存在的岗位ID，请从当前岗位名单选择')
    if 'allowed_roles' in payload:
        payload['allowed_roles'] = ','.join(dict.fromkeys(roles))
    status = b.get('status', 'draft')
    if status not in ('draft', 'confirmed', 'retired'):
        raise ValueError('记录状态不正确')
    if status == 'confirmed' and not (payload.get('source', '').strip() and payload.get('evidence', '').strip()):
        raise ValueError('确认记录前须填写来源及核验依据，不能把提案直接当成实测事实')
    ident = b.get('id') or app.uid()
    previous = c.execute('SELECT * FROM business_records WHERE id=?', (ident,)).fetchone()
    if b.get('id') and not previous:
        raise ValueError('业务记录不存在')
    if previous and (type(b.get('expected_version')) is not int or b.get('expected_version') != previous['version']):
        raise ValueError('记录版本已变化，请刷新后再保存')
    if previous and previous['kind'] != kind:
        raise ValueError('不能改变记录类型')
    version = previous['version'] + 1 if previous else 1
    raw = json.dumps(payload, ensure_ascii=False)
    c.execute('INSERT INTO business_records VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,payload=excluded.payload,status=excluded.status,version=excluded.version,updated_at=excluded.updated_at',
              (ident, kind, title, raw, status, version, previous['created_at'] if previous else app.now(), app.now()))
    c.execute('INSERT INTO business_record_versions(record_id,version,payload,title,status,actor,created_at) VALUES(?,?,?,?,?,?,?)',
              (ident, version, raw, title, status, _actor(app), app.now()))
    app.event(c, None, 'chief', 'business_record', '业务记录保存：' + title + ' v' + str(version))
    return {'id': ident, 'version': version}


def records(c):
    out = []
    for r in c.execute('SELECT * FROM business_records ORDER BY updated_at DESC'):
        item = dict(r); item['payload'] = json.loads(item['payload'])
        item['history'] = [dict(v) for v in c.execute('SELECT version,title,status,actor,created_at FROM business_record_versions WHERE record_id=? ORDER BY version DESC', (r['id'],))]
        out.append(item)
    return out


def context(c, role, query):
    rows = []
    for r in records(c):
        allowed = [x.strip() for x in r['payload'].get('allowed_roles', '').split(',') if x.strip()]
        if r['status'] != 'confirmed' or (allowed and role not in allowed):
            continue
        if r['title'] in query or any(x in query for x in re.findall(r'[A-Za-z0-9]{3,}|[\u4e00-\u9fff]{2,4}', r['title'])):
            rows.append({k: r[k] for k in ('id', 'kind', 'title', 'payload', 'version', 'updated_at')})
    return rows[:6]


def lane(task):
    if task.get('kind') in ('study', 'study_review', 'study_summary') or '学习' in task.get('source', ''):
        return 'learning'
    if task.get('kind', '').startswith('meeting_') or task.get('source') == '每日AI例会':
        return 'meeting'
    return 'business'


def select_next(c, app, cfg):
    rows = [dict(r) for r in c.execute("SELECT t.*,o.priority,o.due_at FROM tasks t LEFT JOIN operation_items o ON o.task_id=t.id WHERE t.status='queued'")]
    counts = {'business': 0, 'learning': 0, 'meeting': 0}
    for r in c.execute("SELECT t.* FROM events e JOIN tasks t ON t.id=e.task_id WHERE e.kind='started' AND e.created_at LIKE ?", (app.now()[:10] + '%',)):
        counts[lane(dict(r))] += 1
    limit = cfg.get('daily_limit', 30)
    reserve = cfg.get('business_reserved_calls', max(1, limit // 3))
    if type(limit) is not int or limit < 0 or type(reserve) is not int or reserve < 0:
        raise ValueError('每日启动额度与业务预留必须为非负整数')
    total = c.execute("SELECT count(*) FROM events WHERE kind='started' AND created_at LIKE ?", (app.now()[:10] + '%',)).fetchone()[0]
    if limit > 0 and total >= limit:
        return None
    reserve = min(reserve, limit)
    background_used = counts['learning'] + counts['meeting']
    eligible = [r for r in rows if limit == 0 or lane(r) == 'business' or background_used < max(0, limit-reserve)]
    # Fair background lanes; urgent/direct business cannot be starved by a daily meeting.
    eligible.sort(key=lambda r: (0 if lane(r) == 'business' else 1,
        {'high': 0, 'normal': 1, 'low': 2}.get(r.get('priority'), 1),
        0 if lane(r) == 'business' else counts[lane(r)],
        not bool(r.get('due_at')), r.get('due_at') or '', r['created_at'], r['id']))
    return eligible[0] if eligible else None


def snapshot(c, app):
    d = decisions(c, app)
    pending = [dict(r) for r in c.execute("SELECT * FROM tasks WHERE status IN ('queued','running')")]
    return {'decisions': d, 'records': records(c), 'queue': {k: sum(lane(t) == k for t in pending) for k in ('business', 'meeting', 'learning')},
            'principle': '整理不等于批准；已交付不等于已验收；用户确认与原始凭据核验分别记录。'}
