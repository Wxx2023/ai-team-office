# Prepare an EMPTY Tencent Windows host only. Never starts a public service.
# Supply a locally uploaded, reviewed source-only ZIP and its independently
# confirmed SHA256. Never paste passwords, AppSecret or model keys here.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SourceZip,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$SourceSha256,
    [string]$PythonPath,
    [string]$OfflineDependenciesZip,
    [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$OfflineDependenciesSha256,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$baseDir = 'C:\AI-Office'
$appDir = 'C:\AI-Office\app'
$instanceDir = 'C:\AI-Office\instances\junyu'
$venvDir = 'C:\AI-Office\venv'
$offlineDir = 'C:\AI-Office\offline-dependencies'
$pythonVersion = '3.13.15'
$pythonUrl = 'https://www.python.org/ftp/python/3.13.15/python-3.13.15-amd64.exe'
# python.org release page, Windows installer (64-bit), checked 2026-09-25.
$pythonSha256 = 'edec09c4853aeae9ac36efb8c9f95b6b8e2fee65eee56d9767a8b7c69c574403'

function Assert-NoReparse([string]$Path) {
    $part = [System.IO.Path]::GetFullPath($Path)
    while ($part) {
        if (Test-Path -LiteralPath $part) {
            if ((Get-Item -LiteralPath $part -Force).Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                throw 'Links and junctions are not allowed in deployment paths.'
            }
        }
        $parent = [System.IO.Directory]::GetParent($part)
        if (-not $parent) { break }
        $part = $parent.FullName
    }
}

function Test-Python([string]$Candidate) {
    if (-not $Candidate -or -not (Test-Path -LiteralPath $Candidate -PathType Leaf)) { return $false }
    if ($Candidate -match '\\WindowsApps\\') { return $false }
    try {
        # Windows PowerShell 5.1 strips embedded quotes in native -c arguments.
        $result = 'import sys,struct,venv; print("ok" if (3,12)<=sys.version_info[:2]<(3,15) and struct.calcsize("P")==8 else "no")' | & $Candidate -I -S - 2>$null
        return ($LASTEXITCODE -eq 0 -and $result -eq 'ok')
    } catch { return $false }
}

if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 is required.' }
if (-not (Test-Path -LiteralPath $SourceZip -PathType Leaf)) { throw 'Upload the reviewed ZIP to a local file first.' }
$zipPath = (Resolve-Path -LiteralPath $SourceZip).Path
if ($zipPath.StartsWith('\\')) { throw 'Source ZIP must be a local file, not a network share.' }
if ((Get-Item -LiteralPath $zipPath).Length -gt 600MB) { throw 'Source ZIP exceeds the deployment package size limit.' }
Assert-NoReparse $zipPath
foreach ($path in @($baseDir,$appDir,$instanceDir,$venvDir)) { Assert-NoReparse $path }
if ((Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash -ne $SourceSha256) { throw 'Source ZIP SHA256 does not match the independently reviewed release.' }
foreach ($path in @($appDir,$instanceDir,$venvDir)) {
    if (Test-Path -LiteralPath $path) { throw "Refusing to overwrite an existing installation: $path" }
}
$offlinePath = $null
if ([bool]$OfflineDependenciesZip -ne [bool]$OfflineDependenciesSha256) { throw 'OfflineDependenciesZip and OfflineDependenciesSha256 must be supplied together.' }
if ($OfflineDependenciesZip) {
    if (-not (Test-Path -LiteralPath $OfflineDependenciesZip -PathType Leaf)) { throw 'Upload the reviewed offline dependencies ZIP to a local file first.' }
    $offlinePath = (Resolve-Path -LiteralPath $OfflineDependenciesZip).Path
    if ($offlinePath.StartsWith('\\')) { throw 'Offline dependencies must be a local file.' }
    Assert-NoReparse $offlinePath
    Assert-NoReparse $offlineDir
    if (Test-Path -LiteralPath $offlineDir) { throw 'Refusing to overwrite an existing offline dependencies directory.' }
    if ((Get-Item -LiteralPath $offlinePath).Length -gt 100MB) { throw 'Offline dependencies ZIP exceeds the size limit.' }
    if ((Get-FileHash -LiteralPath $offlinePath -Algorithm SHA256).Hash -ne $OfflineDependenciesSha256) { throw 'Offline dependencies ZIP SHA256 mismatch.' }
}

if ($PythonPath) {
    $PythonPath = (Resolve-Path -LiteralPath $PythonPath).Path
    if (-not (Test-Python $PythonPath)) { throw 'Specified Python must be 64-bit version 3.12-3.14 with venv.' }
} else {
    $existing = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($existing -and (Test-Python $existing.Source)) { $PythonPath = $existing.Source }
    # Do not invoke py.exe: a newer install manager may download an unpinned
    # runtime automatically. Supply -PythonPath for an installation not on PATH.
}
if (-not $PythonPath) {
    if ($CheckOnly) { throw 'CheckOnly requires an existing compatible Python; it will not download or install.' }
    $downloadDir = Join-Path $baseDir 'downloads'
    $installDir = Join-Path $baseDir ('Python' + $pythonVersion.Replace('.',''))
    Assert-NoReparse $downloadDir
    Assert-NoReparse $installDir
    if (Test-Path -LiteralPath $installDir) { throw 'Pinned Python installation path already exists; specify its PythonPath after inspection.' }
    New-Item -ItemType Directory -Path $downloadDir -Force | Out-Null
    $installer = Join-Path $downloadDir ('python-' + $pythonVersion + '-amd64.exe')
    Assert-NoReparse $installer
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -UseBasicParsing -Uri $pythonUrl -OutFile $installer
    if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ne $pythonSha256) { throw 'Official Python installer SHA256 mismatch; not executed.' }
    $signature = Get-AuthenticodeSignature -LiteralPath $installer
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation') { throw 'Python installer signature verification failed; not executed.' }
    $arguments = @('/quiet','InstallAllUsers=1',('TargetDir="'+$installDir+'"'),'PrependPath=0','Include_launcher=0','Include_test=0','Include_doc=0','Include_pip=1','AssociateFiles=0','Shortcuts=0')
    $process = Start-Process -FilePath $installer -ArgumentList $arguments -PassThru -Wait -WindowStyle Hidden
    if ($process.ExitCode -notin @(0,3010)) { throw 'Python installation did not complete successfully.' }
    $PythonPath = Join-Path $installDir 'python.exe'
    if (-not (Test-Python $PythonPath)) { throw 'Installed Python did not pass the runtime check.' }
}

# This release accepts only the three previously verified official PyPI wheels.
# The supplied whole-ZIP hash must come from the independent deployment record.
# Validate the complete allowlist and every digest before extracting anything.
$verifyOffline = @'
import hashlib,json,re,stat,sys,zipfile
from pathlib import Path
from urllib.parse import urlsplit
archive,expected,dest,mode=sys.argv[1:]
target=Path(dest)
def fail(message): raise SystemExit(message)
if hashlib.sha256(Path(archive).read_bytes()).hexdigest()!=expected.lower(): fail('Offline ZIP hash changed.')
if target.exists(): fail('Offline target already exists; no overwrite.')
for p in (target,*target.parents):
    if p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()): fail('Linked offline target path.')
