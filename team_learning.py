"""Bounded peer consultation and reviewed, role-scoped experience storage."""
import json,hashlib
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
 ''')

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

def remember(c,t,result,uid,now):
 for item in result.get('lessons',[])[:2]:
  title=item.get('title','');body=item.get('body','')
  if not isinstance(title,str) or not isinstance(body,str) or not title.strip() or not body.strip():continue
  stamp=now()
  c.execute('INSERT OR IGNORE INTO lessons(id,task_id,role,title,body,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',(uid(),t['id'],t['role'],title.strip()[:100],body.strip()[:1600],stamp,stamp))

def source_state(c,lesson):
 """A durable approval belongs to both the lesson and its exact source revision."""
 task=c.execute('SELECT status,result,instruction,attempts,updated_at FROM tasks WHERE id=?',(lesson['task_id'],)).fetchone()
 source_hash=hashlib.sha256(json.dumps(dict(task),sort_keys=True,ensure_ascii=False).encode()).hexdigest() if task else ''
 lesson_hash=hashlib.sha256((lesson['title']+'\n'+lesson['body']).encode()).hexdigest()
 last=c.execute('SELECT * FROM lesson_approvals WHERE lesson_id=? ORDER BY revision DESC LIMIT 1',(lesson['id'],)).fetchone()
 reason=''
 if not task or not task['result'] or task['status'] not in ('completed','needs_review','waiting_input'):reason='来源任务尚无当前有效交付，完成后重新核对经验'
 elif not last:reason='历史确认尚未绑定来源版本，需要重新核对后启用'
 elif last['source_hash']!=source_hash:reason='来源任务已补充或重做，原确认记录保留，经验需重新核对'
 elif last['lesson_hash']!=lesson_hash:reason='经验内容已变化，需重新核对'
 approved=lesson['status']=='approved'
 return dict(source_hash=source_hash,lesson_hash=lesson_hash,source_valid=bool(task and task['result'] and task['status'] in ('completed','needs_review','waiting_input')),reusable=approved and not reason,requires_review=approved and bool(reason),review_reason=reason if approved else '',effective_status='needs_review' if approved and reason else lesson['status'],approval_revision=last['revision'] if last else 0)

def context(c,role):
 # Never broadcast HR or stale approved experience into unrelated roles.
 out=[]
 for r in c.execute("SELECT * FROM lessons WHERE role=? AND status='approved' ORDER BY updated_at DESC,id",(role,)):
  if source_state(c,r)['reusable']:out.append({k:r[k] for k in ('id','task_id','title','body','updated_at')})
  if len(out)>=8:break
 return out

def replies(c,task_id):
 return [dict(r) for r in c.execute('SELECT e.from_role,e.to_role,e.question,t.id,t.status,t.result,t.error FROM exchanges e JOIN tasks t ON t.id=e.peer_task_id WHERE e.task_id=? ORDER BY e.id',(task_id,))]

def snapshot(c):
 lessons=[dict(r) for r in c.execute('SELECT * FROM lessons ORDER BY updated_at DESC,id DESC LIMIT 100')]
 for row in lessons:
  row.update({k:v for k,v in source_state(c,row).items() if k not in ('source_hash','lesson_hash')})
 review=lesson_review.review(c);by_id={r['id']:r for r in lessons}
 for row in review:
  state=by_id.get(row['id'])
  if state and state['requires_review']:
   row['flags'].insert(0,state['review_reason']);row['review_category']='来源已变化 · 需重新确认'
 return {'exchanges':[dict(r) for r in c.execute('SELECT e.*,t.status,t.result,t.error FROM exchanges e JOIN tasks t ON t.id=e.peer_task_id ORDER BY e.id DESC LIMIT 40')],
 'review':review,'lessons':lessons,'counts':{r['status']:r['n'] for r in c.execute('SELECT status,count(*) AS n FROM lessons GROUP BY status')},'shown':len(lessons)}

def decide(c,b,now):
 row=c.execute('SELECT * FROM lessons WHERE id=?',(b.get('id'),)).fetchone()
 if not row:raise ValueError('经验不存在')
 action=b.get('action')
 if action not in ('approve','retire'):raise ValueError('不支持的经验操作')
 state=source_state(c,row)
 if action=='approve' and row['status']!='pending' and not state['requires_review']:raise ValueError('该经验已处理')
 if action=='approve' and not state['source_valid']:raise ValueError('来源任务尚未形成有效交付，请完成后再确认经验')
 if action=='retire' and row['status'] not in ('pending','approved'):raise ValueError('该经验已停用')
 stamp=now()
 if action=='approve':c.execute('INSERT INTO lesson_approvals VALUES(?,?,?,?,?)',(row['id'],state['approval_revision']+1,state['source_hash'],state['lesson_hash'],stamp))
 c.execute('UPDATE lessons SET status=?,updated_at=? WHERE id=?',('approved' if action=='approve' else 'retired',stamp,row['id']))
 return row
