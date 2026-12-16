# Installs Headroom (the app, with its dashboard, and the mod for Claude Code) from this folder,
# on Windows.
#
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# This is Headroom's own installer (files\install-core.ps1), pointed at the copy of Headroom in
# this folder instead of the internet. It asks before it changes Claude Code or your PATH.
# It needs no administrator rights and only writes inside your user folder.
# To remove it again: powershell -ExecutionPolicy Bypass -File uninstall.ps1
#
# The questions can be answered ahead of time: $env:HEADROOM_MOD, $env:HEADROOM_SKILLS and
# $env:HEADROOM_PATH ("yes" or "no"), as described at the top of files\install-core.ps1.

$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$wheel = Get-ChildItem -Path (Join-Path $here 'files') -Filter 'headroom-*.whl' -ErrorAction SilentlyContinue |
    Select-Object -First 1
$core = Join-Path $here 'files\install-core.ps1'
if (-not $wheel -or -not (Test-Path $core)) {
    Write-Host "Headroom not installed: the 'files' folder is missing. Unzip the whole package and run this from inside it." -ForegroundColor Red
    exit 1
}

$env:HEADROOM_SOURCE = $wheel.FullName
& $core @args
