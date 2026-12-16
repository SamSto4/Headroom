"""Search over past prompts: keywords, meaning (with a stand-in model) and how they are joined.
Made-up store only; the real model (BGE-small through fastembed) is optional and not used here."""

import sqlite3

import pytest

from headroom import cli, store
from headroom.ingest.parse import Prompt, Turn
from headroom.memory import search
from headroom.rubric.history import score_history

TASKS = {
    "t1": "Fix the login page in src/auth/login.tsx: the sign in button does nothing; done when it signs in",
    "t2": "Add a dark mode toggle to src/settings/page.tsx using the theme hook; done when it switches",
    "t3": "Write tests for the CSV parser in src/parse.py so empty rows are skipped",
    "t4": "lets make a web page",
}


def make_store(tmp_path, tasks=TASKS):
    conn = store.connect(tmp_path / store.DB_NAME)
    for n, (uuid, text) in enumerate(tasks.items()):
        ts = f"2026-05-0{n + 1}T10:00:00.000Z"
        store.save(conn, Prompt(uuid, f"chat-{uuid}", ts, "typed", "typed", text, text))
        store.save(conn, Turn(f"r-{uuid}", f"chat-{uuid}", ts.replace("10:00", "10:01"), "m", None, 1, 1, 0, 0, 0, False))
    score_history(conn)
    return conn


# A stand-in for the meaning model: each text becomes counts of a few topic words, so "sign-in
# screen" lands near the login task without sharing a word with it.
TOPICS = [("login", "sign", "auth"), ("dark", "theme", "colour"), ("test", "parser", "csv")]


class FakeModel:
    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, texts):
        self.calls.append(list(texts))
        return [[float(sum(w in t.lower() for w in topic)) + 0.01 for topic in TOPICS] for t in texts]


def test_keywords_find_exact_words_like_file_names(tmp_path):
    conn = make_store(tmp_path)
    result = search.search(conn, "parse.py", meaning="off")
    assert [h.episode.uuid for h in result.hits] == ["t3"]
    assert (result.hits[0].keyword_rank, result.hits[0].meaning_rank) == (1, None)
    assert result.meaning == "off"
    assert search.search(conn, "zebra quantum", meaning="off").hits == []


def test_anything_typed_is_read_as_words_never_as_search_syntax(tmp_path):
    conn = make_store(tmp_path)
    for query in ('"', "AND", "NEAR(login page)", "login*", "body:login", "' OR 1=1 --", "", "   ", "é 日本", "x" * 5000):
        search.search(conn, query, meaning="off")  # never raises
    # Any of the words counts, case aside; the task with the most of them comes first.
    assert search.search(conn, "LOGIN AND page", meaning="off").hits[0].episode.uuid == "t1"


def test_words_in_any_language_are_found(tmp_path):
    conn = make_store(tmp_path, {"u1": "Fix the café menu page", "u2": "Fix the parser Müller wrote", "u3": "Fix the m key binding", "u4": "Fix 翻訳 日本語 ページ"})
    assert len(search.build(conn)) == 4  # all four are tasks, so all four are searched
    for query, want in (("café", "u1"), ("cafe", "u1"), ("Müller", "u2"), ("muller", "u2"), ("日本語", "u4")):
        assert [h.episode.uuid for h in search.search(conn, query, meaning="off").hits] == [want], query


def test_meaning_finds_a_task_that_shares_no_word_and_only_close_ones(tmp_path):
    conn = make_store(tmp_path)
    model = FakeModel()
    result = search.search(conn, "authentication screen", embedder=model)
    assert result.meaning == "on"
    # Only the login task is close enough; the others score under MIN_SIMILARITY.
    assert [(h.episode.uuid, h.keyword_rank, h.meaning_rank) for h in result.hits] == [("t1", None, 1)]


def test_both_rankings_are_joined_by_reciprocal_rank_fusion(tmp_path):
    conn = make_store(tmp_path)
    model = FakeModel()
    both = search.search(conn, "login auth", embedder=model)
    assert both.hits[0].episode.uuid == "t1"
    assert both.hits[0].score == round(2 / (search.RRF_K + 1), 6)  # first on both lists
    # A task second on both lists beats one first on one list only.
    first_once = [{"score": 1 / (search.RRF_K + 1)}]
    second_twice = 2 / (search.RRF_K + 2)
    assert second_twice > first_once[0]["score"]


