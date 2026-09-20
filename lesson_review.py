"""Conservative, source-backed review queue; never automatically approves lessons."""
import re,hashlib
from difflib import SequenceMatcher

def normalized(value):return re.sub(r'\W+','',value).lower()

def review(c):
 rows=[dict(r) for r in c.execute('SELECT l.*,t.status AS source_status,t.title AS source_title,t.result AS source_result FROM lessons l LEFT JOIN tasks t ON t.id=l.task_id ORDER BY l.created_at,l.id')]
 seen=[];out=[]
 for x in rows:
  body=x['title']+' '+x['body'];flags=[];duplicate=None
  for old in seen:
   if old['role']!=x['role']:continue
   if normalized(old['body'])==normalized(x['body']) or SequenceMatcher(None,normalized(old['title']),normalized(x['title'])).ratio()>=.84:
    duplicate=old['id'];break
  if duplicate:flags.append('同岗位近似经验，建议对照后保留一份')
  if not x['source_result'] or x['source_status'] in ('failed','cancelled','queued','running'):flags.append('来源任务未形成当前有效交付')
  if re.search(r'\d[\d,.，]*(?:元|万|%|％|℃|台|秒)|报价|政策|认证|锁定|占号|到账|收款',body):flags.append('涉及价格、政策或业务口径，需核对当前原件')
  if re.search(r'1[3-9]\d{9}|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}',body):flags.append('可能含联系方式，不宜进入经验库')
  if re.search(r'本轮|本次|沈飞|吉利|幻灯片\d|页\d|\d{4}[-年/]\d',body):flags.append('包含本轮或项目实例，复用前需分离方法与可能过期的事实')
  if not any(w in x['body'] for w in ('适用','条件','局限','边界')):flags.append('适用条件或局限尚不明确')
  digest=hashlib.sha256((x['title']+'\n'+x['body']).encode()).hexdigest()
  out.append({k:x[k] for k in ('id','task_id','role','title','body','status','source_status','source_title')}|{'flags':flags,'duplicate_of':duplicate,'fingerprint':digest,'review_category':'需要核对' if flags else '工作方法候选'})
  if x['status']!='retired':seen.append(x)
 return out

def report(c,app):
 rows=review(c);pending=[r for r in rows if r['status']=='pending']
 lines=['# AI团队经验审阅清单', '',app.now(),'','规则筛查用于排序和提示，不代表事实已核验，也不自动批准或停用。',f'待确认 {len(pending)} 条；工作方法候选 {sum(not r["flags"] for r in pending)} 条；需要核对 {sum(bool(r["flags"]) for r in pending)} 条。','']
 for r in pending:
  lines+=['## '+r['title'],f'岗位：{r["role"]}｜来源任务：{r["task_id"]}｜来源状态：{r["source_status"]}',r['body'],'筛查：'+'；'.join(r['flags'] or ['可优先人工审阅：有来源及适用条件']),('近似条目：'+r['duplicate_of']) if r['duplicate_of'] else '', '']
 p=app.DATA/'deliverables'/'经验审阅清单.md';p.parent.mkdir(exist_ok=True);p.write_text('\n\n'.join(lines),encoding='utf-8')
 return rows
