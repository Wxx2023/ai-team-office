# User-driven launcher. The Windows runas console owns the password prompt.
# Passwords are never accepted as arguments, saved, or handled by this script.
[CmdletBinding()]
param([switch]$InServiceSession)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ServiceSetup.Common.ps1')
$script = 'C:\AI-Office\ops\Start-LocalSetup.ps1'
$python = 'C:\AI-Office\venv\Scripts\python.exe'
$runner = 'C:\AI-Office\app\deploy\windows\run_instance.py'
$config = 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json'
foreach ($path in @($script, $python, $runner, $config)) { $null = Assert-SafeDeploymentPath $path }
if (-not $PSCommandPath.Equals($script, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Launch the reviewed deployed script from C:\AI-Office\ops.'
}
if (-not $InServiceSession) {
    $user = Assert-LocalServiceUser
    $service = Get-Service -Name seclogon -ErrorAction Stop
    if ($service.Status -ne 'Running') {
        throw 'Secondary Logon is not running. Ask the host administrator to review/start it locally; this launcher does not alter services or logon rights.'
    }
    $shell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $command = '"' + $shell + '" -NoLogo -NoProfile -NoExit -File "' + $script + '" -InServiceSession'
    Write-Output 'Enter the AIOfficeSvc Windows password only at the following Windows runas prompt.'
    Write-Output 'Keep the new setup console open. In your existing server browser use:'
    Write-Output '  http://127.0.0.1:8878/#company'
    Write-Output '  http://127.0.0.1:8878/mobile-access.html'
    & (Join-Path $env:SystemRoot 'System32\runas.exe') /profile "/user:$env:COMPUTERNAME\AIOfficeSvc" $command
    if ($LASTEXITCODE -ne 0) { throw 'Windows runas did not launch setup. Review the local Windows error; do not paste any password.' }
    return
}
$account = New-Object Security.Principal.NTAccount($env:COMPUTERNAME, 'AIOfficeSvc')
$expectedSid = $account.Translate([Security.Principal.SecurityIdentifier]).Value
Assert-CurrentServiceIdentity $expectedSid
$cfg = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json
if ($cfg.instance_root -ne 'C:\AI-Office\instances\junyu' -or $cfg.port -ne 8878 -or $cfg.domain -ne 'api.xianxiao.wang') {
    throw 'The fixed Junyu instance/port/domain does not match the reviewed launcher.'
}
# Import validation performs no application initialization or worker startup.
$env:PYTHONDONTWRITEBYTECODE = '1'
$probe = @'
import sys,tempfile
from pathlib import Path
sys.path.insert(0,r'C:\AI-Office\app\deploy\windows')
from prepare_instance import load_config
cfg=load_config(r'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json')
with open(r'C:\AI-Office\app\server.py','rb') as source:
    if not source.read(1): raise SystemExit('Application source is unexpectedly empty.')
with tempfile.TemporaryFile(dir=Path(cfg['instance_root'])/'data') as probe:
    probe.write(b'local-write-check')
    probe.flush()
print('Same-user runtime/configuration access check passed; no secrets accessed.')
'@
$probe | & $python -B -
if ($LASTEXITCODE -ne 0) { throw 'Service-user runtime/access preflight failed.' }
foreach ($name in @('company-documents', 'business-ledger')) {
    $directory = Join-Path 'C:\AI-Office\instances\junyu' $name
    if (-not (Test-Path -LiteralPath $directory)) {
        New-Item -ItemType Directory -Path $directory -ErrorAction Stop | Out-Null
    }
    $null = Assert-SafeDeploymentPath $directory
    if (-not (Test-Path -LiteralPath $directory -PathType Container)) { throw 'A company directory is not a directory.' }
}
Write-Output "SETUP_IDENTITY: $env:COMPUTERNAME\AIOfficeSvc ($expectedSid)"
Write-Output 'Use the existing server browser: http://127.0.0.1:8878/#company'
Write-Output 'Phone access: http://127.0.0.1:8878/mobile-access.html'
Write-Output 'This console runs the server. Press Ctrl+C here after local configuration.'
Set-Location -LiteralPath 'C:\AI-Office\instances\junyu'
& $python -B $runner --config $config --setup
if ($LASTEXITCODE -ne 0) { throw 'Setup stopped with an error. Review this local console.' }
