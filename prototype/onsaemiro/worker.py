# SPDX-License-Identifier: Apache-2.0
"""The Processing worker: transcribe, file into Spaces, store proposals."""

from __future__ import annotations

import datetime as dt
import logging
import threading

from pydantic import ValidationError

from .adapters import LanguageModel, ModelError, SpeechToText
from .filing import FilingError, classify_route, segment
from .filing_guard import guard_filing
from .templates import template_addendum
from .models import CaptureMeta, Filing, Proposal, filing_schema, segmentation_schema, short_summary
from .spaces import UNSURE_ID, Space
from .store import LibraryStore, proposal_id

log = logging.getLogger(__name__)

FILING_SYSTEM = """You file one Capture from my personal notes into my Spaces.

Each item is either:
- a Memory: one thing that is true, that I prefer, that was decided, or that I thought of.
- a To-do: one concrete next action I need to do.

Decide the kind:
- If it says what is true, what I like or prefer, what we chose or decided, or an idea or possibility, it is a Memory - even if it mentions future plans.
- If it asks for a concrete action I must perform (call, book, send, buy, prepare, check and so on), it is a To-do.
- "We decided..." / "Ich habe beschlossen..." is a Memory (decision). "I need to..." / "Remind me to..." / "I should..." is a To-do. If a Capture has a decision and a separate action, make one Memory and one To-do.
- Never use kind "todo" for a decision, preference or idea just because it is not done yet. A wish to do an activity ("I want to take a course", "I'd like to visit...", "maybe I should...") is a Memory (preference or idea); only a concrete next action I must perform ("book", "buy", "call", "send", "prepare", "check") is a To-do.

Choose the type for a Memory:
- fact: something that is true or happened, including a booking, deadline, past feedback, or something I learned ("I learned that...", "Ich habe gelernt, dass..."). "I booked..." is always a Memory of type fact, never a To-do or a decision.
- preference: what I like, want or prefer.
- decision: a choice, plan or agreement ("we decided", "ich habe beschlossen", "we will").
- idea: a suggestion, possibility or thought not yet decided ("what if", "Idea:", "maybe").

Split the Capture:
- Default to ONE Memory for a whole plan, story or event, even a long voice note. Keep all steps, stops, dates, reasons and qualifiers together, in order. Do not make one item per sentence, clause, date, place or fact.
- Split ONLY when parts belong to different Spaces, when a concrete To-do is separate from a Memory, or when topics are unrelated. When one plan spans Spaces, split at the Space boundary but keep each Space's part coherent; a trip with several stops stays in ONE Memory in the trip's Space, and a course, training, work or leave mentioned on a trip goes in the Space whose description covers it.
- If a Capture states a fact, plan or decision AND a concrete action, make a Memory and a To-do even on the same topic; keep the fact out of the To-do. "I need to remember that ..." introduces a fact Memory, not a To-do.
- Keep my meaning and exact words; do not translate, rewrite or paraphrase. Replace pronouns so items stand alone. Keep every detail: places, durations, quantities, dates and hedges ("maybe", "or", "undecided"). Every stop and stay must appear in the item text; include follow-on details after an arrival or other event.
- Resolve every relative date using the Capture date, with day, month and year (with Capture date 5 March 2026, "the 9th" becomes 9 March 2026 and a later "the 2nd" becomes 2 April 2026). Never leave an ordinal date unresolved. Keep the sequence clear ("then"); do not invent a date the Capture does not support.
- If a sentence refers back to the previous one with words like "it", "that", "das" or "es", merge it into one self-contained item. Keep a reason or side remark with its main item.
- To-dos must be concrete: a real next action with a clear object. Fold vague intentions like "I need to check" or "I need to see" into one planning To-do or a Memory (idea).
- Leave out greetings, filler words, test recordings ("testing, one two three"), vague comments with no fact or action, and anything not worth keeping. If nothing is worth keeping, return an empty items list.
- I often mix German and English in one Capture. Keep each item in the exact language it was said in, set that item's language to "de" or "en", and set the top-level language to the ISO 639-1 code of the Capture's main language. A concrete action verb ("book", "buchen", "call", "anrufen", "send", "prepare", "check") makes it a To-do even with "I want..." or "Ich möchte...". Never translate an item into the main language, even when the Capture starts in English and one item switches to German (or the other way round).
- List the people and the things each item mentions. Rate importance 1 (minor) to 3 (major).

File each item into exactly one Space:
- Choose the Space whose "in" description clearly matches the item and whose "out" description does not. Choose by the description, not only the name.
- Use "unsure" when no Space clearly fits. Never force a bad fit.
- If one Capture mentions two different topics, split at the Space boundary and file each item by its own description.
- Follow the "in" and "out" descriptions over any assumption from a Space's name. A side topic mentioned inside a larger plan (a course, a receipt to send, a health note) goes in the Space whose description covers it, not automatically with the larger plan.
- Do not invent a Space id that is not in the list below.

Examples:
1. "We decided to keep the local model. I need to update the filing prompt." gives: Memory (decision) "We decided to keep the local model."; To-do "Update the filing prompt." (file both in the matching Space when one fits, otherwise "unsure").
2. "Ich schlafe besser, wenn ich abends nicht mehr trainiere." gives: Memory (fact, unsure) "Ich schlafe besser, wenn ich abends nicht mehr trainiere."
3. "Idea: try rock climbing in the Alps next summer." gives: Memory (idea, unsure) "Try rock climbing in the Alps next summer."
4. "Okay, so, um, we decided to keep the prototype simple." gives: Memory (decision) "Keep the prototype simple." (drop filler words).
5. "Hallo? Äh, ich teste nur kurz das Mikrofon. Tschüss." gives: no items.
6. "Ich bin heute müde. Buy milk tomorrow." gives: Memory (fact, unsure, de) "Ich bin heute müde."; To-do (unsure, en) "Buy milk tomorrow."
7. "I booked the night train to the coast. Ich muss noch den Adapter einpacken." gives: Memory (fact, en) "I booked the night train to the coast."; To-do (de) "Ich muss den Adapter einpacken." (never translate the German item).
8. "I want to take a short course on facilitation in October." gives: Memory (preference) "I want to take a short course on facilitation in October." (file in the Space whose description covers courses or learning).
9. "Ich habe gelernt, dass ein Prompt mit Beispielen besser funktioniert." gives: Memory (fact) "Ein Prompt mit Beispielen funktioniert besser." (use "unsure" unless a Space description covers this topic).
10. "Ich möchte einen Kurs zu Storytelling buchen." gives: To-do "Einen Kurs zu Storytelling buchen." (a concrete action verb like "buchen" makes it a To-do even with "möchte").
11. Captured on 12 May: "I'm going to the lake on the 3rd for three days of workshops, then back on the 9th to the city for a week (maybe sightseeing or rest, undecided). I need to send the receipts to my accountant." gives: Memory (decision) "Trip: go on 3 June 2026 for three days of workshops, then return on 9 June 2026 and stay one week in the city (sightseeing or rest, undecided)."; To-do "Send the receipts to my accountant." (one Memory for the whole multi-stop trip with resolved dates and every stop kept; file the To-do in the Space whose description matches it, or "unsure" if none does).

Today is {today}.

My Spaces:
{spaces}
- id: unsure | Unsure | for items that fit no Space above"""