pins={
 'et_xmlfile-2.0.0-py3-none-any.whl':('et_xmlfile','2.0.0',18059,'7a91720bc756843502c3b7504c77b8fe44217c85c537d85037f0f536151b2caa'),
 'openpyxl-3.1.5-py2.py3-none-any.whl':('openpyxl','3.1.5',250910,'5282c12b107bffeef825f4617dc029afaf41d0ea60823bbb665ef3079dc79de2'),
 'pypdfium2-5.13.0-py3-none-win_amd64.whl':('pypdfium2','5.13.0',3885553,'47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb'),
}
allowed={'README.md','requirements-offline.txt','source-manifest.json','SHA256SUMS.txt'}|{'wheels/'+n for n in pins}
with zipfile.ZipFile(archive) as z:
    infos=z.infolist()
    if len(infos)!=len(allowed) or sum(i.file_size for i in infos)>64*1024*1024: fail('Offline archive size/count limit.')
    names=set()
    for i in infos:
        if i.filename not in allowed or i.filename in names or i.is_dir(): fail('Unexpected/duplicate offline archive path.')
        if stat.S_ISLNK(i.external_attr>>16) or i.flag_bits&1 or i.file_size>16*1024*1024: fail('Invalid offline archive entry.')
        names.add(i.filename)
    if names!=allowed: fail('Offline archive file set mismatch.')
    sums={}
    for line in z.read('SHA256SUMS.txt').decode('utf-8').splitlines():
        match=re.fullmatch(r'([0-9a-f]{64})  (.+)',line)
        if not match or match[2] in sums: fail('Invalid offline checksum manifest.')
        sums[match[2]]=match[1]
    if set(sums)!=allowed-{'SHA256SUMS.txt'}: fail('Offline checksum file set mismatch.')
    for name,digest in sums.items():
        if hashlib.sha256(z.read(name)).hexdigest()!=digest: fail('Offline content digest mismatch.')
    manifest=json.loads(z.read('source-manifest.json'))
    if manifest.get('schema')!=1 or manifest.get('index_url')!='https://pypi.org/simple': fail('Unexpected offline source index.')
    if manifest.get('target')!={'platform':'win_amd64','python_version':'313','implementation':'cp','abi':'cp313'}: fail('Unexpected offline wheel target.')
    if set(manifest.get('requested_requirements',[]))!={'openpyxl==3.1.5','pypdfium2==5.13.0'}: fail('Unexpected offline requested dependencies.')
    rows=manifest.get('files')
    if not isinstance(rows,list) or len(rows)!=len(pins): fail('Offline wheel manifest mismatch.')
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or row.get('filename') not in pins or row['filename'] in seen: fail('Unexpected/duplicate offline wheel.')
        name=row['filename'];seen.add(name);package,version,size,digest=pins[name]
        if (row.get('package'),row.get('version'),row.get('bytes'),row.get('sha256'))!=(package,version,size,digest) or row.get('yanked') is not False: fail('Offline wheel pin mismatch.')
        url=urlsplit(row.get('source_url',''))
        if url.scheme!='https' or url.netloc!='files.pythonhosted.org' or not url.path.endswith('/'+name) or url.query or url.fragment: fail('Unexpected offline wheel source.')
        if row.get('metadata_url')!='https://pypi.org/pypi/'+package+'/'+version+'/json': fail('Unexpected offline metadata source.')
        data=z.read('wheels/'+name)
        if len(data)!=size or hashlib.sha256(data).hexdigest()!=digest: fail('Unreviewed wheel bytes.')
    lines=z.read('requirements-offline.txt').decode('utf-8').splitlines()
    wanted={package+'=='+version+' --hash=sha256:'+digest for package,version,size,digest in pins.values()}
    if len(lines)!=len(wanted) or set(lines)!=wanted: fail('Offline requirements must match reviewed hashes without extra options.')
    if z.testzip() is not None: fail('Offline archive CRC failed.')
    if mode=='extract':
        target.mkdir(parents=True,exist_ok=False)
        for name in sorted(allowed):
            out=target.joinpath(*name.split('/'))
            out.parent.mkdir(parents=True,exist_ok=True)
            with out.open('xb') as f:f.write(z.read(name))
    print(json.dumps({'ok':True,'offline_files':len(allowed),'wheels':len(pins),'mode':mode}))
