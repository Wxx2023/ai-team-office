"""Chairman-approved AI staffing and durable, bounded daily meetings."""
import json, hashlib, re
from datetime import datetime, timedelta

def init(c,app):
 c.executescript('''CREATE TABLE IF NOT EXISTS ai_staff(id TEXT PRIMARY KEY,department TEXT,name TEXT,job TEXT,request_id TEXT UNIQUE,created_at TEXT);
 CREATE TABLE IF NOT EXISTS staff_requests(id TEXT PRIMARY KEY,department TEXT,name TEXT,job TEXT,reason TEXT,first_task TEXT,source_task TEXT);
 CREATE TABLE IF NOT EXISTS office_meetings(id TEXT PRIMARY KEY,day TEXT UNIQUE,phase TEXT,created_at TEXT,finished_at TEXT);
 CREATE TABLE IF NOT EXISTS meeting_versions(meeting_id TEXT,version INTEGER,source_hash TEXT,result TEXT,created_at TEXT,PRIMARY KEY(meeting_id,version));
 CREATE TABLE IF NOT EXISTS meeting_inputs(meeting_id TEXT PRIMARY KEY,source_hash TEXT);
 CREATE TABLE IF NOT EXISTS meeting_agendas(meeting_id TEXT PRIMARY KEY,payload TEXT NOT NULL);''')
 for k,v in [('staffing_enabled',True),('meeting_enabled',True),('meeting_time','09:00'),('meeting_start_date',app.now()[:10]),('meeting_scope','incremental')]:
  c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(k,json.dumps(v)))

def employee_display_name(value):
 # A model once included request status in the proposed name. Remove only the
 # exact legacy status suffix when presenting an approved employee; keep the
 # request and ai_staff records intact for audit and preserve genuine name text.
 name=str(value or '').strip()
 cleaned=re.sub(r'\s*(?:[（(【\[]\s*待批(?:准|复)?\s*[）)】\]]|[·•—\-]\s*待批(?:准|复)?|待批(?:准|复)?)\s*$', '', name).strip()
 return cleaned or name

def roster(c,base):
 rows=[dict(r,department=r['id'],is_employee=False) for r in base]
 by={r['id']:r for r in rows}
 for s in c.execute('SELECT * FROM ai_staff ORDER BY created_at,id'):
  if s['department'] not in by:continue
  manager=by[s['department']]
  display_name=employee_display_name(s['name'])
  rows.append(dict(id=s['id'],name=display_name,department=s['department'],is_employee=True,label=manager['name']+' · AI专员',initial=display_name[:1],color=manager['color'],job=s['job'],created_at=s['created_at']))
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

