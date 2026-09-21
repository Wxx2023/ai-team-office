"""Bounded peer consultation and reviewed, role-scoped experience storage."""
import json,hashlib,re
import lesson_review

def init(c):
 c.executescript('''
 CREATE TABLE IF NOT EXISTS exchanges(
 id INTEGER PRIMARY KEY, task_id TEXT NOT NULL, peer_task_id TEXT NOT NULL UNIQUE,
 from_role TEXT NOT NULL, to_role TEXT NOT NULL, question TEXT NOT NULL,
 created_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS lessons(
 id TEXT PRIMARY KEY, task_id TEXT NOT NULL, role TEXT NOT NULL,
 title TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(task_id,title));
 CREATE TABLE IF NOT EXISTS lesson_approvals(
 lesson_id TEXT NOT NULL,revision INTEGER NOT NULL,source_hash TEXT NOT NULL,
 lesson_hash TEXT NOT NULL,approved_at TEXT NOT NULL,
 PRIMARY KEY(lesson_id,revision));
 CREATE TABLE IF NOT EXISTS lesson_versions(
 lesson_id TEXT NOT NULL,revision INTEGER NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,
 content_hash TEXT NOT NULL,source_hash TEXT NOT NULL,status_at_save TEXT NOT NULL,saved_at TEXT NOT NULL,
 PRIMARY KEY(lesson_id,revision));
 CREATE TABLE IF NOT EXISTS lesson_uses(
 task_id TEXT NOT NULL,lesson_id TEXT NOT NULL,content_hash TEXT NOT NULL,approval_revision INTEGER NOT NULL,
 role TEXT NOT NULL,provided_at TEXT NOT NULL,relevance REAL NOT NULL,task_attempt INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(task_id,lesson_id,content_hash,task_attempt));
 CREATE TABLE IF NOT EXISTS lesson_feedback(
 id INTEGER PRIMARY KEY,task_id TEXT NOT NULL,lesson_id TEXT NOT NULL,content_hash TEXT NOT NULL,
 outcome TEXT NOT NULL,feedback TEXT NOT NULL,evidence_ref TEXT NOT NULL,recorded_at TEXT NOT NULL,
 UNIQUE(task_id,lesson_id,content_hash,outcome,evidence_ref));
 ''')
 # Legacy rows retain their status; recording history never approves experience.
 for row in c.execute('SELECT * FROM lessons').fetchall():
  _save_version(c,row,row['updated_at'])

def schema(base,roles,consult=False):
 s=json.loads(json.dumps(base))
 s['properties']['lessons']={'type':'array','maxItems':2,'items':{'type':'object','properties':{'title':{'type':'string'},'body':{'type':'string'}},'required':['title','body'],'additionalProperties':False}}
 s['required'].append('lessons')
 if consult:
  s['properties']['consultations']={'type':'array','maxItems':2,'items':{'type':'object','properties':{'role':{'type':'string','enum':list(roles)},'question':{'type':'string'}},'required':['role','question'],'additionalProperties':False}}
  s['required'].append('consultations')
 return s

def normalize_notes(result,notes):
 # Preserve model-added explanation inside the text body, not as executable fields.
 for field,allowed,destination in [('lessons',{'title','body'},'body'),('ideas',{'title','proposal','reason','validation','sources'},'reason')]:
  rows=result.get(field,[])
  if not isinstance(rows,list):continue
  for item in rows:
   if not isinstance(item,dict) or not isinstance(item.get(destination),str):continue
   extras=[k for k in item if k not in allowed]
   for key in extras:
    value=item.pop(key);item[destination]+='\n'+str(key)+'：'+(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False))
   if extras:notes.append('结构整理：'+field+'的附加说明（'+','.join(extras)+'）保留在'+destination+'正文，未改变提案或经验状态。')
 return result

def eligible(origin,target):
 # HR exchanges stay within HR / chief, even if a model requests another role.
 return origin!=target and (origin!='hr' or target=='chief') and (target!='hr' or origin=='chief')

