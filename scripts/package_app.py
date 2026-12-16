"""Build the app zip: Headroom's dashboard and its mod, in one zip.

    python3 scripts/package_app.py            # writes dist/headroom-app-<commit>[-dirty].zip

`scripts/package_mod.py` builds a zip of the mod alone. This one carries the whole of Headroom,
for people who install from a file instead of from GitHub:

  headroom-app/READ-ME-FIRST.md        what it is, what it keeps, how to install and remove it
  headroom-app/FEEDBACK.md             the feedback form (the repository's own file)
  headroom-app/install.sh, .ps1        point Headroom's own installer at the wheel in this zip
  headroom-app/uninstall.sh, .ps1      stop the app, remove the mod and the command, ask about the data
  headroom-app/files/headroom-*.whl    the app, with the mod and the skills inside it, built from the commit
  headroom-app/files/install-core.*    the repository's install.sh and install.ps1, unchanged
  headroom-app/files/uninstall-mod.*   the mod's own uninstaller (scripts/friend-package/uninstall.*)

The installer is the repository's own, so someone installing from the zip gets exactly what `install.sh` gives anyone
else, except that Headroom comes from the wheel instead of GitHub.

The wheel is built from the files git tracks, never from untracked ones, and the build refuses to
run while any of them has uncommitted changes, so a zip always matches a commit. dist/ is ignored by
git: the zip is never committed. Building needs `uv`.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Path("scripts") / "friend-package-app"  # inside the repository being packaged
MOD_TEMPLATES = Path("scripts") / "friend-package"  # the mod-only zip's scripts: the uninstaller is reused
TOP = "headroom-app"
# A fixed time, so two builds of the same files are byte-for-byte the same.
_STAMP = (2026, 1, 1, 0, 0, 0)
_SCRIPTS = ("install.sh", "install.ps1", "uninstall.sh", "uninstall.ps1")
# What the wheel is built from: the package, the mod and skills it carries inside, and its metadata.
_WHEEL_INPUTS = ("pyproject.toml", "README.md", ".claude-plugin", "src", "mod", "skills")
# Everything else the zip is made from, so a change to any of it must be committed first.
_OTHER_INPUTS = ("install.sh", "install.ps1", "FEEDBACK.md", TEMPLATES.as_posix(), MOD_TEMPLATES.as_posix(),
                 "scripts/package_app.py")


class PackageError(Exception):
    """The package cannot be built; the message says why."""


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout


def _tracked(root: Path, prefix: str) -> list[str]:
    return [line for line in _git(root, "ls-files", "--", prefix).splitlines() if line]


def _dirty(root: Path, paths: list[str]) -> list[str]:
    """Paths under these that differ from the commit: edited, added, or deleted (staged or not)."""
    out = _git(root, "status", "--porcelain", "--untracked-files=no", "--", *paths)
    return [line[3:] for line in out.splitlines() if line]


def _line_endings(name: str, data: bytes) -> bytes:
    # The same bytes whatever the checkout did: CRLF for PowerShell, LF for sh.
    data = data.replace(b"\r\n", b"\n")
    return data.replace(b"\n", b"\r\n") if name.endswith(".ps1") else data


def rules_version(root: Path) -> int:
    """The rules version in the rules the zip ships (mod/hooks/rules.generated.ts)."""
    text = (root / "mod" / "hooks" / "rules.generated.ts").read_text(encoding="utf-8")
    found = re.search(r'"version":\s*(\d+)', text)
    if found is None:
        raise PackageError("could not read the rules version from mod/hooks/rules.generated.ts")
    return int(found.group(1))


def build_wheel(root: Path, out_dir: Path, epoch: str) -> Path:
    """Build the wheel from the tracked files into out_dir and return its path."""
    files = [rel for prefix in _WHEEL_INPUTS for rel in _tracked(root, prefix)]
    if not files:
        raise PackageError("git tracks none of the files the wheel is built from")
    with tempfile.TemporaryDirectory(prefix="headroom-wheel-") as scratch:
        source = Path(scratch)
        for rel in files:
            target = source / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / rel).read_bytes())
        # The commit's own time: the wheel's file dates, and so its bytes, do not depend on the day.
        env = {**os.environ, "SOURCE_DATE_EPOCH": epoch}
        try:
            result = subprocess.run(["uv", "build", "--wheel", "--out-dir", str(out_dir), str(source)],
                                    env=env, capture_output=True, text=True)
        except FileNotFoundError as error:
            raise PackageError("uv is needed to build the wheel (https://docs.astral.sh/uv/)") from error
        if result.returncode != 0:
            raise PackageError("the wheel did not build:\n" + (result.stderr or result.stdout).strip())
    built = sorted(out_dir.glob("headroom-*.whl"))
    if len(built) != 1:
        raise PackageError(f"expected one wheel in {out_dir}, found {len(built)}")
    return built[0]


def _readme(root: Path, version: int, commit: str) -> str:
    text = (root / TEMPLATES / "READ-ME-FIRST.md").read_text(encoding="utf-8")
    return text.replace("{version}", str(version)).replace("{commit}", commit)


def _add(z: zipfile.ZipFile, name: str, data: bytes, executable: bool = False) -> None:
    info = zipfile.ZipInfo(f"{TOP}/{name}", date_time=_STAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o755 if executable else 0o644) << 16
    z.writestr(info, data)


def build(root: Path, out_dir: Path, allow_dirty: bool = False) -> Path:
    """Write the zip into out_dir and return its path."""
    changed = _dirty(root, [*_WHEEL_INPUTS, *_OTHER_INPUTS])
    # `git status` above skips files git has never seen, so check the ones the zip itself is made of.
    known = set(_tracked(root, "scripts"))
    own = [f"{folder.as_posix()}/{name}" for folder in (TEMPLATES,) for name in (*_SCRIPTS, "READ-ME-FIRST.md")]
    changed += [path for path in [*own, "scripts/package_app.py"] if path not in known]
    if changed and not allow_dirty:
        raise PackageError("commit these first, so the zip matches a commit: " + ", ".join(changed))

    commit = _git(root, "rev-parse", "--short", "HEAD").strip() + ("-dirty" if changed else "")
    epoch = _git(root, "log", "-1", "--format=%ct").strip()
    version = rules_version(root)

    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"headroom-app-{commit}.zip"
    with tempfile.TemporaryDirectory(prefix="headroom-dist-") as scratch:
        wheel = build_wheel(root, Path(scratch), epoch)
        with zipfile.ZipFile(target, "w") as z:
            _add(z, "READ-ME-FIRST.md", _readme(root, version, commit).encode("utf-8"))
            _add(z, "FEEDBACK.md", (root / "FEEDBACK.md").read_bytes())
            for script in _SCRIPTS:
                _add(z, script, _line_endings(script, (root / TEMPLATES / script).read_bytes()),
                     executable=script.endswith(".sh"))
            _add(z, f"files/{wheel.name}", wheel.read_bytes())
            # Headroom's own installers, as they are in the repository.
            for core in ("install.sh", "install.ps1"):
                _add(z, f"files/install-core{Path(core).suffix}", _line_endings(core, (root / core).read_bytes()),
                     executable=core.endswith(".sh"))
            # The mod's uninstaller the mod-only zip ships: it already handles Claude Code's plugin cache.
            for old in ("uninstall.sh", "uninstall.ps1"):
                _add(z, f"files/uninstall-mod{Path(old).suffix}", _line_endings(old, (root / MOD_TEMPLATES / old).read_bytes()),
                     executable=old.endswith(".sh"))
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "dist", help="folder for the zip (default: dist/)")
    args = parser.parse_args(argv)
    try:
        path = build(ROOT, args.out)
    except PackageError as error:
        print(f"Not built: {error}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
