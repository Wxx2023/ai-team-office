# Run explicitly on the selected deployment host after local setup and preflight.
# This script does not open ports or modify DNS. It does not start tasks.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Config,
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$Caddy,
    [Parameter(Mandatory=$true)][ValidatePattern('^[A-Za-z0-9_-]{3,40}$')][string]$InstanceName,
    [string]$SourceDeploymentDir = 'C:\AI-Office\app\deploy\windows',
    [switch]$ManualTls
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ServiceSetup.Common.ps1')
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'AtStartup task registration requires an elevated administrator. DPAPI will be checked in a separate dedicated-user process.'
}
$serviceUser = Assert-LocalServiceUser
$deployDir = (Resolve-Path -LiteralPath $SourceDeploymentDir).Path
foreach ($name in @('prepare_instance.py', 'run_instance.py')) {
    if (-not (Test-Path -LiteralPath (Join-Path $deployDir $name) -PathType Leaf)) { throw 'Deployment source module is missing.' }
}
$cfgPath = (Resolve-Path -LiteralPath $Config).Path
$pythonPath = (Resolve-Path -LiteralPath $Python).Path
$caddyPath = (Resolve-Path -LiteralPath $Caddy).Path
foreach ($item in @($cfgPath,$pythonPath,$caddyPath,$deployDir)) {
    if ($item.Contains('"') -or $item.Contains("`n") -or $item.Contains("`r")) { throw 'Unsupported path characters' }
    $null = Assert-SafeDeploymentPath $item
}
# Resolve credentials to the selected local account before using Windows to
# start the child. The child then checks its actual token SID and loaded profile.
function Assert-TaskCredentialIdentity {
    param([string]$CredentialName, [string]$ExpectedSid)
    try {
        $account = New-Object Security.Principal.NTAccount($CredentialName)
        $credentialSid = $account.Translate([Security.Principal.SecurityIdentifier]).Value
    } catch { throw 'Cannot resolve the scheduled-task credential identity.' }
    if ($credentialSid -ne $ExpectedSid) {
        throw 'Scheduled-task credentials must be the selected AIOfficeSvc local account.'
    }
}

