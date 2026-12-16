# Installs Headroom's mod (the prompt coach) into Claude Code, on Windows.
#
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# What it does, after asking you first:
#   1. Copies the mod's files from this folder to %USERPROFILE%\.headroom\claude-mod.
#   2. Asks Claude Code to register that folder and install the mod for your user.
# It needs no administrator rights, only writes inside your user folder, and sends nothing anywhere.
# To remove it again: powershell -ExecutionPolicy Bypass -File uninstall.ps1
#
# HEADROOM_MOD=yes installs without asking; HEADROOM_MOD=no stops without changing anything.
# HEADROOM_DATA moves Headroom's folder somewhere other than %USERPROFILE%\.headroom.

$ErrorActionPreference = 'Stop'

# Runs `claude` and returns its exit code. Windows PowerShell 5.1 turns a program's error output
# into a fatal error under 'Stop', and `claude` prints one whenever there is nothing to remove.
function Invoke-Claude {
    $ErrorActionPreference = 'Continue'
    # Each line as plain text: in 5.1 an error line would otherwise print as a "NativeCommandError" block.
    $script:claudeOutput = (& claude @args 2>&1 | ForEach-Object { "$_" } | Out-String)
    return $LASTEXITCODE
}

# True when no one can answer a question: input is piped, or PowerShell runs with -NonInteractive.
function Test-NoOneToAsk {
    return (-not [Environment]::UserInteractive) -or [Console]::IsInputRedirected -or
        ([Environment]::GetCommandLineArgs() -contains '-NonInteractive')
}

function Stop-Install([string]$Why) {
    [Console]::Error.WriteLine("Headroom mod not installed: $Why")
    exit 1
}

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path (Join-Path $here 'marketplace\.claude-plugin\marketplace.json'))) {
    Stop-Install "the 'marketplace' folder is missing. Unzip the whole package and run this from inside it."
}

$data = $env:HEADROOM_DATA
if ([string]::IsNullOrEmpty($data)) {
    $data = Join-Path $env:USERPROFILE '.headroom'
} elseif ($data -eq '~') {
    $data = $env:USERPROFILE
} elseif ($data.StartsWith('~/') -or $data.StartsWith('~\')) {
    $data = Join-Path $env:USERPROFILE $data.Substring(2)
}
$data = $data.TrimEnd('\', '/')
$target = Join-Path $data 'claude-mod'

$claude = Get-Command claude -ErrorAction SilentlyContinue
if ($null -eq $claude) {
    Stop-Install "the 'claude' command was not found. Install Claude Code's command-line tool (https://claude.com/claude-code; the desktop app alone does not add it), open a new PowerShell window, then run this again."
}

$answer = "$env:HEADROOM_MOD".ToLower()
if ($answer -eq 'no') {
    Write-Output 'Nothing changed.'
    exit 0
}
if ($answer -ne 'yes') {
    if (Test-NoOneToAsk) {
        Write-Output 'No one to ask, so nothing changed. To install without a question, set HEADROOM_MOD=yes first.'
        exit 0
    }
    Write-Output "Headroom's mod scores your prompts as you type and holds a weak one once, showing what to add."
    Write-Output "Installing copies its files to $target and registers it in your Claude Code settings."
    $reply = Read-Host 'Install it now? [Y/n]'
    if (@('', 'y', 'yes') -notcontains "$reply".Trim().ToLower()) {
        Write-Output 'Nothing changed.'
        exit 0
    }
}

Write-Output "Copying the mod to $target ..."
if (Test-Path $target) { Remove-Item -Recurse -Force $target }
New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item -Recurse -Force -Path (Join-Path $here 'marketplace\*') -Destination $target

Write-Output 'Registering it with Claude Code ...'
# Registering again is safe; an earlier registration may point somewhere else.
Invoke-Claude plugin marketplace remove headroom | Out-Null
$added = (Invoke-Claude plugin marketplace add "$target") -eq 0
if ($added) {
    $added = (Invoke-Claude plugin install headroom@headroom --scope user) -eq 0
}
if (-not $added) {
    [Console]::Error.WriteLine($script:claudeOutput.Trim())
    # Leave nothing half-done behind.
    Invoke-Claude plugin marketplace remove headroom | Out-Null
    Remove-Item -Recurse -Force $target -ErrorAction SilentlyContinue
    if ((Test-Path $data) -and -not (Get-ChildItem -Force $data)) { Remove-Item -Force $data }
    Stop-Install 'Claude Code refused it (see the message above). Nothing was left behind, including any earlier install of the mod (with the Headroom app, headroom mod install brings its copy back).'
}

Write-Output ''
Write-Output "Done. Headroom's mod loads in every Claude Code session you start from now on."
Write-Output "It keeps a small log of its holds in $data\mod-log (no prompt text) and sends nothing anywhere."
Write-Output 'To remove it: powershell -ExecutionPolicy Bypass -File uninstall.ps1'
exit 0
