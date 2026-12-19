<#
.SYNOPSIS
    Create or remove native Windows .lnk shortcuts for Scyrox V6 Battery.

.DESCRIPTION
    Creates standard Windows shortcuts pointing directly to pythonw.exe so the
    tray app starts cleanly without a console window and without VBScript.
#>
[CmdletBinding()]
param(
    [switch]$Taskbar,
    [switch]$Floating,
    [switch]$NoDesktop,
    [switch]$Launch,
    [switch]$Uninstall,
    [string]$TargetDir
)

$ErrorActionPreference = 'Stop'

$trayScript = (Resolve-Path (Join-Path $PSScriptRoot 'scyrox_tray.py')).Path
$iconCandidate = Join-Path $PSScriptRoot 'assets\scyrox_battery.ico'
$iconPath = if (Test-Path $iconCandidate) { (Resolve-Path $iconCandidate).Path } else { $null }
$shortcutName = 'Scyrox V6 Battery.lnk'

function Resolve-PythonwPath {
    $candidates = @()
    foreach ($cmd in @(Get-Command pythonw.exe -All -ErrorAction SilentlyContinue)) {
        if ($cmd.Source -and (Test-Path $cmd.Source)) {
            $candidates += $cmd.Source
        }
    }

    $realPythonw = $candidates | Where-Object { $_ -notlike '*\Microsoft\WindowsApps\*' } | Select-Object -First 1
    if ($realPythonw) {
        return $realPythonw
    }

    foreach ($cmd in @(Get-Command python.exe -All -ErrorAction SilentlyContinue)) {
        if ($cmd.Source -and $cmd.Source -notlike '*\Microsoft\WindowsApps\*') {
            $sibling = Join-Path (Split-Path -Parent $cmd.Source) 'pythonw.exe'
            if (Test-Path $sibling) {
                return $sibling
            }
        }
    }

    if ($candidates.Count -gt 0) {
        return $candidates[0]
    }

    $pyw = Get-Command pyw.exe -ErrorAction SilentlyContinue
    if ($pyw -and $pyw.Source -and (Test-Path $pyw.Source)) {
        return $pyw.Source
    }

    throw 'pythonw.exe (Python 3.10+) was not found in PATH.'
}

function Get-ShortcutPaths {
    if ($TargetDir) {
        return @((Join-Path $TargetDir $shortcutName))
    }

    $paths = @()
    $startMenuPrograms = [Environment]::GetFolderPath('Programs')
    if ($startMenuPrograms) {
        $paths += (Join-Path $startMenuPrograms $shortcutName)
    }
    if (-not $NoDesktop) {
        $desktop = [Environment]::GetFolderPath('Desktop')
        if ($desktop) {
            $paths += (Join-Path $desktop $shortcutName)
        }
    }
    return $paths
}

$shortcutPaths = Get-ShortcutPaths

if ($Uninstall) {
    $removed = 0
    foreach ($path in $shortcutPaths) {
        if (Test-Path $path) {
            Remove-Item -LiteralPath $path -Force
            Write-Output "Removed shortcut: $path"
            $removed++
        }
    }
    if ($removed -eq 0) {
        Write-Output 'No Scyrox V6 Battery shortcuts found to remove.'
    }
    exit 0
}

$pythonwPath = Resolve-PythonwPath
$arguments = "`"$trayScript`""
if ($Taskbar) {
    $arguments += ' --taskbar'
} elseif ($Floating) {
    $arguments += ' --floating'
}

$shell = New-Object -ComObject WScript.Shell
try {
    foreach ($path in $shortcutPaths) {
        $parentDir = Split-Path -Parent $path
        if ($parentDir -and -not (Test-Path $parentDir)) {
            New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
        }
        $shortcut = $shell.CreateShortcut($path)
        $shortcut.TargetPath = $pythonwPath
        $shortcut.Arguments = $arguments
        $shortcut.WorkingDirectory = $PSScriptRoot
        $shortcut.Description = 'Scyrox V6 Battery Tray Indicator'
        $shortcut.WindowStyle = 7
        if ($iconPath) {
            $shortcut.IconLocation = "$iconPath,0"
        }
        $shortcut.Save()
        Write-Output "Created shortcut: $path"
    }
} finally {
    if ($shell) {
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
    }
}

if ($Launch) {
    Start-Process -FilePath $pythonwPath -ArgumentList $arguments -WorkingDirectory $PSScriptRoot
    Write-Output 'Launched Scyrox V6 Battery in the background.'
}
