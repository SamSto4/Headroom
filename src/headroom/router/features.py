"""What the router looks at: the user's OWN words, plus a little from the transcript's tail.

Own text drops everything the user did not type: blocks Claude Code injects, pasted blocks,
quoted `>` lines, HTML comments, code fences, pasted error traces and `[Image #n]` markers.
The tag list is the one in `headroom.ingest.parse` and `mod/hooks/clean.ts`
(`tests/test_router.py` keeps this copy equal; it is not imported so the hook stays fast).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from headroom.router import config, rules

INJECTED_TAGS = (
    "system-reminder", "ide_opened_file", "ide_selection", "local-command-caveat", "local-command-stdout",
    "local-command-stderr", "bash-stdout", "bash-stderr", "task-notification", "wake", "relay",
    "create-pr-command", "project_claude_message", "browser_instruction",
)
_INJECTED = re.compile(r"<(" + "|".join(INJECTED_TAGS) + r")\b[^>]*>.*?</\1>", re.DOTALL | re.IGNORECASE)
_PASTE_BLOCK = re.compile(r"<pasted_content\b[^>]*>.*?</pasted_content\b[^>]*>", re.DOTALL | re.IGNORECASE)
_PASTE_TAG = re.compile(r"</?pasted_content\b[^>]*>", re.IGNORECASE)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_FENCE = re.compile(r"```.*?```", re.DOTALL)
_IMAGE = re.compile(r"\[Image[: #][^\]]*\]")
_COMMAND_NAME = re.compile(r"<command-name>")
_SLASH = re.compile(r"^/[A-Za-z][\w:.-]*(\s|$)")
# The lookbehind starts a match only at the start of a path-like run, so a long unbroken run (a
# pasted hash or base64 blob) is scanned once, not once per character (it took seconds at Enter).
_FILE = re.compile(
    r"(?<![\w./\\-])[\w./\\-]*\w\.(?:py|ts|tsx|js|jsx|mjs|json|md|toml|yaml|yml|css|scss|html|rs|go|java|rb|sh|ps1|sql|txt|csv|ini|cfg|ipynb)\b",
    re.IGNORECASE,
)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S")
_TAIL_BYTES = 256 * 1024


@dataclass
class Features:
    text: str = ""  # the user's own words
    prompt_len: int = 0  # length of the whole prompt as sent
    words: int = 0
    is_slash: bool = False
    is_system: bool = False  # nothing of the user's own, or an injected skill/system message
    is_approval: bool = False
    is_question: bool = False  # reads as a question (ends with ? or starts with a wh-word)
    n_files: int = 0
    n_bullets: int = 0
    n_steps: int = 0  # sequencing words ("then", "also")
    has_paste: bool = False
    has_trace: bool = False
    has_image: bool = False
    quoted_reply: bool = False
    visual_feedback: bool = False
    named_model: bool = False  # the user named a model or an effort
    tests_named: bool = False
    tests_in_repo: bool = False
    non_english: bool = False
    # from the transcript's tail
    ctx_tokens: int | None = None
    current_model: str | None = None  # haiku, sonnet, opus or None
    prev_assistant_question: bool = False
    headless: bool = False


def own_text(raw: str) -> tuple[str, dict]:
    """The user's own words from a prompt, plus what was dropped."""
    info = {"paste": False, "image": False, "quoted": False, "trace": False}
    r = rules.load()
    text = _INJECTED.sub("", raw)
    info["image"] = bool(_IMAGE.search(text))
    text = _IMAGE.sub("", text)
    info["paste"] = bool(_PASTE_TAG.search(text))
    text = _PASTE_BLOCK.sub(" ", text)
    text = _PASTE_TAG.sub("", text)
    text = _HTML_COMMENT.sub(" ", text)
    if _FENCE.search(text):
        info["paste"] = True
        text = _FENCE.sub(" ", text)
    kept: list[str] = []
    in_trace = False
    for line in text.splitlines():
        if line.lstrip().startswith(">"):
            info["quoted"] = True
            continue
        if r.matches("trace_line", line):
            info["trace"] = in_trace = True
            continue
        if in_trace and line.strip() and (line[:1] in " \t"):
            continue  # a code line under a trace line
        in_trace = False
        kept.append(line)
    return "\n".join(kept).strip(), info


_CODE_LIKE = re.compile(r"[a-z][A-Z]|[A-Z]{2,}|\w[./\\_]\w|[./\\]\w")


def _is_code_like(word: str) -> bool:
    """CamelCase, ALL-CAPS, snake_case, a path, a dotted name or a file name: neutral for language detection."""
    return bool(_CODE_LIKE.search(word)) or bool(_FILE.fullmatch(word.strip(",;:.()")))


