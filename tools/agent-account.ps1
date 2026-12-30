<#
.SYNOPSIS
Creates a Windows account for AI agents that can change this project and no other.

.DESCRIPTION
Run it with no mode first: it lists what it would do and changes nothing.
  -Apply   creates the account and locks the listed folders (needs an administrator window)
  -Check   run as the agent account: tries to write to each folder and reports any that let it
  -Undo    removes the locks and disables the account (needs an administrator window)

Windows already keeps standard accounts out of other people's user folders. Folders made
directly on a drive are open to every account, so this script locks those one by one.
Run -Apply again after creating new folders there or attaching another drive.

Not covered: loose files directly on a drive, the shared Public and ProgramData folders, network
drives, drives without Windows permissions (many USB sticks), and any file or folder with its own
permissions that let the account in. Files moved into the held-back folder can keep their old
permissions, so create them there or run -Apply again.
#>
[CmdletBinding()]
param(
    # Folder for the held-back final test records. The agent account can't even list it.
    [Parameter(Mandatory)][string]$HeldBack,
    [switch]$Apply,
    [switch]$Check,
    [switch]$Undo,
    [string]$Account = 'fix-or-bin-agent',
    # Default: the project this script is in.
    [string]$Project,
    # Places whose direct subfolders get locked. Default: every attached drive, and the project's parent.
    [string[]]$SearchIn
)

Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'

# Windows protects these itself.
$SystemFolders = @(
    'Windows', 'Program Files', 'Program Files (x86)', 'ProgramData', 'Users', 'Recovery', 'PerfLogs',
    '$Recycle.Bin', '$WinREAgent', 'System Volume Information', 'Documents and Settings', 'Config.Msi'
)
# Writing, deleting and changing permissions. Reading stays allowed: the project's Python may live elsewhere.
$ChangeRights = '(OI)(CI)(WD,AD,WEA,WA,DE,DC,WDAC,WO)'
# Folders above the project: lock the folder and the files directly in it, without reaching the project.
$ParentRights = '(WD,AD,WEA,WA,DE,DC,WDAC,WO)', '(OI)(NP)(IO)(WD,AD,WEA,WA,DE,WDAC,WO)'
$Description = 'AI agents for one project'

