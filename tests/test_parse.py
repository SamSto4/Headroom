"""Single-record rules for the log parser (ported from Pompy's test_parse.py).

Imports happen inside each test, so until the parser exists each test fails on its own and the
rest of the suite still runs.
"""

import importlib


def _parse():
    return importlib.import_module("headroom.ingest.parse")


def _user(content, **extra):
    return {
        "type": "user",
        "uuid": "u1",
        "sessionId": "s1",
        "message": {"content": content},
        **extra,
    }


def _prompts(record):
    p = _parse()
    return [i for i in p.parse_record(record, "s1") if isinstance(i, p.Prompt)]


def test_browser_extension_instructions_are_stripped():
    record = _user(
        "<browser_instruction># Browser automation rules</browser_instruction>\nbook a table"
    )
    [prompt] = _prompts(record)
    assert prompt.text == "book a table"


def test_instruction_only_message_is_not_a_prompt():
    record = _user(
        "<browser_instruction># Browser automation rules</browser_instruction>"
    )
    assert not _prompts(record)


def test_pasted_markup_is_kept():
    record = _user("why does this fail? <key>CFBundleName</key>", promptSource="typed")
    [prompt] = _prompts(record)
    assert "<key>CFBundleName</key>" in prompt.text


def test_paste_closing_tag_with_id_is_removed_from_own_words():
    """Real Claude Code writes the id on the closing tag too: </pasted_content id="...">."""
    record = _user(
        '<pasted_content id="p9">\nKeyError: id\n</pasted_content id="p9">\nwhy does this happen',
        promptSource="sdk",
    )
    [prompt] = _prompts(record)
    assert prompt.own_text == "why does this happen"
    assert "KeyError" in prompt.text and "pasted_content" not in prompt.text
    assert prompt.has_paste and prompt.word_len == 4


def test_a_reply_keeps_its_token_counts_but_no_text():
    """Claude's reply text is not stored yet, so the parser does not keep it."""
    p = _parse()
    record = {
        "type": "assistant",
        "uuid": "a1",
        "sessionId": "s1",
        "timestamp": "2026-01-01T00:00:00Z",
        "message": {
            "id": "msg_1",
            "model": "claude-opus-5-5",
            "content": [
                {"type": "thinking", "thinking": "private reasoning"},
                {"type": "text", "text": "Which file?"},
                {"type": "tool_use", "id": "t1", "name": "Read", "input": {}},
            ],
            "usage": {
                "input_tokens": 10,
                "output_tokens": 5,
                "cache_read_input_tokens": 100,
                "cache_creation_input_tokens": 40,
                "cache_creation": {
                    "ephemeral_1h_input_tokens": 30,
                    "ephemeral_5m_input_tokens": 10,
                },
            },
        },
    }
    [turn] = [i for i in p.parse_record(record, "s1") if isinstance(i, p.Turn)]
    assert (turn.input_tokens, turn.output_tokens) == (10, 5)
    assert (turn.cache_read_tokens, turn.cache_creation_tokens) == (100, 40)
    assert turn.cache_write_1h_tokens == 30
    assert not hasattr(turn, "text")


ARTIFACT_COMMENT = """[Artifact comment sent to Claude]
Artifact: https://example.test/artifact/00000000
Comment thread: thread-1
Sent to Claude at: 2026-11-23T08:39:00Z

I sent you this comment from the artifact's comment thread. Please handle it in this session.

=== BEGIN ARTIFACT COMMENT abc123 ===
> make the header smaller
>
> and drop the dashes
=== END ARTIFACT COMMENT abc123 ===

The comment is anchored to the part of the artifact described below.
<comment-anchor-context source="artifact content: index.html">
Location: Header
</comment-anchor-context>

Answer this comment in its thread, not here."""


def test_an_artifact_comment_keeps_only_your_quoted_words():
    [prompt] = _prompts(_user(ARTIFACT_COMMENT))
    assert prompt.text == "make the header smaller\n\nand drop the dashes"
    assert prompt.own_text == "make the header smaller and drop the dashes"
    assert prompt.kind == "typed" and prompt.source == "artifact_comment"


def test_an_artifact_comment_without_its_quote_is_not_a_prompt():
    assert not _prompts(
        _user("[Artifact comment sent to Claude]\nArtifact: https://example.test/a")
    )


def test_the_apps_pull_request_note_is_not_a_prompt():
    record = _user(
        "A pull request was just created for this branch from the Claude Code UI: "
        "https://github.com/example/repo/pull/5 You don't need to create one."
    )
    assert not _prompts(record)


def test_a_reply_that_quotes_text_is_still_yours():
    record = _user("<!-- reply 1 -->\n> the old plan\nkeep the budget at $2 per task")
    [prompt] = _prompts(record)
    assert "keep the budget at $2 per task" in prompt.own_text


def test_non_english_text_is_kept_exactly():
    [prompt] = _prompts(
        _user("añade una página de inicio 日本語のテスト", promptSource="typed")
    )
    assert prompt.text == "añade una página de inicio 日本語のテスト"


def test_odd_records_never_crash_the_parser():
    """Unknown or damaged log lines are skipped."""
    p = _parse()
    odd = [
        None,
        "text",
        {},
        {"type": "assistant", "message": "not a dict"},
        {"type": "assistant", "message": {"id": "m", "usage": "none", "content": "x"}},
        {"type": "assistant", "message": {"id": "m", "usage": {"input_tokens": "5"}}},
        {"type": "user", "message": {"content": [None, 3, {"type": "text", "text": None}]}},
    ]
    for record in odd:
        p.parse_record(record, "s1")
    [turn] = [i for i in p.parse_record(odd[5], "s1") if isinstance(i, p.Turn)]
    assert turn.input_tokens == 0  # a count that is not a number counts as 0
