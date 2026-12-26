# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the narrow filing guardrails (mixed-language repair, anaphora merge)."""

from __future__ import annotations

from companion.adapters.fakes import FakeLanguageModel
from companion.filing_guard import (
    find_translated_items,
    guard_filing,
    is_anaphoric_pair,
    is_mixed_language,
    merge_anaphora,
    split_compound_todos,
)
from companion.models import FiledItem, Filing


def _item(**kw):
    base = dict(kind="memory", type="fact", text="x", space="work", people=[], things=[], importance=2, language="de")
    base.update(kw)
    return FiledItem(**base)


def test_mixed_language_detection_and_translated_item_trigger():
    capture = "Work: next step is to send the revised offer by Wednesday. Außerdem muss ich meinen Parkausweis verlängern, aber ich weiß nicht, wohin das gehört."
    assert is_mixed_language(capture)
    filing = Filing(language="en", items=[
        _item(text="Send the revised offer by Wednesday.", language="en"),
        _item(text="Extend my parking permit.", language="en", space="unsure"),
    ])
    assert find_translated_items(capture, filing) == [1]

    good = Filing(language="en", items=[
        _item(text="Send the revised offer by Wednesday.", language="en"),
        _item(text="Ich muss meinen Parkausweis verlängern.", language="de", space="unsure"),
    ])
    assert find_translated_items(capture, good) == []


def test_anaphora_pair_merges_into_one_decision_memory():
    a = _item(text="Für Work hat die Kundin gewünscht, dass die Rechnungsansicht vereinfacht wird.",
              type="preference", people=["Kundin"], things=["Work", "Rechnungsansicht"])
    b = _item(text="Wir haben entschieden, das im nächsten Sprint umzusetzen.",
              type="decision", things=["Work", "Rechnungsansicht", "nächsten Sprint"])
    todo = _item(kind="todo", type=None, text="Ich muss bis Montag die neue Freigabe anfordern.",
                 things=["Freigabe"])
    filing = Filing(language="de", items=[a, b, todo])
    assert is_anaphoric_pair(a, b)
    merged = merge_anaphora(filing)
    assert len(merged.items) == 2
    memory = merged.items[0]
    assert memory.kind == "memory" and memory.type == "decision"
    assert "Rechnungsansicht" in memory.text and "nächsten Sprint" in memory.text
    assert memory.people == ["Kundin"]
    assert "Rechnungsansicht" in memory.things
    assert merged.items[1].kind == "todo"


def test_guard_filing_repairs_only_translated_language_fields():
    capture = "For the trip, I booked the train. Außerdem muss ich meinen Parkausweis verlängern."
    original = Filing(language="en", items=[
        _item(text="Booked the train.", language="en", space="travel", things=["train"]),
        _item(text="Extend my parking permit.", language="en", space="unsure",
              people=["me"], things=["parking permit"], importance=3),
    ])
    repaired_raw = {
        "language": "en",
        "items": [
            {"text": "Booked the train.", "language": "en", "kind": "memory", "type": "fact",
             "space": "travel", "people": [], "things": ["train"], "importance": 2},
            {"text": "Ich muss meinen Parkausweis verlängern.", "language": "de", "kind": "memory",
             "type": "fact", "space": "travel", "people": [], "things": ["changed"],
             "importance": 1},
        ],
    }
    llm = FakeLanguageModel()
    llm.filing_results = [repaired_raw]
    out = guard_filing(llm, original, capture, ["travel", "unsure"])
    assert len(llm.file_calls) == 1
    assert out.items[1].text == "Ich muss meinen Parkausweis verlängern."
    assert out.items[1].language == "de"
    # Only text/language are adopted from the repair; structure stays original.
    assert out.items[1].space == "unsure"
    assert out.items[1].things == ["parking permit"]
    assert out.items[1].importance == 3


def test_compound_todo_splits_into_two_todos_with_tags():
    todo = _item(kind="todo", type=None, language="en", space="travel",
                 text="Book the hotel in Lisbon before Friday and pack the rain jacket.",
                 things=["hotel in Lisbon", "rain jacket"])
    filing = Filing(language="en", items=[todo])
    out = split_compound_todos(filing)
    assert [i.text for i in out.items] == [
        "Book the hotel in Lisbon before Friday",
        "Pack the rain jacket.",
    ]
    assert all(i.kind == "todo" and i.type is None for i in out.items)
    assert out.items[0].things == ["hotel in Lisbon"]
    assert out.items[1].things == ["rain jacket"]

    german = _item(kind="todo", type=None, language="de", space="admin",
                   text="Ruf morgen die Buchhaltung an und schick die Spendenbescheinigung.")
    out = split_compound_todos(Filing(language="de", items=[german]))
    assert len(out.items) == 2
    assert "Buchhaltung" in out.items[0].text
    assert "Spendenbescheinigung" in out.items[1].text


