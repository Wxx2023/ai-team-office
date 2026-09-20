"""Allowlisted, data-free pilot release; never copy a working data directory."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parent
VERSION='0.2.0-pilot.1'
MODULES=('server.py','launch.py','model_router.py','company_profile.py','secret_store.py',
 'usage_metering.py','restore_pilot.py','company_library.py','company_innovation.py',
 'industry_knowledge.py','office_operations.py','office_org.py','team_learning.py','lesson_review.py')
WEB=('index.html','app.js','style.css','operations.js','operations.css','pilot.js','favicon.svg')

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

def build(destination):
 destination=Path(destination).resolve()
 destination.parent.mkdir(parents=True,exist_ok=True)
 files={name:(ROOT/name).read_bytes() for name in MODULES}
 files.update({'dist/'+name:(ROOT/'dist'/name).read_bytes() for name in WEB})
 for name in ('试点安装与恢复说明.md','试点验收表.md'):
  files[name]=(ROOT/'商业化交付'/name).read_bytes()
 files['edition.json']=json.dumps({'version':VERSION,'office_3d':False,'delivery':'single_company_pilot'},ensure_ascii=False,indent=2).encode()
 files['requirements.txt']=b'openpyxl==3.1.5\npypdfium2==5.13.0\n'
 files['安装依赖.cmd']=('@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\npy -3 -m venv .venv\r\nif errorlevel 1 goto failed\r\n".venv\\Scripts\\python.exe" -m pip install -r requirements.txt\r\nif errorlevel 1 goto failed\r\necho 安装完成，请双击启动试点.cmd\r\npause\r\nexit /b 0\r\n:failed\r\necho 安装未完成，请确认已安装 Python 3.11 或更高版本，并查看上述错误。\r\npause\r\nexit /b 1\r\n').encode('utf-8')
 files['启动试点.cmd']=('@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\nif not exist ".venv\\Scripts\\pythonw.exe" (\r\n echo 请先运行安装依赖.cmd\r\n pause\r\n exit /b 1\r\n)\r\nstart "" ".venv\\Scripts\\pythonw.exe" "%~dp0launch.py"\r\n').encode('utf-8')
 files['交付范围.txt']=('企业AI团队工作台 '+VERSION+'\n单企业、本机、一个管理员。客户自带模型账号，未附带任何密钥、模型权重或客户资料。\n标准包采用员工列表工作视图；原开发实例的三维模型未完成再分发许可核验，不随本包分发。\nGmail/日历/Drive不是本程序独立连接器。当前首批行业模板为新材料与工业品。\n自动化初始关闭；初始化后由管理员配置与启用。试点使用权和服务范围须在双方合同中另行约定。\n').encode('utf-8')
 manifest={'version':VERSION,'contains_customer_data':False,'contains_credentials':False,'three_d_assets_included':False,
  'files':{name:hashlib.sha256(raw).hexdigest() for name,raw in sorted(files.items())}}
 files['release-manifest.json']=json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8')
 # Inspect only the allowlisted package bytes; private data and tests are not read.
 for name,raw in files.items():
  check_release_text(name,raw)
 with zipfile.ZipFile(destination,'x',zipfile.ZIP_DEFLATED) as archive:
  for name,raw in sorted(files.items()):archive.writestr('企业AI团队工作台/'+name,raw)
 with zipfile.ZipFile(destination) as archive:
  if archive.testzip():raise ValueError('压缩包完整性检查失败')
 return {'path':str(destination),'files':len(files),'bytes':destination.stat().st_size,'sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),'version':VERSION}

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--out',required=True)
 print(json.dumps(build(parser.parse_args().out),ensure_ascii=False,indent=2))
