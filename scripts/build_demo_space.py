"""Writes the folder for Headroom's demo as a Hugging Face Space that uses the Gradio SDK slot.

    python scripts/build_demo_space.py OUTPUT_FOLDER

OUTPUT_FOLDER must not exist or must be empty, and must not be this repository or hold it. The folder gets:

- `README.md` with the Space's metadata (`sdk: gradio`, `app_file: app.py`), `app.py` (starts the Flask demo on
  port 7860), `requirements.txt` and `LICENSE` (MIT)
- `src/headroom/`: the app's code (no `__pycache__`), which builds its made-up chats when it starts
- `skills/nudges.json`: the nudge catalog the advice reads

It holds no data of anyone's: the demo's logs are made when the app starts (`headroom/demo/generate.py`),
inside the container's temporary folder. No `.env`, no keys, no project notes.
The script pushes nothing: publishing the folder is a separate, deliberate step.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PORT = 7860
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo"}

README = """---
title: Headroom demo
emoji: 🛋️
colorFrom: green
colorTo: gray
sdk: gradio
python_version: "3.12"
app_file: app.py
pinned: false
license: mit
short_description: "Headroom on made-up data: prompt scores and token habits"
---

# Headroom demo

Headroom coaches you to write better prompts for Claude Code and shows where your tokens go. This Space runs
its app on **synthetic data only**: the projects, chats, prompts, scores and limit hits are all made up when
the Space starts, and they are dated relative to today so "this week" is never empty.

- No live AI, no API key and no network call: the advice comes from fixed templates.
- Nothing of yours is read, and nothing you type is saved or sent anywhere. Saving, export and delete are off.
- The calls to the Space are limited per visitor.

To see your own numbers, install Headroom on your computer (it stays there, and nothing leaves it).
"""

APP = '''"""Entry point for a Hugging Face Space that uses the Gradio SDK slot: it starts Headroom's demo
(made-up data, Flask) on port {port}. No Gradio code is used.

That slot builds on Python 3.10 whatever the README asks for (python_version is ignored there), and
Headroom is written for 3.12 and 3.13, where `datetime.UTC` exists. The one name from a newer Python that
Headroom uses is that one, so it is added here before Headroom is imported. Nothing else needs it."""
import datetime
import os
import sys

if not hasattr(datetime, "UTC"):
    datetime.UTC = datetime.timezone.utc

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
os.environ["HEADROOM_DEMO"] = "1"

from headroom.cli import main  # noqa: E402

raise SystemExit(
    main(["demo", "--host", "0.0.0.0", "--port", "{port}", "--allow-host", "*.hf.space", "--behind-proxy", "--no-browser"])
)
'''

LICENSE_TEXT = """MIT License

Copyright (c) 2026 Sammy Stokar and Yoshi Briones

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

REQUIREMENTS = "flask>=3.0\n"


def _copy_tree(source: Path, dest: Path) -> None:
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if not path.is_file() or SKIP_DIRS & set(relative.parts) or path.suffix in SKIP_SUFFIXES:
            continue
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


def build_space(out: Path) -> Path:
    """Writes the Space folder to `out` and returns it. Exits with a message if `out` is a bad place for it."""
    out = Path(out).expanduser().resolve()
    if out == REPO or out in REPO.parents or REPO in out.parents:
        sys.exit(f"build_demo_space: {out} is this repository, holds it or is inside it. Pick a new folder elsewhere.")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        sys.exit(f"build_demo_space: {out} is not empty. Pick a new folder (nothing is deleted here).")
    out.mkdir(parents=True, exist_ok=True)

    (out / "README.md").write_text(README.format(port=PORT), encoding="utf-8")
    (out / "app.py").write_text(APP.format(port=PORT), encoding="utf-8")
    (out / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8")
    (out / "LICENSE").write_text(LICENSE_TEXT, encoding="utf-8")
    _copy_tree(REPO / "src" / "headroom", out / "src" / "headroom")
    (out / "skills").mkdir()
    shutil.copyfile(REPO / "skills" / "nudges.json", out / "skills" / "nudges.json")
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    out = build_space(Path(argv[0]))
    count = sum(1 for p in out.rglob("*") if p.is_file())
    print(f"Built the demo Space folder: {out} ({count} files).")
    print("Nothing was pushed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
