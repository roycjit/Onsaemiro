# SPDX-License-Identifier: Apache-2.0
"""Optional local ICS calendar context for calendar-aware Capture filing."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from .filing_guard import content_words
from .spaces import UNSURE


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _parse_dt(value: str):
    value = value.strip().split(":")[0].strip()
    if not value:
        return None
    try:
        if value.endswith("Z"):
            return dt.datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
        if "T" in value:
            return dt.datetime.strptime(value, "%Y%m%dT%H%M%S")
        day = dt.datetime.strptime(value, "%Y%m%d")
        return day
    except ValueError:
        return None


def parse_events(text: str) -> list[dict]:
    events: list[dict] = []
    current: dict | None = None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            current = {"title": "", "start": None, "end": None, "location": "", "people": []}
            continue
        if line == "END:VEVENT":
            if current:
                events.append(current)
            current = None
            continue
        if current is None or ":" not in line:
            continue
        key, value = line.split(":", 1)
        name = key.split(";", 1)[0].upper()
        if name == "SUMMARY":
            current["title"] = value.replace("\\,", ",").replace("\\n", " ").strip()
        elif name == "DTSTART":
            current["start"] = _parse_dt(value)
        elif name == "DTEND":
            current["end"] = _parse_dt(value)
        elif name == "LOCATION":
            current["location"] = value.replace("\\,", ",").strip()
        elif name in ("ATTENDEE", "ORGANIZER"):
            cn = re.search(r"CN=([^;:]+)", key, re.I)
            if cn:
                person = cn.group(1).strip().strip('"')
                if person and person not in current["people"]:
                    current["people"].append(person)
    return [e for e in events if e["title"] or e["start"]]


def _as_utc(value, tz):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=tz).astimezone(dt.timezone.utc)
    return value.astimezone(dt.timezone.utc)


def current_event(ics_path: str | Path | None, now: dt.datetime) -> dict | None:
    if not ics_path:
        return None
    path = Path(ics_path)
    if not path.is_file():
        return None
    try:
        events = parse_events(path.read_text(encoding="utf-8"))
    except OSError:
        return None
    now_utc = now.astimezone(dt.timezone.utc)
    for event in events:
        start = _as_utc(event["start"], now.tzinfo)
        end = _as_utc(event["end"], now.tzinfo)
        if start is None:
            continue
        if end is None:
            end = start + dt.timedelta(hours=1)
        if start <= now_utc < end:
            return {
                "title": event["title"] or "Calendar event",
                "start": start.isoformat(),
                "end": end.isoformat(),
                "location": event["location"],
                "people": event["people"],
            }
    return None


def suggest_space(store, event: dict | None) -> str | None:
    if not event:
        return None
    words = content_words(" ".join([event.get("title", ""), event.get("location", "")]))
    if not words:
        return None
    best = None
    best_score = 0
    for space in [*store.load_spaces(), UNSURE]:
        text = " ".join([space.name, space.inside, space.outside, space.id])
        score = len(words & content_words(text))
        if score > best_score:
            best, best_score = space.id, score
    return best


def context_for(store, config, now: dt.datetime) -> dict:
    event = current_event(config.calendar_ics, now)
    if not event:
        return {"calendar_configured": bool(config.calendar_ics), "event": None, "suggested_space": None, "context": None}
    suggested = suggest_space(store, event)
    bits = [event["title"]]
    if event.get("people"):
        bits.append("with " + ", ".join(event["people"]))
    if event.get("location"):
        bits.append("at " + event["location"])
    return {
        "calendar_configured": True,
        "event": event,
        "suggested_space": suggested,
        "context": "Calendar event: " + " ".join(bits),
    }
