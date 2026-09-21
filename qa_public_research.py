"""Opt-in real reads of public endpoints; no production writes or model calls."""
import json,time
from pathlib import Path
import industry_knowledge as k
out=Path(__file__).parent/'_archive/knowledge-20260920'
out.mkdir(parents=True,exist_ok=True)
results=[]
for name,url,parse in k.endpoints(k.TOPICS[:2],'2026-09-20'):
 started=time.monotonic()
 try:
  records=parse(k.fetch(url),k.TOPICS[:2]);item=dict(provider=name,ok=True,seconds=round(time.monotonic()-started,1),count=len(records),abstracts=sum(bool(r['body']) for r in records),titles=[r['title'] for r in records])
 except Exception as e:item=dict(provider=name,ok=False,seconds=round(time.monotonic()-started,1),error=str(e))
 results.append(item);print(json.dumps(item,ensure_ascii=False),flush=True)
(out/'public-source-check.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
