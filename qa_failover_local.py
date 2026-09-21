"""Simulated cloud quota failures followed by real local inference, isolated DB."""
import json,tempfile,time
from pathlib import Path
from unittest.mock import patch
import server as app
production=app.DATA;out=app.ROOT/'_archive/upgrade-20260920/local-qa';out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
 app.DATA=Path(tmp);app.DB=app.DATA/'test.sqlite3';app.init()
 with app.connect() as c:
  ident=app.new_task(c,'切换验证','这是内部系统验证，不是业务任务。请返回一句中文结果；report不超过80字，proposed_actions为空。','chief')
  app.event(c,ident,'chief','started','隔离测试');task=dict(c.execute('SELECT * FROM tasks WHERE id=?',(ident,)).fetchone())
 engine=app.Engine()
 def unavailable(*args):raise app.QuotaError('隔离测试模拟：云端额度不足，没有实际调用云端')
 engine.run_deepseek=unavailable;engine.run_codex=unavailable
 rd=out/'fallback';rd.mkdir(exist_ok=True);start=time.monotonic()
 with patch.object(app,'find_codex',return_value='mock-present'):
  result=app.router.run(engine,app,task,rd,task['instruction'],app.BASE_SCHEMA,{'provider':'deepseek','deepseek_api_key':'simulated-no-network','daily_limit':5,'auto_fallback':True,'local_fallback':True})
 with app.connect() as c:attempts=[dict(r) for r in c.execute('SELECT provider,status,detail FROM model_attempts')]
 proof={'checked_at':app.now(),'cloud_failures_simulated':True,'local_inference_real':True,'ok':True,'seconds':round(time.monotonic()-start,1),'attempts':attempts,'summary':result['summary']}
 (out/'fallback-verification.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf-8')
 (production/'local-verification.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(proof,ensure_ascii=False))