def requests(c,t,result,roles):
 if c.execute('SELECT 1 FROM exchanges WHERE task_id=?',(t['id'],)).fetchone():return []
 out=[];seen=set()
 for x in result.get('consultations',[])[:2]:
  target=x.get('role');question=x.get('question','')
  if target in roles and (eligible(roles[t['role']].get('department',t['role']),roles[target].get('department',target)) or (t['role']!=target and roles[t['role']].get('department',t['role'])==roles[target].get('department',target))) and target not in seen and isinstance(question,str) and question.strip():
   out.append((target,question.strip()[:1800]));seen.add(target)
 return out

def _content_hash(title,body):
 return hashlib.sha256((title+'\n'+body).encode()).hexdigest()

def _source_hash(c,task_id):
 task=c.execute('SELECT status,result,instruction,attempts,updated_at FROM tasks WHERE id=?',(task_id,)).fetchone()
 return hashlib.sha256(json.dumps(dict(task),sort_keys=True,ensure_ascii=False).encode()).hexdigest() if task else ''

def _save_version(c,row,stamp):
 digest=_content_hash(row['title'],row['body'])
 last=c.execute('SELECT revision,content_hash FROM lesson_versions WHERE lesson_id=? ORDER BY revision DESC LIMIT 1',(row['id'],)).fetchone()
 if last and last['content_hash']==digest:return last['revision']
 revision=last['revision']+1 if last else 1
 c.execute('INSERT INTO lesson_versions VALUES(?,?,?,?,?,?,?,?)',(row['id'],revision,row['title'],row['body'],digest,_source_hash(c,row['task_id']),row['status'],stamp))
 return revision

def history(c,lesson_id):
 return [dict(r) for r in c.execute('SELECT * FROM lesson_versions WHERE lesson_id=? ORDER BY revision DESC',(lesson_id,))]

def remember(c,t,result,uid,now):
 for item in result.get('lessons',[])[:2]:
  title=item.get('title','');body=item.get('body','')
  if not isinstance(title,str) or not isinstance(body,str) or not title.strip() or not body.strip():continue
  stamp=now()
  title=title.strip()[:100];body=body.strip()[:1600]
  old=c.execute('SELECT * FROM lessons WHERE task_id=? AND title=?',(t['id'],title)).fetchone()
  if old:
   _save_version(c,old,old['updated_at'])
   if old['body']==body:continue
   # A revision requires a fresh human decision. Retiring a method remains an
   # explicit decision, so subsequent model output cannot reactivate it.
   status='retired' if old['status']=='retired' else 'pending'
   c.execute('UPDATE lessons SET body=?,status=?,updated_at=? WHERE id=?',(body,status,stamp,old['id']))
   ident=old['id']
  else:
   ident=uid()
   c.execute('INSERT INTO lessons(id,task_id,role,title,body,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',(ident,t['id'],t['role'],title,body,stamp,stamp))
  _save_version(c,c.execute('SELECT * FROM lessons WHERE id=?',(ident,)).fetchone(),stamp)

def source_state(c,lesson):
 """A durable approval belongs to both the lesson and its exact source revision."""
 task=c.execute('SELECT status,result,instruction,attempts,updated_at FROM tasks WHERE id=?',(lesson['task_id'],)).fetchone()
 source_hash=_source_hash(c,lesson['task_id'])
 lesson_hash=_content_hash(lesson['title'],lesson['body'])
 last=c.execute('SELECT * FROM lesson_approvals WHERE lesson_id=? ORDER BY revision DESC LIMIT 1',(lesson['id'],)).fetchone()
 reason=''
 if not task or not task['result'] or task['status'] not in ('completed','needs_review','waiting_input'):reason='来源任务尚无当前有效交付，完成后重新核对经验'
 elif not last:reason='历史确认尚未绑定来源版本，需要重新核对后启用'
 elif last['source_hash']!=source_hash:reason='来源任务已补充或重做，原确认记录保留，经验需重新核对'
 elif last['lesson_hash']!=lesson_hash:reason='经验内容已变化，需重新核对'
 approved=lesson['status']=='approved'
 return dict(source_hash=source_hash,lesson_hash=lesson_hash,source_valid=bool(task and task['result'] and task['status'] in ('completed','needs_review','waiting_input')),reusable=approved and not reason,requires_review=approved and bool(reason),review_reason=reason if approved else '',effective_status='needs_review' if approved and reason else lesson['status'],approval_revision=last['revision'] if last else 0)