'@
if ($offlinePath) {
    $verifyOffline | & $PythonPath -I -S - $offlinePath $OfflineDependenciesSha256 $offlineDir 'check'
    if ($LASTEXITCODE -ne 0) { throw 'Offline dependency validation failed; nothing extracted.' }
}

# This verifier is embedded in this reviewed script; no code from the ZIP is run
# before every archive path, manifest assertion and file digest is checked.
$verifySource = @'
import hashlib,json,os,re,stat,sys,zipfile
from pathlib import Path,PurePosixPath
archive,expected,dest,mode=sys.argv[1:]
target=Path(dest)
def fail(message): raise SystemExit(message)
if hashlib.sha256(Path(archive).read_bytes()).hexdigest()!=expected.lower(): fail('Source hash changed.')
if target.exists(): fail('Target already exists; no overwrite.')
for p in (target,*target.parents):
    if p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()): fail('Linked target path.')
blocked={'data','protected','.git','.venv','node_modules','__pycache__','runtime','logs','credentials','backups'}
suffixes={'.py','.js','.css','.html','.svg','.glb','.png','.json','.txt','.md','.cmd','.ps1','.csv','.jpg','.webp'}
with zipfile.ZipFile(archive) as z:
    infos=z.infolist()
    if not 1<=len(infos)<=2000 or sum(i.file_size for i in infos)>512*1024*1024: fail('Archive size/count limit.')
    names=set(); regular={}
    for i in infos:
        n=i.filename.rstrip('/') if i.is_dir() else i.filename
        if not n or any(c in n for c in '\\:<>"|?*') or any(ord(c)<32 or ord(c)==127 for c in n): fail('Invalid archive path.')
        p=PurePosixPath(n)
        if p.is_absolute() or any(s in ('','.','..') or s.endswith((' ','.')) for s in n.split('/')): fail('Archive path traversal.')
        if any(s.lower() in blocked or s.lower().startswith('.env') or re.match(r'(?i)^(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)',s) or re.fullmatch(r'(?i)credentials.*\.json|config\.local\.js|project\.private\.config\.json',s) for s in p.parts): fail('Forbidden private/runtime path.')
        if stat.S_ISLNK(i.external_attr>>16) or i.flag_bits&1: fail('Links/encrypted entries are not supported.')
        if n.casefold() in names: fail('Case-insensitive duplicate entry.')
        names.add(n.casefold())
        if not i.is_dir():
            if p.suffix.lower() not in suffixes or i.file_size>128*1024*1024: fail('Forbidden file type/size.')
            regular[n]=i
    manifests=[n for n in regular if n.endswith('/release-manifest.json') and n.count('/')==1]
    if len(manifests)!=1: fail('Exactly one rooted release-manifest.json is required.')
    mname=manifests[0]; prefix=mname.rsplit('/',1)[0]+'/'
    manifest=json.loads(z.read(mname))
    if manifest.get('contains_customer_data') is not False or manifest.get('contains_credentials') is not False: fail('Release is not declared data/credential free.')
    files=manifest.get('files')
    if not isinstance(files,dict): fail('Manifest files missing.')
    actual={n[len(prefix):] for n in regular if n.startswith(prefix) and n!=mname}
    if any(not n.startswith(prefix) for n in regular) or set(files)!=actual: fail('Manifest/archive file set mismatch.')
    required={'server.py','requirements.txt','secret_store.py','office_mobile.py','deploy/windows/prepare_instance.py','deploy/windows/run_instance.py'}
    if not required<=actual: fail('Source ZIP is missing required server/deployment modules.')
    for n,digest in files.items():
        if not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest) or hashlib.sha256(z.read(prefix+n)).hexdigest()!=digest: fail('Manifest checksum mismatch.')
    if z.testzip() is not None: fail('Archive CRC failed.')
    if mode=='extract':
        target.mkdir(parents=True,exist_ok=False)
        for n in sorted(actual|{'release-manifest.json'}):
            out=target.joinpath(*PurePosixPath(n).parts)
            if not out.resolve().is_relative_to(target.resolve()): fail('Extraction escaped target.')
            out.parent.mkdir(parents=True,exist_ok=True)
            with out.open('xb') as f:f.write(z.read(prefix+n))
    print(json.dumps({'ok':True,'files':len(actual)+1,'version':manifest.get('version'),'mode':mode}))
