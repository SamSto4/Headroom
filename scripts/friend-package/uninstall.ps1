# Removes Headroom's mod from Claude Code, on Windows.
#
#   powershell -ExecutionPolicy Bypass -File uninstall.ps1
#
# It uninstalls the mod, unregisters its folder, and deletes the mod's files
# (%USERPROFILE%\.headroom\claude-mod). Then it asks whether to delete the mod's hold log
# (%USERPROFILE%\.headroom\mod-log) too; without an answer, the log stays.
# Files of the Headroom app, if you have it, are never touched.
#
# HEADROOM_DELETE_LOG=yes deletes the log without asking; HEADROOM_DELETE_LOG=no keeps it.
# HEADROOM_DATA: the same folder you installed with, if you moved it.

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

$data = $env:HEADROOM_DATA
if ([string]::IsNullOrEmpty($data)) {
    $data = Join-Path $env:USERPROFILE '.headroom'
} elseif ($data -eq '~') {
    $data = $env:USERPROFILE
} elseif ($data.StartsWith('~/') -or $data.StartsWith('~\')) {
    $data = Join-Path $env:USERPROFILE $data.Substring(2)
}
$data = $data.TrimEnd('\', '/')

if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    # Deleting the files while Claude Code still lists the mod would leave it "failed to load".
    [Console]::Error.WriteLine("Nothing changed: the 'claude' command was not found, so the mod cannot be removed from Claude Code first.")
    [Console]::Error.WriteLine("Either install Claude Code's command-line tool and run this again, or in Claude Code type /plugin, uninstall headroom, then run this again.")
    exit 1
}
Invoke-Claude plugin uninstall headroom@headroom | Out-Null
Invoke-Claude plugin marketplace remove headroom | Out-Null
# Claude Code keeps an uninstalled mod's copy in its cache, marked .orphaned_at, to clear later.
# Clear it now so nothing is left behind, but only when every copy there carries that mark.
$config = $env:CLAUDE_CONFIG_DIR
if ([string]::IsNullOrEmpty($config)) { $config = Join-Path $env:USERPROFILE '.claude' }
$cache = Join-Path $config 'plugins\cache\headroom'
if (Test-Path $cache) {
    $inUse = @(Get-ChildItem -Directory $cache | Get-ChildItem -Directory |
        Where-Object { -not (Test-Path (Join-Path $_.FullName '.orphaned_at')) })
    if ($inUse.Count -eq 0) { Remove-Item -Recurse -Force $cache }
}
Write-Output 'Removed the mod from Claude Code.'

$files = Join-Path $data 'claude-mod'
if (Test-Path $files) { Remove-Item -Recurse -Force $files }
Write-Output "Deleted the mod's files ($files)."

$log = Join-Path $data 'mod-log'
if (Test-Path $log) {
    $answer = "$env:HEADROOM_DELETE_LOG".ToLower()
    if ($answer -eq '' -and -not (Test-NoOneToAsk)) {
        $answer = "$(Read-Host "Also delete the hold log in ${log}? [y/N]")".Trim().ToLower()
    }
    if (@('y', 'yes') -contains $answer) {
        Remove-Item -Recurse -Force $log
        Write-Output 'Deleted the hold log.'
    } else {
        Write-Output "Kept the hold log in $log. Delete that folder by hand whenever you like."
    }
}

# Remove Headroom's folder only when nothing else is in it.
if ((Test-Path $data) -and -not (Get-ChildItem -Force $data)) { Remove-Item -Force $data }
Write-Output 'Done.'
exit 0
