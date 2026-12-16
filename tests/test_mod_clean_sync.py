"""The mod drops the same injected blocks from a prompt as Python's log reader does.

Python scores a prompt only after `parse._clean_text` removes the blocks Claude Code adds
(`INJECTED_TAGS`); the mod does the same at Enter (`mod/hooks/clean.ts`). If the two lists
drift, a prompt the mod scores at Enter scores differently once ingested (a side chat's
reminder block once made the mod hold "merge pr 22").
"""

import re
from pathlib import Path

from headroom.ingest import parse

CLEAN_TS = Path(__file__).resolve().parent.parent / "mod" / "hooks" / "clean.ts"


def _mod_tags() -> list[str]:
    code = CLEAN_TS.read_text(encoding="utf-8")
    block = re.search(r"INJECTED_TAGS = \[(.*?)\] as const", code, re.DOTALL)
    assert block, "mod/hooks/clean.ts has no INJECTED_TAGS list"
    return re.findall(r"'([^']+)'", block.group(1))


def test_mod_drops_the_same_blocks_as_python():
    assert _mod_tags() == list(parse.INJECTED_TAGS)


def test_python_scores_the_side_chat_prompt_by_its_words():
    raw = "<system-reminder>\nA long note from the app, only for Claude.\n</system-reminder>\n\nmerge pr 22"
    kind, text, *_ = parse._clean_text(raw)
    assert (kind, text) == ("typed", "merge pr 22")
