"""Conservative, source-backed review queue; never automatically approves lessons."""
import re,hashlib
from difflib import SequenceMatcher,unified_diff

TOPICS=(('pricing','报价与成本',r'报价|价格|成本|毛利|税|付款|收款|回款'),('evidence','证据与资料核验',r'证据|来源|原件|核验|核实|资料|引用'),('delivery','项目执行与验收',r'验收|交付|期限|延期|里程碑|负责人|返工'),('product','研发与技术验证',r'研发|测试|检测|实验|试验|涂层|材料|性能'),('sales','客户与渠道',r'客户|代理|招商|线索|渠道|销售'),('people','人事与组织',r'简历|招聘|人事|候选人|培训|考勤'))

def topic(title,body):
 text=title+' '+body
 scores=[(len(re.findall(pattern,text)),ident,label) for ident,label,pattern in TOPICS]
 score,ident,label=max(scores)
 return (ident,label) if score else ('method','通用工作方法')

def difference(before,after):
 # Explicit line-level evidence, not a model-generated claim that a rule changed.
 return '\n'.join(unified_diff(before.splitlines(),after.splitlines(),fromfile='原文',tofile='当前草稿',lineterm=''))[:5000]

def groups(rows):
 """Suggestions only: each item retains its source, status and individual decision."""
 grouped={}
 for row in rows:
  if row['status']!='pending' and row.get('review_category')!='来源已变化 · 需重新确认':continue
  key=row['role']+':'+row['topic_id']
  group=grouped.setdefault(key,dict(id=key,role=row['role'],topic=row['topic_name'],count=0,lesson_ids=[],duplicates=0,needs_source_review=0))
  group['count']+=1;group['lesson_ids'].append(row['id'])
  group['duplicates']+=bool(row['duplicate_of'])
  group['needs_source_review']+=bool(row['flags'])
 return sorted(grouped.values(),key=lambda g:(-g['count'],g['id']))

def normalized(value):return re.sub(r'\W+','',value).lower()

def review(c):
 rows=[dict(r) for r in c.execute('SELECT l.*,t.status AS source_status,t.title AS source_title,t.result AS source_result FROM lessons l LEFT JOIN tasks t ON t.id=l.task_id ORDER BY l.created_at,l.id')]
 seen=[];out=[]
 for x in rows:
  body=x['title']+' '+x['body'];flags=[];duplicate=None;comparison=''
  for old in seen:
   if old['role']!=x['role']:continue
   if normalized(old['body'])==normalized(x['body']) or SequenceMatcher(None,normalized(old['title']),normalized(x['title'])).ratio()>=.84:
    duplicate=old['id'];comparison=difference(old['body'],x['body']);break
  if duplicate:flags.append('同岗位近似经验，建议对照后保留一份')
  if not x['source_result'] or x['source_status'] in ('failed','cancelled','queued','running'):flags.append('来源任务未形成当前有效交付')
  if re.search(r'\d[\d,.，]*(?:元|万|%|％|℃|台|秒)|报价|政策|认证|锁定|占号|到账|收款',body):flags.append('涉及价格、政策或业务口径，需核对当前原件')
  if re.search(r'1[3-9]\d{9}|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}',body):flags.append('可能含联系方式，不宜进入经验库')
  if re.search(r'本轮|本次|沈飞|吉利|幻灯片\d|页\d|\d{4}[-年/]\d',body):flags.append('包含本轮或项目实例，复用前需分离方法与可能过期的事实')
  if not any(w in x['body'] for w in ('适用','条件','局限','边界')):flags.append('适用条件或局限尚不明确')
  digest=hashlib.sha256((x['title']+'\n'+x['body']).encode()).hexdigest()
  topic_id,topic_name=topic(x['title'],x['body'])
  versions=[dict(r) for r in c.execute('SELECT revision,title,body,content_hash,status_at_save,saved_at FROM lesson_versions WHERE lesson_id=? ORDER BY revision DESC LIMIT 2',(x['id'],))]
  revision_diff=difference(versions[1]['body'],x['body']) if len(versions)>1 else ''
  out.append({k:x[k] for k in ('id','task_id','role','title','body','status','source_status','source_title')}|{'flags':flags,'duplicate_of':duplicate,'fingerprint':digest,'review_category':'需要核对' if flags else '工作方法候选','topic_id':topic_id,'topic_name':topic_name,'duplicate_diff':comparison,'revision_diff':revision_diff,'revision':versions[0]['revision'] if versions else 0,'previous_version':versions[1] if len(versions)>1 else None})
  if x['status']!='retired':seen.append(x)
 return out

def report(c,app):
 rows=review(c);pending=[r for r in rows if r['status']=='pending']
 lines=['# AI团队经验审阅清单', '',app.now(),'','规则筛查用于排序和提示，不代表事实已核验，也不自动批准或停用。',f'待确认 {len(pending)} 条；工作方法候选 {sum(not r["flags"] for r in pending)} 条；需要核对 {sum(bool(r["flags"]) for r in pending)} 条。','']
 for group in groups(rows):
  lines+=[f'主题分组：{group["role"]} · {group["topic"]}，{group["count"]} 条（近似 {group["duplicates"]} 条）；仅建议一起核对，不合并来源和审批。','']
 for r in pending:
  lines+=['## '+r['title'],f'岗位：{r["role"]}｜来源任务：{r["task_id"]}｜来源状态：{r["source_status"]}',r['body'],'筛查：'+'；'.join(r['flags'] or ['可优先人工审阅：有来源及适用条件']),('近似条目：'+r['duplicate_of']) if r['duplicate_of'] else '', '']
  if r['revision_diff']:lines+=['与上一正文版本的差异：\n```diff\n'+r['revision_diff']+'\n```','']
  if r['duplicate_diff']:lines+=['与近似条目的差异：\n```diff\n'+r['duplicate_diff']+'\n```','']
 p=app.DATA/'deliverables'/'经验审阅清单.md';p.parent.mkdir(exist_ok=True);p.write_text('\n\n'.join(lines),encoding='utf-8')
 return rows
