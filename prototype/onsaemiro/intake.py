# SPDX-License-Identifier: Apache-2.0
"""Intake: the Hand-off operation."""

from __future__ import annotations

import datetime as dt
from pathlib import PurePath

from .models import CaptureAttachment, CaptureMeta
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


def _audio_ext(filename: str | None) -> str:
    ext = PurePath(filename or "").suffix.lower()
    return ext if ext in AUDIO_EXTENSIONS else ".m4a"


def _image_ext(filename: str | None) -> str:
    ext = PurePath(filename or "").suffix.lower()
    return ext if ext in IMAGE_EXTENSIONS else ".jpg"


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
    images: list[tuple[bytes, str | None]] | None = None,
    template: str | None = None,
    context: str | None = None,
) -> dict:
    if not capture_id or not CAPTURE_ID.match(capture_id) or ".." in capture_id:
        raise IntakeError("capture_id is required: letters, digits, '.', '_' or '-', at most 100")
    if kind not in ("voice", "text", "photo", "mixed"):
        raise IntakeError("kind must be 'voice', 'text', 'photo' or 'mixed'")
    when = parse_captured_at(captured_at)

    all_images: list[tuple[bytes, str | None]] = []
    if image is not None:
        all_images.append((image, image_filename))
    if images:
        all_images.extend(images)

    note: str | None = None
    template_id = str(template).strip() if template and str(template).strip() else None
    context_text = " ".join(str(context).split()) if context and str(context).strip() else None
    now = clock.now()

    if kind == "mixed":
        text_bytes = text.encode("utf-8") if text is not None and text.strip() else None
        if not text_bytes and not audio and not all_images:
            raise IntakeError("a mixed Capture needs text, audio or at least one image")
        attachments: list[CaptureAttachment] = []
        files: dict[str, bytes] = {}
        if text_bytes is not None:
            files["raw.txt"] = text_bytes
            attachments.append(CaptureAttachment(kind="text", file="raw.txt", filename="raw.txt"))
            note = text.strip() if text else None
        if audio:
            filename = f"audio{_audio_ext(audio_filename)}"
            files[filename] = audio
            attachments.append(CaptureAttachment(kind="audio", file=filename, filename=audio_filename or filename))
        for idx, (img, filename) in enumerate(all_images, start=1):
            dest = f"image-{idx}{_image_ext(filename)}"
            files[dest] = img
            attachments.append(CaptureAttachment(kind="image", file=dest, filename=filename or dest))
        meta = CaptureMeta(
            id=capture_id,
            kind="mixed",
            captured_at=when,
            received_at=now,
            raw_file=attachments[0].file,
            note=note,
            template=template_id,
            context=context_text,
            attachments=attachments,
        )
        result = store.store_capture_files(meta, files)
    else:
        if kind == "text":
            if text is None or not text.strip():
                raise IntakeError("a text Capture needs its text")
            raw = text.encode("utf-8")
            raw_file = "raw.txt"
        elif kind == "photo":
            if not image:
                raise IntakeError("a photo Capture needs its image file")
            raw_file = f"raw{_image_ext(image_filename)}"
            raw = image
            if text is not None and text.strip():
                note = text.strip()
        else:
            if not audio:
                raise IntakeError("a voice Capture needs its audio file")
            raw_file = f"raw{_audio_ext(audio_filename)}"
            raw = audio
            if text is not None and text.strip():
                note = text.strip()
        meta = CaptureMeta(
            id=capture_id,
            kind=kind,
            captured_at=when,
            received_at=now,
            raw_file=raw_file,
            note=note,
            template=template_id,
            context=context_text,
        )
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
