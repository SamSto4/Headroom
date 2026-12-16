# Headroom installer for Windows.
#
#   irm https://raw.githubusercontent.com/SamSto4/Headroom/main/install.ps1 | iex
#
# If your computer blocks that, download this file, read it, then run:
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# What it does, in order:
#   1. Installs uv (Astral's Python tool) if this computer doesn't have it.
#   2. Installs Headroom with Python 3.13 (uv downloads that Python if needed).
#   3. Checks that Headroom runs. If a security setting blocks the headroom.exe
#      launcher, it checks `python -m headroom` instead and tells you to use that.
#   4. If Claude Code is on this computer, asks before adding Headroom's mod to it (or updates the
#      mod added on an earlier run), then shows Headroom's skills and asks before installing them
#      (it never replaces one of yours).
# It needs no administrator rights and only writes inside your user folder.
#
# For testing, install from somewhere else:
#   $env:HEADROOM_SOURCE = "C:\path\to\Headroom"; .\install.ps1
# $env:HEADROOM_MOD = "yes" adds the mod without asking; "no" skips it.
# $env:HEADROOM_SKILLS = "yes" installs the skills without asking (with or without the mod); "no" skips them.
# $env:HEADROOM_PATH = "yes" changes your user PATH without asking; "no" leaves it alone.

$ErrorActionPreference = "Stop"

$Source = if ($env:HEADROOM_SOURCE) { $env:HEADROOM_SOURCE } else { "git+https://github.com/SamSto4/Headroom" }
$PythonVersion = "3.13"
# A fixed uv release, not whatever is newest on the day (privacy gap 4). Raise it on purpose.
$UvVersion = "0.13.12"
$UvInstaller = "https://astral.sh/uv/$UvVersion/install.ps1"

function Say($Text) { Write-Host $Text }

function Stop-Install($Text) {
    Write-Host "Headroom install stopped: $Text" -ForegroundColor Red
    # `throw` ends the script without closing the window when it is run through `irm | iex`.
    throw "Headroom install stopped."
}

# Runs a program and fails with a plain message if it exits with an error.
function Invoke-Checked($FailMessage, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { Stop-Install $FailMessage }
}

# Makes `headroom` work in new terminals with `uv tool update-shell`, which adds uv's folder to your
# user PATH, a setting of yours, so it asks first. With no console to ask on, it only says how.
# Returns $true only when the PATH was changed. Never stops the install.
function Offer-Path {
    if ($env:HEADROOM_PATH -eq "no") { return $false }
    if ($env:HEADROOM_PATH -ne "yes") {
        try {
            if (-not ([Environment]::UserInteractive -and -not [Console]::IsInputRedirected)) {
                throw "no console to ask on"
            }
            Say ""
            Say "To make the headroom command work in new terminals, uv adds its folder to your user PATH."
            # Inside try: Read-Host throws when PowerShell runs with -NonInteractive.
            $Answer = Read-Host "Change your user PATH now? [Y/n]"
        } catch {
            return $false
        }
        if ("$Answer".Trim() -notmatch "^(|y|yes|yeah|yep|sure|ok|okay)$") { return $false }
    }
    # PowerShell 5.1 under "Stop" throws on any stderr line from a program, so judge by the exit code.
    $ErrorActionPreference = 'Continue'
    uv tool update-shell *> $null
    return ($LASTEXITCODE -eq 0)
}

