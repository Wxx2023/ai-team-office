"""Opt-in local-only inference checks. No cloud calls or production task mutations."""
import json,time
from pathlib import Path
import server as app
out=app.ROOT/'_archive'/'upgrade-20260920'/'local-qa';out.mkdir(exist_ok=True)
results=[]
cases=[('short','内部演练：客户尚未提供型号和测试报告。给出两项待补资料，不能声称已验证性能。所有proposed_actions为空。'),
 ('meeting','内部例会演练。销售提出民用胶带先做客户访谈；研发提出先明确应用场景并取得测试证据。请汇总分歧、待补证据和内部验证步骤，不虚构订单或实验结果。proposed_actions为空。\n'+('\n资料条目：这是练习资料，不是公司事实；性能、客户、价格均待确认。'*140))]
for name,prompt in cases:
 rd=out/name;rd.mkdir(exist_ok=True);start=time.monotonic()
 try:
  r=app.router.local_run(rd,prompt,app.BASE_SCHEMA)
  problem=app.validate_schema(r,app.BASE_SCHEMA)
  if problem:raise RuntimeError(problem)
  results.append({'case':name,'ok':True,'seconds':round(time.monotonic()-start,1),'summary':r['summary'],'status':r['status']})
 except Exception as e:results.append({'case':name,'ok':False,'seconds':round(time.monotonic()-start,1),'error':str(e)})
 (out/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(results[-1],ensure_ascii=False),flush=True)