'@
$verifyMode = if ($CheckOnly) { 'check' } else { 'extract' }
$verifySource | & $PythonPath -I -S - $zipPath $SourceSha256 $appDir $verifyMode
if ($LASTEXITCODE -ne 0) { throw 'Source ZIP validation/extraction failed; application code not executed.' }
if ($CheckOnly) { Write-Output 'Read-only package/runtime checks passed. No installation, data, listener or firewall changes.'; return }

& $PythonPath -m venv $venvDir
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
$venvPython = Join-Path $venvDir 'Scripts\python.exe'
# Ignore machine/user pip settings. Offline mode cannot contact an index or
# accept a source distribution, a dependency without a hash, or extra packages.
if ($offlinePath) {
    $verifyOffline | & $PythonPath -I -S - $offlinePath $OfflineDependenciesSha256 $offlineDir 'extract'
    if ($LASTEXITCODE -ne 0) { throw 'Offline dependency extraction failed; services remain stopped.' }
    & $venvPython -m pip --isolated --disable-pip-version-check install --no-index --only-binary=:all: --no-cache-dir --find-links (Join-Path $offlineDir 'wheels') --require-hashes -r (Join-Path $offlineDir 'requirements-offline.txt')
} else {
    & $venvPython -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -r (Join-Path $appDir 'requirements.txt')
}
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed; services remain stopped.' }
& $venvPython (Join-Path $appDir 'deploy\windows\prepare_instance.py') prepare --instance-root $instanceDir --domain api.xianxiao.wang --port 8878
if ($LASTEXITCODE -ne 0) { throw 'Clean instance preparation failed; services remain stopped.' }
& $venvPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency preflight failed.' }
Write-Output 'READY_FOR_LOCAL_SETUP: app=C:\AI-Office\app; instance=C:\AI-Office\instances\junyu; backend=127.0.0.1:8878.'
Write-Output 'No administrator/password/AppSecret/model key, service, DNS, firewall rule or public listener was created.'
Write-Output 'Next: select the dedicated Windows service user and ACLs, then run run_instance.py --setup locally as that user. Never configure DPAPI secrets under the Tencent SYSTEM automation identity.'
