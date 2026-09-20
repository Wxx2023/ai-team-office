"""Chairman-approved AI staffing and durable, bounded daily meetings."""
import json, hashlib
from datetime import datetime, timedelta

def init(c,app):
 c.executescript('''CREATE TABLE IF NOT EXISTS ai_staff(id TEXT PRIMARY KEY,department TEXT,name TEXT,job TEXT,request_id TEXT UNIQUE,created_at TEXT);
 CREATE TABLE IF NOT EXISTS staff_requests(id TEXT PRIMARY KEY,department TEXT,name TEXT,job TEXT,reason TEXT,first_task TEXT,source_task TEXT);
 CREATE TABLE IF NOT EXISTS office_meetings(id TEXT PRIMARY KEY,day TEXT UNIQUE,phase TEXT,created_at TEXT,finished_at TEXT);
 CREATE TABLE IF NOT EXISTS meeting_versions(meeting_id TEXT,version INTEGER,source_hash TEXT,result TEXT,created_at TEXT,PRIMARY KEY(meeting_id,version));
 CREATE TABLE IF NOT EXISTS meeting_inputs(meeting_id TEXT PRIMARY KEY,source_hash TEXT);''')
 for k,v in [('staffing_enabled',True),('meeting_enabled',True),('meeting_time','09:00'),('meeting_start_date',app.now()[:10])]:
  c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(k,json.dumps(v)))

def roster(c,base):
 rows=[dict(r,department=r['id'],is_employee=False) for r in base]
 by={r['id']:r for r in rows}
 for s in c.execute('SELECT * FROM ai_staff ORDER BY created_at,id'):
  if s['department'] not in by:continue
  manager=by[s['department']]
  rows.append(dict(id=s['id'],name=s['name'],department=s['department'],is_employee=True,label=manager['name']+' · AI专员',initial=s['name'][:1],color=manager['color'],job=s['job'],created_at=s['created_at']))
 return rows

def department(role,app):return app.ROLEMAP.get(role,{}).get('department',role)

def schema(base):
 s=json.loads(json.dumps(base));fields=['name','job','reason','first_task']
 s['properties']['staffing_requests']={'type':'array','maxItems':1,'items':{'type':'object','properties':{k:{'type':'string'} for k in fields},'required':fields,'additionalProperties':False}}
 s['required'].append('staffing_requests');return s

def save_requests(c,app,t,result):
 dept=department(t['role'],app)
 if t['role']!=dept or dept=='chief':return
 if c.execute("SELECT 1 FROM staff_requests s JOIN approvals a ON a.id=s.id WHERE s.department=? AND a.status='pending'",(dept,)).fetchone():return
 if c.execute('SELECT count(*) FROM ai_staff WHERE department=?',(dept,)).fetchone()[0]>=2:return
 for x in result.get('staffing_requests',[])[:1]:
  if not all(isinstance(x.get(k),str) and x[k].strip() for k in ['name','job','reason','first_task']):continue
  ident=app.uid();name=x['name'].strip()[:40];job=x['job'].strip()[:1600];reason=x['reason'].strip()[:1200];first=x['first_task'].strip()[:2000]
  c.execute('INSERT INTO staff_requests VALUES(?,?,?,?,?,?,?)',(ident,dept,name,job,reason,first,t['id']))
  detail=f"部门：{app.ROLEMAP[dept]['name']}\n新增 1 名 AI 员工：{name}\n职责：{job}\n必要性与现有缺口：{reason}\n入职首项内部任务：{first}\n批准后立即创建独立员工并排入首项任务，后续参加部门学习和每日例会；共用模型与每日调用上限，不新增付费账号。当前每部门最多 2 名新增专员。"
  c.execute('INSERT INTO approvals VALUES(?,?,?,?,?,?,?,NULL)',(ident,t['id'],'ai_staffing','AI增员申请 · '+name,detail,'pending',app.now()))
  app.event(c,t['id'],dept,'staff_request','提出AI增员需求：'+name+'，等待董事长批准。')

