# Shared Windows PowerShell 5.1 helpers. Loading this file never changes ACLs.
Set-StrictMode -Version 2.0

function Assert-SafeDeploymentPath {
    param([Parameter(Mandatory=$true)][string]$Path)
    if ($Path -notmatch '^C:\\AI-Office(?:\\|$)' -or
        $Path -match '[\x00-\x1f"*?]' -or $Path.Substring(2).Contains(':') -or
        @($Path.Split('\') | Where-Object { $_ -eq '..' -or $_ -eq '.' -or $_ -match '[. ]$' }).Count) {
        throw 'Only canonical paths within C:\AI-Office are allowed.'
    }
    $full = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    if (-not $full.Equals($Path.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Deployment path is not canonical.'
    }
    $part = $full
    while ($part) {
        $item = Get-Item -LiteralPath $part -Force -ErrorAction Stop
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "A link or junction was found: $part"
        }
        $parent = [IO.Directory]::GetParent($part)
        if (-not $parent) { break }
        $part = $parent.FullName
    }
    return $full
}

function Assert-SingleFileLink {
    param([Parameter(Mandatory=$true)][string]$Path)
    if (-not ('AIOfficeFileLinks' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
public static class AIOfficeFileLinks {
    [StructLayout(LayoutKind.Sequential)]
    private struct Info {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME Creation, Access, Write;
        public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
    }
    [DllImport("kernel32.dll", SetLastError=true)]
    private static extern bool GetFileInformationByHandle(SafeFileHandle handle, out Info info);
    public static uint Count(string path) {
        using (var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) {
            Info info;
            if (!GetFileInformationByHandle(file.SafeFileHandle, out info))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            return info.Links;
        }
    }
}
'@
    }
    if ([AIOfficeFileLinks]::Count($Path) -ne 1) {
        throw "Hard-linked files are not allowed for ACL changes: $Path"
    }
}

function Get-CheckedDeploymentTree {
    param([Parameter(Mandatory=$true)][string]$Path)
    $null = Assert-SafeDeploymentPath $Path
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    $pending.Push($Path)
    while ($pending.Count) {
        $current = $pending.Pop()
        $null = Assert-SafeDeploymentPath $current
        $item = Get-Item -LiteralPath $current -Force -ErrorAction Stop
        if ($item.PSIsContainer) {
            # Enumerate one level only; inspect a child before descending into it.
            foreach ($child in @(Get-ChildItem -LiteralPath $current -Force -ErrorAction Stop)) {
                if ($child.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                    throw "A link or junction was found: $($child.FullName)"
                }
                $pending.Push($child.FullName)
            }
        } else { Assert-SingleFileLink $current }
        $item
    }
}

function Assert-LocalServiceUser {
    $user = Get-LocalUser -Name 'AIOfficeSvc' -ErrorAction Stop
    if (-not $user.Enabled) { throw 'AIOfficeSvc must already exist and be enabled.' }
    $admins = @(Get-LocalGroupMember -SID 'S-1-5-32-544' -ErrorAction Stop)
    if (@($admins | Where-Object { $_.SID.Value -eq $user.SID.Value }).Count) {
        throw 'AIOfficeSvc must not be a member of Administrators.'
    }
    return $user
}

function Assert-CurrentServiceIdentity {
    param([Parameter(Mandatory=$true)][string]$ExpectedSid)
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($identity.User.Value -ne $ExpectedSid -or
        @($identity.Groups | Where-Object { $_.Value -eq 'S-1-5-32-544' }).Count) {
        throw 'This step must run as the non-administrator AIOfficeSvc identity.'
    }
    $profile = [Environment]::GetFolderPath('UserProfile')
    if (-not $profile -or -not (Test-Path -LiteralPath $profile -PathType Container) -or
        -not (Test-Path -LiteralPath ("Registry::HKEY_USERS\" + $ExpectedSid))) {
        throw 'The dedicated user profile is not loaded. Use runas /profile; do not change C:\Users permissions.'
    }
}

function New-DeploymentAcl {
    param(
        [Parameter(Mandatory=$true)][string]$ServiceSid,
        [Parameter(Mandatory=$true)][Security.AccessControl.FileSystemRights]$Rights,
        [bool]$Directory = $true,
        [bool]$ServiceInherits = $true
    )
    $security = if ($Directory) { New-Object Security.AccessControl.DirectorySecurity } else { New-Object Security.AccessControl.FileSecurity }
    $security.SetAccessRuleProtection($true, $false)
    $adminSid = New-Object Security.Principal.SecurityIdentifier('S-1-5-32-544')
    $systemSid = New-Object Security.Principal.SecurityIdentifier('S-1-5-18')
    $service = New-Object Security.Principal.SecurityIdentifier($ServiceSid)
    $inherit = [Security.AccessControl.InheritanceFlags]::None
    if ($Directory) { $inherit = [Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit' }
    foreach ($sid in @($adminSid, $systemSid)) {
        $rule = New-Object Security.AccessControl.FileSystemAccessRule($sid, 'FullControl', $inherit, 'None', 'Allow')
        $security.AddAccessRule($rule)
    }
    $serviceFlags = if ($ServiceInherits) { $inherit } else { [Security.AccessControl.InheritanceFlags]::None }
    $security.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($service, $Rights, $serviceFlags, 'None', 'Allow')))
    # Prevent a historical service-account owner from later granting itself code write access.
    $security.SetOwner($adminSid)
    return $security
}

function Test-DeploymentAcl {
    param($Actual, $Expected)
    if (-not $Actual.AreAccessRulesProtected -or
        $Actual.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne 'S-1-5-32-544') { return $false }
    $serialize = {
        param($Acl)
        @($Acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | ForEach-Object {
            '{0}|{1}|{2}|{3}|{4}|{5}' -f $_.IdentityReference.Value, [int]$_.FileSystemRights,
                $_.AccessControlType, $_.InheritanceFlags, $_.PropagationFlags, $_.IsInherited
        } | Sort-Object) -join ';'
    }
    # Ignore Windows' auto-inheritance bookkeeping flag, but compare every ACE.
    return (& $serialize $Actual) -eq (& $serialize $Expected)
}