def test_vectors_are_made_once_and_again_only_when_the_words_change(tmp_path):
    conn = make_store(tmp_path)
    model = FakeModel()
    fresh = search.search(conn, "authentication screen", embedder=model, data=tmp_path)
    cached = search.search(conn, "authentication screen", embedder=model, data=tmp_path)
    assert [(h.episode.uuid, h.meaning_rank) for h in cached.hits] == [(h.episode.uuid, h.meaning_rank) for h in fresh.hits] == [("t1", 1)]
    model.calls.clear()
    search.search(conn, "login", embedder=model, data=tmp_path)
    assert model.calls == [["login"]]
    model.calls.clear()
    (tmp_path / search.VECTORS_FILE).unlink()
    search.search(conn, "login", embedder=model, data=tmp_path)
    assert sorted(model.calls[0]) == sorted(TASKS.values())  # every task, once
    model.calls.clear()
    search.search(conn, "theme", embedder=model, data=tmp_path)
    assert model.calls == [["theme"]]  # only the query: the tasks came from the cache
    conn.execute("UPDATE prompts SET own_text = 'Fix the logout button' WHERE uuid = 't1'")
    model.calls.clear()
    search.search(conn, "theme", embedder=model, data=tmp_path)
    assert model.calls == [["Fix the logout button"], ["theme"]]
    assert sqlite3.connect(tmp_path / search.VECTORS_FILE).execute("SELECT COUNT(*) FROM vectors").fetchone()[0] == 4


def test_the_cache_is_kept_per_model_and_loses_prompts_no_longer_stored(tmp_path):
    conn = make_store(tmp_path)
    episodes = search.build(conn)
    cache = tmp_path / search.VECTORS_FILE
    model = FakeModel()
    search.meaning_ranking(episodes, "login", model, cache, model="A")
    model.calls.clear()
    search.meaning_ranking(episodes, "login", model, cache, model="B")
    assert len(model.calls[0]) == 4  # another model: every task again
    search.meaning_ranking([e for e in episodes if e.uuid == "t1"], "login", model, cache, model="A", keep={"t1"})
    assert sqlite3.connect(cache).execute("SELECT DISTINCT uuid FROM vectors").fetchall() == [("t1",)]  # both models
    assert search._cosine([1.0, 0.0], [1.0, 0.0, 5.0]) == 0.0  # vectors of two sizes never compare


def test_a_damaged_cache_is_started_again(tmp_path):
    conn = make_store(tmp_path)
    (tmp_path / search.VECTORS_FILE).write_bytes(b"not a database at all, just junk bytes")
    result = search.search(conn, "authentication screen", embedder=FakeModel(), data=tmp_path)
    assert result.meaning == "on" and result.hits[0].episode.uuid == "t1"
    assert (tmp_path / (search.VECTORS_FILE + ".damaged")).exists()
    # A row that cannot be read is made again.
    db = sqlite3.connect(tmp_path / search.VECTORS_FILE)
    db.execute("UPDATE vectors SET vector = x'010203' WHERE uuid = 't1'")
    db.commit()
    model = FakeModel()
    again = search.search(conn, "authentication screen", embedder=model, data=tmp_path)
    assert again.hits[0].episode.uuid == "t1" and model.calls[0] == [TASKS["t1"]]


def test_a_rebuild_deletes_the_vectors_with_the_store(tmp_path):
    from headroom.ingest import reader

    (tmp_path / search.VECTORS_FILE).write_bytes(b"x")
    reader._delete_db(tmp_path / store.DB_NAME)
    assert not (tmp_path / search.VECTORS_FILE).exists()


def test_a_failing_model_falls_back_to_keywords(tmp_path):
    conn = make_store(tmp_path)

    def broken(texts):
        raise RuntimeError("no model")

    result = search.search(conn, "login", embedder=broken)
    assert [h.episode.uuid for h in result.hits] == ["t1"]
    assert result.meaning.startswith("meaning search failed")
    wrong_count = search.search(conn, "login", embedder=lambda texts: [[1.0]])
    assert wrong_count.meaning.startswith("meaning search failed")