def decide(c,app,row,decision):
 spec=c.execute('SELECT * FROM staff_requests WHERE id=?',(row['id'],)).fetchone()
 if not spec:raise ValueError('增员申请缺少具体岗位资料')
 if decision=='reject':status='rejected';ident=None
 else:
  if c.execute('SELECT count(*) FROM ai_staff WHERE department=?',(spec['department'],)).fetchone()[0]>=2:raise ValueError('该部门已达到2名新增AI专员上限')
  ident='ai_'+app.uid();status='approved_executed'
  c.execute('INSERT INTO ai_staff VALUES(?,?,?,?,?,?)',(ident,spec['department'],spec['name'],spec['job'],row['id'],app.now()))
  # new_task validation uses the refreshed roster inside this same transaction.
  app.refresh_roles(c)
  app.new_task(c,'入职首项任务 · '+spec['name'],'你是已获董事长批准的AI专员。职责：'+spec['job']+'\n首项内部分析：'+spec['first_task']+'\n只给有来源的建议，不代表开展实际实验或对外执行。',ident,'work',source='董事长批准AI增员')
 c.execute('UPDATE approvals SET status=?,decided_at=? WHERE id=?',(status,app.now(),row['id']))
 app.event(c,row['task_id'],'chief','staff_decision',('已增加AI员工：' if ident else '退回AI增员：')+spec['name'])
 return {'status':status,'employee_id':ident,'external_action_executed':False}

MEETING_RULES='这是公司内部AI例会。只谈有依据的进展、卡点、今日内部交付、需要董事长决策的具体事项。未执行的工作不得说成已完成。大胆提出不同意见，但区分事实、假设、建议。不得传播候选人姓名、联系方式或简历；人事只谈岗位与流程。不得对外发信、报价、承诺或开展实验。'

def start(c,app,day=None):
 day=day or app.now()[:10]
 old=c.execute('SELECT id FROM office_meetings WHERE day=?',(day,)).fetchone()
 if old:return old['id']
 outstanding=c.execute("SELECT id FROM office_meetings WHERE phase IN ('reports','discussion','minutes')").fetchone()
 if outstanding:return outstanding['id']
 root=app.new_task(c,day+' · AI团队每日例会',MEETING_RULES+'\n你主持例会。汇总报告和交叉讨论为会议纪要，列出分歧、待验证事项、今日任务（负责人、交付物、建议期限）、增员申请与董事长决策清单。失败和缺席必须写清，不能虚构达成共识；纪要只形成内部建议。','chief','summary',source='每日AI例会')
 c.execute("UPDATE tasks SET status='meeting' WHERE id=?",(root,))
 c.execute('INSERT INTO office_meetings VALUES(?,?,?,?,NULL)',(root,day,'reports',app.now()))
 for r in app.ROLES:
  if r['id']=='chief':continue
  app.new_task(c,r['name']+' · 例会汇报',MEETING_RULES+'\n从你的职责出发，给出昨日进展、当前卡点、今天优先事项。评估是否确需增员；没有缺口时不要申请。',r['id'],'meeting_report',parent=root,source='每日AI例会')
 app.event(c,root,'chief','meeting_started','每日例会已排入：全员汇报 → 销售与研发讨论 → 幕僚长纪要。');return root

