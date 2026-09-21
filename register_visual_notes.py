"""Register only visual observations actually inspected in this task."""
from pathlib import Path
import company_library as lib
import server as app
data=Path(__file__).parent/'data'
notes={
 '灭火产品图/微信图片_20260918153034_124_1633.jpg':'可见两段盘绕的灰绿色编织绳，带红色标记，部分端头红色封帽。仅能确认展示形态；无法从照片确认灭火能力、成分、规格或认证。',
 '灭火产品图/微信图片_20260918153213_133_1633.jpg':'可见蓝色长条模块、黑色引线、两端安装孔。标签写有自感温智能灭火（模块）贴，并带其他企业名称/标识。原图来源与钧御贴牌展示须区分，不能推断是钧御自主研发、已取得授权或已通过认证。',
 '灭火产品图/微信图片_20260918153313_136_1633.jpg':'手持透明玻璃小瓶，瓶中为透明液体，背景有材料展示牌。不能凭外观确认液体成分、毒理、灭火性能或批次。',
 '灭火产品图/微信图片_20260918153330_138_1633.jpg':'手持玻璃小瓶，瓶中为黄色颗粒状样品。仅可确认外观；成分、粒径、释放条件和性能待资料证明。',
 '灭火产品图/微信图片_20260918153337_139_1633.jpg':'玻璃展示容器中可见黄色颗粒状样品。形态照片不构成材料成分或灭火性能的测试依据。',
 '灭火产品图/钧御版/灭火凝胶.jpg':'文件名标为灭火凝胶；画面可见手动胶枪及双筒容器。可作施工作业形态展示，不能凭照片确认胶体成分、容量或灭火能力。',
 '灭火产品图/钧御版/灭火毯.jpg':'文件名标为灭火毯；画面为柔性片状材料，一侧棕黄色表面，翻起侧呈银灰织物纹理。未见可靠尺寸标尺或检测条件，性能和规格不能从照片认定。',
 '灭火产品图/钧御版/灭火胶带.jpg':'文件名标为灭火胶带；画面为红色胶带卷、白色卷芯。可用于产品形态展示；尺寸、绝缘、阻燃和灭火能力必须另有材料和试验证据。'}
with lib.connection(data) as c:
 for rel,body in notes.items():
  row=c.execute('SELECT id FROM library_files WHERE rel=? AND present=1',(rel,)).fetchone()
  if not row:continue
  fid=row['id'];loc='图片视觉摘要（AI观察，未核验性能）'
  c.execute('DELETE FROM library_chunks WHERE file_id=? AND locator=?',(fid,loc))
  c.execute('INSERT INTO library_chunks(file_id,locator,body) VALUES(?,?,?)',(fid,loc,body))
  c.execute("UPDATE library_files SET status='visual',chunks=(SELECT count(*) FROM library_chunks WHERE file_id=?),warning='已登记AI视觉摘要，仅描述可见外观；不代表品牌授权、认证、性能或量产已核实',indexed_at=? WHERE id=?",(fid,lib.stamp(),fid))
with app.connect() as c:
 print('calls_today',c.execute("SELECT count(*) FROM events WHERE kind='started' AND created_at LIKE ?",(app.now()[:10]+'%',)).fetchone()[0])
 print('queued',c.execute("SELECT count(*) FROM tasks WHERE status='queued'").fetchone()[0])
print('visual_notes',len(notes))
