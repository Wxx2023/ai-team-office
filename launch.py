"""Open the local office, starting its own hidden process when needed."""
import ctypes, hashlib, hmac, json, os, socket, subprocess, sys, time, urllib.request, urllib.error, webbrowser
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PORT=int(os.environ.get('AI_OFFICE_PORT','8765'))
DATA=Path(os.environ.get('AI_OFFICE_DATA',str(ROOT/'data'))).resolve()
URL=f'http://127.0.0.1:{PORT}'

class _NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None

def _local_json(path):
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
 with opener.open(URL+path,timeout=2) as response:
  raw=response.read(65537)
  if len(raw)>65536:raise ValueError('启动检查响应过大')
  result=json.loads(raw)
  if not isinstance(result,dict):raise ValueError('启动检查响应无效')
  return result

def ready():
 try:
  result=_local_json('/api/health')
  return result.get('service')=='ai-office' and result.get('instance_id')==str(DATA)
 except urllib.error.HTTPError as exc:
  if exc.code!=401:return False
  # Account mode intentionally protects health details. The public session
  # endpoint carries only an opaque path fingerprint, never a login grant.
  # A 401 alone cannot identify the correct company when a port is occupied.
  try:
   session=_local_json('/api/access/session')
   expected=hashlib.sha256(str(DATA.resolve()).encode('utf-8')).hexdigest()
   actual=session.get('instance_fingerprint')
   return session.get('enabled') is True and isinstance(actual,str) and hmac.compare_digest(actual,expected)
  except Exception:return False
 except Exception:return False
def port_busy():
 try:
  with socket.create_connection(('127.0.0.1',PORT),timeout=1):return True
 except OSError:return False
def open_browser():
 """开机自启动时只起服务、不弹浏览器；可用 --no-browser 或环境变量关闭。"""
 return not (os.environ.get('AI_OFFICE_NO_BROWSER') or '--no-browser' in sys.argv)
def main():
 if not ready():
  # 端口被别的程序占用时直接说明，不误导为“启动未成功”。
  if port_busy():raise RuntimeError(f'端口 {PORT} 已被其他程序占用，AI总裁办无法启动。\n\n请关闭占用该端口的程序后重试。')
  DATA.mkdir(parents=True,exist_ok=True)
  env=os.environ.copy();env['PYTHONIOENCODING']='utf-8'   # 日志统一按 UTF-8 写入，避免中文乱码
  with (DATA/'launcher.log').open('a',encoding='utf-8') as log:
   log.write(time.strftime('%Y-%m-%d %H:%M:%S')+' 启动\n')
   subprocess.Popen([sys.executable,str(ROOT/'server.py')],cwd=ROOT,stdout=log,stderr=log,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  for _ in range(30):
   if ready():break
   time.sleep(.5)
  else:
   if port_busy():raise RuntimeError(f'端口 {PORT} 已被其他程序占用。\n\n请关闭占用该端口的程序后重试。')
   raise RuntimeError(f'启动未成功，请查看：\n{DATA/"launcher.log"}\n{DATA/"errors.log"}')
 if open_browser():webbrowser.open(URL)
if __name__=='__main__':
 try:main()
 except Exception as exc:ctypes.windll.user32.MessageBoxW(0,str(exc),'AI总裁办启动提示',0)
