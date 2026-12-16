"""The model router: an advisory hint, never a switch. Fixture cases are hand-labelled."""

import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from headroom import cli
from headroom.router import config as rconfig
from headroom.router import engine, features, hook, rules

CASES = [json.loads(line) for line in (Path(__file__).parent / "fixtures" / "router_cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]

# The code each abstain fixture must give (one per rule in design 8b).
ABSTAIN_CODE = {
    "abstain-slash-model": "slash_command",
    "abstain-slash-clear": "slash_command",
    "abstain-yes": "short_reply",
    "abstain-approval": "short_reply",
    "abstain-thanks": "short_reply",
    "abstain-short-task": "short_reply",
    "abstain-answer": "answer_to_question",
    "abstain-system": "system_message",
    "abstain-skill-message": "system_message",
    "abstain-german": "non_english",
    "abstain-japanese": "non_english",
    "abstain-spanish": "non_english",
    "abstain-german-ascii": "non_english",
    "abstain-hebrew": "non_english",
    "abstain-russian": "non_english",
    "abstain-terse-chores": "low_confidence",
    "abstain-headless-entry": "headless",
    "abstain-headless-hook": "headless",
    "abstain-named-model": "user_named_model",
    "abstain-named-haiku": "user_named_model",
    "abstain-named-effort": "user_named_model",
    "abstain-current-model": "same_model",
    "abstain-low-confidence": "low_confidence",
}


def transcript_for(case: dict, tmp_path: Path) -> Path | None:
    """A made-up Claude Code transcript with the case's context fields."""
    needs = any(k in case for k in ("prev_assistant", "ctx_tokens", "current_model", "first_entry"))
    if not needs:
        return None
    rows = []
    if case.get("first_entry"):
        rows.append({"type": case["first_entry"], "agentSetting": "coder"})
    rows.append({"type": "user", "message": {"role": "user", "content": "earlier prompt"}})
    ctx = case.get("ctx_tokens", 1000)
    rows.append({
        "type": "assistant",
        "message": {
            "id": "m1",
            "role": "assistant",
            "model": case.get("current_model", "claude-sonnet-4-5"),
            "content": [{"type": "text", "text": case.get("prev_assistant", "Done.")}],
            "usage": {"input_tokens": 10, "cache_read_input_tokens": ctx - 10, "cache_creation_input_tokens": 0, "output_tokens": 5},
        },
    })
    # a side-chain reply with a different model and size must be ignored
    rows.append({"type": "assistant", "isSidechain": True,
                 "message": {"id": "m2", "model": "claude-opus-4-1", "content": [{"type": "text", "text": "sub"}],
                             "usage": {"input_tokens": 999999}}})
    path = tmp_path / f"{case['id']}.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def decide_case(case: dict, tmp_path: Path):
    return engine.decide(
        case["prompt"],
        transcript_path=transcript_for(case, tmp_path),
        cwd=str(tmp_path),
        hook_input=case.get("hook_extra"),
    )


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_fixture_agreement(case, tmp_path):
    s = decide_case(case, tmp_path)
    if case["expected"] == "abstain":
        assert s.level is None, f"{case['id']}: got {s.tier}/{s.level}, reasons {s.reasons}"
        assert s.abstain_reason == ABSTAIN_CODE[case["id"]], f"{case['id']}: abstained for {s.abstain_reason}"
    else:
        assert s.tier == case["expected"], f"{case['id']}: got {s.tier} ({s.confidence}), reasons {s.reasons}, abstain {s.abstain_reason}"
        assert s.level in ("delegate", "consider")
        assert s.reasons, "every verdict has plain-English reasons"
        if case.get("expected_level"):
            assert s.level == case["expected_level"], f"{case['id']}: level {s.level}, reasons {s.reasons}"


def test_injected_tags_match_the_ingest_list():
    from headroom.ingest.parse import INJECTED_TAGS

    assert features.INJECTED_TAGS == INJECTED_TAGS


def test_fixture_file_is_big_and_spread():
    kinds = [c["expected"] for c in CASES]
    assert len(CASES) >= 40
    for kind in ("small", "medium", "large", "abstain"):
        assert kinds.count(kind) >= 6
    assert {c["id"] for c in CASES if c["expected"] == "abstain"} == set(ABSTAIN_CODE)


def test_long_chat_raises_confidence_and_visual_feedback_caps_it():
    prompt = "add input validation to the signup handler in signup.py"
    assert engine.decide(prompt).level == "consider"
    big = features.extract(prompt)
    big.ctx_tokens = 220000
    assert engine.route(big).level == "delegate"
    steered = engine.decide("the header looks off, rename the variable hdr_sp to header_spacing in header.css")
    assert steered.tier == "small" and steered.level == "consider" and steered.steering
    assert engine.decide("rename the variable hdr_sp to header_spacing in header.css").level == "delegate"


def test_suggestion_fields(tmp_path):
    s = engine.decide("design the architecture for a plugin system so third parties can add exporters")
    assert (s.tier, s.model, s.effort, s.agent) == ("large", "opus", "high", "headroom-large")
    assert 0 < s.confidence <= 1
    assert isinstance(s.reasons, list) and all(isinstance(r, str) for r in s.reasons)
    assert s.as_dict()["tier"] == "large"


def test_rules_file_is_marked_uncalibrated():
    data = json.loads((Path(rules.__file__).parent / "rules.json").read_text(encoding="utf-8"))
    assert isinstance(data["version"], int)
    assert data["calibrated"] is False
    assert "PLACEHOLDER" in data["note"].upper()
    assert rules.load().version == data["version"]


# ---- own text -------------------------------------------------------------------------------

def test_own_text_strips_pasted_quoted_comments_and_markers():
    raw = ("<system-reminder>x</system-reminder><!-- hidden -->\n> quoted line\n[Image #2]\n"
           "keep this\n<pasted_content>secret paste</pasted_content>\n```\ncode fence\n```\n")
    f = features.extract(raw)
    assert f.text == "keep this"
    assert f.quoted_reply and f.has_image


def test_features_counts():
    f = features.extract("update src/a.py, src/b.py and docs/c.md:\n- one\n- two\n- three\nwhy is this slow?")
    assert f.n_files == 3 and f.n_bullets == 3 and f.is_question


def test_transcript_tail_gives_model_context_and_headless(tmp_path):
    case = {"id": "t", "prompt": "x", "ctx_tokens": 123456, "current_model": "claude-opus-4-1", "first_entry": "agent-setting"}
    p = transcript_for(case, tmp_path)
    f = features.extract("add a flag to the export command and test it", transcript_path=p)
    assert f.ctx_tokens == 123456  # the side chain's 999999 is ignored
    assert f.current_model == "opus"
    assert f.headless


# ---- config ---------------------------------------------------------------------------------

def test_default_config_has_three_tiers_and_no_model_ids():
    cfg = rconfig.load()
    assert set(cfg.tiers) == {"small", "medium", "large"}
    assert {t.agent for t in cfg.tiers.values()} == {"headroom-small", "headroom-medium", "headroom-large"}
    assert {t.model for t in cfg.tiers.values()} <= {"haiku", "sonnet", "opus"}
    example = Path(rconfig.__file__).parent / "router.example.json"
    assert "claude-" not in example.read_text(encoding="utf-8")


def test_user_config_overrides(tmp_path, monkeypatch):
    (Path(os.environ["HEADROOM_DATA"])).mkdir(parents=True, exist_ok=True)
    (Path(os.environ["HEADROOM_DATA"]) / "router.json").write_text(
        json.dumps({"tiers": {"large": {"model": "sonnet", "effort": "high"}}}), encoding="utf-8")
    s = engine.decide("design the architecture for a plugin system so third parties can add exporters")
    assert s.tier == "large" and s.model == "sonnet" and s.agent == "headroom-large"


def test_unknown_model_name_is_silent(monkeypatch):
    (Path(os.environ["HEADROOM_DATA"])).mkdir(parents=True, exist_ok=True)
    (Path(os.environ["HEADROOM_DATA"]) / "router.json").write_text(
        json.dumps({"tiers": {"large": {"model": "gpt-9"}}}), encoding="utf-8")
    s = engine.decide("design the architecture for a plugin system so third parties can add exporters")
    assert s.level is None and s.abstain_reason == "unknown_model"
    assert "large" in rconfig.load().problems[0]


def test_broken_user_config_is_ignored(monkeypatch):
    (Path(os.environ["HEADROOM_DATA"])).mkdir(parents=True, exist_ok=True)
    (Path(os.environ["HEADROOM_DATA"]) / "router.json").write_text("{not json", encoding="utf-8")
    s = engine.decide("design the architecture for a plugin system so third parties can add exporters")
    assert s.tier == "large"


# ---- hook -----------------------------------------------------------------------------------

def run_hook(payload, tmp_path=None) -> tuple[int, str]:
    out = io.StringIO()
    stdin = io.StringIO(payload if isinstance(payload, str) else json.dumps(payload))
    rc = hook.main(stdin, out)
    return rc, out.getvalue()


def log_lines():
    path = Path(os.environ["HEADROOM_DATA"]) / "route-log.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_hook_output_shape_and_wording(tmp_path):
    rc, out = run_hook({"prompt": "design the architecture for a plugin system so third parties can add exporters",
                        "cwd": str(tmp_path), "session_id": "s1"})
    assert rc == 0
    data = json.loads(out)
    assert list(data) == ["hookSpecificOutput"]
    spec = data["hookSpecificOutput"]
    assert spec["hookEventName"] == "UserPromptSubmit"
    line = spec["additionalContext"]
    assert "\n" not in line
    low = line.lower()
    for needle in ("advisory", "large", "headroom-large", "opus", "high", "delegating to", "inline because"):
        assert needle in low, needle
    assert "steer" in low
    assert "automatic" not in low.replace("not automatic", "").replace("does not hand off automatically", "")


def test_hook_silent_when_abstaining(tmp_path):
    rc, out = run_hook({"prompt": "yes", "cwd": str(tmp_path)})
    assert rc == 0 and out == ""


@pytest.mark.parametrize("payload", ["", "{bad json", "[]", "null", '{"prompt": 5}', '{"prompt": "design the architecture of a plugin system", "transcript_path": "Z:/no/such/file.jsonl"}'])
def test_hook_fails_open(payload):
    rc, out = run_hook(payload)
    assert rc == 0
    if out:  # a missing transcript is fine: the prompt alone may still route
        json.loads(out)


def test_hook_fails_open_on_garbage_transcript(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_bytes(b"\xff\xfe not json\n{\"type\":\n" * 50)
    rc, out = run_hook({"prompt": "design the architecture for a plugin system so third parties can add exporters", "transcript_path": str(p)})
    assert rc == 0


def test_hook_fails_open_when_the_engine_raises(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bug")
    monkeypatch.setattr(engine, "decide", boom)
    rc, out = run_hook({"prompt": "design the architecture for a plugin system so third parties can add exporters"})
    assert rc == 0 and out == ""


def test_log_never_holds_prompt_text(tmp_path):
    marker = "zebra-unique-marker-7781"
    prompts = [f"design the architecture for the {marker} plugin system so third parties can add exporters", f"yes {marker}", f"/model {marker}"]
    for p in prompts:
        run_hook({"prompt": p, "cwd": str(tmp_path), "session_id": "s9"})
    raw = (Path(os.environ["HEADROOM_DATA"]) / "route-log.jsonl").read_text(encoding="utf-8")
    assert marker not in raw
    rows = log_lines()
    assert len(rows) == 3, "every decision is logged, abstentions too"
    for r in rows:
        assert "prompt" not in r and isinstance(r["prompt_len"], int)
        assert {"ts", "session_id", "tier", "level", "confidence", "abstain_reason", "reasons"} <= set(r)
    assert rows[0]["tier"] == "large"
    assert rows[1]["abstain_reason"] == "short_reply"
    assert rows[2]["abstain_reason"] == "slash_command"


def test_log_failure_does_not_break_the_hook(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("HEADROOM_DATA", str(blocker / "sub"))  # cannot be created
    rc, out = run_hook({"prompt": "design the architecture for a plugin system so third parties can add exporters"})
    assert rc == 0 and out


def test_hook_is_fast_even_with_a_big_transcript(tmp_path):
    rows = [json.dumps({"type": "user", "message": {"content": "hello " * 200}}) for _ in range(6000)]
    rows.append(json.dumps({"type": "assistant", "message": {"id": "z", "model": "claude-sonnet-4-5", "content": [{"type": "text", "text": "ok"}],
                                                                "usage": {"input_tokens": 5, "cache_read_input_tokens": 50000}}}))
    p = tmp_path / "big.jsonl"
    p.write_text("\n".join(rows), encoding="utf-8")
    assert p.stat().st_size > 5_000_000
    payload = {"prompt": "refactor the invoice module so totals are computed in one place", "transcript_path": str(p), "cwd": str(tmp_path)}
    run_hook(payload)  # warm up imports
    start = time.perf_counter()
    for _ in range(5):
        run_hook(payload)
    per_call = (time.perf_counter() - start) / 5
    assert per_call < 0.1, f"{per_call * 1000:.0f} ms per hook call in-process"


@pytest.mark.parametrize("prompt", [
    "refactor UserService: extract validation helpers, add unit tests",
    "Fix login redirect bug after OAuth callback in auth.ts",
    "bump eslint, regenerate lockfile, rerun CI",
    "rename getUserById to fetchUser across src/api/users.ts and tests/api.test.ts, then update docs",
])
def test_terse_english_with_code_tokens_is_not_non_english(prompt):
    assert features.extract(prompt).non_english is False


@pytest.mark.parametrize("prompt", [
    "Por favor revisa el código de la función de pago y añade pruebas para los casos límite",
    "Bitte ändere die Funktion so, dass sie keine Ausnahme mehr wirft und füge Tests hinzu",
    "אנא תקן את הבאג בפונקציית התשלום והוסף בדיקות עבור המקרים הקיצוניים",
    "Пожалуйста исправь ошибку в функции оплаты и добавь тесты для граничных случаев",
    "Veuillez corriger la fonction de paiement et ajouter des tests pour les cas limites dans le module",
])
def test_real_non_english_text_is_still_detected(prompt):
    assert features.extract(prompt).non_english is True


def test_hook_path_does_not_import_webbrowser():
    root = Path(__file__).resolve().parents[1]
    # the hook module, the CLI entry it goes through, and the platform module a data-folder lookup loads
    code = "import sys; from headroom.router import hook; import headroom.cli; import headroom.platform; print('webbrowser' in sys.modules)"
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=30)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "False"


def test_command_line_hook_runs_end_to_end(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root / "src"), "HEADROOM_DATA": str(tmp_path / "d")}
    payload = json.dumps({"prompt": "design the architecture for a plugin system so third parties can add exporters", "cwd": str(tmp_path)})
    start = time.perf_counter()
    done = subprocess.run([sys.executable, "-m", "headroom", "route-hint"], input=payload, capture_output=True, text=True, env=env, timeout=30)
    elapsed = time.perf_counter() - start
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert elapsed < 1.5, f"whole process took {elapsed:.2f}s"


# ---- CLI ------------------------------------------------------------------------------------

def test_cli_route_json_and_text(capsys):
    assert cli.main(["route", "rename the variable usr_cnt to user_count in utils.py", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["tier"] == "small" and data["agent"] == "headroom-small" and data["reasons"]
    assert cli.main(["route", "yes"]) == 0
    assert "silent" in capsys.readouterr().out.lower()
    assert cli.main(["route", "design the architecture for a plugin system so third parties can add exporters"]) == 0
    text = capsys.readouterr().out
    assert "large" in text
    assert "because" in text.lower() or "why" in text.lower()