def test_guard_filing_keeps_original_when_repair_fails():
    capture = "For the trip, I booked the train. Außerdem muss ich meinen Parkausweis verlängern."
    original = Filing(language="en", items=[
        _item(text="Extend my parking permit.", language="en", space="unsure", things=["parking permit"]),
    ])
    llm = FakeLanguageModel()
    llm.filing_results = [RuntimeError("down")]
    out = guard_filing(llm, original, capture, ["travel", "unsure"])
    assert out.model_dump() == original.model_dump()


def test_a_memory_with_remember_fact_and_action_splits_into_two_items():
    from companion.filing_guard import split_memory_actions

    memory = _item(
        kind="memory", type="fact", language="en", space="unsure",
        text="I need to remember that the building access code changes every quarter, and I should ask facilities for the new code on Monday.",
        things=["building access code", "facilities"],
    )
    out = split_memory_actions(Filing(language="en", items=[memory]))
    assert len(out.items) == 2
    fact, todo = out.items
    assert fact.kind == "memory" and fact.type == "fact"
    assert fact.text == "The building access code changes every quarter."
    assert todo.kind == "todo" and todo.type is None
    assert todo.text == "Ask facilities for the new code on Monday."
    assert todo.space == "unsure" and todo.language == "en"
    assert todo.importance == memory.importance


def test_a_declarative_state_is_a_fact_not_a_preference():
    from companion.filing_guard import normalize_memory_types

    state = _item(kind="memory", type="preference", language="en", space="unsure",
                  text="My favorite sandwich place is closed on Sundays.")
    like = _item(kind="memory", type="preference", language="en", space="learning",
                 text="I prefer short courses with practical exercises over long lectures.")
    out = normalize_memory_types(Filing(language="en", items=[state, like]))
    assert out.items[0].type == "fact"
    assert out.items[1].type == "preference"


def test_a_rewritten_mixed_language_item_counts_as_translated():
    capture = ("Work: next step is to send the revised offer to the client by Wednesday. "
               "Außerdem muss ich meinen Parkausweis verlängern, aber ich weiß nicht, wohin das gehört.")
    rewritten = Filing(language="en", items=[
        _item(text="Send the revised offer to the client by Wednesday.", language="en"),
        _item(text="Erweitern Sie meinen Parkausweis, aber ich weiß nicht, wohin das gehört.",
              language="de", space="unsure"),
    ])
    assert find_translated_items(capture, rewritten) == [1]


def test_guard_restores_the_verbatim_capture_sentence_if_repair_still_rewrites():
    capture = ("Work: next step is to send the revised offer to the client by Wednesday. "
               "Außerdem muss ich meinen Parkausweis verlängern, aber ich weiß nicht, wohin das gehört.")
    original = Filing(language="en", items=[
        _item(text="Send the revised offer to the client by Wednesday.", language="en", space="work"),
        _item(text="Erweitern Sie meinen Parkausweis, aber ich weiß nicht, wohin das gehört.",
              language="de", space="unsure"),
    ])
    still_rewritten = {
        "language": "en",
        "items": [
            {"text": "Send the revised offer to the client by Wednesday.", "language": "en", "kind": "todo",
             "type": None, "space": "work", "people": [], "things": [], "importance": 2},
            {"text": "Erstrecke meine Parkausweisverlängerung, aber ich weiß nicht, wohin das gehört.",
             "language": "de", "kind": "todo", "type": None, "space": "unsure",
             "people": [], "things": [], "importance": 2},
        ],
    }
    llm = FakeLanguageModel()
    llm.filing_results = [still_rewritten]
    out = guard_filing(llm, original, capture, ["work", "unsure"])
    assert "muss ich meinen Parkausweis verlängern" in out.items[1].text
    assert out.items[1].language == "de"


def test_top_language_follows_the_first_item_language():
    from companion.filing_guard import normalize_top_language

    filing = Filing(language="en", items=[
        _item(text="Ich habe die Entscheidung getroffen, dass der Companion lokal laufen soll.",
              language="de", space="app-project"),
        _item(kind="todo", type=None, text="Buy a new microphone for Work tomorrow.",
              language="en", space="work"),
    ])
    assert normalize_top_language(filing).language == "de"

    flipped = Filing(language="de", items=[
        _item(kind="todo", type=None, text="Send the revised offer to the client by Wednesday.",
              language="en", space="work"),
        _item(kind="todo", type=None, language="de", space="unsure",
              text="Außerdem muss ich meinen Parkausweis verlängern, aber ich weiß nicht, wohin das gehört."),
    ])
    assert normalize_top_language(flipped).language == "en"


def test_a_todo_with_background_fact_splits_into_memory_and_todo():
    from companion.filing_guard import split_todo_background

    todo = _item(kind="todo", type=None, language="en", space="work",
                 text="Meeting with Anna from Work: she wants the prototype demo on Friday. I will prepare three slides.",
                 people=["Anna"], things=["Work", "prototype demo", "three slides"])
    out = split_todo_background(Filing(language="en", items=[todo]))
    assert [i.kind for i in out.items] == ["memory", "todo"]
    memory, action = out.items
    assert memory.type == "fact"
    assert "prototype demo on Friday" in memory.text
    assert action.text == "I will prepare three slides."
    assert action.things == ["three slides"]


