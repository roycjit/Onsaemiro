# SPDX-License-Identifier: Apache-2.0
"""Ticket 03: typed Ask on the laptop."""

import datetime as dt

import pytest

from onsaemiro.models import Memory
from onsaemiro.store import render_memory


def seed(fh, space, mem_id, text, created, filename=None):
    path = fh.library_dir / "Spaces" / space / (filename or f"{mem_id}.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        render_memory(Memory(id=mem_id, type="fact", space=space, text=text, created=created, language="en")),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def seeded(fh):
    seed(fh, "kitchen-renovation", "m-k2", "The plumber is Jonas.", dt.date(2026, 12, 3))
    seed(fh, "kitchen-renovation", "m-k1", "Kitchen tiles will be white.", dt.date(2026, 12, 1))
    seed(fh, "health", "m-h1", "I sleep better without evening training.", dt.date(2026, 12, 2))
    return fh


def ask(h, question="What colour are the tiles?", conversation="conv-1", space="kitchen-renovation", **extra):
    data = {"space_id": space, "conversation_id": conversation, "channel": "laptop", "mode": "typed", "question": question}
    data.update(extra)
    return h.client.post("/api/ask", data=data)


def test_prefix_is_rebuilt_only_when_memories_change(seeded, monkeypatch):
    import onsaemiro.ask as ask_mod

    calls = {"n": 0}
    real = ask_mod.build_prefix

    def counting(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(ask_mod, "build_prefix", counting)
    seeded.llm.answer_results = [
        {"answer": "White.", "language": "en", "memory_ids": ["m-k1"]},
        {"answer": "White.", "language": "en", "memory_ids": ["m-k1"]},
        {"answer": "Dark green.", "language": "en", "memory_ids": ["m-k1"]},
    ]
    ask(seeded, "Q1")
    ask(seeded, "Q2")
    assert calls["n"] == 1  # the unchanged prefix was reused
    path = seeded.library_dir / "Spaces" / "kitchen-renovation" / "m-k1.md"
    path.write_text(path.read_text(encoding="utf-8").replace("white", "dark green"), encoding="utf-8")
    ask(seeded, "Q3")
    assert calls["n"] == 2
    assert "dark green" in seeded.llm.answer_calls[2].prefix


def test_preload_sends_the_spaces_prefix_and_returns(seeded):
    r = seeded.client.post("/api/ask/preload", json={"space_id": "kitchen-renovation", "conversation_id": "conv-1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    [prefix] = seeded.llm.preload_calls
    assert "Kitchen tiles will be white." in prefix
    assert "The plumber is Jonas." in prefix
    assert "evening training" not in prefix
    assert len(seeded.events("preload")) == 1


def test_prefix_holds_instructions_and_memories_oldest_first_with_dates(seeded):
    ask(seeded)
    prefix = seeded.llm.answer_calls[0].prefix
    assert prefix.index("Kitchen tiles will be white.") < prefix.index("The plumber is Jonas.")
    assert "2026-12-01" in prefix and "2026-12-03" in prefix
    assert "[m-k1]" in prefix
    lowered = prefix.lower()
    assert "only" in lowered and "plainly" in lowered  # answer only from these; say plainly when not covered
    assert "language" in lowered
    assert "how to reply" in lowered and "exact words" in lowered  # give concrete wording for advice questions
    assert "do not add extra details from other memories" in lowered
    assert "including refusals" in lowered
    assert "do not invent a quoted line" in lowered
    assert "cite in memory_ids" in lowered


def test_typed_ask_returns_answer_language_and_memories_used(seeded):
    seeded.llm.answer_results = [{"answer": "They will be white.", "language": "en", "memory_ids": ["m-k1", "m-zzz"]}]
    r = ask(seeded)
    assert r.status_code == 200
    body = r.json()
    assert body["ask_id"]
    assert body["answer"] == "They will be white."
    assert body["language"] == "en"
    assert body["memory_ids"] == ["m-k1"]  # ids not in the Space are dropped
    assert body["memories_used"][0]["text"] == "Kitchen tiles will be white."
    assert body["truncated"] is False
    assert body["speech"] is None
    assert seeded.llm.answer_calls[0].question == "What colour are the tiles?"


def test_only_the_chosen_spaces_memories_reach_the_model(seeded):
    ask(seeded, space="health", question="How do I sleep?")
    prefix = seeded.llm.answer_calls[0].prefix
    assert "evening training" in prefix
    assert "tiles" not in prefix


def test_two_turns_send_an_identical_prefix_and_the_history(seeded):
    seeded.llm.answer_results = [
        {"answer": "White.", "language": "en", "memory_ids": ["m-k1"]},
        {"answer": "Jonas.", "language": "en", "memory_ids": ["m-k2"]},
    ]
    ask(seeded, "What colour are the tiles?")
    ask(seeded, "And who is the plumber?")
    first, second = seeded.llm.answer_calls
    assert first.prefix == second.prefix
    assert first.history == []
    assert [(t.question, t.answer) for t in second.history] == [("What colour are the tiles?", "White.")]


def test_split_sentences_does_not_split_a_german_date():
    from onsaemiro.ask import split_sentences

    parts = split_sentences("Der Zug fährt am 12. Juni um 08:15 ab. Er verlässt Gleis 7.")
    assert parts == ["Der Zug fährt am 12 Juni um 08:15 ab.", "Er verlässt Gleis 7."]


def test_a_new_conversation_starts_without_history(seeded):
    ask(seeded, conversation="a")
    ask(seeded, conversation="b")
    assert seeded.llm.answer_calls[1].history == []


def test_an_edit_made_in_a_memory_file_shows_up_in_the_next_ask(seeded):
    ask(seeded)
    path = seeded.library_dir / "Spaces" / "kitchen-renovation" / "m-k1.md"
    path.write_text(path.read_text(encoding="utf-8").replace("white", "dark green"), encoding="utf-8")
    ask(seeded, "Tiles again?")
    assert "Kitchen tiles will be dark green." in seeded.llm.answer_calls[1].prefix


def test_a_memory_written_by_hand_without_front_matter_counts(seeded):
    (seeded.library_dir / "Spaces" / "kitchen-renovation" / "note.md").write_text("Oven goes left.", encoding="utf-8")
    ask(seeded)
    assert "Oven goes left." in seeded.llm.answer_calls[0].prefix


def test_answer_language_follows_the_model(seeded):
    seeded.llm.answer_results = [{"answer": "Sie sind weiß.", "language": "de", "memory_ids": []}]
    body = ask(seeded, "Welche Farbe haben die Fliesen?").json()
    assert body["language"] == "de"


def test_when_a_space_does_not_fit_the_newest_memories_are_used(seeded):
    for i in range(30):
        seed(seeded, "kitchen-renovation", f"m-x{i:02d}", f"Filler memory number {i} " + "word " * 40,
             dt.date(2026, 11, 1) + dt.timedelta(days=i))
    seeded.config.num_ctx = 1500
    body = ask(seeded).json()
    assert body["truncated"] is True
    assert body["memories_in_prefix"] < body["memories_in_space"] == 32
    prefix = seeded.llm.answer_calls[0].prefix
    assert "The plumber is Jonas." in prefix  # newest kept
    assert "Filler memory number 0 " not in prefix  # oldest dropped


def test_ask_is_logged_and_never_filed(seeded):
    ask(seeded)
    [event] = seeded.events("ask")
    assert event["channel"] == "laptop"
    assert event["mode"] == "typed"
    assert event["space"] == "kitchen-renovation"
    assert seeded.events("capture_received") == []
    assert seeded.anon.get("/api/health").json()["captures_waiting"] == 0
    assert seeded.client.get("/api/review").json()["captures"] == []
    assert not any((seeded.library_dir / "captures").iterdir())


def test_this_helped_logs_one_event(seeded):
    ask_id = ask(seeded).json()["ask_id"]
    r = seeded.client.post(f"/api/ask/{ask_id}/helped")
    assert r.status_code == 200
    seeded.client.post(f"/api/ask/{ask_id}/helped")  # a second tap counts once
    [event] = seeded.events("helped")
    assert event["ask_id"] == ask_id


def test_this_helped_for_an_unknown_ask_is_refused(seeded):
    assert seeded.client.post("/api/ask/nope/helped").status_code == 404
    assert seeded.events("helped") == []


@pytest.mark.parametrize(
    "change",
    [
        {"space_id": "nope"},
        {"channel": "watch"},
        {"mode": "sung"},
        {"question": "  "},
        {"conversation_id": ""},
    ],
)
def test_bad_ask_requests_are_refused(seeded, change):
    r = ask(seeded, **change)
    assert r.status_code in (404, 422)
    assert r.json()["error"]
    assert seeded.events("ask") == []


def test_preload_of_an_unknown_space_is_refused(seeded):
    r = seeded.client.post("/api/ask/preload", json={"space_id": "nope", "conversation_id": "c"})
    assert r.status_code == 404


def test_ask_page_is_served(fh):
    r = fh.anon.get("/ask")
    assert r.status_code == 200
    assert "/api/ask/preload" in r.text


def test_speak_refuses_overlong_text(seeded):
    r = seeded.client.post("/api/speak", json={"text": "word " * 2000, "language": "en"})
    assert r.status_code == 422
    assert r.json()["error"]


def test_ask_all_spaces_uses_memories_from_every_space(seeded):
    seeded.llm.answer_results = [{"answer": "Both are in the Library.", "language": "en",
                                  "memory_ids": ["m-k1", "m-h1"]}]
    r = seeded.client.post("/api/ask", data={
        "space_id": "all", "conversation_id": "all-1", "channel": "laptop", "mode": "typed",
        "question": "What do you know?",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "Both are in the Library."
    prefix = seeded.llm.answer_calls[0].prefix
    assert "All Spaces" in prefix
    assert "Kitchen tiles will be white." in prefix
    assert "I sleep better without evening training." in prefix
    assert "[kitchen-renovation]" in prefix and "[health]" in prefix
    assert set(body["memory_ids"]) == {"m-k1", "m-h1"}
