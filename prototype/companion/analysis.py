# SPDX-License-Identifier: Apache-2.0
"""Optional cloud comparison for a Capture.

Local processing stays the default. The user can explicitly ask for the same
Capture to be analysed by the configured cloud model and see the difference;
the result is stored on the Capture and an egress event is logged (never the
raw content).
"""

from __future__ import annotations

import time
from difflib import SequenceMatcher

from pydantic import ValidationError

from .models import CaptureMeta, Filing, Proposal, filing_schema, short_summary
from .spaces import UNSURE_ID
from .templates import template_addendum
from .worker import FILING_SYSTEM, PHOTO_ADDENDUM, format_spaces


class AnalysisError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def cloud_available(config, cloud_llm) -> tuple[bool, str]:
    if cloud_llm is None or not getattr(config, "cloud_api_url", "") or not getattr(config, "cloud_model", ""):
        return False, "No cloud model is configured. Add cloud_api_url, cloud_api_key and cloud_model to companion.yaml."
    return True, ""


def _require_text_ready(meta: CaptureMeta, store) -> tuple[str | None, str | None, list[tuple[bytes, str]], str]:
    """Return (note, transcript, images, text) for the Capture."""
    kind = meta.kind
    if kind == "text":
        text = store.read_raw(meta.id).decode("utf-8", errors="replace")
        return text, None, [], text
    if kind == "voice":
        if meta.transcript is None:
            raise AnalysisError("This Capture has no transcript yet. Wait for Processing to finish.", 409)
        return None, meta.transcript, [], meta.transcript
    if kind == "photo":
        return meta.note, meta.transcript, [(store.read_raw(meta.id), meta.raw_file)], (meta.note or meta.transcript or "")
    if kind == "mixed":
        note = meta.note
        images: list[tuple[bytes, str]] = []
        has_audio = False
        for attachment in meta.attachments:
            if attachment.kind == "image":
                images.append((store.read_file(meta.id, attachment.file), attachment.filename or attachment.file))
            elif attachment.kind == "audio":
                has_audio = True
            elif attachment.kind == "text" and note is None:
                note = store.read_file(meta.id, attachment.file).decode("utf-8", errors="replace").strip() or None
        if has_audio and meta.transcript is None:
            raise AnalysisError("This Capture has an audio clip that is not transcribed yet. Wait for Processing to finish.", 409)
        text = "\n\n".join(part for part in (note, meta.transcript) if part)
        return note, meta.transcript, images, text
    raise AnalysisError(f"Unsupported Capture kind {kind!r}")


def _prompt(meta: CaptureMeta, spaces, config, note: str | None, transcript: str | None,
            images: list[tuple[bytes, str]]) -> tuple[str, str, dict]:
    # Use the capture date for relative-date resolution, matching local filing.
    today = meta.captured_at.date().isoformat()
    system = FILING_SYSTEM.format(today=today, spaces=format_spaces(spaces))
    addendum = template_addendum(meta.template, config.library_dir)
    if images:
        system += PHOTO_ADDENDUM
    if addendum:
        system += "\n" + addendum
    space_ids = [s.id for s in spaces] + [UNSURE_ID]
    if meta.kind == "mixed":
        parts = [f"Captured at {meta.captured_at.strftime('%Y-%m-%d %H:%M')} (mixed):"]
        if meta.context:
            parts.append(f"Calendar context: {meta.context}")
        if note:
            parts.append(f"Typed note:\n{note.strip()}")
        if transcript:
            parts.append(f"Transcribed audio:\n{transcript.strip()}")
        if images:
            parts.append(
                f"Attached images: {len(images)} photo{'s' if len(images) != 1 else ''} attached to this same Capture. "
                "Read all of them together with the note and transcript and file the combined Capture."
            )
        user = "\n\n".join(parts)
    elif meta.kind == "photo":
        note_line = f"My note with this photo: {note.strip()}" if note else "No note with this photo."
        context = f"Calendar context: {meta.context}\n\n" if meta.context else ""
        user = f"Captured at {meta.captured_at.strftime('%Y-%m-%d %H:%M')} (photo):\n\n{context}{note_line}"
    else:
        text = (transcript if meta.kind == "voice" else note) or ""
        context = f"Calendar context: {meta.context}\n\n" if meta.context else ""
        user = f"Captured at {meta.captured_at.strftime('%Y-%m-%d %H:%M')} ({meta.kind}):\n\n{context}{text.strip()}"
    schema = filing_schema(space_ids, require_summary=bool(images))
    return system, user, schema


def _proposal_dict(p: Proposal | dict, prefix: str | None = None) -> dict:
    if isinstance(p, Proposal):
        return {
            "id": p.id,
            "kind": p.kind,
            "type": p.type,
            "text": p.text,
            "space": p.space,
            "people": list(p.people),
            "things": list(p.things),
            "importance": p.importance,
            "language": p.language,
            "fixes": list(p.fixes),
        }
    out = dict(p)
    if prefix:
        out["id"] = f"{prefix}{out.get('id', '')}"
    return out


