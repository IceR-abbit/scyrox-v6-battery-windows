<#
.SYNOPSIS
    Manage Windows startup registration for Scyrox V6 Battery tray app.
#>
[CmdletBinding(DefaultParameterSetName = 'Status')]
param(
    [Parameter(ParameterSetName = 'Enable', Mandatory = $true)]
    [switch]$Enable,

    [Parameter(ParameterSetName = 'Disable', Mandatory = $true)]
    [switch]$Disable,

    [Parameter(ParameterSetName = 'Status')]
    [switch]$Status
)

$ErrorActionPreference = 'Stop'
$trayScript = Join-Path $PSScriptRoot 'scyrox_tray.py'
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    throw 'Python 3.10+ was not found in PATH.'
}

if ($Enable) {
    $code = "import sys; from pathlib import Path; sys.path.insert(0, r'$PSScriptRoot'); import win_autostart; win_autostart.set_autostart_enabled(True, Path(r'$trayScript')); print('Autostart enabled:', win_autostart.build_autostart_command(Path(r'$trayScript')))"
} elseif ($Disable) {
    $code = "import sys; from pathlib import Path; sys.path.insert(0, r'$PSScriptRoot'); import win_autostart; win_autostart.set_autostart_enabled(False, Path(r'$trayScript')); print('Autostart disabled')"
} else {
    $code = "import sys; sys.path.insert(0, r'$PSScriptRoot'); import win_autostart; print('Autostart enabled:' if win_autostart.is_autostart_enabled() else 'Autostart disabled')"
}

& $pythonCmd.Source -c $code
