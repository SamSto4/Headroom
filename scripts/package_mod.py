"""Build the mod package: a zip of just Headroom's mod, with its own installers.

    python3 scripts/package_mod.py            # writes dist/headroom-mod-<commit>[-test].zip

The zip holds:
  headroom-mod/READ-ME-FIRST.md     one page: what it does, what it writes, how to remove it
  headroom-mod/FEEDBACK.md          the feedback form (the repository's own file)
  headroom-mod/install.sh, .ps1     ask first, then register the mod with Claude Code
  headroom-mod/uninstall.sh, .ps1   remove it again
  headroom-mod/marketplace/         the same files `headroom mod install` copies

It is built from the files git tracks, never from untracked ones, and it refuses to build
while the mod has uncommitted changes, so a zip always matches a commit. dist/ is ignored
by git: the zip is never committed. A build made before rules version 3 is marked as a test
build in its name and in READ-ME-FIRST.md.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Path("scripts") / "friend-package"  # inside the repository being packaged
TOP = "headroom-mod"
FRIEND_RULES = 3  # builds on rules version 3 or later are shared; older ones are test builds
# A fixed time, so two builds of the same files are byte-for-byte the same.
_STAMP = (2026, 1, 1, 0, 0, 0)
_SCRIPTS = ("install.sh", "install.ps1", "uninstall.sh", "uninstall.ps1")

sys.path.insert(0, str(ROOT / "src"))
from headroom.mod import SKIP_PATTERNS  # noqa: E402  (the same filter `headroom mod install` uses)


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


def _skipped(rel: str) -> bool:
    # shutil.ignore_patterns matches each name in the path, so a match anywhere skips it.
    return any(fnmatch.fnmatch(part, pattern) for part in rel.split("/") for pattern in SKIP_PATTERNS)


def mod_files(root: Path) -> list[str]:
    """The mod's files a user gets: tracked, minus tests and developer files."""
    files = [rel for rel in _tracked(root, "mod") if not _skipped(rel.split("/", 1)[1])]
    return [".claude-plugin/marketplace.json", *sorted(files)]


def rules_version(root: Path) -> int:
    """The rules version in the rules the zip ships (mod/hooks/rules.generated.ts)."""
    text = (root / "mod" / "hooks" / "rules.generated.ts").read_text(encoding="utf-8")
    found = re.search(r'"version":\s*(\d+)', text)
    if found is None:
        raise PackageError("could not read the rules version from mod/hooks/rules.generated.ts")
    return int(found.group(1))


def _readme(root: Path, version: int, commit: str) -> str:
    text = (root / TEMPLATES / "READ-ME-FIRST.md").read_text(encoding="utf-8")
    if version < FRIEND_RULES:
        note = (f"**This is a test build** (rules version {version}). The build to share comes after rules "
                f"version {FRIEND_RULES}. Please don't pass this one on.\n\n")
    else:
        note = ""
    return text.replace("{test_note}", note).replace("{version}", str(version)).replace("{commit}", commit)


def _add(z: zipfile.ZipFile, name: str, data: bytes, executable: bool = False) -> None:
    info = zipfile.ZipInfo(f"{TOP}/{name}", date_time=_STAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o755 if executable else 0o644) << 16
    z.writestr(info, data)


def build(root: Path, out_dir: Path, allow_dirty: bool = False) -> Path:
    """Write the zip into out_dir and return its path."""
    files = mod_files(root)
    # Everything the zip is made from, including the packager and the skip list it shares.
    changed = _dirty(root, ["mod", ".claude-plugin", "FEEDBACK.md", TEMPLATES.as_posix(),
                            "scripts/package_mod.py", "src/headroom/mod.py"])
    if changed and not allow_dirty:
        raise PackageError("commit these first, so the zip matches a commit: " + ", ".join(changed))

    commit = _git(root, "rev-parse", "--short", "HEAD").strip() + ("-dirty" if changed else "")
    version = rules_version(root)
    name = f"headroom-mod-{commit}{'-test' if version < FRIEND_RULES else ''}.zip"

    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / name
    with zipfile.ZipFile(target, "w") as z:
        _add(z, "READ-ME-FIRST.md", _readme(root, version, commit).encode("utf-8"))
        _add(z, "FEEDBACK.md", (root / "FEEDBACK.md").read_bytes())
        for script in _SCRIPTS:
            data = _line_endings(script, (root / TEMPLATES / script).read_bytes())
            _add(z, script, data, executable=script.endswith(".sh"))
        for rel in files:
            _add(z, f"marketplace/{rel}", (root / rel).read_bytes())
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
    if path.name.endswith("-test.zip"):
        print(f"This is a test build: it is older than rules version {FRIEND_RULES}, so don't send it to a friend.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
