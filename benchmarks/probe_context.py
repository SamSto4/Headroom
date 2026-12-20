"""Measures the extra context Headroom adds to a one-word prompt: run the same tiny call in arm A and arm B and print the first-turn token counts. Run with the repo python after `run_bench.py setup`."""
import importlib.util, tempfile, json
from pathlib import Path
spec = importlib.util.spec_from_file_location("rb", "benchmarks/run_bench.py"); rb = importlib.util.module_from_spec(spec); spec.loader.exec_module(rb)
home, cfg = rb.bench_home(), dict(rb.load_config(), max_turns=1)
for arm in ("A","B","A","B"):
    env = rb.arm_env(arm, home)
    work = Path(tempfile.mkdtemp(prefix="ctx-"))
    r = rb._claude(cfg, env, work, "Reply with the single word: ok", None)
    u = (r.get("json") or {}).get("usage") or {}
    print(arm, "first-turn context: cache_write", u.get("cache_creation_input_tokens"), "cache_read", u.get("cache_read_input_tokens"), "input", u.get("input_tokens"), "out", u.get("output_tokens"))
