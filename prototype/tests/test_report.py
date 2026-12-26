# SPDX-License-Identifier: Apache-2.0
"""Ticket 08: the validation report from the event log. Start date: 2026-12-07
(day 1); week 1 is 7-13 December, week 2 is 14-20 December (Europe/Berlin)."""

import datetime as dt

import pytest

from .conftest import TZ

START = dt.date(2026, 12, 7)


def at(day: int, hour: int = 12, minute: int = 0) -> str:
    """ISO time on test day `day` (1 = start date), Berlin time."""
    d = START + dt.timedelta(days=day - 1)
    return dt.datetime(d.year, d.month, d.day, hour, minute, tzinfo=TZ).isoformat()


def log(h, type_, when, **fields):
    h.store.append_event({"type": type_, "time": when, **fields})


def capture(h, day, hour=12):
    when = at(day, hour)
    log(h, "capture_received", when, capture_id=f"c{day}-{hour}", captured_at=when)


def report(h, **params):
    r = h.client.get("/api/report", params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    return body, {c["id"]: c for c in body["checks"]}


def test_habit_passes_at_10_of_14_days(h):
    for day in [1, 2, 3, 4, 5, 8, 9, 10, 11, 12]:
        capture(h, day)
    capture(h, 1, hour=18)  # a second Capture on one day counts once
    _, checks = report(h)
    habit = checks["habit"]
    assert habit["overall"]["value"] == 10 and habit["overall"]["pass"] is True
    assert [w["value"] for w in habit["weeks"]] == [5, 5]
    assert [w["pass"] for w in habit["weeks"]] == [True, True]  # 5 of 7 is on track


def test_habit_fails_at_9_days_and_ignores_days_outside_the_window(h):
    for day in [0, 1, 2, 3, 4, 8, 9, 10, 11, 12, 15]:
        capture(h, day)
    _, checks = report(h)
    habit = checks["habit"]
    assert habit["overall"]["value"] == 9 and habit["overall"]["pass"] is False
    assert [w["value"] for w in habit["weeks"]] == [4, 5]
    assert habit["weeks"][0]["pass"] is False


def test_captures_count_by_captured_at_on_the_laptops_calendar(h):
    # Captured 23:30 in New York on 13 December is 05:30 on 14 December in Berlin: day 8, week 2.
    log(h, "capture_received", at(9), capture_id="ny", captured_at="2026-12-13T23:30:00-05:00")
    _, checks = report(h)
    assert [w["value"] for w in checks["habit"]["weeks"]] == [0, 1]


def reviewed(h, day, clean: int, fixed: int, deleted: int = 0):
    n = 0
    for _ in range(clean):
        n += 1
        log(h, "item_approved", at(day), proposal_id=f"d{day}~{n}", fixed=False)
    for _ in range(fixed):
        n += 1
        log(h, "item_fixed", at(day), proposal_id=f"d{day}~{n}", fix="move")
        log(h, "item_approved", at(day), proposal_id=f"d{day}~{n}", fixed=True)
    for _ in range(deleted):
        n += 1
        log(h, "item_fixed", at(day), proposal_id=f"d{day}~{n}", fix="delete")


def test_filing_passes_at_a_ratio_of_0_8(h):
    reviewed(h, 2, clean=4, fixed=1)
    _, checks = report(h)
    assert checks["filing"]["overall"]["value"] == pytest.approx(0.8)
    assert checks["filing"]["overall"]["pass"] is True


def test_filing_fails_below_0_8_and_deletes_count_as_fixes(h):
    reviewed(h, 2, clean=3, fixed=0, deleted=1)
    _, checks = report(h)
    assert checks["filing"]["overall"]["value"] == pytest.approx(0.75)
    assert checks["filing"]["overall"]["pass"] is False


def test_filing_shows_each_week(h):
    reviewed(h, 1, clean=1, fixed=1)
    reviewed(h, 9, clean=4, fixed=0)
    _, checks = report(h)
    assert [w["value"] for w in checks["filing"]["weeks"]] == [pytest.approx(0.5), pytest.approx(1.0)]


def test_filing_with_nothing_reviewed_has_no_value_and_does_not_pass(h):
    _, checks = report(h)
    assert checks["filing"]["overall"]["value"] is None
    assert checks["filing"]["overall"]["pass"] is False


def helped(h, day, n):
    for i in range(n):
        log(h, "helped", at(day, 10 + i), ask_id=f"a{day}-{i}")


def test_payoff_passes_at_3_in_each_week(h):
    helped(h, 3, 3)
    helped(h, 14, 3)
    _, checks = report(h)
    assert [w["value"] for w in checks["payoff"]["weeks"]] == [3, 3]
    assert checks["payoff"]["overall"]["pass"] is True


def test_payoff_fails_when_one_week_has_2(h):
    helped(h, 3, 5)
    helped(h, 14, 2)
    _, checks = report(h)
    assert checks["payoff"]["weeks"][1]["pass"] is False
    assert checks["payoff"]["overall"]["pass"] is False


def sooner(h, days):
    for i, day in enumerate(days):
        log(h, "wanted_sooner", at(day), capture_id=f"s{i}")


def test_waiting_passes_below_3_taps(h):
    sooner(h, [2, 10])
    _, checks = report(h)
    waiting = checks["waiting"]
    assert waiting["overall"]["value"] == 2 and waiting["overall"]["pass"] is True
    assert [w["value"] for w in waiting["weeks"]] == [1, 2]  # running count


def test_waiting_fails_at_3_taps(h):
    sooner(h, [2, 3, 10])
    _, checks = report(h)
    assert checks["waiting"]["overall"]["pass"] is False
    assert checks["waiting"]["weeks"][0]["pass"] is True  # 2 by the end of week 1: still below 3


def asks(h, day, spoken, typed):
    for i in range(spoken):
        log(h, "ask", at(day, 9, i), ask_id=f"s{day}-{i}", mode="spoken", channel="laptop")
    for i in range(typed):
        log(h, "ask", at(day, 10, i), ask_id=f"t{day}-{i}", mode="typed", channel="laptop")


def test_voice_passes_at_1_in_4_spoken(h):
    asks(h, 2, spoken=1, typed=3)
    _, checks = report(h)
    assert checks["voice"]["overall"]["value"] == pytest.approx(0.25)
    assert checks["voice"]["overall"]["pass"] is True


def test_voice_fails_at_1_in_5(h):
    asks(h, 2, spoken=1, typed=4)
    _, checks = report(h)
    assert checks["voice"]["overall"]["value"] == pytest.approx(0.2)
    assert checks["voice"]["overall"]["pass"] is False


def test_week_split_at_midnight_between_day_7_and_day_8(h):
    log(h, "helped", at(7, 23, 59), ask_id="late")
    log(h, "helped", at(8, 0, 0), ask_id="early")
    log(h, "helped", at(15, 0, 0), ask_id="after")  # outside the 14 days
    _, checks = report(h)
    assert [w["value"] for w in checks["payoff"]["weeks"]] == [1, 1]


def test_verdict(h):
    for day in range(1, 15):
        capture(h, day)
    reviewed(h, 2, clean=9, fixed=1)
    helped(h, 3, 3)
    helped(h, 10, 4)
    sooner(h, [2, 3, 4])
    asks(h, 2, spoken=0, typed=4)
    body, _ = report(h)
    verdict = body["verdict"]
    assert verdict["mvp"] is True
    assert verdict["wifi_only_sync_stays"] is False
    assert verdict["voice_in_first_mvp"] is False
    assert verdict["text"]


def test_the_start_date_can_be_overridden(h):
    capture(h, 1)  # 7 December
    body, checks = report(h, start="2026-12-08")
    assert body["start"] == "2026-12-08" and body["end"] == "2026-12-21"
    assert checks["habit"]["overall"]["value"] == 0


def test_without_a_start_date_the_report_says_so(h):
    h.config.validation_start = None
    r = h.client.get("/api/report")
    assert r.status_code == 422
    assert "start" in r.json()["error"]


def test_a_bad_start_date_is_refused(h):
    assert h.client.get("/api/report", params={"start": "soon"}).status_code == 422


def test_report_page_is_served(h):
    r = h.anon.get("/report")
    assert r.status_code == 200
    assert "/api/report" in r.text
