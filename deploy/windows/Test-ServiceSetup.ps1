# Local boundary tests: no real account creation, deployment ACL writes, secrets,
# task registration, listener, credential prompt or network request.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ServiceSetup.Common.ps1')
$script:passed = 0
function Assert-True($Value, [string]$Message) { if (-not $Value) { throw $Message } }
function Assert-Throws([scriptblock]$Action) {
    $thrown = $false
    try { & $Action | Out-Null } catch { $thrown = $true }
    Assert-True $thrown 'Expected a fail-closed rejection.'
}
function Test-Case([string]$Name, [scriptblock]$Action) {
    & $Action
    $script:passed++
    Write-Output "PASS $Name"
}
$sid = 'S-1-5-21-111-222-333-444'
Test-Case 'all deployment scripts parse in this PowerShell engine' {
    foreach ($file in @(Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.ps1')) {
        $tokens = $null; $errors = $null
        $null = [Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors)
        Assert-True ($errors.Count -eq 0) ("Parser error in " + $file.Name + ': ' + ($errors | Out-String))
    }
}
Test-Case 'outside roots and prefix collisions rejected before filesystem access' {
    foreach ($path in @('C:\Users\Administrator', 'C:\AI-Office-other\app', 'D:\AI-Office', '\\host\share\AI-Office', 'app')) {
        Assert-Throws { Assert-SafeDeploymentPath $path }
    }
}
Test-Case 'traversal alternate streams wildcards and ambiguous names rejected' {
    foreach ($path in @('C:\AI-Office\..\Users', 'C:\AI-Office\.\app', 'C:\AI-Office\app:stream',
        'C:\AI-Office\app\*', 'C:\AI-Office\app ', 'C:\AI-Office\app.', "C:\AI-Office\app`nfile")) {
        Assert-Throws { Assert-SafeDeploymentPath $path }
    }
}
Test-Case 'junction in any ancestor is rejected' {
    function Get-Item { param($LiteralPath, [switch]$Force, $ErrorAction)
        [pscustomobject]@{ Attributes = if ($LiteralPath -eq 'C:\AI-Office') { [IO.FileAttributes]::ReparsePoint } else { [IO.FileAttributes]::Directory } }
    }
    Assert-Throws { Assert-SafeDeploymentPath 'C:\AI-Office\app\server.py' }
}
Test-Case 'missing targets fail closed' {
    function Get-Item { param($LiteralPath, [switch]$Force, $ErrorAction) throw 'Missing fixture path' }
    Assert-Throws { Assert-SafeDeploymentPath 'C:\AI-Office\missing' }
}
Test-Case 'existing enabled nonadmin local account accepted' {
    function Get-LocalUser { param($Name, $ErrorAction) [pscustomobject]@{ Enabled=$true; SID=[pscustomobject]@{Value=$sid} } }
    function Get-LocalGroupMember { param($SID, $ErrorAction) @() }
    Assert-True ((Assert-LocalServiceUser).SID.Value -eq $sid) 'Wrong account SID.'
}
Test-Case 'disabled missing and administrator accounts rejected' {
    & {
        function Get-LocalUser { param($Name, $ErrorAction) [pscustomobject]@{ Enabled=$false; SID=[pscustomobject]@{Value=$sid} } }
        Assert-Throws { Assert-LocalServiceUser }
    }
    & {
        function Get-LocalUser { param($Name, $ErrorAction) throw 'No such local account' }
        Assert-Throws { Assert-LocalServiceUser }
    }
    & {
        function Get-LocalUser { param($Name, $ErrorAction) [pscustomobject]@{ Enabled=$true; SID=[pscustomobject]@{Value=$sid} } }
        function Get-LocalGroupMember { param($SID, $ErrorAction) [pscustomobject]@{ SID=[pscustomobject]@{Value='S-1-5-21-111-222-333-444'} } }
        Assert-Throws { Assert-LocalServiceUser }
    }
}
Test-Case 'source ACL grants no write delete ownership or ACL-change rights' {
    $acl = New-DeploymentAcl -ServiceSid $sid -Rights ReadAndExecute
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    Assert-True ($rules.Count -eq 3) 'Unexpected principals in ACL.'
    $rule = @($rules | Where-Object { $_.IdentityReference.Value -eq $sid })[0]
    $forbidden = [Security.AccessControl.FileSystemRights]'Write, Delete, DeleteSubdirectoriesAndFiles, ChangePermissions, TakeOwnership'
    Assert-True (([int]$rule.FileSystemRights -band [int]$forbidden) -eq 0) 'Source permission is writable.'
    Assert-True $acl.AreAccessRulesProtected 'Inherited broad permissions retained.'
}
Test-Case 'instance Modify does not grant ownership or ACL changes' {
    $acl = New-DeploymentAcl -ServiceSid $sid -Rights Modify
    $rule = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | Where-Object { $_.IdentityReference.Value -eq $sid })[0]
    $forbidden = [Security.AccessControl.FileSystemRights]'ChangePermissions, TakeOwnership'
    Assert-True (([int]$rule.FileSystemRights -band [int]$forbidden) -eq 0) 'Instance permission exceeds Modify.'
    Assert-True (([int]$rule.FileSystemRights -band [int][Security.AccessControl.FileSystemRights]::Write) -ne 0) 'Instance is not writable.'
}
Test-Case 'parents grant traversal and attributes without listing or inheritance' {
    $acl = New-DeploymentAcl -ServiceSid $sid -Rights 'Traverse, ReadAttributes' -ServiceInherits $false
    $rule = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | Where-Object { $_.IdentityReference.Value -eq $sid })[0]
    Assert-True ($rule.InheritanceFlags -eq 'None') 'Service can inherit parent permissions.'
    Assert-True (([int]$rule.FileSystemRights -band [int][Security.AccessControl.FileSystemRights]::ListDirectory) -eq 0) 'Service can list parent.'
    Assert-True (([int]$rule.FileSystemRights -band [int][Security.AccessControl.FileSystemRights]::ReadAttributes) -ne 0) 'Metadata path checks would fail.'
}
Test-Case 'SYSTEM and Administrators keep FullControl and admin ownership' {
    $acl = New-DeploymentAcl -ServiceSid $sid -Rights Modify
    foreach ($wellKnown in @('S-1-5-18','S-1-5-32-544')) {
        $rule = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | Where-Object { $_.IdentityReference.Value -eq $wellKnown })[0]
        Assert-True ($rule.FileSystemRights -eq [Security.AccessControl.FileSystemRights]::FullControl) 'Admin/System access lost.'
    }
    Assert-True ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -eq 'S-1-5-32-544') 'Owner not Administrators.'
}
Test-Case 'ACL comparison is idempotent and detects excessive grants' {
    $first = New-DeploymentAcl -ServiceSid $sid -Rights ReadAndExecute
    $second = New-DeploymentAcl -ServiceSid $sid -Rights ReadAndExecute
    Assert-True (Test-DeploymentAcl $first $second) 'Identical ACLs differ.'
    $second.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule('Everyone','Read','Allow')))
    Assert-True (-not (Test-DeploymentAcl $first $second)) 'Excessive ACE was missed.'
}
Test-Case 'hardlinked file rejected without following or modifying it' {
    $fixture = Join-Path ([IO.Path]::GetTempPath()) ('ai-office-link-test-' + [guid]::NewGuid().ToString('N'))
    $null = New-Item -ItemType Directory -Path $fixture
    $original = Join-Path $fixture 'original.txt'
    $link = Join-Path $fixture 'link.txt'
    try {
        [IO.File]::WriteAllText($original, 'synthetic boundary fixture')
        Assert-SingleFileLink $original
        $null = New-Item -ItemType HardLink -Path $link -Target $original
        Assert-Throws { Assert-SingleFileLink $original }
        Assert-True ([IO.File]::ReadAllText($link) -eq 'synthetic boundary fixture') 'Fixture changed.'
    } finally {
        if (Test-Path -LiteralPath $link) { Remove-Item -LiteralPath $link }
        if (Test-Path -LiteralPath $original) { Remove-Item -LiteralPath $original }
        Remove-Item -LiteralPath $fixture
    }
}
Test-Case 'child rejects an unexpected actual Windows SID before profile checks' {
    Assert-Throws { Assert-CurrentServiceIdentity 'S-1-5-21-111-222-333-444' }
}
Test-Case 'task credentials resolve to the expected SID and reject a different SID' {
    $tokens = $null; $errors = $null
    $tree = [Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot 'Register-InstanceTasks.ps1'), [ref]$tokens, [ref]$errors)
    $node = $tree.Find({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Assert-TaskCredentialIdentity' }, $true)
    . ([scriptblock]::Create($node.Extent.Text))
    $current = [Security.Principal.WindowsIdentity]::GetCurrent()
    Assert-TaskCredentialIdentity -CredentialName $current.Name -ExpectedSid $current.User.Value
    Assert-Throws { Assert-TaskCredentialIdentity -CredentialName $current.Name -ExpectedSid 'S-1-5-21-111-222-333-444' }
    Assert-Throws { Assert-TaskCredentialIdentity -CredentialName 'AI_OFFICE_NO_SUCH_DOMAIN\missing_user' -ExpectedSid $current.User.Value }
}
Test-Case 'registration checks credentialed child before tasks and leaves tasks stopped' {
    $text = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Register-InstanceTasks.ps1') -Raw
    Assert-True ($text.IndexOf('if ($checked.ExitCode -ne 0)') -lt $text.IndexOf('Register-VerifiedTaskPair -Definitions')) 'Task registration precedes child success.'
    Assert-True ($text.Contains('-Credential $credential -LoadUserProfile')) 'Child logon/profile loading missing.'
    Assert-True ($text.Contains('-RunLevel Limited')) 'Task is not Limited.'
    $tokens = $null; $errors = $null
    $tree = [Management.Automation.Language.Parser]::ParseInput($text,[ref]$tokens,[ref]$errors)
    $starts = @($tree.FindAll({ param($n) $n -is [Management.Automation.Language.CommandAst] -and $n.GetCommandName() -eq 'Start-ScheduledTask' }, $true))
    Assert-True ($starts.Count -eq 0) 'Registration starts a task.'
}
Test-Case 'manual TLS is explicit and forwards the fixed candidate to child and task' {
    foreach ($name in @('Register-InstanceTasks.ps1','Test-ServicePreflight.ps1')) {
        $tokens = $null; $errors = $null
        $tree = [Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot $name), [ref]$tokens, [ref]$errors)
        $parameter = @($tree.ParamBlock.Parameters | Where-Object { $_.Name.VariablePath.UserPath -eq 'ManualTls' })
        Assert-True ($parameter.Count -eq 1 -and $parameter[0].StaticType -eq [switch] -and $null -eq $parameter[0].DefaultValue) 'Manual TLS changed the default mode.'
        $text = $tree.Extent.Text
        Assert-True ($text.Contains('$caddyfile = Join-Path $cfg.instance_root ''Caddyfile''')) 'Automatic default configuration changed.'
        Assert-True ($text.Contains('Caddyfile.manual-tls')) 'Fixed manual candidate missing.'
    }
    $parentText = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Register-InstanceTasks.ps1') -Raw
    Assert-True ($parentText.Contains('if ($ManualTls) { $childArguments += '' -ManualTls'' }')) 'Explicit manual mode is not forwarded to child.'
    $childText = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Test-ServicePreflight.ps1') -Raw
    Assert-True ($childText.Contains('$manualHelper check --config $Config --source-deployment-dir $SourceDeploymentDir')) 'Child does not verify manual candidate against original source.'
    Assert-True ($childText.IndexOf('$manualHelper check --config') -lt $childText.IndexOf('& $Caddy validate')) 'Caddy is provisioned before manual candidate checks.'
}
function Invoke-FakeRegistrationCase([string]$Mode) {
    $tokens = $null; $errors = $null
    $tree = [Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot 'Register-InstanceTasks.ps1'), [ref]$tokens, [ref]$errors)
    $node = $tree.Find({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Register-VerifiedTaskPair' }, $true)
    . ([scriptblock]::Create($node.Extent.Text))
    $script:fakeTasks = @{}
    $script:fakeDeleted = @()
    $script:fakeMode = $Mode
    $actualIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $script:fakeSid = $actualIdentity.User.Value
    $empty = New-Object Security.SecureString
    $credential = New-Object Management.Automation.PSCredential($actualIdentity.Name, $empty)
    $action = [pscustomobject]@{Execute='C:\AI-Office\fixture.exe'; Arguments='run --config "C:\AI-Office\instances\junyu\Caddyfile.manual-tls" --adapter caddyfile'; WorkingDirectory='C:\AI-Office\instances\junyu'}
    $definitions = @(@{Name='fixture-backend'; Action=$action}, @{Name='fixture-https'; Action=$action})
    if ($Mode -eq 'existing') { $script:fakeTasks['fixture-backend'] = [pscustomobject]@{ Description='pre-existing task' } }
    function Register-ScheduledTask {
        param($TaskPath,$TaskName,$Action,$Trigger,$Settings,$User,$Password,$RunLevel,$Description,$ErrorAction)
        if ($script:fakeTasks.ContainsKey($TaskName)) { throw 'Already exists' }
        if ($script:fakeMode -eq 'second-fails' -and $TaskName -eq 'fixture-https') { throw 'Synthetic second registration failure' }
        $logon = if ($script:fakeMode -eq 'wrong-logon') { 'S4U' } else { 'Password' }
        $storedAction = if ($script:fakeMode -eq 'wrong-action') { [pscustomobject]@{Execute=$Action.Execute; Arguments='run --config "C:\AI-Office\unreviewed"'; WorkingDirectory=$Action.WorkingDirectory} } else { $Action }
        $script:fakeTasks[$TaskName] = [pscustomobject]@{Description=$Description; Principal=[pscustomobject]@{UserId=$script:fakeSid; LogonType=$logon; RunLevel=$RunLevel}; Actions=@($storedAction)}
        $script:fakeTasks[$TaskName]
    }
    function Get-ScheduledTask { param($TaskPath,$TaskName,$ErrorAction) $script:fakeTasks[$TaskName] }
    function Unregister-ScheduledTask {
        param($TaskPath,$TaskName,$Confirm,$ErrorAction)
        $script:fakeDeleted += $TaskName
        $script:fakeTasks.Remove($TaskName)
    }
    $failed = $false
    try { Register-VerifiedTaskPair -Definitions $definitions -Trigger @{} -Settings @{} -Credential $credential -ExpectedSid $script:fakeSid } catch { $failed=$true }
    if ($Mode -eq 'success') {
        Assert-True (-not $failed -and $script:fakeTasks.Count -eq 2 -and $script:fakeDeleted.Count -eq 0) 'Verified successful pair was not retained.'
    } elseif ($Mode -eq 'existing') {
        Assert-True ($failed -and $script:fakeTasks.Count -eq 1 -and $script:fakeDeleted.Count -eq 0) 'Pre-existing task was modified or deleted.'
        Assert-True ($script:fakeTasks['fixture-backend'].Description -eq 'pre-existing task') 'Existing task was overwritten.'
    } else {
        Assert-True ($failed -and $script:fakeTasks.Count -eq 0 -and $script:fakeDeleted.Count -eq 1) 'Own partial task was not rolled back.'
    }
}
Test-Case 'successful registration verifies Password Limited SID and actions' { Invoke-FakeRegistrationCase success }
Test-Case 'second registration failure rolls back only the new backend task' { Invoke-FakeRegistrationCase second-fails }
Test-Case 'incorrect stored logon principal is rejected and rolled back' { Invoke-FakeRegistrationCase wrong-logon }
Test-Case 'incorrect stored manual configuration action is rejected and rolled back' { Invoke-FakeRegistrationCase wrong-action }
Test-Case 'pre-existing task is never overwritten or deleted on failure' { Invoke-FakeRegistrationCase existing }
Test-Case 'launchers contain no policy bypass saved credentials or os.access ACL claim' {
    foreach ($name in @('Start-LocalSetup.ps1','Register-InstanceTasks.ps1','Test-ServicePreflight.ps1')) {
        $text = Get-Content -LiteralPath (Join-Path $PSScriptRoot $name) -Raw
        Assert-True ($text -notmatch '-ExecutionPolicy\s+Bypass|/savecred|/netonly|os\.access') 'Unexpected credential/policy shortcut.'
    }
}
Write-Output "SERVICE_SETUP_TESTS_PASSED: $script:passed"
