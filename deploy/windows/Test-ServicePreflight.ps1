# Private child entrypoint for Register-InstanceTasks.ps1; read-only checks.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$ExpectedSid,
    [Parameter(Mandatory=$true)][string]$Config,
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$Caddy,
    [Parameter(Mandatory=$true)][string]$SourceDeploymentDir,
    [switch]$ManualTls
)
$ErrorActionPreference = 'Stop'
try {
    . (Join-Path $PSScriptRoot 'ServiceSetup.Common.ps1')
    Assert-CurrentServiceIdentity $ExpectedSid
    foreach ($path in @($Config, $Python, $Caddy, $SourceDeploymentDir)) { $null = Assert-SafeDeploymentPath $path }
    foreach ($name in @('PYTHONHOME','PYTHONPATH')) { Remove-Item -LiteralPath ("Env:\" + $name) -ErrorAction SilentlyContinue }
    $env:PYTHONDONTWRITEBYTECODE = '1'
    & $Python -B (Join-Path $SourceDeploymentDir 'prepare_instance.py') check --config $Config
    if ($LASTEXITCODE -ne 0) { throw 'Metadata check failed.' }
    & $Python -B (Join-Path $SourceDeploymentDir 'run_instance.py') --config $Config --check
    if ($LASTEXITCODE -ne 0) { throw 'Service-user DPAPI check failed.' }
    $cfg = Get-Content -LiteralPath $Config -Raw | ConvertFrom-Json
    $caddyfile = Join-Path $cfg.instance_root 'Caddyfile'
    if ($ManualTls) {
        $manualHelper = Join-Path $PSScriptRoot 'stage_manual_tls.py'
        $null = Assert-SafeDeploymentPath $manualHelper
        & $Python -B $manualHelper check --config $Config --source-deployment-dir $SourceDeploymentDir
        if ($LASTEXITCODE -ne 0) { throw 'Restricted manual-TLS candidate/keypair check failed.' }
        $caddyfile = Join-Path $cfg.instance_root 'Caddyfile.manual-tls'
    }
    $null = Assert-SafeDeploymentPath $caddyfile
    & $Caddy validate --config $caddyfile --adapter caddyfile
    if ($LASTEXITCODE -ne 0) { throw 'Service-user Caddy check failed.' }
    exit 0
} catch {
    # Never echo a native exception or credential-bearing diagnostic here.
    Write-Error 'SERVICE_PREFLIGHT_FAILED: review identity/profile/metadata/DPAPI/Caddy locally as the dedicated user.' -ErrorAction Continue
    exit 1
}
