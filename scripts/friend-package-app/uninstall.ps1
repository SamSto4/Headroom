# Removes Headroom (the app and its mod) from this computer, on Windows.
#
#   powershell -ExecutionPolicy Bypass -File uninstall.ps1
#
# In order:
#   1. Stops Headroom's app if it is running.
#   2. Removes the mod from Claude Code and deletes its files (files\uninstall-mod.ps1).
#   3. Removes the headroom command (uv tool uninstall headroom).
#   4. Asks whether to delete Headroom's data folder, %USERPROFILE%\.headroom: the scores and history
#      Headroom kept, and the mod's log. Without an answer, it stays.
# It never touches Claude Code's own logs, uv, Python, your PATH, or the skills you installed.
#
# HEADROOM_DELETE_DATA=yes deletes the data folder without asking; HEADROOM_DELETE_DATA=no keeps it.

$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$modUninstaller = Join-Path $here 'files\uninstall-mod.ps1'
if (-not (Test-Path $modUninstaller)) {
    [Console]::Error.WriteLine("Nothing changed: the 'files' folder is missing. Run this from inside the unzipped package.")
    exit 1
}

# True when no one can answer a question: input is piped, or PowerShell runs with -NonInteractive.
function Test-NoOneToAsk {
    return (-not [Environment]::UserInteractive) -or [Console]::IsInputRedirected -or
        ([Environment]::GetCommandLineArgs() -contains '-NonInteractive')
}

# Runs a program, never stopping on its error output (Windows PowerShell 5.1 would), and returns its output.
function Invoke-Quiet {
    $ErrorActionPreference = 'Continue'
    $script:quietOutput = (& $args[0] @($args | Select-Object -Skip 1) 2>&1 | ForEach-Object { "$_" } | Out-String)
    return $LASTEXITCODE
}

$data = Join-Path $env:USERPROFILE '.headroom'
$hasUv = [bool](Get-Command uv -ErrorAction SilentlyContinue)
$hasHeadroom = [bool](Get-Command headroom -ErrorAction SilentlyContinue)

$answer = "$env:HEADROOM_DELETE_DATA".ToLower()
if ($answer -eq '' -and (Test-Path $data) -and -not (Test-NoOneToAsk)) {
    Write-Output "Headroom's data folder, $data, holds the scores and history it kept from your Claude Code logs"
    Write-Output '(including the text of your prompts) and the mod''s log. Nothing else uses it.'
    $answer = "$(Read-Host 'Delete it too, after removing Headroom? [y/N]')".Trim().ToLower()
}
$deleteData = @('y', 'yes') -contains $answer

if ($hasHeadroom) { Invoke-Quiet headroom stop | Out-Null }

# The mod goes first: deleting its files while Claude Code still lists it would leave it "failed to load".
$modAdded = Test-Path (Join-Path $data 'claude-mod')
if (-not $modAdded -and $hasHeadroom) {
    Invoke-Quiet headroom mod status | Out-Null
    $modAdded = $script:quietOutput -match '(?m)^Installed\.'
}
if ($modAdded) {
    $env:HEADROOM_DELETE_LOG = if ($deleteData) { 'yes' } else { 'no' }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $modUninstaller
    if ($LASTEXITCODE -ne 0) {
        [Console]::Error.WriteLine('Stopped: the mod could not be removed from Claude Code, so nothing else was changed.')
        exit 1
    }
} else {
    Write-Output 'The mod was not added to Claude Code, so there is none to remove.'
}

$listed = $false
if ($hasUv) {
    Invoke-Quiet uv tool list | Out-Null
    $listed = $script:quietOutput -match '(?m)^headroom '
}
if ($listed) {
    Invoke-Quiet uv tool uninstall headroom | Out-Null
    Write-Output 'Removed the headroom command.'
} else {
    Write-Output 'The headroom command was not installed.'
}

if (Test-Path $data) {
    if ($deleteData) {
        Remove-Item -Recurse -Force $data
        Write-Output "Deleted $data."
    } else {
        Write-Output "Kept $data. Delete that folder by hand whenever you like."
    }
}

Write-Output ''
Write-Output 'Done. Left alone on purpose: the skills Headroom may have added to %USERPROFILE%\.claude\skills (they are yours;'
Write-Output "delete any you don't want), and the PATH change uv may have made, which is harmless."
exit 0