def _non_english(text: str, n_words: int, r: rules.Rules) -> bool:
    """True for text that is clearly not English: mostly non-ASCII letters, or a Latin-script sentence
    whose function words are another language's. A terse English task ("bump eslint, regenerate
    lockfile") has few English stopwords but also no foreign ones, so it is NOT non-English; code-like
    tokens are neutral (left out of the count)."""
    t = r.thresholds
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    if sum(1 for c in letters if ord(c) > 127) / len(letters) > t["non_english_letters_share"]:
        return True
    if n_words < t["non_english_min_words"]:
        return False
    words = [w for w in text.split() if not _is_code_like(w)]
    tokens = [m.lower() for w in words for m in re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", w)]
    if not tokens:
        return False
    english = sum(1 for w in tokens if w in r.stopwords) / len(words)
    foreign = sum(1 for w in tokens if w in r.foreign_stopwords) / len(words)
    return english < t["non_english_stopword_share"] and foreign >= t["non_english_foreign_share"]


def _transcript(path: str | os.PathLike | None) -> dict:
    """First entry type, and from the tail: last main-thread assistant model, context size, question."""
    out: dict = {"first": None, "model": None, "ctx": None, "question": False}
    if not path:
        return out
    try:
        p = Path(path)
        size = p.stat().st_size
        with p.open("rb") as fh:
            first = fh.readline(65536)
            try:
                out["first"] = json.loads(first).get("type")
            except (ValueError, AttributeError):
                pass
            fh.seek(max(0, size - _TAIL_BYTES))
            chunk = fh.read()
    except OSError:
        return out
    lines = chunk.split(b"\n")
    if size > _TAIL_BYTES:
        lines = lines[1:]  # the first line of the tail is cut in half
    got_usage = got_text = False
    for line in reversed(lines):
        if got_usage and got_text:
            break
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("type") != "assistant" or rec.get("isSidechain"):
            continue
        msg = rec.get("message")
        if not isinstance(msg, dict) or msg.get("model") == "<synthetic>":
            continue
        usage = msg.get("usage")
        if not got_usage and isinstance(usage, dict):
            total = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            out["model"] = msg.get("model")
            out["ctx"] = total
            got_usage = True
        if not got_text:
            content = msg.get("content")
            blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
            text = " ".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)).strip()
            if text:
                out["question"] = text.endswith("?")
                got_text = True
    return out


def _tests_in_repo(cwd: str | None) -> bool:
    if not cwd:
        return False
    base = Path(cwd)
    try:
        return any((base / name).exists() for name in ("tests", "test", "pytest.ini", "__tests__", "spec"))
    except OSError:
        return False


def extract(prompt: str, transcript_path=None, cwd: str | None = None, hook_input: dict | None = None) -> Features:
    r = rules.load()
    t = r.thresholds
    raw = prompt if isinstance(prompt, str) else ""
    f = Features(prompt_len=len(raw))
    hook_input = hook_input if isinstance(hook_input, dict) else {}

    stripped = raw.lstrip()
    f.is_slash = bool(_SLASH.match(stripped)) or bool(_COMMAND_NAME.search(raw))
    text, info = own_text(raw)
    f.text = " ".join(text.split())
    f.has_paste, f.has_image, f.quoted_reply, f.has_trace = info["paste"], info["image"], info["quoted"], info["trace"]
    f.words = len(f.text.split())
    f.is_system = (not f.text) or r.matches("skill_message", f.text)
    f.is_approval = bool(f.text) and r.matches("approval", f.text)

    f.non_english = _non_english(f.text, f.words, r)

    f.is_question = f.text.rstrip().endswith("?") or r.matches("question_start", f.text)
    f.n_files = len({m.group(0).lower() for m in _FILE.finditer(f.text)})
    f.n_bullets = sum(1 for line in text.splitlines() if _BULLET.match(line))
    f.n_steps = sum(len(p.findall(f.text)) for p in r.patterns["sequencer"])
    f.visual_feedback = f.has_image or r.matches("visual", f.text)
    f.named_model = r.matches("named_model", f.text) or r.matches("named_effort", f.text)
    f.tests_named = r.matches("tests_named", f.text)
    f.tests_in_repo = _tests_in_repo(cwd)

    tr = _transcript(transcript_path)
    f.headless = tr["first"] == "agent-setting" or bool(hook_input.get("agent_id") or hook_input.get("agent_type"))
    f.current_model = config.model_alias(tr["model"])
    f.ctx_tokens = tr["ctx"]
    f.prev_assistant_question = tr["question"]
    return f