# Adds Headroom's mod (the prompt coach) to Claude Code, after asking: it registers a
# plugin in your Claude Code settings, which are yours. With no console to ask on, it only says how.
# Returns $true only when the mod was added. Never stops the install.
# $Cmd is the command to show the user: headroom, or python -m headroom when Windows blocks the .exe.
function Offer-Mod($Launcher, $Cmd) {
    if ($env:HEADROOM_MOD -eq "no") {
        Say "Skipped the mod. To add it later: $Cmd mod install"
        return $false
    }

    $Program = $Launcher[0]
    $Before = if ($Launcher.Count -gt 1) { $Launcher[1..($Launcher.Count - 1)] } else { @() }

    # Added on an earlier run (the user said yes then): running the installer again upgrades it.
    $Installed = $false
    if ($env:HEADROOM_MOD -ne "yes") {
        try { $Installed = (& $Program @Before mod status | Out-String) -match "(?m)^Installed\." } catch { $Installed = $false }
    }

    if ($Installed) {
        Say "Updating Headroom's mod in Claude Code..."
    } elseif ($env:HEADROOM_MOD -ne "yes") {
        try {
            if (-not ([Environment]::UserInteractive -and -not [Console]::IsInputRedirected)) {
                throw "no console to ask on"
            }
            Say ""
            Say "Headroom's mod is the part that runs inside Claude Code (the prompt coach)."
            Say "Adding it registers a plugin in your Claude Code settings."
            # Inside try: Read-Host throws when PowerShell runs with -NonInteractive.
            $Answer = Read-Host "Add the mod to Claude Code now? [Y/n]"
        } catch {
            Say "To add Headroom's mod to Claude Code: $Cmd mod install"
            return $false
        }
        # Only Enter or a clear yes adds it: "No thanks" or "nah" must never register a plugin.
        if ("$Answer".Trim() -notmatch "^(|y|yes|yeah|yep|sure|ok|okay)$") {
            Say "Skipped. To add it later: $Cmd mod install"
            return $false
        }
        Say "Adding Headroom's mod to Claude Code..."
    } else {
        Say "Adding Headroom's mod to Claude Code..."
    }

    try {
        # Out-Host: what it prints goes to the screen, not into this function's answer.
        & $Program @Before mod install | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "mod install failed" }
        return $true
    } catch {
        Say "The mod was not added. Headroom itself is installed; try later with: $Cmd mod install"
        return $false
    }
}

# Offers Headroom's skills (caveman, handoff, grill-me): what its nudges suggest. They go in
# ~/.claude/skills, which is yours, so this shows what would change and asks first. `headroom skills`
# never replaces a skill of yours with the same name. Never stops the install.
# $Launcher is how Headroom runs on this computer: the headroom.exe, or python -m headroom.
function Offer-Skills($Launcher, $Cmd) {
    if ($env:HEADROOM_SKILLS -eq "no") { return }

    $Program = $Launcher[0]
    $Before = if ($Launcher.Count -gt 1) { $Launcher[1..($Launcher.Count - 1)] } else { @() }

    try {
        Say ""
        Say "Headroom's skills are what its nudges suggest:"
        $Preview = & $Program @Before skills | Out-String
        if ($LASTEXITCODE -ne 0) { throw "skills check failed" }
        Write-Host $Preview.TrimEnd()

        # Nothing new to install (for example when the installer runs again to upgrade): nothing to ask.
        if ($Preview -notmatch "will be installed") { return }

        $Install = $false

        if ($env:HEADROOM_SKILLS -eq "yes") {
            $Install = $true
        } elseif ([Environment]::UserInteractive -and -not [Console]::IsInputRedirected) {
            $Answer = Read-Host "Install the new skills now? [y/N]"
            $Install = "$Answer".Trim() -match "^(y|yes)$"
            if (-not $Install) { Say "Skipped. To install them later: $Cmd skills install" }
        } else {
            Say "To install them: $Cmd skills install"
        }

        if ($Install) {
            & $Program @Before skills install --yes
            if ($LASTEXITCODE -ne 0) { throw "skills install failed" }
        }
    } catch {
        Say "The skills were not installed. Try later with: $Cmd skills install"
    }
}