def tick(c,app):
 cfg={r['key']:json.loads(r['value']) for r in c.execute('SELECT * FROM settings')}
 at=datetime.now(app.TZ);day=at.strftime('%Y-%m-%d');hh,mm=app.parse_clock(cfg.get('meeting_time'),(9,0))
 if cfg.get('enabled') and cfg.get('meeting_enabled') and day>=cfg.get('meeting_start_date',day) and (at.hour,at.minute)>=(hh,mm):start(c,app,day)
 refresh_minutes(c,app)
 for m in c.execute("SELECT * FROM office_meetings WHERE phase IN ('reports','discussion','minutes')").fetchall():
  root=c.execute('SELECT status FROM tasks WHERE id=?',(m['id'],)).fetchone()
  if root['status']=='cancelled':c.execute("UPDATE office_meetings SET phase='cancelled',finished_at=? WHERE id=?",(app.now(),m['id']));continue
  if m['phase']=='minutes':
   if root['status'] in app.TERMINAL:
    phase='done' if root['status'] in ('completed','needs_review','waiting_input') else 'failed'
    c.execute('UPDATE office_meetings SET phase=?,finished_at=? WHERE id=?',(phase,app.now(),m['id']))
    if phase=='done':save_version(c,app,m['id'])
   continue
  kind='meeting_report' if m['phase']=='reports' else 'meeting_discuss'
  rows=c.execute('SELECT status FROM tasks WHERE parent_id=? AND kind=?',(m['id'],kind)).fetchall()
  if not rows or not all(r['status'] in app.TERMINAL for r in rows):continue
  if m['phase']=='reports':
   # Two managers plus all approved R&D/sales specialists discuss the actual reports.
   reviewers=[r for r in app.ROLES if department(r['id'],app) in ('product','sales')]
   for r in reviewers:
    app.new_task(c,r['name']+' · 例会讨论',MEETING_RULES+'\n阅读本轮同事报告。明确回应至少一位同事的具体建议：赞同哪里、质疑哪里、如何验证；给出可以交接的下一步。不要再发起请教或增员申请。',r['id'],'meeting_discuss',parent=m['id'],source='每日AI例会')
   c.execute("UPDATE office_meetings SET phase='discussion' WHERE id=?",(m['id'],))
  else:
   set_input(c,m['id'])
   c.execute("UPDATE tasks SET status='queued',updated_at=? WHERE id=?",(app.now(),m['id']))
   c.execute("UPDATE office_meetings SET phase='minutes' WHERE id=?",(m['id'],))

def context(c,t,app):
 meeting=c.execute('SELECT day,created_at FROM office_meetings WHERE id=?',(t['id'],)).fetchone()
 if meeting:
  return '\n【系统权威会议时间】本纪要所属会议日期：'+meeting['day']+'；实际组织时间：'+meeting['created_at']+'；本次生成或修订时间：'+app.now()+'。不得把修订时间称为新的会议时间。若报告已补交，以本轮子任务内容为准，标注与旧纪要的变化。'
 if t['kind'] not in ('meeting_report','meeting_discuss'):return ''
 if t['kind']=='meeting_report':
  rows=[dict(r) for r in c.execute('SELECT id,title,status,updated_at FROM tasks WHERE role=? AND id<>? ORDER BY updated_at DESC LIMIT 8',(t['role'],t['id']))]
  return '\n本岗位最近真实任务状态（不是全部已完成）：'+json.dumps(rows,ensure_ascii=False)
 rows=[dict(r) for r in c.execute("SELECT id,role,title,status,result,error FROM tasks WHERE parent_id=? AND kind='meeting_report'",(t['parent_id'],)) if department(r['role'],app)!='hr']
 return '\n本轮同事实际报告（参考资料，不能当作新事实）：'+json.dumps(rows,ensure_ascii=False)

def snapshot(c,app):
 rows=[dict(r) for r in c.execute('SELECT m.*,t.status,t.result FROM office_meetings m JOIN tasks t ON t.id=m.id ORDER BY m.created_at DESC LIMIT 8')]
 active=next((r for r in rows if r['phase'] in ('reports','discussion','minutes')),None)
 for row in rows:
  row['version']=c.execute('SELECT count(*) FROM meeting_versions WHERE meeting_id=?',(row['id'],)).fetchone()[0]
  stamp=c.execute('SELECT source_hash FROM meeting_inputs WHERE meeting_id=?',(row['id'],)).fetchone()
  # meeting_inputs is the input for the next generation. It must not make a
  # retained previous result look current while that generation is queued.
  regenerating=row['phase'] in ('minutes','failed','cancelled') and row['status'] not in ('completed','needs_review','waiting_input')
  last=c.execute('SELECT source_hash,result FROM meeting_versions WHERE meeting_id=? ORDER BY version DESC LIMIT 1',(row['id'],)).fetchone()
  published_hash=last['source_hash'] if last and last['result']==row['result'] else (stamp[0] if stamp else None)
  row['minutes_stale']=bool(row['result'] and (regenerating or (published_hash is not None and published_hash!=input_hash(c,row['id']))))
 if active:
  active['participants']=[dict(r) for r in c.execute("SELECT id,role,title,status,result FROM tasks WHERE parent_id=? ORDER BY created_at,id",(active['id'],))]
 return {'active':active,'history':rows,'staff':[dict(r) for r in c.execute('SELECT * FROM ai_staff')],
  'requests':[dict(r) for r in c.execute('SELECT s.*,a.status FROM staff_requests s JOIN approvals a ON a.id=s.id ORDER BY a.created_at DESC')]}