_STOP={'公司','任务','资料','报告','总结','分析','工作','本次','内部','完成','输出','确认','方法','请','the','and','for','with','this','that','from','company','task','report'}

def _terms(text):
 terms=set()
 for token in re.findall(r'[a-zA-Z][a-zA-Z0-9_-]{2,}|[\u4e00-\u9fff]+',str(text).lower()):
  if re.search(r'[\u4e00-\u9fff]',token):
   terms.update(token[i:i+2] for i in range(len(token)-1))
   if len(token)<=10:terms.add(token)
  else:terms.add(token)
 return terms-_STOP

def relevance(lesson,query):
 terms=_terms(query);title=_terms(lesson['title']);body=_terms(lesson['body'])
 return 3*len(terms&title)+len(terms&body)

def context(c,role,query='',task=None,now=None,limit=8):
 """Rank approved methods by this task, and trace provision (not adoption).

 Calls without task/query keep the legacy role-only inspection API. Runtime
 callers should pass task and now so later acceptance can be revision-bound.
 """
 if task is not None:
  task=dict(task);query=' '.join(str(task.get(k,'') or '') for k in ('title','instruction'))
 limit=max(1,min(int(limit),8));ranked=[]
 for r in c.execute("SELECT * FROM lessons WHERE role=? AND status='approved' ORDER BY updated_at DESC,id",(role,)):
  state=source_state(c,r)
  if not state['reusable']:continue
  score=relevance(r,query) if query else 0
  if query and score==0:continue
  ranked.append((score,dict(r),state))
 ranked.sort(key=lambda x:x[0],reverse=True);out=[]
 for score,r,state in ranked[:limit]:
  out.append({k:r[k] for k in ('id','task_id','title','body','updated_at')}|{'relevance':score,'content_hash':state['lesson_hash'],'approval_revision':state['approval_revision']})
  if task is not None and now is not None:
   current=c.execute('SELECT attempts FROM tasks WHERE id=?',(task['id'],)).fetchone()
   if current:c.execute('INSERT OR IGNORE INTO lesson_uses VALUES(?,?,?,?,?,?,?,?)',(task['id'],r['id'],state['lesson_hash'],state['approval_revision'],task['role'],now(),score,current['attempts']))
 return out

def record_outcome(c,task_id,outcome,now,feedback='',evidence_ref=''):
 """Called only after an actual human task review; never approves a lesson.

 Outcomes are associated with methods supplied to a task, not proof that each
 method caused its success/failure. Distinct review revisions retain history.
 """
 if outcome not in ('accepted','rework','rejected'):raise ValueError('经验反馈须来自通过验收、返工或驳回')
 task=c.execute('SELECT result,status,attempts FROM tasks WHERE id=?',(task_id,)).fetchone()
 if not task:raise ValueError('反馈任务不存在')
 if not isinstance(feedback,str) or not isinstance(evidence_ref,str):raise ValueError('反馈说明与验收记录必须为文本')
 if not evidence_ref:raise ValueError('经验反馈必须关联真实验收记录')
 count=0
 for used in c.execute('SELECT * FROM lesson_uses WHERE task_id=? AND task_attempt=?',(task_id,task['attempts'])).fetchall():
  cursor=c.execute('INSERT OR IGNORE INTO lesson_feedback(task_id,lesson_id,content_hash,outcome,feedback,evidence_ref,recorded_at) VALUES(?,?,?,?,?,?,?)',(task_id,used['lesson_id'],used['content_hash'],outcome,feedback[:2000],evidence_ref[:200],now()))
  count+=cursor.rowcount
 return count