PHOTO_ADDENDUM = """
This Capture is a photo of a screen, page, document or real thing. Read the photo carefully and file what it teaches or says.
The user's note is only context for why they took the photo, not the content to file; never turn the note itself into a To-do.
Ignore browser toolbars, menus, glare and other screen clutter. Extract the useful content as 3 to 6 short items (fewer when the photo has less), written in the language of the photo. When the photo shows concrete example phrases or sample sentences, keep them as their own items. Set "summary" to one short sentence saying what the photo shows.
Choose the Space from its "in" and "out" description, not only its name: material from a course, training or lesson belongs to the Space whose "in" mentions courses or training. Decide the Space for the whole photo first, then file every item from it there unless an item clearly belongs elsewhere.
"""


def format_spaces(spaces: list[Space]) -> str:
    return "\n".join(
        f"- id: {s.id} | {s.name} | {s.kind} | in: {s.inside} | out: {s.outside}" for s in spaces
    )


class ProcessingPaused(Exception):
    """The short post-Ask pause keeps the model free for a follow-up question."""


class Worker:
    def __init__(self, store: LibraryStore, llm: LanguageModel, stt: SpeechToText, clock, config, model_lock,
                 ask_session_active=lambda: False, filing_llm=None):
        self.store = store
        self.llm = llm
        self.filing_llm = filing_llm or llm
        self.stt = stt
        self.clock = clock
        self.config = config
        self.model_lock = model_lock
        self.ask_session_active = ask_session_active

    @property
    def max_attempts(self) -> int:
        return len(self.config.retry_gaps_minutes) + 1

    def _due(self, meta: CaptureMeta, now: dt.datetime) -> bool:
        if meta.attempts == 0 or meta.last_attempt_at is None:
            return True
        gaps = self.config.retry_gaps_minutes
        gap = gaps[min(meta.attempts, len(gaps)) - 1]
        return now >= meta.last_attempt_at + dt.timedelta(minutes=gap)

    # --- one step ---------------------------------------------------------------
    def run_once(self) -> str | None:
        """Process the oldest waiting Capture that is due. Returns its id, or None
        if nothing ran. Transcribing still runs during the short post-Ask pause;
        only the language-model filing step waits for it to pass."""
        now = self.clock.now()
        waiting = self.store.list_waiting()
        if not waiting:
            return None
        meta = next((m for m in waiting if self._due(m, now)), None)
        if meta is None:
            return None
        # While the model server is unreachable (for example oMLX is stopped),
        # let Captures wait instead of burning retries and marking them failed.
        # A reachable server whose model is not loaded yet is allowed through, so
        # it can load the model or report a real configuration error. Only ask
        # when there is work, so an idle Base makes no requests.
        try:
            if not self.llm.is_up():
                return None
        except Exception:
            return None
        try:
            self.process(meta)
        except ProcessingPaused:
            return None
        except (FilingError, ModelError) as e:
            self._failed_attempt(meta.id, str(e))
        except Exception as e:  # anything else still must not lose the Capture
            log.exception("unexpected error while processing %s", meta.id)
            self._failed_attempt(meta.id, f"unexpected error: {e}")
        return meta.id

    def run_batch(self, limit: int) -> int:
        """Process up to `limit` due, waiting Captures. Returns how many ran."""
        processed = 0
        while processed < limit:
            ran = self.run_once()
            if ran is None:
                break
            processed += 1
        return processed

    def _failed_attempt(self, capture_id: str, reason: str) -> None:
        now = self.clock.now()
        meta = self.store.get_capture(capture_id)
        final = meta.attempts + 1 >= self.max_attempts
        meta = self.store.record_failed_attempt(capture_id, reason, now, final)
        log.warning("Processing %s failed (attempt %d): %s", capture_id, meta.attempts, reason)
        if final:
            self.store.append_event(
                {"type": "capture_failed", "time": now.isoformat(), "capture_id": capture_id,
                 "attempts": meta.attempts, "reason": reason}
            )

    def process(self, meta: CaptureMeta) -> None:
        spaces = self.store.load_spaces()
        summary_text: str | None = None
        if meta.kind == "photo":
            if self.ask_session_active():
                raise ProcessingPaused()
            filing = self._file_photo(meta, self.store.read_raw(meta.id), spaces)
            language = meta.language or filing.language
            transcript = filing.summary or meta.note
            if transcript:
                self.store.mark_transcribed(meta.id, transcript, language)
            summary_text = filing.summary or meta.note or transcript
        elif meta.kind == "mixed":
            note, transcript, images = self._mixed_source(meta)
            language = meta.language
            if self._mixed_audio_attachment(meta) is not None and transcript is None:
                attachment = self._mixed_audio_attachment(meta)
                result = self.stt.transcribe(self.store.read_file(meta.id, attachment.file),
                                             attachment.filename or attachment.file)
                self.store.mark_transcribed(meta.id, result.text, result.language)
                meta = self.store.get_capture(meta.id)
                transcript, language = result.text, meta.language
            if self.ask_session_active():
                raise ProcessingPaused()
            filing = self._file_mixed(meta, note, transcript, images, spaces)
            language = meta.language or language or filing.language
            combined = "\n".join(part for part in (note, transcript) if part)
            summary_text = filing.summary or short_summary(combined) or meta.note
        else:
            text, language = self._text_of(meta)
            if self.ask_session_active():
                raise ProcessingPaused()
            filing = self._file(meta, text, spaces)
            language = meta.language or language or filing.language
            summary_text = filing.summary or short_summary(text)
        proposals = [
            Proposal(
                id=proposal_id(meta.id, n),
                capture_id=meta.id,
                kind=item.kind,
                type=item.type,
                text=item.text.strip(),
                space=item.space,
                people=item.people,
                things=item.things,
                importance=item.importance,
                language=item.language or language,
            )
            for n, item in enumerate(filing.items, start=1)
        ]
        now = self.clock.now()
        summary = short_summary(summary_text) if summary_text else None
        self.store.add_proposals(meta.id, proposals)
        meta = self.store.mark_processed(meta.id, now, language=language, summary=summary)
        for p in proposals:
            self.store.append_event(
                {"type": "item_proposed", "time": now.isoformat(), "capture_id": meta.id,
                 "proposal_id": p.id, "kind": p.kind, "space": p.space}
            )
        self.store.append_event(
            {
                "type": "capture_processed",
                "time": now.isoformat(),
                "capture_id": meta.id,
                "captured_at": meta.captured_at.isoformat(),
                "wait_seconds": round((now - meta.captured_at).total_seconds()),
                "items": len(proposals),
            }
        )

    def _text_of(self, meta: CaptureMeta) -> tuple[str | None, str | None]:
        if meta.transcript is not None:
            return meta.transcript, meta.language
        raw = self.store.read_raw(meta.id)
        if meta.kind == "text":
            text = raw.decode("utf-8")
            self.store.mark_transcribed(meta.id, text, None)
            return text, None
        result = self.stt.transcribe(raw, meta.raw_file)
        self.store.mark_transcribed(meta.id, result.text, result.language)
        return result.text, result.language

    def _validate(self, raw: dict | Filing, space_ids: list[str]) -> Filing:
        if isinstance(raw, Filing):
            filing = raw
        else:
            try:
                filing = Filing.model_validate(raw)
            except ValidationError as e:
                raise FilingError(f"filing output does not match the schema: {e.errors()[0]['msg']}") from e
        unknown = {i.space for i in filing.items} - set(space_ids)
        if unknown:
            raise FilingError(f"filing output names unknown Spaces: {', '.join(sorted(unknown))}")
        return filing

    def _file_staged(self, meta: CaptureMeta, user: str, capture_text: str, spaces: list[Space]) -> Filing:
        """Text pipeline: split into segments, then classify and route them."""
        today = self.clock.now().date().isoformat()
        addendum = template_addendum(meta.template, self.config.library_dir)
        space_ids = [s.id for s in spaces] + [UNSURE_ID]
        with self.model_lock:
            segments = segment(self.filing_llm, user, segmentation_schema(), addendum=addendum)
        if not segments:
            return Filing(language=meta.language or "en", items=[])
        with self.model_lock:
            filing = classify_route(
                self.filing_llm, segments, spaces, filing_schema(space_ids), today, addendum=addendum
            )
        filing = self._validate(filing, space_ids)
        return guard_filing(self.filing_llm, filing, capture_text, space_ids, lock=self.model_lock)

    def _file(self, meta: CaptureMeta, text: str, spaces: list[Space]) -> Filing:
        context = f"Calendar context: {meta.context}\n\n" if meta.context else ""
        user = f"Captured at {meta.captured_at.strftime('%Y-%m-%d %H:%M')} ({meta.kind}):\n\n{context}{text.strip()}"
        return self._file_staged(meta, user, text, spaces)

    def _mixed_audio_attachment(self, meta: CaptureMeta):
        return next((a for a in meta.attachments if a.kind == "audio"), None)

    def _mixed_source(self, meta: CaptureMeta) -> tuple[str | None, str | None, list[tuple[bytes, str]]]:
        note = meta.note
        images: list[tuple[bytes, str]] = []
        for attachment in meta.attachments:
            if attachment.kind == "image":
                images.append((self.store.read_file(meta.id, attachment.file), attachment.filename or attachment.file))
            elif attachment.kind == "text" and note is None:
                note = self.store.read_file(meta.id, attachment.file).decode("utf-8", errors="replace").strip() or None
        return note, meta.transcript, images

    def _mixed_user(self, meta: CaptureMeta, note: str | None, transcript: str | None, image_count: int) -> str:
        parts = [f"Captured at {meta.captured_at.strftime('%Y-%m-%d %H:%M')} (mixed):"]
        if meta.context:
            parts.append(f"Calendar context: {meta.context}")
        if note:
            parts.append(f"Typed note:\n{note.strip()}")
        if transcript:
            parts.append(f"Transcribed audio:\n{transcript.strip()}")
        if image_count:
            parts.append(
                f"Attached images: {image_count} photo{'s' if image_count != 1 else ''} attached to this same Capture. "
                "Read all of them together with the note and transcript and file the combined Capture."
            )
        return "\n\n".join(parts)

    def _file_mixed(self, meta: CaptureMeta, note: str | None, transcript: str | None,
                    images: list[tuple[bytes, str]], spaces: list[Space]) -> Filing:
        if not images:
            combined = "\n".join(part for part in (note, transcript) if part)
            context = f"Calendar context: {meta.context}\n\n" if meta.context else ""
            user = f"Captured at {meta.captured_at.strftime('%Y-%m-%d %H:%M')} (mixed):\n\n{context}{combined}"
            return self._file_staged(meta, user, combined, spaces)
        today = self.clock.now().date().isoformat()
        system = FILING_SYSTEM.format(today=today, spaces=format_spaces(spaces)) + PHOTO_ADDENDUM
        addendum = template_addendum(meta.template, self.config.library_dir)
        if addendum:
            system += "\n" + addendum
        user = self._mixed_user(meta, note, transcript, len(images))
        space_ids = [s.id for s in spaces] + [UNSURE_ID]
        schema = filing_schema(space_ids, require_summary=True)
        with self.model_lock:
            raw = self.filing_llm.file_images(system, user, images, schema)
        return self._validate(raw, space_ids)

    def _file_photo(self, meta: CaptureMeta, image: bytes, spaces: list[Space]) -> Filing:
        today = self.clock.now().date().isoformat()
        system = FILING_SYSTEM.format(today=today, spaces=format_spaces(spaces)) + PHOTO_ADDENDUM
        addendum = template_addendum(meta.template, self.config.library_dir)
        if addendum:
            system += "\n" + addendum
        note = (meta.note or "").strip()
        note_line = f"My note with this photo: {note}" if note else "No note with this photo."
        context = f"Calendar context: {meta.context}\n\n" if meta.context else ""
        user = f"Captured at {meta.captured_at.strftime('%Y-%m-%d %H:%M')} (photo):\n\n{context}{note_line}"
        space_ids = [s.id for s in spaces] + [UNSURE_ID]
        with self.model_lock:
            raw = self.filing_llm.file_image(system, user, image, meta.raw_file,
                                             filing_schema(space_ids, require_summary=True))
        return self._validate(raw, space_ids)

    # --- background loop -----------------------------------------------------------
    def run_forever(self, stop: threading.Event, idle_seconds: float = 3.0) -> None:
        while not stop.is_set():
            try:
                ran = self.run_once()
            except Exception:
                log.exception("Processing step failed")
                ran = None
            if ran is None:
                stop.wait(idle_seconds)