# Everything runs from Install-Headroom, called on the last line, so a download that is
# cut off part-way runs nothing.
function Install-Headroom {
    if ($PSVersionTable.PSVersion.Major -lt 5) {
        Stop-Install "PowerShell 5 or newer is needed (Windows 10 and 11 have it)."
    }

    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Say "Installing uv (it manages Python for Headroom)..."
        # uv's installer would change the user PATH itself; Offer-Path asks first. Put the variable
        # back afterwards: run through `irm | iex`, it would stay set in this window.
        $OldNoModify = $env:UV_NO_MODIFY_PATH
        try {
            $env:UV_NO_MODIFY_PATH = "1"
            Invoke-RestMethod $UvInstaller | Invoke-Expression
        } catch {
            Stop-Install "uv could not be installed. See https://docs.astral.sh/uv/ and run this again."
        } finally { $env:UV_NO_MODIFY_PATH = $OldNoModify }
        # uv's installer puts it here; add it for the rest of this run.
        $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
            Stop-Install "uv was installed but isn't on your PATH. Open a new terminal and run this again."
        }
    }

    Say "Installing Headroom with Python $PythonVersion..."
    # --force makes running the installer again an upgrade.
    uv tool install --force --python $PythonVersion $Source
    if ($LASTEXITCODE -ne 0) {
        # The Claude desktop app is a Store (MSIX) app: a terminal opened inside it sees a private,
        # copy-on-write view of %APPDATA%. If uv's tool folder was changed from inside it, the real
        # folder and the app's copy disagree and uv cannot replace the old install (os error 4395).
        # A normal window sees the real folder. Checked on Windows 11 (docs/windows-claude-app-4395.md).
        $AppCopy = Get-ChildItem "$env:LOCALAPPDATA\Packages\Claude_*\LocalCache\Roaming\uv\tools\headroom" -ErrorAction SilentlyContinue
        if ($AppCopy) {
            Write-Host "uv's Headroom folder has a copy kept by the Claude desktop app, which uv cannot replace from inside that app." -ForegroundColor Yellow
            Write-Host "Close the Claude app's terminal, open a normal PowerShell from the Start menu, and run this installer again there." -ForegroundColor Yellow
        }
        Stop-Install "Headroom could not be installed from $Source."
    }

    $BinDir = (uv tool dir --bin | Select-Object -First 1).Trim()
    $Exe = Join-Path $BinDir "headroom.exe"
    $Version = $null

    if (Test-Path $Exe) {
        try { $Version = & $Exe --version } catch { $Version = $null }
        if ($LASTEXITCODE -ne 0) { $Version = $null }
    }

    Say ""

    $Launcher = @($Exe)
    # What to tell the user to type.
    $Cmd = "headroom"

    if ($Version) {
        Say "Installed: $Version"

        if (Get-Command headroom -ErrorAction SilentlyContinue) {
            Say "Run it with: headroom"
        } else {
            if (Offer-Path) {
                Say "Open a new terminal, then run: headroom"
            } else {
                # uv's full path: a uv installed just now isn't on PATH in a new terminal either.
                $Uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
                Say "Your user PATH was left alone. To add headroom to it later: & `"$Uv`" tool update-shell"
            }
            Say "(Or run it now with: $Exe)"
        }
    } else {
        # App control (AppLocker, Smart App Control) can block the launcher .exe that uv
        # creates. Python itself usually still runs, so check `python -m headroom`.
        $ToolPython = Join-Path (Join-Path (uv tool dir | Select-Object -First 1).Trim() "headroom") "Scripts\python.exe"
        $Version = $null

        if (Test-Path $ToolPython) {
            try { $Version = & $ToolPython -m headroom --version } catch { $Version = $null }
            if ($LASTEXITCODE -ne 0) { $Version = $null }
        }

        if (-not $Version) {
            Stop-Install "Headroom was installed but did not run. Please report this with the text above."
        }

        $Launcher = @($ToolPython, "-m", "headroom")
        $Cmd = "& `"$ToolPython`" -m headroom"
        Say "Installed: $Version"
        Say "Windows blocked the headroom command, but Headroom runs this way:"
        Say "  $ToolPython -m headroom"
    }

    if (Get-Command claude -ErrorAction SilentlyContinue) {
        # The mod is the part that runs inside Claude Code (same step as install.sh). The skills are
        # offered with the mod (they only help with it), or installed anyway when HEADROOM_SKILLS=yes
        # asks for them. A failure here never stops the install.
        if ((Offer-Mod $Launcher $Cmd) -or $env:HEADROOM_SKILLS -eq "yes") {
            Offer-Skills $Launcher $Cmd
        } elseif ($env:HEADROOM_SKILLS -ne "no") {
            Say "Headroom's skills (what its nudges suggest) can be added later too: $Cmd skills install"
        }
    } else {
        Say "Claude Code was not found, so the mod was not added. After installing Claude Code, run: $Cmd mod install, then: $Cmd skills install"
    }

    Say "To remove it: $Cmd mod uninstall, then uv tool uninstall headroom"
}

Install-Headroom
