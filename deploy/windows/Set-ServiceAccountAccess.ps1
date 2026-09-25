# Run on the selected server as an elevated administrator, only after the user
# has created AIOfficeSvc. Default is a read-only plan; -Apply is explicit.
[CmdletBinding()]
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ServiceSetup.Common.ps1')
if (-not [Environment]::Is64BitProcess) { throw 'Use 64-bit Windows PowerShell.' }
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Use an elevated administrator console to inspect and apply these deployment ACLs.'
}
$user = Assert-LocalServiceUser
$baseDir = 'C:\AI-Office'
$instanceDir = 'C:\AI-Office\instances\junyu'
$venvConfig = 'C:\AI-Office\venv\pyvenv.cfg'
$null = Assert-SafeDeploymentPath $venvConfig
$runtimeMatches = @(Select-String -LiteralPath $venvConfig -Pattern '^home\s*=\s*(.+)$')
if ($runtimeMatches.Count -ne 1) { throw 'A single Python home is required in pyvenv.cfg.' }
$runtime = $runtimeMatches[0].Matches[0].Groups[1].Value.Trim()
if ($runtime -ne 'C:\AI-Office\Python31315') {
    throw 'The venv base runtime is not the approved C:\AI-Office\Python31315. Review it; do not grant access outside C:\AI-Office.'
}
$scopes = @(
    @{ Path = 'C:\AI-Office\app'; Rights = 'ReadAndExecute' },
    @{ Path = 'C:\AI-Office\venv'; Rights = 'ReadAndExecute' },
    @{ Path = $runtime; Rights = 'ReadAndExecute' },
    @{ Path = 'C:\AI-Office\tools'; Rights = 'ReadAndExecute' },
    @{ Path = 'C:\AI-Office\ops'; Rights = 'ReadAndExecute' },
    @{ Path = $instanceDir; Rights = 'Modify' }
)
$items = New-Object 'System.Collections.Generic.List[object]'
foreach ($path in @($baseDir, 'C:\AI-Office\instances')) {
    $null = Assert-SafeDeploymentPath $path
    if (-not (Test-Path -LiteralPath $path -PathType Container)) { throw 'Required deployment directory is missing.' }
    $items.Add(@{ Item = Get-Item -LiteralPath $path -Force; Rights = 'Traverse, ReadAttributes'; Inherits = $false })
}
foreach ($scope in $scopes) {
    if (-not (Test-Path -LiteralPath $scope.Path -PathType Container)) { throw "Required deployment directory missing: $($scope.Path)" }
    foreach ($item in @(Get-CheckedDeploymentTree $scope.Path)) {
        $items.Add(@{ Item = $item; Rights = $scope.Rights; Inherits = $true })
    }
}
# Refuse a concurrent setup/production process before changing any directory.
$running = @(Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
    $_.ExecutablePath -and $_.ExecutablePath.StartsWith('C:\AI-Office\', [StringComparison]::OrdinalIgnoreCase)
})
if ($running.Count) { throw 'Stop C:\AI-Office application/runtime processes before the ACL step.' }
Write-Output "Account: $env:COMPUTERNAME\AIOfficeSvc ($($user.SID.Value)); non-administrator verified."
Write-Output 'Plan: Administrators/SYSTEM FullControl and Administrators ownership; protected DACLs.'
Write-Output 'C:\AI-Office and C:\AI-Office\instances: service Traverse/ReadAttributes only, without inheritance or directory listing.'
foreach ($scope in $scopes) { Write-Output ($scope.Path + ': service ' + $scope.Rights + ', including existing descendants.') }
Write-Output 'Base Administrators/SYSTEM inheritance may remove old inherited broad grants from other C:\AI-Office children. Their explicit entries are not rewritten.'
Write-Output "Validated $($items.Count) entries; no junctions, symlinks or hard-linked files in the explicit scopes."
if (-not $Apply) { Write-Output 'CHECK_ONLY: no ACLs, accounts, profile, firewall, DNS or tasks changed. Add -Apply only after reviewing this exact plan.'; return }

# Preflight has completed for every explicit target. Recheck immediately before
# each ACL write. An interruption can leave a partial hardening; rerun to finish.
$changed = 0
foreach ($entry in $items) {
    $path = $entry.Item.FullName
    $null = Assert-SafeDeploymentPath $path
    $currentItem = Get-Item -LiteralPath $path -Force
    if (-not $currentItem.PSIsContainer) { Assert-SingleFileLink $path }
    $desired = New-DeploymentAcl -ServiceSid $user.SID.Value -Rights $entry.Rights -Directory $currentItem.PSIsContainer -ServiceInherits $entry.Inherits
    $current = Get-Acl -LiteralPath $path
    if (-not (Test-DeploymentAcl -Actual $current -Expected $desired)) {
        Set-Acl -LiteralPath $path -AclObject $desired
        $changed++
    }
    $verified = Get-Acl -LiteralPath $path
    if (-not (Test-DeploymentAcl -Actual $verified -Expected $desired)) {
        throw "ACL verification failed: $path. Stop and review before setup."
    }
}
Write-Output "ACL_APPLIED: $changed entries changed and all $($items.Count) verified. No process or scheduled task was started."
