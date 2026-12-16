# Windows: `uv tool install` fails with os error 4395 inside the Claude app

**Symptom.** `install.ps1` stops at `uv tool install --force`:
`failed to remove directory ...\uv\tools\headroom\Lib: The object manager encountered a reparse point while retrieving an object. (os error 4395)`. The old install keeps working.

**Cause (found on Windows 11).** The Claude desktop app is a Store (MSIX) app. Programs started from it, including its Terminal tab and Claude Code sessions run in it, get a private copy-on-write view of `%APPDATA%`. Their writes land in `%LOCALAPPDATA%\Packages\Claude_<id>\LocalCache\Roaming\...`, and files they touch show up in the real folder as reparse-point stubs. Once `...\uv\tools\headroom` has been changed from inside the app, the real folder and the app's copy disagree, and uv's recursive delete of `Lib` hits a reparse point.

**Evidence.**
- Inside the app, `pyvenv.cfg` and `uv-receipt.toml` in the tool folder were reparse points targeting the package's `LocalCache`; a process started outside the app saw the real folder with files the app's view did not list.
- `uv tool install --force --python 3.13 .` failed inside the app, and the same command, started outside it (WMI `Win32_Process.Create`), succeeded (`Installed 8 packages`, exit 0).
- Installing into a folder outside `%APPDATA%` (`UV_TOOL_DIR`) also worked inside the app.

**Fix for a user.** Run `install.ps1` (or `uv tool install --force ...`) from a normal PowerShell window opened from the Start menu, not from the Claude app. `install.ps1` now says so when it fails and finds the app's copy.

**Not done on purpose.** Moving uv's tool folder with `UV_TOOL_DIR` would work around it but puts Headroom somewhere other than uv's default for every user, so it is left out.

**Also seen.** The `headroom.exe` launcher written to a new folder was blocked by Windows App Control (unsigned); `python -m headroom` is the fallback, as the installer already says.