function Get-PlainPath([string]$Path) {
    if (-not [IO.Path]::IsPathRooted($Path)) { throw "Use a full path, not: $Path" }
    $full = [IO.Path]::GetFullPath($Path)
    if ($full -eq [IO.Path]::GetPathRoot($full)) { return $full }
    return $full.TrimEnd('\')
}

function Test-Inside([string]$Path, [string]$Folder) {
    return ($Path.TrimEnd('\') + '\').StartsWith($Folder.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)
}

function Get-FoldersToLock {
    foreach ($root in $SearchIn) {
        foreach ($folder in Get-ChildItem -LiteralPath $root -Directory -Force) {
            $path = $folder.FullName
            $isDriveRoot = $root -eq [IO.Path]::GetPathRoot($root)
            if ($isDriveRoot -and $SystemFolders -contains $folder.Name) { continue }
            if ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
            # The project, the folders above it and the held-back folder are handled separately.
            if ((Test-Inside $Project $path) -or $path -eq $HeldBack) { continue }
            $path
        }
    }
}

function Get-ProjectParents {
    $parent = Split-Path $Project -Parent
    while ($parent -and $parent -ne [IO.Path]::GetPathRoot($parent)) {
        $parent
        $parent = Split-Path $parent -Parent
    }
}

function Get-GroupNames([string]$Name) {
    $entry = [ADSI]"WinNT://$env:COMPUTERNAME/$Name,user"
    foreach ($group in $entry.psbase.Invoke('Groups')) {
        $group.GetType().InvokeMember('Name', 'GetProperty', $null, $group, $null)
    }
}

function Invoke-Icacls([string[]]$Arguments) {
    $output = & "$env:SystemRoot\System32\icacls.exe" @Arguments
    if ($LASTEXITCODE -ne 0) { throw "icacls failed for $($Arguments[0]): $($output -join ' ')" }
}

function Assert-Administrator {
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Open PowerShell with "Run as administrator" and try again. Nothing was changed.'
    }
}

# Each probe answers 'blocked' only when Windows refuses permission, so a wrong path can't look like a lock.
function Get-Outcome([scriptblock]$Try) {
    try { [void](& $Try); return 'allowed' }
    catch [UnauthorizedAccessException] { return 'blocked' }
    catch { return "unclear: $($_.Exception.Message)" }
}

function Test-Create([string]$Folder) {
    $probe = Join-Path $Folder ('agent-check-' + [guid]::NewGuid().ToString('N') + '.tmp')
    $outcome = Get-Outcome { [IO.File]::Open($probe, 'CreateNew').Dispose() }
    if ($outcome -eq 'allowed') {
        try { [IO.File]::Delete($probe) } catch { Write-Warning "Could not delete $probe" }
    }
    return $outcome
}

function Test-List([string]$Folder) {
    return Get-Outcome { [IO.Directory]::GetFileSystemEntries($Folder) }
}

function Get-ChangeableFile([string]$Folder) {
    # Opens existing files for writing but never writes to them.
    foreach ($file in Get-ChildItem -LiteralPath $Folder -Recurse -File -Force -ErrorAction SilentlyContinue | Select-Object -First 25) {
        if ((Get-Outcome { [IO.File]::Open($file.FullName, 'Open', 'Write', 'ReadWrite').Dispose() }) -eq 'allowed') { return $file.FullName }
    }
}

function Write-Finding([string]$What, [string]$Outcome, [string]$Wanted) {
    if ($Outcome -eq $Wanted) { Write-Host "ok       ${What}: $Outcome" }
    else { Write-Host "PROBLEM  ${What}: $Outcome"; $script:problems++ }
}

if (@($Apply, $Check, $Undo | Where-Object { $_ }).Count -gt 1) { throw 'Choose one of -Apply, -Check and -Undo.' }
# Set here because Windows PowerShell leaves $PSScriptRoot empty in a parameter's default under -File.
if (-not $Project) { $Project = Split-Path $PSScriptRoot -Parent }
$Project = Get-PlainPath $Project
$HeldBack = Get-PlainPath $HeldBack
if ((Test-Inside $HeldBack $Project) -or (Test-Inside $Project $HeldBack)) {
    throw 'The held-back folder and the project must be separate.'
}
if (-not $SearchIn) {
    $drives = [IO.DriveInfo]::GetDrives() | Where-Object { $_.IsReady -and $_.DriveType -in 'Fixed', 'Removable' }
    # Other formats, common on USB sticks, have no permissions to set.
    $drives | Where-Object { $_.DriveFormat -notin 'NTFS', 'ReFS' } | ForEach-Object { Write-Warning "$($_.Name) cannot be locked. Unplug it while agents work." }
    $drives = $drives | Where-Object { $_.DriveFormat -in 'NTFS', 'ReFS' }
    $SearchIn = @($drives | ForEach-Object { $_.RootDirectory.FullName })
}
$parents = @(Get-ProjectParents)
$SearchIn = @($SearchIn) + $parents
$SearchIn = @($SearchIn | ForEach-Object { Get-PlainPath $_ } | Select-Object -Unique)
$folders = @(Get-FoldersToLock | Select-Object -Unique)

if ($Check) {
    if ($env:USERNAME -ne $Account) { throw "Run this check while signed in as $Account." }
    $problems = 0
    foreach ($folder in $parents + $folders) {
        Write-Finding "create a file in $folder" (Test-Create $folder) 'blocked'
    }
    foreach ($folder in $folders) {
        $file = Get-ChangeableFile $folder
        if ($file) { Write-Finding "change $file" 'allowed' 'blocked' }
    }
    Write-Finding 'open the held-back folder' (Test-List $HeldBack) 'blocked'
    foreach ($other in Get-ChildItem -LiteralPath (Split-Path $env:USERPROFILE -Parent) -Directory) {
        if ($other.Name -in 'Public', 'Default' -or $other.FullName -eq $env:USERPROFILE) { continue }
        Write-Finding "open $($other.FullName)" (Test-List $other.FullName) 'blocked'
    }
    Write-Finding 'create a file in the project' (Test-Create $Project) 'allowed'
    'This tries up to 25 existing files per folder, so it can miss one with unusual permissions.'
    "$problems problem(s) found."
    exit [Math]::Min($problems, 100)
}

"Account:                 $Account (standard, not an administrator)"
"Can change:              $Project"
"Cannot open at all:      $HeldBack"
'Can read but not change:'
$parents | ForEach-Object { "  $_ (the folder and files directly in it)" }
$folders | ForEach-Object { "  $_" }

if (-not ($Apply -or $Undo)) {
    ''
    'Nothing was changed. Run again with -Apply to do this.'
    exit 0
}

Assert-Administrator
$user = Get-LocalUser | Where-Object Name -eq $Account

if ($user -and $user.Description -ne $Description) {
    throw "$Account already exists and this script didn't create it. Nothing was changed."
}
$failed = 0

if ($Undo) {
    if (-not $user) { "There is no account called $Account."; exit 0 }
    $sid = "*$($user.SID)"
    Disable-LocalUser -SID $user.SID
    foreach ($folder in $parents + $folders + $HeldBack) {
        try { if (Test-Path -LiteralPath $folder) { Invoke-Icacls @($folder, '/remove:d', $sid) } }
        catch { Write-Warning "Lock not removed: $folder. $($_.Exception.Message)"; $failed++ }
    }
    Invoke-Icacls @($Project, '/remove:g', $sid)
    if ($failed) { "Account disabled, but $failed lock(s) remain. See the warnings above."; exit 1 }
    'Locks removed and account disabled. Its files were kept.'
    exit 0
}

if (-not $user) {
    $password = Read-Host "Choose a password for $Account" -AsSecureString
    if ($password.Length -eq 0) { throw 'The account needs a password. Nothing was changed.' }
    # Disabled until the locks are in place.
    $user = New-LocalUser -Name $Account -Password $password -Description $Description -PasswordNeverExpires -Disabled
}
$groups = @(Get-GroupNames $Account)
if ($groups -contains (Get-LocalGroup -SID 'S-1-5-32-544').Name) {
    throw "$Account is an administrator, so locks would not hold. Remove it from Administrators first."
}
if ($groups -notcontains (Get-LocalGroup -SID 'S-1-5-32-545').Name) {
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $user
}

$sid = "*$($user.SID)"
Disable-LocalUser -SID $user.SID
if (-not (Test-Path -LiteralPath $HeldBack)) {
    [void](New-Item -ItemType Directory -Path $HeldBack)
    $folders = @(Get-FoldersToLock | Select-Object -Unique)  # it may have made a new parent folder too
}
Invoke-Icacls @($HeldBack, '/deny', "${sid}:(OI)(CI)F")
Invoke-Icacls @($Project, '/grant', "${sid}:(OI)(CI)M")
foreach ($folder in $parents) {
    Invoke-Icacls @($folder, '/deny', "${sid}:$($ParentRights[0])", "${sid}:$($ParentRights[1])")
    "Locked $folder"
}
foreach ($folder in $folders) {
    try { Invoke-Icacls @($folder, '/deny', "${sid}:$ChangeRights"); "Locked $folder" }
    catch { Write-Warning "NOT locked: $folder. $($_.Exception.Message)"; $failed++ }
}
''
if ($failed) { "Account left disabled: $failed folder(s) could not be locked. See the warnings above."; exit 1 }
Enable-LocalUser -SID $user.SID
"Finished. Sign in to Windows as $Account and run this script with -Check."