def test_without_fastembed_search_says_keywords_only(tmp_path, monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_fastembed(name, *args, **kwargs):
        if name == "fastembed":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_fastembed)
    embedder, why = search.default_embedder(tmp_path)
    assert embedder is None and "fastembed" in why
    assert "uv tool install" in why and "headroom[memory]" in why and "pip" not in why
    result = search.search(make_store(tmp_path), "login", data=tmp_path)
    assert [h.episode.uuid for h in result.hits] == ["t1"] and "fastembed" in result.meaning


def test_a_stronger_prompt_for_a_similar_task(tmp_path):
    conn = make_store(tmp_path, {**TASKS, "t5": "make a login page"})
    # Scoring v5: t5 scored 1.2; t1 (3.7) is the login task that scored higher, t4 (0) is not stronger.
    found = search.search(conn, "make a login page", meaning="off", exclude="t5", min_score=3.5)
    assert found.hits[0].episode.uuid == "t1"
    assert "t4" not in [h.episode.uuid for h in found.hits]
    assert all((h.episode.score10 or 0) >= 3.5 for h in found.hits)
    # The score filter comes before the limit: the best stronger task is still found.
    assert [h.episode.uuid for h in search.search(conn, "make a login page", meaning="off", min_score=3.5, limit=1).hits] == ["t1"]
    # exclude leaves out a task that would otherwise come first.
    assert "t1" not in [h.episode.uuid for h in search.search(conn, "login", meaning="off", exclude="t1").hits]


def test_limit_and_a_stable_order(tmp_path):
    conn = make_store(tmp_path)
    first = [h.episode.uuid for h in search.search(conn, "src done", meaning="off", limit=2).hits]
    assert len(first) == 2
    assert [h.episode.uuid for h in search.search(conn, "src done", meaning="off", limit=2).hits] == first
    assert search.search(conn, "src", meaning="off", limit=0).hits == []


def test_the_report_shows_the_users_own_tasks_shortened(tmp_path):
    conn = make_store(tmp_path)
    text = search.report(search.search(conn, "login", meaning="off"), width=30)
    assert "2026-05-01" in text and "/10" in text and "..." in text
    escapes = make_store(tmp_path / "x", {"e1": "Fix the login \x1b[31mred\x07 page\x08"}) if (tmp_path / "x").mkdir() is None else None
    shown = search.report(search.search(escapes, "login", meaning="off"))
    assert "\x1b" not in shown and "\x07" not in shown and "\x08" not in shown
    assert "Search: keywords only (off)." in text
    assert "No past task matches" in search.report(search.Result([], "on"))


def test_the_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(search, "load", lambda query, limit: search.Result([], f"q={query} n={limit}"))
    monkeypatch.setattr(search, "get_model", lambda: "model fetched")
    assert cli.main(["search", "login", "page", "--limit", "3"]) == 0
    assert "q=login page n=3" in capsys.readouterr().out
    assert cli.main(["search", "x", "--limit", "0"]) == 2
    capsys.readouterr()
    assert cli.main(["search", "--get-model"]) == 0
    assert capsys.readouterr().out == "model fetched\n"
    assert cli.main(["search"]) == 2


def test_the_model_is_never_downloaded_unless_asked(tmp_path, monkeypatch):
    import sys
    import types

    seen = []

    class FakeTextEmbedding:
        def __init__(self, name, cache_dir=None, local_files_only=False, **kwargs):
            seen.append((name, cache_dir, local_files_only))
            if local_files_only:
                raise FileNotFoundError("not downloaded")

        def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=FakeTextEmbedding))
    embedder, why = search.default_embedder(tmp_path)
    assert embedder is None and "--get-model" in why
    assert seen[-1] == (search.MODEL, str(tmp_path / search.MODELS_DIR), True)
    assert search.get_model(tmp_path).startswith("The meaning model is ready")
    assert seen[-1][2] is False  # the download was asked for


@pytest.mark.parametrize("query", ["src/auth/login.tsx", "login.tsx"])
def test_a_path_is_one_word(tmp_path, query):
    conn = make_store(tmp_path)
    assert [h.episode.uuid for h in search.search(conn, query, meaning="off").hits] == ["t1"]