def _has_table(c,name):return bool(c.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?',('table',name)).fetchone())

def agenda(c,app,scope='incremental'):
 """Use record metadata, never document text or previous model prose, as triggers."""
 stamp=app.now()
 last=c.execute('SELECT id,created_at FROM office_meetings ORDER BY created_at DESC,rowid DESC LIMIT 1').fetchone()
 cutoff=last['created_at'] if last else (datetime.fromisoformat(stamp)-timedelta(days=1)).isoformat(timespec='seconds')
 previous={}
 if last:
  prior=c.execute('SELECT payload FROM meeting_agendas WHERE meeting_id=?',(last['id'],)).fetchone()
  if prior:
   try:previous=json.loads(prior[0])
   except (ValueError,TypeError):pass
 public="AND NOT EXISTS(SELECT 1 FROM task_actors a WHERE a.task_id=t.id AND a.public_only=1)" if _has_table(c,'task_actors') else ''
 eligible="""t.kind NOT IN ('meeting_report','meeting_discuss','study','study_review','peer')
 AND COALESCE(t.source,'') NOT IN ('每日AI例会','每日晨报','公司自主学习','员工互评','行业自主学习')
 AND NOT EXISTS(SELECT 1 FROM office_meetings m WHERE m.id=t.id OR m.id=t.parent_id) """+public
 active=('queued','running','delegated','consulting','learning','waiting_input','needs_review','failed')
 raw=c.execute('SELECT t.id,t.role,t.status,t.updated_at FROM tasks t WHERE '+eligible+
  " AND (t.updated_at>=? OR t.status IN ('queued','running','delegated','consulting','learning','waiting_input','needs_review','failed')) ORDER BY t.updated_at DESC,t.id LIMIT 501",(cutoff,)).fetchall()
 task_rows=[];selected={};versions={};previous_versions=previous.get('task_versions',{})
 def select(role,reason):
  if role in app.ROLEMAP and role!='chief':selected.setdefault(role,set()).add(reason)
 for row in raw[:500]:
  version=row['updated_at']+'|'+row['status'];versions[row['id']]=version
  changed=row['updated_at']>=cutoff and previous_versions.get(row['id'])!=version
  if row['status'] not in active and not changed:continue
  reason='未解决任务' if row['status'] in active else '本轮新增或更新任务'
  task_rows.append({'id':row['id'],'role':row['role'],'status':row['status'],'reason':reason})
  select(row['role'],reason)
 approvals=[]
 if _has_table(c,'approvals'):
  approvals=[{'id':r['id'],'task_id':r['task_id'],'role':r['role']} for r in c.execute(
   'SELECT a.id,a.task_id,t.role FROM approvals a JOIN tasks t ON t.id=a.task_id WHERE a.status=\'pending\' AND '+eligible+' ORDER BY a.created_at LIMIT 501')]
  for row in approvals[:500]:select(row['role'],'待裁定方案')
 note_ids=[];seen_notes=[]
 if _has_table(c,'notes'):
  prior_notes=set(previous.get('seen_note_ids',previous.get('note_ids',[])))
  seen_notes=[r[0] for r in c.execute('SELECT id FROM notes WHERE created_at>=? ORDER BY created_at,id LIMIT 501',(cutoff,))]
  note_ids=[ident for ident in seen_notes if ident not in prior_notes]
 records=[];record_versions={}
 if _has_table(c,'business_records'):
  old_records=previous.get('record_versions',{})
  mapping={'product':'product','experiment':'product','customer':'sales','project':'project'}
  for r in c.execute('SELECT id,kind,version,status,payload FROM business_records WHERE updated_at>=? ORDER BY updated_at,id LIMIT 501',(cutoff,)):
   record_versions[r['id']]=r['version']
   if old_records.get(r['id'])==r['version']:continue
   records.append({'id':r['id'],'kind':r['kind'],'version':r['version'],'status':r['status']})
   try:allowed=[x.strip() for x in json.loads(r['payload']).get('allowed_roles','').split(',') if x.strip()]
   except (ValueError,TypeError,AttributeError):allowed=[]
   if allowed:
    for role in allowed:select(role,'授权范围内业务记录更新')
   else:select(mapping.get(r['kind'],'chief'),'业务记录更新')
 if scope=='all':
  for role in app.ROLES:select(role['id'],'全员模式')
 roles=[r['id'] for r in app.ROLES if r['id'] in selected]
 limited=any(n>500 for n in (len(raw),len(approvals),len(seen_notes),len(record_versions)))
 return {'mode':scope,'created_at':stamp,'last_cutoff':cutoff,'previous_meeting_id':last['id'] if last else None,
  'selected_roles':roles,'selection_reasons':{r:sorted(selected[r]) for r in roles},'tasks':task_rows,
  'task_versions':versions,'approvals':approvals[:500],'note_ids':note_ids[:500],'seen_note_ids':seen_notes,
  'records':records[:500],'record_versions':record_versions,
  'counts':{'tasks':len(task_rows),'pending_decisions':len(approvals),'notes':len(note_ids),'records':len(records)},
  'coverage_limited':limited,
  'has_topics':bool(task_rows or approvals or note_ids or records or scope=='all' or limited),
  'scope_note':'只核对本机登记的非例会业务任务、待裁定方案、业务记录和补充信息；不代表已核验外部邮件或实际业务事实。议程不保存标题或正文。'}

def _quiet_minutes(c,app,root,plan):
 stamp=app.now()
 report='无新增业务议题。\n\n核对范围：'+plan['last_cutoff']+' 至 '+stamp+' 的本机登记更新，以及当前未解决的非例会业务任务和待裁定方案。\n本次未发现新增或修订业务记录、业务补充、待处理任务或待裁定议题，因此未安排全员汇报或模型讨论。\n这是系统依据登记状态生成的简短记录，不是AI讨论、业务验收或外部事实核验；外部未同步情况仍可能存在。'
 result={'summary':'无新增业务议题 · 系统短纪要','report':report,'status':'completed','missing_inputs':[],
  'evidence':[plan['scope_note']],'proposed_actions':[],'meeting_mode':'quiet','model_called':False}
 c.execute("UPDATE tasks SET status='completed',result=?,updated_at=? WHERE id=?",(json.dumps(result,ensure_ascii=False),stamp,root))
 c.execute("UPDATE office_meetings SET phase='done',finished_at=? WHERE id=?",(stamp,root))
 set_input(c,root);save_version(c,app,root)
 dest=app.DATA/'deliverables';dest.mkdir(parents=True,exist_ok=True)
 (dest/(root+'.md')).write_text('# 无新增业务议题\n\n'+report,encoding='utf-8')
 app.event(c,root,'chief','meeting_completed','本次没有新增或待裁定业务议题；已保存系统短纪要，未调用模型。')

def start(c,app,day=None):
 day=day or app.now()[:10]
 old=c.execute('SELECT id FROM office_meetings WHERE day=?',(day,)).fetchone()
 if old:return old['id']
 outstanding=c.execute("SELECT id FROM office_meetings WHERE phase IN ('reports','discussion','minutes')").fetchone()
 if outstanding:return outstanding['id']
 setting=c.execute("SELECT value FROM settings WHERE key='meeting_scope'").fetchone()
 scope=json.loads(setting[0]) if setting else 'incremental'
 if scope not in ('incremental','all'):raise ValueError('例会范围应为incremental或all')
 plan=agenda(c,app,scope)
 root=app.new_task(c,day+' · AI团队每日例会',MEETING_RULES+'\n你主持例会。汇总报告和交叉讨论为会议纪要，列出分歧、待验证事项、今日任务（负责人、交付物、建议期限）、增员申请与董事长决策清单。失败和缺席必须写清，不能虚构达成共识；纪要只形成内部建议。','chief','summary',source='每日AI例会')
 c.execute("UPDATE tasks SET status='meeting' WHERE id=?",(root,))
 c.execute('INSERT INTO office_meetings VALUES(?,?,?,?,NULL)',(root,day,'reports',app.now()))
 c.execute('INSERT INTO meeting_agendas VALUES(?,?)',(root,json.dumps(plan,ensure_ascii=False)))
 if not plan['has_topics']:
  app.event(c,root,'chief','meeting_started','增量例会已核对登记议题；没有待展开讨论的内容。')
  _quiet_minutes(c,app,root,plan);return root
 for r in app.ROLES:
  if r['id'] not in plan['selected_roles']:continue
  ids=[x['id'] for x in plan['tasks'] if x['role']==r['id']]
  instruction=MEETING_RULES+'\n仅围绕新增变化、当前未解决事项和待裁定议题汇报。避免重复上次例会；没有新情况简要说明。相关任务编号：'+json.dumps(ids)+'。评估是否确需增员；没有缺口时不要申请。'
  app.new_task(c,r['name']+' · 例会汇报',instruction,r['id'],'meeting_report',parent=root,source='每日AI例会')
 if not plan['selected_roles']:
  set_input(c,root);c.execute("UPDATE tasks SET status='queued' WHERE id=?",(root,));c.execute("UPDATE office_meetings SET phase='minutes' WHERE id=?",(root,))
 app.event(c,root,'chief','meeting_started','每日例会已排入：'+('全员' if scope=='all' else '相关岗位')+'汇报 → 有依据的交叉讨论 → 幕僚长纪要。');return root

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
   reported=set()
   for r in c.execute("SELECT role,result FROM tasks WHERE parent_id=? AND kind='meeting_report' AND status IN ('completed','needs_review','waiting_input') AND result IS NOT NULL",(m['id'],)):
    try:content=json.loads(r['result'])
    except (ValueError,TypeError):continue
    if isinstance(content,dict) and isinstance(content.get('report'),str) and content['report'].strip():reported.add(department(r['role'],app))
   reviewers=[r for r in app.ROLES if r['id'] in ('product','sales') and r['id'] in reported]
   for r in reviewers:
    app.new_task(c,r['name']+' · 例会讨论',MEETING_RULES+'\n阅读本轮同事报告。明确回应至少一位同事的具体建议：赞同哪里、质疑哪里、如何验证；给出可以交接的下一步。不要再发起请教或增员申请。',r['id'],'meeting_discuss',parent=m['id'],source='每日AI例会')
   if reviewers:c.execute("UPDATE office_meetings SET phase='discussion' WHERE id=?",(m['id'],))
   else:
    set_input(c,m['id']);c.execute("UPDATE tasks SET status='queued',updated_at=? WHERE id=?",(app.now(),m['id']));c.execute("UPDATE office_meetings SET phase='minutes' WHERE id=?",(m['id'],))
  else:
   set_input(c,m['id'])
   c.execute("UPDATE tasks SET status='queued',updated_at=? WHERE id=?",(app.now(),m['id']))
   c.execute("UPDATE office_meetings SET phase='minutes' WHERE id=?",(m['id'],))

def context(c,t,app):
 meeting=c.execute('SELECT day,created_at FROM office_meetings WHERE id=?',(t['id'],)).fetchone()
 if meeting:
  planned=c.execute('SELECT payload FROM meeting_agendas WHERE meeting_id=?',(t['id'],)).fetchone()
  info=json.loads(planned[0]) if planned else None
  return '\n【系统权威会议时间】本纪要所属会议日期：'+meeting['day']+'；实际组织时间：'+meeting['created_at']+'；本次生成或修订时间：'+app.now()+'。不得把修订时间称为新的会议时间。若报告已补交，以本轮子任务内容为准，标注与旧纪要的变化。'+('\n本轮登记议程元数据（仅编号、岗位与状态；不代表事实已经核验）：'+json.dumps(info,ensure_ascii=False) if info else '')
 if t['kind'] not in ('meeting_report','meeting_discuss'):return ''
 if t['kind']=='meeting_report':
  planned=c.execute('SELECT payload FROM meeting_agendas WHERE meeting_id=?',(t['parent_id'],)).fetchone()
  if planned:
   info=json.loads(planned[0]);ids=[x['id'] for x in info.get('tasks',[]) if x['role']==t['role']]
   rows=[dict(r) for r in c.execute('SELECT id,title,status,updated_at FROM tasks WHERE role=? AND id IN ('+','.join('?' for _ in ids)+') ORDER BY updated_at DESC LIMIT 20',(t['role'],*ids))] if ids else []
  else:
   rows=[dict(r) for r in c.execute("SELECT id,title,status,updated_at FROM tasks WHERE role=? AND id<>? AND kind NOT IN ('meeting_report','meeting_discuss') ORDER BY updated_at DESC LIMIT 8",(t['role'],t['id']))]
  return '\n本岗位最近真实任务状态（不是全部已完成）：'+json.dumps(rows,ensure_ascii=False)
 rows=[dict(r) for r in c.execute("SELECT id,role,title,status,result,error FROM tasks WHERE parent_id=? AND kind='meeting_report'",(t['parent_id'],)) if department(r['role'],app)!='hr']
 return '\n本轮同事实际报告（参考资料，不能当作新事实）：'+json.dumps(rows,ensure_ascii=False)

def snapshot(c,app):
 rows=[dict(r) for r in c.execute('SELECT m.*,t.status,t.result FROM office_meetings m JOIN tasks t ON t.id=m.id ORDER BY m.created_at DESC LIMIT 8')]
 active=next((r for r in rows if r['phase'] in ('reports','discussion','minutes')),None)
 for row in rows:
  planned=c.execute('SELECT payload FROM meeting_agendas WHERE meeting_id=?',(row['id'],)).fetchone()
  row['agenda']=json.loads(planned[0]) if planned else None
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
