"""scripts/build_demo_space.py: writes a self-contained Gradio-slot Space folder, with no real data or secrets."""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build_demo_space.py"


def _load():
    spec = importlib.util.spec_from_file_location("build_demo_space", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def space(tmp_path_factory):
    out = tmp_path_factory.mktemp("space") / "headroom-demo"
    _load().build_space(out)
    return out


def yaml_safe(front: str) -> bool:
    """The README's metadata must be valid YAML: an unquoted value with ': ' in it is not (Hugging Face said so)."""
    for line in front.strip().splitlines():
        key, _, value = line.partition(": ")
        if value and not value.startswith(('"', "'")) and ": " in value:
            return False
    return True


def _files(folder):
    return [p for p in folder.rglob("*") if p.is_file()]


def test_the_folder_has_what_a_gradio_slot_space_needs(space):
    for name in ("app.py", "README.md", "requirements.txt", "LICENSE"):
        assert (space / name).is_file(), name
    readme = (space / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("---\n")
    front = readme.split("---\n")[1]
    assert "sdk: gradio" in front and "app_file: app.py" in front and "title:" in front
    assert "license: mit" in front
    description = re.search(r'^short_description: "(.*)"$', front, re.M)
    assert description and len(description.group(1)) <= 60  # Hugging Face rejects a longer one
    assert yaml_safe(front)
    assert "made-up data" in readme.lower() or "synthetic" in readme.lower()
    assert "flask" in (space / "requirements.txt").read_text().lower()


def test_app_py_runs_the_demo_on_the_space_port_and_covers_python_3_10(space):
    text = (space / "app.py").read_text(encoding="utf-8")
    compile(text, "app.py", "exec")
    assert "datetime.UTC" in text and "hasattr(datetime" in text  # the Gradio slot builds on 3.10
    assert '"demo"' in text and "0.0.0.0" in text and "7860" in text and "*.hf.space" in text and "--behind-proxy" in text
    assert 'os.environ["HEADROOM_DEMO"] = "1"' in text
    assert not re.search(r"(KEY|TOKEN|SECRET|PASSWORD)\s*=", text, re.I)
    assert not (space / "Dockerfile").exists()


def test_the_code_and_data_it_needs_are_there_and_nothing_else(space):
    assert (space / "src" / "headroom" / "demo" / "generate.py").is_file()
    assert (space / "src" / "headroom" / "web" / "templates" / "base.html").is_file()
    assert (space / "src" / "headroom" / "rubric" / "rules.json").is_file()
    assert (space / "skills" / "nudges.json").is_file()
    top = {p.name for p in space.iterdir()}
    assert top <= {"app.py", "README.md", "requirements.txt", "LICENSE", "src", "skills"}
    assert not any("__pycache__" in str(p) or p.suffix == ".pyc" for p in _files(space))


def test_no_real_data_no_secrets_no_env_files(space):
    names = {p.name for p in _files(space)}
    assert not {n for n in names if n == ".env" or n.startswith(".env")}
    forbidden = {"communication.jsonl", "PLAN.md", "CLAUDE.md", "ACP.md", "FEEDBACK.md", "headroom.db"}
    assert not (names & forbidden)
    assert not any(p.suffix in (".db", ".sqlite", ".sqlite3", ".key", ".pem") for p in _files(space))
    patterns = [r"sk-ant-[A-Za-z0-9_-]{10,}", r"hf_[A-Za-z0-9]{20,}", r"gh[pousr]_[A-Za-z0-9]{20,}", r"AKIA[0-9A-Z]{16}",
                r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"[\w.+-]+@(?!example\.)[\w-]+\.[a-z]{2,}"]
    for path in _files(space):
        if path.suffix in (".webp", ".png", ".ico", ".woff2"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in patterns:
            match = re.search(pattern, text)
            assert not match, (path, pattern, match.group(0)[:20])
        assert "yoshi" not in text.lower().replace("yoshi's", "") or path.suffix != ".jsonl"


def test_the_built_folder_runs_on_its_own_and_shows_the_demo(space, tmp_path):
    code = (
        "import sys; sys.path.insert(0, 'src')\n"
        "import headroom\n"
        "assert headroom.__file__.replace(chr(92), '/').startswith(sys.argv[1]), headroom.__file__\n"
        "from headroom.demo import build\n"
        "from headroom.web.app import create_app\n"
        "demo = build.build(__import__('pathlib').Path(sys.argv[2]))\n"
        "with build.environment(demo):\n"
        "    page = create_app(demo.source, demo.data, demo=True).test_client().get('/').get_data(as_text=True)\n"
        "assert 'Demo: made-up data' in page\n"
        "print('ok')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, (space / "src").as_posix(), str(tmp_path / "run")],
        cwd=space, capture_output=True, text=True, timeout=180, check=False,
    )
    assert result.stdout.strip().endswith("ok"), result.stderr[-800:]


def test_it_refuses_a_folder_that_is_not_empty_and_the_repo_itself(tmp_path):
    module = _load()
    full = tmp_path / "full"
    full.mkdir()
    (full / "keep.txt").write_text("mine")
    with pytest.raises(SystemExit):
        module.build_space(full)
    assert (full / "keep.txt").read_text() == "mine"
    for bad in (REPO, REPO / "src", REPO.parent):
        with pytest.raises(SystemExit):
            module.build_space(bad)


def test_the_command_line_takes_the_output_folder(tmp_path):
    out = tmp_path / "cli-out"
    result = subprocess.run([sys.executable, str(SCRIPT), str(out)], capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stderr
    assert (out / "app.py").is_file()
    assert "not pushed" in result.stdout.lower() or "nothing was pushed" in result.stdout.lower()
