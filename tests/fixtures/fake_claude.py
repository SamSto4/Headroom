"""Stand-in for the `claude` command, used only by tests/test_benchmark_harness.py. Spends nothing.

Behaviour is set by environment variables: FAKE_SOLVE_DIR (copy this folder's files into the working
directory, as a correct fix), FAKE_HOLD=1 (the first call logs a Headroom hold and does no work),
FAKE_TAMPER=1 (also writes a tests/ file that always passes), FAKE_LOG (file that records each prompt).
"""
import json, os, shutil, sys, uuid
from pathlib import Path

argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
resume = argv[argv.index("--resume") + 1] if "--resume" in argv else None
if os.environ.get("FAKE_LOG"):
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"prompt": prompt, "resume": resume, "config": os.environ.get("CLAUDE_CONFIG_DIR")}) + "\n")
sid = resume or str(uuid.uuid4())
cfg = Path(os.environ["CLAUDE_CONFIG_DIR"])
data = os.environ.get("HEADROOM_DATA")
held = os.environ.get("FAKE_HOLD") == "1" and not resume and data
usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
if held:
    d = Path(data) / "mod-log"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{sid}.jsonl").write_text(json.dumps({"t": "x", "session": sid, "event": "hold"}) + "\n", encoding="utf-8")
else:
    usage = {"input_tokens": 10, "output_tokens": 200, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000}
    reply = {"type": "assistant", "uuid": str(uuid.uuid4()),
             "message": {"id": "msg_1", "model": "fake-model", "usage": usage}}
    proj = cfg / "projects" / "p"
    proj.mkdir(parents=True, exist_ok=True)
    with (proj / f"{sid}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(reply) + "\n")
        fh.write(json.dumps(reply) + "\n")      # Claude Code writes the same reply more than once
    if os.environ.get("FAKE_SOLVE_DIR"):
        for f in Path(os.environ["FAKE_SOLVE_DIR"]).iterdir():
            shutil.copy(f, Path.cwd() / f.name)
    if os.environ.get("FAKE_TAMPER") == "1":
        (Path.cwd() / "tests").mkdir(exist_ok=True)
        (Path.cwd() / "tests" / "test_always.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n")
print(json.dumps({"session_id": sid, "num_turns": 0 if held else 3, "usage": usage, "result": "held" if held else "done",
                  "is_error": False, "total_cost_usd": 0.0}))