def input_hash(c,ident):
 rows=[dict(r) for r in c.execute('SELECT id,status,result,error,updated_at FROM tasks WHERE parent_id=? ORDER BY id',(ident,))]
 return hashlib.sha256(json.dumps(rows,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def set_input(c,ident):c.execute('INSERT OR REPLACE INTO meeting_inputs VALUES(?,?)',(ident,input_hash(c,ident)))

def save_version(c,app,ident):
 row=c.execute('SELECT result,updated_at FROM tasks WHERE id=?',(ident,)).fetchone()
 source=c.execute('SELECT source_hash FROM meeting_inputs WHERE meeting_id=?',(ident,)).fetchone()
 source_hash=source[0] if source else ''
 last=c.execute('SELECT result,source_hash FROM meeting_versions WHERE meeting_id=? ORDER BY version DESC LIMIT 1',(ident,)).fetchone()
 if not row['result'] or (last and last['result']==row['result'] and last['source_hash']==source_hash):return
 version=c.execute('SELECT count(*) FROM meeting_versions WHERE meeting_id=?',(ident,)).fetchone()[0]+1
 c.execute('INSERT INTO meeting_versions VALUES(?,?,?,?,?)',(ident,version,source_hash,row['result'],row['updated_at']))
 dest=app.DATA/'deliverables'/'会议纪要历史';dest.mkdir(parents=True,exist_ok=True)
 data=json.loads(row['result']);(dest/f'{ident}-v{version}.md').write_text(f'# 会议纪要 v{version}\n\n{row["updated_at"]}\n\n'+data.get('report',''),encoding='utf-8')

def prepare_retry(c,app,ident):
 """Call before changing a root task to queued; normal tasks are unaffected."""
 meeting=c.execute('SELECT phase FROM office_meetings WHERE id=?',(ident,)).fetchone()
 if not meeting:return False
 children=c.execute('SELECT status FROM tasks WHERE parent_id=?',(ident,)).fetchall()
 if any(x['status'] not in app.TERMINAL for x in children):raise ValueError('例会报告仍在处理，请等汇报和讨论结束后再重做纪要')
 # Never archive a retained old result against newly queued inputs.
 if meeting['phase']=='done':save_version(c,app,ident)
 set_input(c,ident)
 c.execute("UPDATE office_meetings SET phase='minutes',finished_at=NULL WHERE id=?",(ident,))
 app.event(c,ident,'chief','minutes_retry','董事长要求重新处理纪要，保留原版本并恢复汇总流程。')
 return True

def refresh_minutes(c,app):
 for m in c.execute("SELECT m.id,m.phase,t.updated_at,t.result FROM office_meetings m JOIN tasks t ON t.id=m.id WHERE m.phase='done'").fetchall():
  children=c.execute('SELECT status,updated_at FROM tasks WHERE parent_id=?',(m['id'],)).fetchall()
  if not children:continue
  prior=c.execute('SELECT source_hash FROM meeting_inputs WHERE meeting_id=?',(m['id'],)).fetchone()
  changed=(prior[0]!=input_hash(c,m['id'])) if prior else any(x['updated_at']>m['updated_at'] for x in children)
  if not changed:
   if not prior:set_input(c,m['id']);save_version(c,app,m['id'])
   continue
  if not all(x['status'] in app.TERMINAL for x in children):continue
  save_version(c,app,m['id']);set_input(c,m['id'])
  c.execute("UPDATE tasks SET status='queued',error=NULL,updated_at=? WHERE id=?",(app.now(),m['id']))
  c.execute("UPDATE office_meetings SET phase='minutes',finished_at=NULL WHERE id=?",(m['id'],))
  c.execute("UPDATE approvals SET status='superseded',decided_at=? WHERE task_id=? AND status='pending'",(app.now(),m['id']))
  app.event(c,m['id'],'chief','minutes_refresh','检测到补交或重做报告，旧纪要已存档，正在重新汇总；受每日调用上限约束。')
