"""Allowlisted, data-free pilot release; never copy a working data directory."""
import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath
import zipfile
from portability import APP_VERSION

ROOT=Path(__file__).resolve().parent
VERSION=APP_VERSION
MODULES=('server.py','launch.py','model_router.py','company_profile.py','secret_store.py',
 'usage_metering.py','restore_pilot.py','company_library.py','company_innovation.py',
 'industry_knowledge.py','office_operations.py','office_org.py','team_learning.py','lesson_review.py',
 'portability.py','inbox_backup.py','preflight.py','upgrade_pilot.py')
WEB=('index.html','app.js','style.css','operations.js','operations.css','pilot.js','favicon.svg')
# Explicit integration allowlist. Referenced missing files fail the release; no glob
# can accidentally copy local data, secrets, ad-hoc scripts or test fixtures.
INTEGRATION_MODULES=('office_organizer.py','office_mobile.py','run_mobile_dev.py','jev_router.py','office_governance.py','model_policy.py','delivery_quality.py','office_connectors.py','office_access.py','work_quality.py')
INTEGRATION_WEB=('mobile-access.html','mobile-access.js','organizer.html','organizer.js','organizer.css','jev.js','governance.js','governance.css','access.js','boss.js','boss.css','commercial-guide.html','liquid-ui.css','liquid-ui.js','liquid-cover-dawn.svg','liquid-cover-ocean.svg','liquid-cover-dusk.svg','workspace.css','workspace.js','workspace-chief.png')
WORKSPACE_ICONS=('squares-four','users','chat-circle-dots','calendar-blank','check-circle','plus','arrow-up-right','arrow-right','magnifying-glass','sliders-horizontal','bell','gear-six','dots-three','files','target','arrow-clockwise','user-circle','briefcase','circles-three-plus','book-open','chart-line','clock','device-mobile','tree-structure','cube')
SCENE=('meeting-panel.js','meeting-panel.css','brand-wall.js','billiard-room.js','leisure-routes.js','architectural-materials.js','realistic-props.js','campus.js','fullscreen.js','human-rig.js','office3d.js','label-layout.js','scene-config.js',
       'scene-controls.css','scene-controls.js','static-furniture.js')
VENDOR=('three.module.js','OrbitControls.js','GLTFLoader.js','SkeletonUtils.js','BufferGeometryUtils.js',
        'LICENSE-threejs.txt','LICENSE-fflate.txt')

def scene_files():
 """Only runtime assets with recorded provenance; never source FBX or old Xbot."""
 files={'dist/office3d.html':(ROOT/'dist/office3d.html').read_bytes()}
 for name in SCENE:
  files['dist/3d/'+name]=(ROOT/'dist/3d'/name).read_bytes()
 for name in VENDOR:
  files['dist/3d/vendor/'+name]=(ROOT/'dist/3d/vendor'/name).read_bytes()
 human=ROOT/'dist/3d/models/humans'
 for name in ('README.md','SOURCE.json','GENERATED.json','LICENSE-Microsoft-Rocketbox.txt'):
  files['dist/3d/models/humans/'+name]=(human/name).read_bytes()
 generated=json.loads((human/'GENERATED.json').read_text('utf-8'))
 expected={'Business_Male_01.glb','Business_Female_01.glb'}
 if {Path(row['file']).name for row in generated['files']} != expected:
  raise ValueError('三维人物发布清单不符合允许范围')
 for row in generated['files']:
  name=Path(row['file']).name
  raw=(human/name).read_bytes()
  if hashlib.sha256(raw).hexdigest()!=row['sha256']:
   raise ValueError('三维模型与构建记录不一致：'+name)
  files['dist/3d/models/humans/'+name]=raw
  for texture in row.get('textures',[]):
   uri=texture['uri']
   if not re.fullmatch(r'Business_(?:Male|Female)_01_textures/texture-[0-9a-f]{16}\.png',uri):
    raise ValueError('三维纹理路径不在允许范围')
   raw=(human/uri).read_bytes()
   if hashlib.sha256(raw).hexdigest()!=texture['sha256']:
    raise ValueError('三维纹理与构建记录不一致：'+uri)
   files['dist/3d/models/humans/'+uri]=raw
 if len([name for name in files if name.endswith('.png')])!=6:
  raise ValueError('三维模型所需六张纹理未完整收录')
 return files

