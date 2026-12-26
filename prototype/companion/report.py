# SPDX-License-Identifier: Apache-2.0
"""The validation report: the five checks for week 1 and week 2, from the event
log alone. Day 1 is the start date; days are calendar days on the laptop."""

from __future__ import annotations

import datetime as dt

EPS = 1e-9


def _local_date(iso: str, tz: dt.tzinfo) -> dt.date | None:
    try:
        when = dt.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=tz)
    return when.astimezone(tz).date()


def _week(day: dt.date | None, start: dt.date) -> int | None:
    if day is None:
        return None
    n = (day - start).days
    if 0 <= n < 7:
        return 1
    if 7 <= n < 14:
        return 2
    return None


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def _fmt_ratio(value: float | None, num: int, den: int) -> str:
    return "nothing yet" if value is None else f"{value:.2f} ({num} of {den})"


def compute(events: list[dict], start: dt.date, tz: dt.tzinfo) -> dict:
    end = start + dt.timedelta(days=13)

    def week_of_time(e: dict) -> int | None:
        return _week(_local_date(e.get("time"), tz), start)

    # Habit: days with at least one Capture, by captured-at.
    days = {1: set(), 2: set()}
    for e in events:
        if e.get("type") == "capture_received":
            day = _local_date(e.get("captured_at") or e.get("time"), tz)
            w = _week(day, start)
            if w:
                days[w].add(day)
    habit_total = len(days[1]) + len(days[2])
    habit = {
        "id": "habit",
        "name": "Habit",
        "question": "Do I capture every day when it costs one tap?",
        "weeks": [
            {"week": w, "value": len(days[w]), "display": f"{len(days[w])} of 7 days",
             "threshold": "5 of 7 days is on track", "pass": len(days[w]) >= 5}
            for w in (1, 2)
        ],
        "overall": {"value": habit_total, "display": f"{habit_total} of 14 days",
                    "threshold": "at least 10 of 14 days", "pass": habit_total >= 10},
    }

    # Filing: items approved without a fix / all reviewed items. An item is
    # reviewed when it is approved or deleted; it was fixed if any fix was logged.
    fixed_ids = {e.get("proposal_id") for e in events if e.get("type") == "item_fixed"}
    final: dict[str, tuple[int | None, bool]] = {}
    for e in events:
        pid = e.get("proposal_id")
        if not pid:
            continue
        if e.get("type") == "item_approved" or (e.get("type") == "item_fixed" and e.get("fix") == "delete"):
            final[pid] = (week_of_time(e), e.get("type") == "item_approved")
    clean = {1: 0, 2: 0}
    total = {1: 0, 2: 0}
    for pid, (w, approved) in final.items():
        if w is None:
            continue
        total[w] += 1
        if approved and pid not in fixed_ids:
            clean[w] += 1
    filing_weeks = []
    for w in (1, 2):
        value = _ratio(clean[w], total[w])
        filing_weeks.append({"week": w, "value": value, "display": _fmt_ratio(value, clean[w], total[w]),
                             "threshold": "at least 0.8", "pass": value is not None and value >= 0.8 - EPS})
    c_all, t_all = clean[1] + clean[2], total[1] + total[2]
    filing_value = _ratio(c_all, t_all)
    filing = {
        "id": "filing",
        "name": "Filing",
        "question": "Does the local model file my Captures well enough?",
        "weeks": filing_weeks,
        "overall": {"value": filing_value, "display": _fmt_ratio(filing_value, c_all, t_all),
                    "threshold": "approved without a fix / reviewed, at least 0.8",
                    "pass": filing_value is not None and filing_value >= 0.8 - EPS},
    }

    # Payoff: "this helped" taps, at least 3 in each week.
    taps = {1: 0, 2: 0}
    for e in events:
        if e.get("type") == "helped":
            w = week_of_time(e)
            if w:
                taps[w] += 1
    payoff = {
        "id": "payoff",
        "name": "Payoff",
        "question": "Do answers bring back what I had forgotten?",
        "weeks": [{"week": w, "value": taps[w], "display": f"{taps[w]} taps", "threshold": "at least 3",
                   "pass": taps[w] >= 3} for w in (1, 2)],
        "overall": {"value": taps[1] + taps[2], "display": f"{taps[1] + taps[2]} taps",
                    "threshold": "at least 3 in each week", "pass": taps[1] >= 3 and taps[2] >= 3},
    }

    # Waiting: "wanted this sooner" taps, fewer than 3 over the 14 days.
    sooner = {1: 0, 2: 0}
    for e in events:
        if e.get("type") == "wanted_sooner":
            w = week_of_time(e)
            if w:
                sooner[w] += 1
    running = [sooner[1], sooner[1] + sooner[2]]
    waiting = {
        "id": "waiting",
        "name": "Waiting",
        "question": "Is waiting until I'm home for Processing tolerable?",
        "weeks": [{"week": w, "value": running[w - 1], "display": f"{running[w - 1]} taps so far",
                   "threshold": "fewer than 3 over 14 days", "pass": running[w - 1] < 3} for w in (1, 2)],
        "overall": {"value": running[1], "display": f"{running[1]} taps", "threshold": "fewer than 3",
                    "pass": running[1] < 3},
    }

    # Voice: spoken Asks / all Asks, at least 0.25.
    spoken = {1: 0, 2: 0}
    all_asks = {1: 0, 2: 0}
    for e in events:
        if e.get("type") == "ask":
            w = week_of_time(e)
            if w:
                all_asks[w] += 1
                spoken[w] += e.get("mode") == "spoken"
    voice_weeks = []
    for w in (1, 2):
        value = _ratio(spoken[w], all_asks[w])
        voice_weeks.append({"week": w, "value": value, "display": _fmt_ratio(value, spoken[w], all_asks[w]),
                            "threshold": "at least 0.25", "pass": value is not None and value >= 0.25 - EPS})
    s_all, a_all = spoken[1] + spoken[2], all_asks[1] + all_asks[2]
    voice_value = _ratio(s_all, a_all)
    voice = {
        "id": "voice",
        "name": "Voice",
        "question": "Do I use voice at all?",
        "weeks": voice_weeks,
        "overall": {"value": voice_value, "display": _fmt_ratio(voice_value, s_all, a_all),
                    "threshold": "spoken Asks / all Asks, at least 0.25",
                    "pass": voice_value is not None and voice_value >= 0.25 - EPS},
    }

    mvp = habit["overall"]["pass"] and filing["overall"]["pass"] and payoff["overall"]["pass"]
    wifi = waiting["overall"]["pass"]
    use_voice = voice["overall"]["pass"]
    text = " ".join([
        "There is an MVP: Habit, Filing and Payoff all pass." if mvp
        else "No MVP yet: " + ", ".join(c["name"] for c in (habit, filing, payoff) if not c["overall"]["pass"])
        + " did not pass.",
        "Wi-Fi-only sync stays." if wifi else "Waiting was a problem: rethink Wi-Fi-only sync.",
        "Voice mode goes into the first MVP." if use_voice else "Voice mode stays out of the first MVP.",
    ])
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "checks": [habit, filing, payoff, waiting, voice],
        "verdict": {"mvp": mvp, "wifi_only_sync_stays": wifi, "voice_in_first_mvp": use_voice, "text": text},
    }