function Register-VerifiedTaskPair {
    param([object[]]$Definitions, $Trigger, $Settings, [pscredential]$Credential, [string]$ExpectedSid)
    $created = New-Object 'System.Collections.Generic.List[string]'
    $tag = 'AI Office reviewed deployment ' + [guid]::NewGuid().ToString('N')
    $password = $Credential.GetNetworkCredential().Password
    try {
        foreach ($definition in $Definitions) {
            # No -Force: a task created concurrently must not be overwritten.
            Register-ScheduledTask -TaskPath '\' -TaskName $definition.Name -Action $definition.Action -Trigger $Trigger -Settings $Settings -User $Credential.UserName -Password $password -RunLevel Limited -Description $tag -ErrorAction Stop | Out-Null
            $created.Add($definition.Name)
            $task = Get-ScheduledTask -TaskPath '\' -TaskName $definition.Name -ErrorAction Stop
            $taskUser = $task.Principal.UserId
            if ($taskUser -match '^S-1-') { $taskSid = $taskUser } else {
                $taskSid = (New-Object Security.Principal.NTAccount($taskUser)).Translate([Security.Principal.SecurityIdentifier]).Value
            }
            $actions = @($task.Actions)
            if ($taskSid -ne $ExpectedSid -or $task.Principal.LogonType -ne 'Password' -or
                $task.Principal.RunLevel -ne 'Limited' -or $task.Description -ne $tag -or
                $actions.Count -ne 1 -or $actions[0].Execute -ne $definition.Action.Execute -or
                $actions[0].Arguments -cne $definition.Action.Arguments -or
                $actions[0].WorkingDirectory -ne $definition.Action.WorkingDirectory) {
                throw 'Registered task principal or action verification failed.'
            }
        }
    } catch {
        $manual = New-Object 'System.Collections.Generic.List[string]'
        # Remove only successful creations by this invocation, guarded by the
        # unique description. Never delete an earlier or concurrently replaced task.
        foreach ($name in $created) {
            try {
                $task = Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction Stop
                if ($task.Description -ne $tag) { throw 'Task changed after registration.' }
                Unregister-ScheduledTask -TaskPath '\' -TaskName $name -Confirm:$false -ErrorAction Stop
            } catch { $manual.Add($name) }
        }
        if ($manual.Count) {
            throw ('Task registration failed. Manual review required before reboot for tasks: ' + ($manual -join ', ') + '. No earlier or changed task was deleted.')
        }
        throw 'Task registration failed; this invocation rolled back its successfully created tasks. No earlier task was deleted. Inspect Task Scheduler before retrying.'
    } finally { $password = $null }
}
$credential = Get-Credential -UserName ($env:COMPUTERNAME + '\AIOfficeSvc') -Message 'Use the dedicated AIOfficeSvc Windows user that configured this instance and its DPAPI secrets.'
if (-not $credential) { throw 'A dedicated service identity is required' }
Assert-TaskCredentialIdentity -CredentialName $credential.UserName -ExpectedSid $serviceUser.SID.Value
$cfg = Get-Content -LiteralPath $cfgPath -Raw | ConvertFrom-Json
$caddyfile = Join-Path $cfg.instance_root 'Caddyfile'
if ($ManualTls) {
    $caddyfile = Join-Path $cfg.instance_root 'Caddyfile.manual-tls'
    $null = Assert-SafeDeploymentPath (Join-Path $PSScriptRoot 'stage_manual_tls.py')
}
$null = Assert-SafeDeploymentPath $cfg.instance_root
$backendName = "AI-Office-$InstanceName-Backend"
$proxyName = "AI-Office-$InstanceName-HTTPS"
foreach ($name in @($backendName,$proxyName)) {
    if (Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction SilentlyContinue) { throw "Task already exists: $name" }
}
$childScript = Join-Path $PSScriptRoot 'Test-ServicePreflight.ps1'
$null = Assert-SafeDeploymentPath $childScript
$shell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
# No password or AppSecret occurs in this argument list. Windows performs the
# credentialed logon, loads its profile, and gives us a verified process exit.
$childArguments = '-NoLogo -NoProfile -NonInteractive -File "' + $childScript +
    '" -ExpectedSid "' + $serviceUser.SID.Value + '" -Config "' + $cfgPath +
    '" -Python "' + $pythonPath + '" -Caddy "' + $caddyPath +
    '" -SourceDeploymentDir "' + $deployDir + '"'
if ($ManualTls) { $childArguments += ' -ManualTls' }
$checked = Start-Process -FilePath $shell -ArgumentList $childArguments -Credential $credential -LoadUserProfile -WorkingDirectory $cfg.instance_root -WindowStyle Hidden -Wait -PassThru
if ($checked.ExitCode -ne 0) { throw 'Dedicated-user preflight failed. No task was registered; review profile, metadata and DPAPI as AIOfficeSvc.' }
Assert-TaskCredentialIdentity -CredentialName $credential.UserName -ExpectedSid $serviceUser.SID.Value
$currentServiceUser = Assert-LocalServiceUser
if ($currentServiceUser.SID.Value -ne $serviceUser.SID.Value) { throw 'The service account changed during preflight.' }
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$backendAction = New-ScheduledTaskAction -Execute $pythonPath -Argument ('"' + (Join-Path $deployDir 'run_instance.py') + '" --config "' + $cfgPath + '"') -WorkingDirectory $cfg.instance_root
$proxyAction = New-ScheduledTaskAction -Execute $caddyPath -Argument ('run --config "' + $caddyfile + '" --adapter caddyfile') -WorkingDirectory $cfg.instance_root
# Windows Task Scheduler stores the task credentials. This future production
# operation requires the user's explicit approval, even though tasks stay stopped.
try {
    Register-VerifiedTaskPair -Definitions @(@{Name=$backendName; Action=$backendAction}, @{Name=$proxyName; Action=$proxyAction}) -Trigger $trigger -Settings $settings -Credential $credential -ExpectedSid $serviceUser.SID.Value
} finally { $credential = $null }
Write-Output "Registered and verified $backendName and $proxyName. Not started now; BOTH WILL START AT THE NEXT REBOOT. Register only after public deployment prerequisites and stored-credential approval are complete."
