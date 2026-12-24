"""Intake: the Hand-off operation."""

from __future__ import annotations

import datetime as dt
from pathlib import PurePath

from .models import CaptureMeta
from .store import CAPTURE_ID, LibraryStore


AUDIO_EXTENSIONS = {".m4a", ".mp4", ".aac", ".caf", ".wav", ".mp3", ".ogg", ".webm", ".flac"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif"}


class IntakeError(ValueError):
    pass


def parse_captured_at(value: str | None) -> dt.datetime:
    if not value:
        raise IntakeError("captured_at is required")
    try:
        when = dt.datetime.fromisoformat(value.strip())
    except ValueError as e:
        raise IntakeError(f"captured_at {value!r} is not an ISO 8601 time") from e
    if when.tzinfo is None:
        raise IntakeError("captured_at needs the phone's offset, e.g. 2026-12-10T08:30:00+01:00")
    return when


def hand_off(
    store: LibraryStore,
    clock,
    *,
    capture_id: str | None,
    kind: str | None,
    captured_at: str | None,
    text: str | None,
    audio: bytes | None,
    audio_filename: str | None,
    image: bytes | None = None,
    image_filename: str | None = None,
    template: str | None = None,
    context: str | None = None,
) -> dict:
    if not capture_id or not CAPTURE_ID.match(capture_id) or ".." in capture_id:
        raise IntakeError("capture_id is required: letters, digits, '.', '_' or '-', at most 100")
    if kind not in ("voice", "text", "photo"):
        raise IntakeError("kind must be 'voice', 'text' or 'photo'")
    when = parse_captured_at(captured_at)

    note: str | None = None
    if kind == "text":
        if text is None or not text.strip():
            raise IntakeError("a text Capture needs its text")
        raw = text.encode("utf-8")
        raw_file = "raw.txt"
    elif kind == "photo":
        if not image:
            raise IntakeError("a photo Capture needs its image file")
        ext = PurePath(image_filename or "").suffix.lower()
        raw_file = f"raw{ext if ext in IMAGE_EXTENSIONS else '.jpg'}"
        raw = image
        if text is not None and text.strip():
            note = text.strip()
    else:
        if not audio:
            raise IntakeError("a voice Capture needs its audio file")
        ext = PurePath(audio_filename or "").suffix.lower()
        raw_file = f"raw{ext if ext in AUDIO_EXTENSIONS else '.m4a'}"
        raw = audio

    now = clock.now()
    template_id = str(template).strip() if template and str(template).strip() else None
    context_text = " ".join(str(context).split()) if context and str(context).strip() else None
    meta = CaptureMeta(id=capture_id, kind=kind, captured_at=when, received_at=now, raw_file=raw_file,
                       note=note, template=template_id, context=context_text)
    result = store.store_capture(meta, raw)
    if result == "stored":
        store.append_event(
            {
                "type": "capture_received",
                "time": now.isoformat(),
                "capture_id": capture_id,
                "kind": kind,
                "captured_at": when.isoformat(),
            }
        )
    return {"capture_id": capture_id, "result": result}