def replies(c,task_id):
 return [dict(r) for r in c.execute('SELECT e.from_role,e.to_role,e.question,t.id,t.status,t.result,t.error FROM exchanges e JOIN tasks t ON t.id=e.peer_task_id WHERE e.task_id=? ORDER BY e.id',(task_id,))]

def snapshot(c):
 lessons=[dict(r) for r in c.execute('SELECT * FROM lessons ORDER BY updated_at DESC,id DESC LIMIT 100')]
 for row in lessons:
  row.update({k:v for k,v in source_state(c,row).items() if k not in ('source_hash','lesson_hash')})
  row['content_hash']=_content_hash(row['title'],row['body'])
  row['revision']=c.execute('SELECT COALESCE(MAX(revision),0) FROM lesson_versions WHERE lesson_id=?',(row['id'],)).fetchone()[0]
  row['provided_to_tasks']=c.execute('SELECT count(DISTINCT task_id) FROM lesson_uses WHERE lesson_id=?',(row['id'],)).fetchone()[0]
  row['feedback_counts']={r['outcome']:r['n'] for r in c.execute('SELECT outcome,count(*) AS n FROM lesson_feedback WHERE lesson_id=? GROUP BY outcome',(row['id'],))}
 review=lesson_review.review(c);by_id={r['id']:r for r in lessons}
 for row in review:
  state=by_id.get(row['id'])
  if state and state['requires_review']:
   row['flags'].insert(0,state['review_reason']);row['review_category']='来源已变化 · 需重新确认'
 return {'exchanges':[dict(r) for r in c.execute('SELECT e.*,t.status,t.result,t.error FROM exchanges e JOIN tasks t ON t.id=e.peer_task_id ORDER BY e.id DESC LIMIT 40')],
 'review':review,'review_groups':lesson_review.groups(review),'lessons':lessons,'counts':{r['status']:r['n'] for r in c.execute('SELECT status,count(*) AS n FROM lessons GROUP BY status')},'shown':len(lessons),
 'usage':{'provided':c.execute('SELECT count(*) FROM lesson_uses').fetchone()[0],'reviewed':c.execute('SELECT count(*) FROM lesson_feedback').fetchone()[0],'meaning':'提供给任务不等于实际采用；验收反馈属于任务，不证明某条经验导致结果。'}}

def decide(c,b,now):
 row=c.execute('SELECT * FROM lessons WHERE id=?',(b.get('id'),)).fetchone()
 if not row:raise ValueError('经验不存在')
 action=b.get('action')
 if action not in ('approve','retire'):raise ValueError('不支持的经验操作')
 state=source_state(c,row)
 if b.get('expected_hash') and b['expected_hash']!=state['lesson_hash']:raise ValueError('经验内容已变化，请刷新并核对新版后再操作')
 if action=='approve' and row['status']!='pending' and not state['requires_review']:raise ValueError('该经验已处理')
 if action=='approve' and not state['source_valid']:raise ValueError('来源任务尚未形成有效交付，请完成后再确认经验')
 if action=='retire' and row['status'] not in ('pending','approved'):raise ValueError('该经验已停用')
 stamp=now()
 _save_version(c,row,stamp)
 if action=='approve':c.execute('INSERT INTO lesson_approvals VALUES(?,?,?,?,?)',(row['id'],state['approval_revision']+1,state['source_hash'],state['lesson_hash'],stamp))
 c.execute('UPDATE lessons SET status=?,updated_at=? WHERE id=?',('approved' if action=='approve' else 'retired',stamp,row['id']))
 return row