def check_release_text(name, raw):
 """Inspect only allowlisted release contents, never the developer's data/tests.

 Contact/path detection is generic. Reserved example domains and explicit fake
 token prefixes are test placeholders, not credentials. Chinese personal names
 cannot be identified reliably by regex; the release allowlist excludes records.
 """
 text=raw.decode('utf-8',errors='replace')
 if re.search(r'(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s\x22\x27<>]+',text):
  raise ValueError('交付文件包含个人主目录路径，停止打包：'+name)
 if re.search(r'(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)',text):
  raise ValueError('交付文件包含手机号，停止打包：'+name)
 for match in re.finditer(r'(?i)\b[A-Z0-9._%+-]+@([A-Z0-9.-]+\.[A-Z]{2,})\b',text):
  domain=match.group(1).lower()
  if domain not in ('example.com','example.org','example.net') and not domain.endswith(('.example','.invalid','.test')):
   raise ValueError('交付文件包含非示例邮箱，停止打包：'+name)
 if re.search(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',text):
  raise ValueError('交付文件包含私钥，停止打包：'+name)
 for match in re.finditer(r'\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b',text):
  token=match.group()
  if not token.startswith(('sk-test-', 'sk-fake-', 'sk-fixture-', 'sk-invalid-')):
   raise ValueError('交付文件包含疑似访问密钥，停止打包：'+name)

def check_runtime_imports(files):
 """Catch missing new runtime modules instead of shipping an unbootable ZIP."""
 known=set(sys.stdlib_module_names)|{'openpyxl','pypdfium2','__future__'}
 for name,raw in files.items():
  if not name.endswith('.py'):continue
  for node in ast.walk(ast.parse(raw.decode('utf-8-sig'),filename=name)):
   imported=([alias.name.split('.')[0] for alias in node.names] if isinstance(node,ast.Import)
             else [node.module.split('.')[0]] if isinstance(node,ast.ImportFrom) and node.module else [])
   for module in imported:
    if module not in known and module+'.py' not in files and str(PurePosixPath(name).parent/(module+'.py')) not in files:
     raise ValueError('交付缺少运行模块或未声明依赖：'+module+'（引用于 '+name+'）')

def build(destination, *, office_3d=True):
 destination=Path(destination).resolve()
 destination.parent.mkdir(parents=True,exist_ok=True)
 files={name:(ROOT/name).read_bytes() for name in MODULES}
 files.update({'dist/'+name:(ROOT/'dist'/name).read_bytes() for name in WEB})
 for name in INTEGRATION_MODULES:
  files[name]=(ROOT/name).read_bytes()
 for name in INTEGRATION_WEB:
  files['dist/'+name]=(ROOT/'dist'/name).read_bytes()
 for name in (*[name+'.svg' for name in WORKSPACE_ICONS],'LICENSE.txt','SOURCE.json'):
  files['dist/workspace-icons/'+name]=(ROOT/'dist/workspace-icons'/name).read_bytes()
 # Include task-registration dependencies. The fixed Junyu ACL/setup helpers
 # remain server-specific operations files, outside the generic customer package.
 for name in ('prepare_instance.py','run_instance.py','probe_https.py','Register-InstanceTasks.ps1','Bootstrap-TencentWindows.ps1',
              'ServiceSetup.Common.ps1','Test-ServicePreflight.ps1','stage_manual_tls.py'):
  files['deploy/windows/'+name]=(ROOT/'deploy/windows'/name).read_bytes()
 for name in ('DEPLOYMENT.md','HOSTING_OPTIONS.md','PLAN.md','WECHAT_SETUP.md'):
  files['docs/miniprogram/'+name]=(ROOT/'docs/miniprogram'/name).read_bytes()
 if office_3d:files.update(scene_files())
 files['library_ocr.ps1']=(ROOT/'library_ocr.ps1').read_bytes()
 files['THIRD_PARTY_NOTICES.md']=(ROOT/'THIRD_PARTY_NOTICES.md').read_bytes()
 for name in ('ACCESS.md','MODEL_POLICY.md','CONNECTORS.md','evaluate_offline.py','model_eval_cases.json'):
  files[name]=(ROOT/name).read_bytes()
 for name in ('开始使用.html','版本更新说明.md','试点安装与恢复说明.md','试点验收表.md','老板模式试用与交付.md','企业老板试用记录模板.csv','30天试点方案.md','试点范围确认单.md'):
  files[name]=(ROOT/'商业化交付'/name).read_bytes()
 for name in ('使用方法.md','工厂-客户沟通.md','工厂-项目记录.md','营销-客户沟通.md','营销-项目记录.md'):
  files['演示样例/'+name]=(ROOT/'商业化交付/演示样例'/name).read_bytes()
 if office_3d:files['三维办公室使用说明.md']=(ROOT/'商业化交付/三维办公室使用说明.md').read_bytes()
 files['edition.json']=json.dumps({'version':VERSION,'office_3d':office_3d,'delivery':'single_company_pilot'},ensure_ascii=False,indent=2).encode()
 files['requirements.txt']=b'openpyxl==3.1.5\npypdfium2==5.13.0\n'
 files['安装依赖.cmd']=('@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\npy -3 preflight.py --skip-dependencies --require-manifest\r\nif errorlevel 1 goto failed\r\npy -3 -m venv .venv\r\nif errorlevel 1 goto failed\r\n".venv\\Scripts\\python.exe" -m pip install -r requirements.txt\r\nif errorlevel 1 goto failed\r\n".venv\\Scripts\\python.exe" preflight.py --require-manifest --out preflight-result.json\r\nif errorlevel 1 goto failed\r\necho 安装完成，请双击启动试点.cmd\r\npause\r\nexit /b 0\r\n:failed\r\necho 安装未完成，请查看预检错误。需要 Python 3.11 或更高版本、可写目录和未被占用的端口。\r\npause\r\nexit /b 1\r\n').encode('utf-8')
 files['启动试点.cmd']=('@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\nif not exist ".venv\\Scripts\\pythonw.exe" (\r\n echo 请先运行安装依赖.cmd\r\n pause\r\n exit /b 1\r\n)\r\nstart "" ".venv\\Scripts\\pythonw.exe" "%~dp0launch.py"\r\n').encode('utf-8')
 scene_scope='默认包含现用三维办公室、Rocketbox商务男女角色及同源纹理，并保留许可；不含旧Xbot和原始FBX。' if office_3d else '本包按交付选项采用列表工作视图，不含三维资产。'
 files['交付范围.txt']=('企业AI团队工作台 '+VERSION+'\n单企业、本机、一个管理员。客户自带模型账号，未附带任何密钥、模型权重或客户资料。\n'+scene_scope+'\nCodex连接授权不等于本程序独立授权；连接器需要在客户实例自行配置。当前首批行业模板为新材料与工业品。\n自动化初始关闭；初始化后由管理员配置与启用。试点使用权和服务范围须在双方合同中另行约定。\n').encode('utf-8')
 manifest={'version':VERSION,'contains_customer_data':False,'contains_credentials':False,'three_d_assets_included':office_3d,
  'files':{name:hashlib.sha256(raw).hexdigest() for name,raw in sorted(files.items())}}
 files['release-manifest.json']=json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8')
 check_runtime_imports(files)
 # Inspect only the allowlisted package bytes; private data and tests are not read.
 for name,raw in files.items():
  # Binary geometry/textures and verbatim third-party notices are separately
  # allowlisted and hash-checked, not interpreted as customer text.
  if name.endswith(('.glb','.png')) or '/vendor/' in name or '/models/humans/' in name:continue
  check_release_text(name,raw)
 with zipfile.ZipFile(destination,'x',zipfile.ZIP_DEFLATED) as archive:
  for name,raw in sorted(files.items()):archive.writestr('企业AI团队工作台/'+name,raw)
 with zipfile.ZipFile(destination) as archive:
  if archive.testzip():raise ValueError('压缩包完整性检查失败')
 return {'path':str(destination),'files':len(files),'bytes':destination.stat().st_size,'sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),'version':VERSION,'office_3d':office_3d}

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--out',required=True)
 parser.add_argument('--without-3d',action='store_true',help='可选：仅交付列表工作视图；默认包含三维办公室')
 args=parser.parse_args()
 print(json.dumps(build(args.out,office_3d=not args.without_3d),ensure_ascii=False,indent=2))