def _normalise(text: str) -> str:
    return " ".join(str(text or "").lower().split()).strip(" .,;:!?")


def _ratio(a: dict, b: dict) -> float:
    return SequenceMatcher(None, _normalise(a.get("text", "")), _normalise(b.get("text", ""))).ratio()


def _diff(local: list[dict], cloud: list[dict]) -> dict:
    pairs: list[tuple[float, int, int]] = []
    for i, lp in enumerate(local):
        for j, cp in enumerate(cloud):
            pairs.append((_ratio(lp, cp), i, j))
    pairs.sort(reverse=True)
    used_local: set[int] = set()
    used_cloud: set[int] = set()
    changed: list[dict] = []
    same = 0
    fields = ("kind", "type", "space", "text", "people", "things", "importance", "language")
    for ratio, i, j in pairs:
        if ratio < 0.55 or i in used_local or j in used_cloud:
            continue
        used_local.add(i)
        used_cloud.add(j)
        lp, cp = local[i], cloud[j]
        diffs = [field for field in fields if lp.get(field) != cp.get(field)]
        if diffs:
            changed.append({"local": lp, "cloud": cp, "fields": diffs, "similarity": round(ratio, 2)})
        else:
            same += 1
    return {
        "same_count": same,
        "local_only": [p for i, p in enumerate(local) if i not in used_local],
        "cloud_only": [p for j, p in enumerate(cloud) if j not in used_cloud],
        "changed": changed,
    }


def compare_capture(store, clock, config, meta: CaptureMeta, cloud_llm) -> dict:
    """Analyse the same Capture with the configured cloud model and store the diff."""
    available, reason = cloud_available(config, cloud_llm)
    if not available:
        raise AnalysisError(reason, 422)
    if meta.status == "waiting":
        raise AnalysisError("Wait for local Processing to finish before comparing with the cloud model.", 409)
    spaces = store.load_spaces()
    note, transcript, images, text = _require_text_ready(meta, store)
    system, user, schema = _prompt(meta, spaces, config, note, transcript, images)
    space_ids = [s.id for s in spaces] + [UNSURE_ID]
    started = time.perf_counter()
    try:
        if images:
            raw = cloud_llm.file_images(system, user, images, schema)
        else:
            raw = cloud_llm.file(system, user, schema)
    except Exception as e:
        raise AnalysisError(f"The cloud model could not analyse this Capture: {e}", 502) from e
    latency_ms = round((time.perf_counter() - started) * 1000)
    try:
        filing = Filing.model_validate(raw)
    except ValidationError as e:
        raise AnalysisError(f"The cloud model returned an invalid result: {e.errors()[0]['msg']}", 502) from e
    unknown = {item.space for item in filing.items} - set(space_ids)
    if unknown:
        raise AnalysisError(f"The cloud model named unknown Spaces: {', '.join(sorted(unknown))}", 502)

    local_models = [p for p in store.proposals_for(meta.id) if p.status == "pending"]
    local_props = [_proposal_dict(p) for p in local_models]
    cloud_props = [
        {
            "id": f"cloud-{n}",
            "kind": item.kind,
            "type": item.type,
            "text": item.text.strip(),
            "space": item.space,
            "people": list(item.people),
            "things": list(item.things),
            "importance": item.importance,
            "language": item.language,
        }
        for n, item in enumerate(filing.items, start=1)
    ]
    local_summary = meta.summary or short_summary(text) or ""
    combined = "\n".join(part for part in (note, transcript) if part)
    cloud_summary = filing.summary or short_summary(combined or text) or ""
    cloud_model = config.cloud_model or "cloud"
    now = clock.now()
    result = {
        "created_at": now.isoformat(),
        "local": {
            "model": config.model,
            "summary": local_summary,
            "language": meta.language,
            "proposals": local_props,
        },
        "cloud": {
            "model": cloud_model,
            "summary": cloud_summary,
            "language": filing.language,
            "latency_ms": latency_ms,
            "proposals": cloud_props,
        },
        "diff": {
            "summary_changed": _normalise(local_summary) != _normalise(cloud_summary),
            "language_changed": (meta.language or "") != (filing.language or ""),
            "items": _diff(local_props, cloud_props),
        },
    }
    store.save_cloud_analysis(meta.id, result)
    store.append_event({
        "type": "cloud_capture_analysis",
        "time": now.isoformat(),
        "capture_id": meta.id,
        "kind": meta.kind,
        "model": cloud_model,
        "images": len(images),
        "has_audio": bool(any(a.kind == "audio" for a in meta.attachments)) if meta.kind == "mixed" else meta.kind == "voice",
        "chars": len(text),
        "local_items": len(local_props),
        "cloud_items": len(cloud_props),
        "latency_ms": latency_ms,
    })
    return result
