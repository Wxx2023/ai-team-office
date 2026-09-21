"""Optional local Windows OCR of standalone images and sparse PDF text pages."""
from pathlib import Path
import json,subprocess
import company_library as lib
import pypdfium2 as pdfium

data=Path(__file__).parent/'data';temp=data/'library-ocr';temp.mkdir(exist_ok=True)
items=[]
with lib.connection(data) as c:files=[dict(r) for r in c.execute("SELECT * FROM library_files WHERE present=1 AND ext IN ('.pdf','.jpg','.png')")]
for f in files:
 if f['ext'] in ('.jpg','.png'):
  items.append({'file_id':f['id'],'locator':'图片 OCR（自动识别待核）','path':f['path']});continue
 pdf=pdfium.PdfDocument(f['path'])
 for i in range(len(pdf)):
  page=pdf[i];tp=page.get_textpage();text=tp.get_text_range();tp.close()
  if len(text.strip())<80:
   image=page.render(scale=min(2,2400/max(page.get_size()))).to_pil();target=temp/(f['id']+'-'+str(i+1)+'.png');image.save(target)
   items.append({'file_id':f['id'],'locator':f'页 {i+1} / OCR（自动识别待核）','path':str(target.resolve())})
  page.close()
 pdf.close()
manifest=temp/'manifest.json';result=temp/'results.json';manifest.write_text(json.dumps(items,ensure_ascii=False),'utf-8')
print('OCR units',len(items),flush=True)
subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(Path(__file__).with_name('library_ocr.ps1')),'-Manifest',str(manifest),'-OutputPath',str(result)],check=True,timeout=180)
rows=json.loads(result.read_text('utf-8-sig'));rows=rows if isinstance(rows,list) else [rows]
with lib.connection(data) as c:
 for r in rows:
  if not r['text'].strip():continue
  c.execute('DELETE FROM library_chunks WHERE file_id=? AND locator=?',(r['file_id'],r['locator']))
  c.execute('INSERT INTO library_chunks(file_id,locator,body) VALUES(?,?,?)',(r['file_id'],r['locator'],r['text'][:10000]))
 for fid in {r['file_id'] for r in rows if r['text'].strip()}:
  c.execute("UPDATE library_files SET status='ocr',warning=warning||'；已补充Windows本机OCR，文字、数值和图表关系仍需人工核验',chunks=(SELECT count(*) FROM library_chunks WHERE file_id=?),indexed_at=? WHERE id=?",(fid,lib.stamp(),fid))
print(json.dumps({'units':len(rows),'with_text':sum(bool(r['text'].strip()) for r in rows),'errors':[r for r in rows if r['error']]},ensure_ascii=False))
