# SPDX-License-Identifier: Apache-2.0
"""Import Hex meeting transcripts into Companion as Sources and meeting Captures."""

from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess

from . import intake
from .models import Source
from .store import LibraryStore


class HexMeetingError(ValueError):
    pass


def hex_executable() -> str:
    found = shutil.which("hex")
    if found:
        return found
    for path in ("/opt/homebrew/bin/hex", "/usr/local/bin/hex", "/Applications/Hex.app/Contents/MacOS/hex"):
        if __import__("os").path.isfile(path):
            return path
    return "hex"


def _run_json(args: list[str], timeout: int = 30) -> dict:
    try:
        result = subprocess.run([hex_executable(), *args], capture_output=True, text=True, timeout=timeout)
    except Exception as e:
        raise HexMeetingError(f"could not run Hex: {e}") from e
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:300]
        raise HexMeetingError(f"Hex meetings failed: {detail or result.returncode}")
    try:
        return json.loads(result.stdout)
    except ValueError as e:
        raise HexMeetingError("Hex returned invalid JSON") from e


def _speaker_label(entry: dict, speakers: dict[str, dict]) -> str:
    speaker_id = entry.get("speaker")
    if speaker_id and speaker_id in speakers:
        return str(speakers[speaker_id].get("name") or speaker_id)
    return "You" if entry.get("source") == "microphone" else "Them"


def _meeting_markdown(meeting: dict, detail: dict) -> str:
    notes = detail.get("notes") or {}
    speakers = {s.get("id"): s for s in (detail.get("speakers") or meeting.get("speakers") or []) if s.get("id")}
    lines = [f"# {meeting.get('title') or detail.get('meeting', {}).get('title') or 'Meeting'}", ""]
    if meeting.get("timestamp_ms"):
        when = dt.datetime.fromtimestamp(meeting["timestamp_ms"] / 1000, tz=dt.timezone.utc)
        lines.append(f"- **Date:** {when.isoformat()}")
    if meeting.get("duration_ms"):
        lines.append(f"- **Duration:** {round(meeting['duration_ms'] / 60000, 1)} min")
    tags = meeting.get("tags") or detail.get("meeting", {}).get("tags") or []
    if tags:
        lines.append(f"- **Tags:** {', '.join(tags)}")
    if speakers:
        lines.append(f"- **Speakers:** {', '.join(str(s.get('name') or sid) for sid, s in speakers.items())}")
    lines.append("")
    if notes:
        if notes.get("title"):
            lines += [f"## {notes['title']}", ""]
        if notes.get("summary"):
            lines += [notes["summary"], ""]
    chapters = detail.get("chapters") or []
    if chapters:
        lines += ["## Chapters", ""]
        for chapter in chapters:
            lines.append(f"- {chapter.get('title', '')}: {chapter.get('summary', '')}".rstrip(": "))
        lines.append("")
    lines += ["## Transcript", ""]
    for entry in detail.get("entries") or []:
        text = " ".join(str(entry.get("text") or "").split())
        if not text:
            continue
        lines.append(f"**{_speaker_label(entry, speakers)}:** {text}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _capture_text(meeting: dict, detail: dict, limit: int = 7000) -> str:
    notes = detail.get("notes") or {}
    title = meeting.get("title") or detail.get("meeting", {}).get("title") or "Meeting"
    summary = " ".join(str(notes.get("summary") or "").split())
    if summary:
        text = f"Meeting: {title}\n\nSummary: {summary}"
    else:
        speakers = {s.get("id"): s for s in (detail.get("speakers") or []) if s.get("id")}
        turns = []
        for entry in detail.get("entries") or []:
            part = " ".join(str(entry.get("text") or "").split())
            if part:
                turns.append(f"{_speaker_label(entry, speakers)}: {part}")
        text = f"Meeting: {title}\n\n" + "\n".join(turns)
    return text[:limit]


def import_hex_meetings(store: LibraryStore, clock, limit: int = 20) -> dict:
    listing = _run_json(["meetings", "list", "--limit", str(max(1, min(int(limit), 200))), "--json"])
    meetings = listing.get("meetings") or []
    existing_sources = {s.id for s in store.list_sources()}
    existing_captures = {m.id for m in store.list_captures()}
    imported = skipped = captures_created = 0
    for meeting in meetings:
        status = meeting.get("status")
        if meeting.get("in_progress") or status in ("starting", "recording", "transcribing"):
            skipped += 1
            continue
        meeting_id = str(meeting.get("id") or "")
        if not meeting_id:
            skipped += 1
            continue
        source_id = f"hex-{meeting_id}"
        capture_id = f"hm-{meeting_id}"
        needs_source = source_id not in existing_sources
        needs_capture = capture_id not in existing_captures
        if not needs_source and not needs_capture:
            skipped += 1
            continue
        detail = _run_json(["meetings", "show", meeting_id, "--json"])
        now = clock.now()
        if needs_source:
            body = _meeting_markdown(meeting, detail)
            source = Source(
                id=source_id,
                title=str(meeting.get("title") or detail.get("meeting", {}).get("title") or "Meeting"),
                kind="meeting",
                url=None,
                created=now,
                tags=[str(t) for t in (meeting.get("tags") or detail.get("meeting", {}).get("tags") or [])],
                content=body,
                metadata={"hex_meeting_id": meeting_id, "duration_ms": meeting.get("duration_ms"),
                          "application": meeting.get("application")},
            )
            store.save_source(source)
            store.append_event({"type": "source_added", "time": now.isoformat(), "source_id": source_id, "kind": "meeting"})
            existing_sources.add(source_id)
            imported += 1
        if needs_capture:
            timestamp = meeting.get("timestamp_ms")
            captured_at = (dt.datetime.fromtimestamp(timestamp / 1000, tz=dt.timezone.utc) if timestamp else now)
            try:
                result = intake.hand_off(
                    store, clock, capture_id=capture_id, kind="text", captured_at=captured_at.isoformat(),
                    text=_capture_text(meeting, detail), audio=None, audio_filename=None, template="meeting",
                )
                if result.get("result") == "stored":
                    captures_created += 1
            except intake.IntakeError as e:
                raise HexMeetingError(str(e)) from e
        else:
            skipped += 1
    return {"imported": imported, "skipped": skipped, "captures_created": captures_created,
            "meetings_seen": len(meetings)}
