# SPDX-License-Identifier: Apache-2.0
"""Ticket 02: Processing files a typed Capture into proposals for the review."""

SEGMENTS = {
    "segments": [
        {"text": "Kitchen tiles will be white.", "language": "en"},
        {"text": "Order tiles", "language": "en"},
        {"text": "Maybe learn pottery.", "language": "en"},
    ],
}

FILING = {
    "language": "en",
    "items": [
        {
            "kind": "memory",
            "type": "decision",
            "text": "Kitchen tiles will be white.",
            "space": "kitchen-renovation",
            "people": ["Anna"],
            "things": ["tiles"],
            "importance": 2,
        },
        {
            "kind": "todo",
            "type": None,
            "text": "Order tiles",
            "space": "kitchen-renovation",
            "people": [],
            "things": ["tiles"],
            "importance": 3,
        },
        {
            "kind": "memory",
            "type": "idea",
            "text": "Maybe learn pottery.",
            "space": "unsure",
            "people": [],
            "things": [],
            "importance": 1,
        },
    ],
}


def test_worker_sends_text_spaces_today_and_capture_time(h):
    h.llm.filing_results = [
        {"segments": [{"text": "White tiles, order them", "language": "en"}]},
        {"language": "en", "items": []},
    ]
    h.hand_off_text("c1", "White tiles, order them", captured_at="2026-12-10T08:30:00+01:00")
    assert h.worker.run_once() == "c1"
    segment_call, classify_call = h.llm.file_calls
    prompt = classify_call.system + "\n" + classify_call.user
    assert "White tiles, order them" in segment_call.user
    for expected in ["Kitchen Renovation", "kitchen-renovation", "Project", "plans, costs and trades", "other rooms",
                     "Health", "Area", "family members' health", "unsure"]:
        assert expected in prompt
    assert "2026-12-10" in classify_call.system  # today
    assert "08:30" in segment_call.user  # the Capture's time
    assert "translat" in segment_call.system.lower()  # it tells the model not to translate
    assert classify_call.schema["properties"]["items"]["items"]["properties"]["space"]["enum"] == [
        "kitchen-renovation", "health", "unsure"]


def test_filing_prompt_keeps_a_whole_plan_together_and_resolves_dates():
    from onsaemiro.worker import FILING_SYSTEM

    text = FILING_SYSTEM.lower()
    assert "default to one memory for a whole plan" in text
    assert "a trip with several stops stays in one memory in the trip's space" in text
    assert "do not make one item per sentence" in text
    assert "resolve every relative date" in text
    # Generic prompts use the configured Spaces, not hardcoded examples.
    assert "projects" not in text and "client-work" not in text


def test_proposals_are_created_from_the_models_output(h):
    h.llm.filing_results = [SEGMENTS, FILING]
    h.hand_off_text("c1", "White tiles")
    h.worker.run_once()
    r = h.client.get("/api/review")
    assert r.status_code == 200
    [capture] = r.json()["captures"]
    assert capture["capture_id"] == "c1"
    assert capture["transcript"] == "White tiles"
    assert capture["captured_at"] == "2026-12-10T08:30:00+01:00"
    assert capture["processed_at"] is not None
    assert capture["status"] == "processed"
    props = capture["proposals"]
    assert [(p["kind"], p["type"], p["space"]) for p in props] == [
        ("memory", "decision", "kitchen-renovation"),
        ("todo", None, "kitchen-renovation"),
        ("memory", "idea", "unsure"),
    ]
    first = props[0]
    assert first["text"] == "Kitchen tiles will be white."
    assert first["people"] == ["Anna"]
    assert first["things"] == ["tiles"]
    assert first["importance"] == 2
    assert first["language"] == "en"
    assert first["id"]
    assert len({p["id"] for p in props}) == 3


def test_unsure_is_kept(h):
    h.llm.filing_results = [SEGMENTS, FILING]
    h.hand_off_text("c1")
    h.worker.run_once()
    props = h.client.get("/api/review").json()["captures"][0]["proposals"]
    assert props[2]["space"] == "unsure"


def test_language_is_kept_as_given(h):
    german = {
        "language": "de",
        "items": [{"kind": "memory", "type": "fact", "text": "Die Fliesen sind weiß.", "space": "kitchen-renovation",
                   "people": [], "things": [], "importance": 2}],
    }
    h.llm.filing_results = [{"segments": [{"text": "Die Fliesen sind weiß", "language": "de"}]}, german]
    h.hand_off_text("c1", "Die Fliesen sind weiß")
    h.worker.run_once()
    [p] = h.client.get("/api/review").json()["captures"][0]["proposals"]
    assert p["text"] == "Die Fliesen sind weiß."
    assert p["language"] == "de"
    assert h.store.get_capture("c1").language == "de"


def test_events_and_processed_at_are_recorded(h):
    h.llm.filing_results = [SEGMENTS, FILING]
    h.hand_off_text("c1", captured_at="2026-12-10T08:30:00+01:00")
    h.clock.advance(minutes=5)
    h.worker.run_once()
    assert len(h.events("item_proposed")) == 3
    [done] = h.events("capture_processed")
    assert done["capture_id"] == "c1"
    assert done["wait_seconds"] == 35 * 60  # 08:30 captured, 09:05 filed
    meta = h.store.get_capture("c1")
    assert meta.status == "processed"
    assert meta.processed_at == h.clock.now()
    assert h.anon.get("/api/health").json()["captures_waiting"] == 0


def test_waiting_captures_are_processed_oldest_first_and_then_nothing(h):
    h.hand_off_text("b", captured_at="2026-12-10T08:40:00+01:00")
    h.hand_off_text("a", captured_at="2026-12-10T08:10:00+01:00")
    assert h.worker.run_once() == "a"
    assert h.worker.run_once() == "b"
    assert h.worker.run_once() is None


def test_review_page_is_served(h):
    r = h.anon.get("/review")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "/api/review" in r.text
