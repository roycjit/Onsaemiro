# SPDX-License-Identifier: Apache-2.0
"""The Ask engine: answers from one Space's Memories, on a reusable prefix."""

from __future__ import annotations

import base64
import datetime as dt
import logging
import re
import threading
import uuid
from dataclasses import dataclass, field

from pydantic import ValidationError

from .adapters import LanguageModel, ModelError, SpeechToText, TextToSpeech, Turn
from .filing_guard import content_words, language_hits
from .models import ANSWER_SCHEMA, Answer, Memory
from .spaces import UNSURE, Space
from .store import LibraryStore
from .trust import cloud_allowed

INSTRUCTIONS = """You answer my questions about one Space of my personal notes: {name}.

Rules:
- Answer only from the Memories listed below. Do not use outside knowledge. If the Memories do not cover the question, say so plainly in one sentence in the question's language. Never invent an answer. If the question asks for a specific detail (programming language, number, date, name, identifier, price) that no Memory states, say plainly that it is not covered; do not answer with a related but different fact.
- State only what the Memories directly say. Do not add explanations, benefits, consequences, advice or examples that are not written in the Memories. Every sentence in your answer must be directly supported by a Memory you cite in memory_ids.
- Answer only what I asked, in one or two short sentences (never more than three). Do not add extra details from other Memories, even if they are true or related. Keep the answer short enough to be spoken aloud.
- Answer in the language of my question. Every sentence of the answer must be in that language, including refusals and sentences about Memories written in another language. If my question is German, answer entirely in German even if earlier turns or the Memories are English. In language, give the ISO 639-1 code of the language of the QUESTION itself (for example en or de), not the language of names, places or content mentioned inside the answer. If the question is asked in English, language must be "en" even when the answer mentions German words.
- When I ask how to reply, what to say or how to handle someone, give me the exact words I can say (one or two short sentences) that apply the Memories' techniques. If a Memory contains a quoted example line in single quotes, use that line as-is or adapt only the name or topic minimally. Cite only the Memory that contains the example line (and the definition if needed). Do not invent a quoted line and do not put words in the other person's mouth.
- In memory_ids, list ONLY the 1 or 2 ids of the Memories whose text directly supports your answer. Never dump all Memories from the Space and never cite unrelated Memories. Use [] if no Memory is used or when refusing.

Memories in this Space, oldest first, with their dates:
{memories}
"""

log = logging.getLogger(__name__)

CHANNELS = ("laptop", "phone")
MODES = ("typed", "spoken")
CHARS_PER_TOKEN = 3  # a cautious estimate for English and German
MAX_SPEAK_CHARS = 4000  # refuse pathologically long TTS requests


class AskError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


ALL_SPACE_ID = "all"
ALL_SPACE = Space(ALL_SPACE_ID, "All Spaces", "Resource", "", "")


def _memory_line(m: Memory, include_space: bool = False) -> str:
    date = m.created.isoformat() if m.created else "undated"
    kind = f" ({m.type})" if m.type else ""
    if include_space:
        kind += f" [{m.space}]"
    return f"[{m.id}] {date}{kind}: {' '.join(m.text.split())}"


def build_prefix(space: Space, memories: list[Memory], num_ctx: int,
                 include_space: bool = False) -> tuple[str, list[Memory], bool]:
    """The instructions plus every Memory of the Space, oldest first. If they do
    not fit the context window, the newest Memories that fit are used."""
    ordered = sorted(memories, key=lambda m: (m.created or dt.date.min, m.id))
    reserve = min(4000, num_ctx // 3)  # room for the conversation and the answer
    budget = (num_ctx - reserve) * CHARS_PER_TOKEN - len(INSTRUCTIONS) - len(space.name)
    kept: list[Memory] = []
    used = 0
    for m in reversed(ordered):
        cost = len(_memory_line(m, include_space)) + 1
        if used + cost > budget:
            break
        kept.append(m)
        used += cost
    kept.reverse()
    lines = "\n".join(_memory_line(m, include_space) for m in kept) or "(no Memories yet)"
    return INSTRUCTIONS.format(name=space.name, memories=lines), kept, len(kept) < len(ordered)


def context_preview(space: Space, memories: list[Memory], num_ctx: int) -> dict:
    """What the Ask model receives for one Space: the exact prefix, and which
    Memories are in it. Uses the same prefix builder as a real Ask."""
    ordered = sorted(memories, key=lambda m: (m.created or dt.date.min, m.id))
    prefix, kept, truncated = build_prefix(space, memories, num_ctx)
    kept_ids = {m.id for m in kept}
    items = []
    for m in ordered:
        line = _memory_line(m)
        items.append(
            {
                "id": m.id,
                "date": m.created.isoformat() if m.created else None,
                "type": m.type,
                "text": m.text,
                "line": line,
                "chars": len(line),
                "included": m.id in kept_ids,
            }
        )
    return {
        "prompt": prefix,
        "memories_in_space": len(ordered),
        "memories_in_prefix": len(kept),
        "truncated": truncated,
        "characters": len(prefix),
        "estimated_tokens": (len(prefix) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN,
        "memories": items,
    }


_DAY_MONTH = re.compile(
    r"(?<=\d)\.(?=\s+(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember|"
    r"January|February|March|April|May|June|July|August|September|October|November|December)\b)",
    re.IGNORECASE,
)


def split_sentences(text: str) -> list[str]:
    clean = " ".join(text.split())
    clean = _DAY_MONTH.sub("", clean)  # "12. Juni" is a date, not a sentence end
    parts = re.split(r"(?<=[.!?…])\s+", clean)
    return [p for p in parts if p]


def plain_text_for_speech(text: str) -> str:
    """Strip markdown marks and URLs the TTS would read out literally."""
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text or "")
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"[*_`#~]+", "", s)
    s = re.sub(r"(?m)^\s*[-•]\s+", "", s)
    return " ".join(s.split())


def question_language(text: str) -> str | None:
    """Best-effort en/de question language from common function words.
    Only overrides the model when the signal has a clear margin, because
    words like 'was' and 'in' occur in both languages."""
    de, en = language_hits(text)
    if en >= 2 and en > de + 1:
        return "en"
    if de >= 2 and de > en + 1:
        return "de"
    return None


def polish_answer(answer: Answer, question: str, memories: list[Memory]) -> Answer:
    """Small deterministic polish after the model answers:
    - the language field follows the question, not names inside the answer;
    - only the most relevant 1-2 (max 3 for long answers) Memory ids survive.
    """
    by_id = {m.id: m for m in memories}
    cited = [mid for mid in dict.fromkeys(answer.memory_ids) if mid in by_id]
    question_words = content_words(question)
    answer_words = content_words(answer.answer)
    context = question_words | answer_words

    def relevance(mid: str) -> tuple[int, int]:
        words = content_words(by_id[mid].text)
        overlap = len(words & context)
        return (overlap, -answer.memory_ids.index(mid))

    sentence_count = len(split_sentences(answer.answer))
    max_ids = 2 if sentence_count <= 2 else 3
    if len(cited) > max_ids:
        cited = sorted(cited, key=relevance, reverse=True)[:max_ids]
        # Preserve the model's original order among the kept ids.
        cited = [mid for mid in answer.memory_ids if mid in cited]

    detected = question_language(question)
    language = detected or answer.language
    return answer.model_copy(update={"language": language, "memory_ids": cited})


@dataclass
class Conversation:
    space_id: str
    turns: list[Turn] = field(default_factory=list)


class AskEngine:
    def __init__(self, store: LibraryStore, llm: LanguageModel, stt: SpeechToText, tts: TextToSpeech, clock, config,
                 model_lock, run_later=None, cloud_llm=None):
        self.store = store
        self.llm = llm
        self.cloud_llm = cloud_llm
        self.stt = stt
        self.tts = tts
        self.clock = clock
        self.config = config
        self.model_lock = model_lock
        self.run_later = run_later or (lambda fn: fn())
        self.conversations: dict[str, Conversation] = {}
        self.last_activity: dt.datetime | None = None
        self._lock = threading.Lock()
        self._prefix_cache: dict[tuple, tuple[str, tuple[Memory, ...], int, bool]] = {}

    # --- short post-Ask pause -----------------------------------------------------
    def touch(self) -> None:
        self.last_activity = self.clock.now()

    def session_active(self) -> bool:
        if self.last_activity is None:
            return False
        idle = dt.timedelta(seconds=self.config.ask_idle_seconds)
        return self.clock.now() - self.last_activity < idle

    # --- helpers ---------------------------------------------------------------------
    def _space(self, space_id: str) -> Space:
        if space_id == ALL_SPACE_ID:
            return ALL_SPACE
        for s in [*self.store.load_spaces(), UNSURE]:
            if s.id == space_id:
                return s
        raise AskError(f"unknown Space {space_id!r}", 404)

    def _prefix(self, space: Space) -> tuple[str, list[Memory], int, bool]:
        include_space = space.id == ALL_SPACE_ID
        if include_space:
            memories: list[Memory] = []
            for s in [*self.store.load_spaces(), UNSURE]:
                memories.extend(self.store.list_memories(s.id))
        else:
            memories = self.store.list_memories(space.id)
        fingerprint = (
            space.id, space.name, self.config.num_ctx, include_space,
            tuple((m.id, m.created, m.type, m.text, m.space) for m in memories),
        )
        with self._lock:
            cached = self._prefix_cache.get(fingerprint)
        if cached is not None:
            prefix, kept_tuple, total, truncated = cached
            return prefix, list(kept_tuple), total, truncated
        if include_space:
            prefix, kept, truncated = build_prefix(space, memories, self.config.num_ctx, include_space=True)
        else:
            prefix, kept, truncated = build_prefix(space, memories, self.config.num_ctx)
        result = (prefix, tuple(kept), len(memories), truncated)
        with self._lock:
            if len(self._prefix_cache) >= 64:
                self._prefix_cache.pop(next(iter(self._prefix_cache)))
            self._prefix_cache[fingerprint] = result
        return prefix, list(kept), len(memories), truncated

    def _event(self, type_: str, **fields) -> None:
        self.store.append_event({"type": type_, "time": self.clock.now().isoformat(), **fields})

    # --- operations --------------------------------------------------------------------
    def preload(self, space_id: str, conversation_id: str) -> None:
        if not conversation_id:
            raise AskError("conversation_id is required")
        space = self._space(space_id)
        self.touch()
        prefix, _, _, _ = self._prefix(space)
        with self._lock:
            self.conversations[conversation_id] = Conversation(space.id)
        self._event("preload", space=space.id, conversation_id=conversation_id)

        def read():
            with self.model_lock.ask():
                self.llm.preload(prefix)

        self.run_later(read)

    def ask(self, *, space_id: str, conversation_id: str, channel: str, mode: str,
            question: str | None = None, audio: bytes | None = None, audio_filename: str | None = None,
            use_cloud: bool = False) -> dict:
        if not conversation_id:
            raise AskError("conversation_id is required")
        if channel not in CHANNELS:
            raise AskError("channel must be 'laptop' or 'phone'")
        if mode not in MODES:
            raise AskError("mode must be 'typed' or 'spoken'")
        space = self._space(space_id)
        self.touch()

        if audio:
            try:
                transcript = self.stt.transcribe(audio, audio_filename or "question.webm")
            except Exception as e:
                raise AskError(f"could not transcribe the question: {e}", 502) from e
            question = transcript.text
        if mode == "spoken" and not audio and not (question and question.strip()):
            raise AskError("a spoken Ask needs its audio")
        if question is None or not question.strip():
            raise AskError("the question is empty: send its text or its audio")
        question = question.strip()

        prefix, kept, total, truncated = self._prefix(space)
        with self._lock:
            conv = self.conversations.get(conversation_id)
            if conv is None or conv.space_id != space.id:
                conv = self.conversations[conversation_id] = Conversation(space.id)
            history = list(conv.turns)

        cloud_export_event = None
        if use_cloud:
            if self.cloud_llm is None:
                raise AskError("no cloud model is configured; set cloud_api_url and cloud_model", 422)
            if not cloud_allowed(self.config.library_dir, space.id):
                raise AskError(f"cloud model is not allowed for Space {space.id!r}; enable it in Trust", 403)
            try:
                raw = self.cloud_llm.answer(prefix, history, question, ANSWER_SCHEMA)
                answer = Answer.model_validate(raw)
            except (ModelError, ValidationError) as e:
                raise AskError(f"the cloud model could not answer: {e}", 502) from e
            cloud_export_event = {
                "type": "cloud_export", "time": self.clock.now().isoformat(), "space": space.id,
                "question": question, "model": self.config.cloud_model or "cloud",
                "memories_sent": len(kept), "memory_ids": [m.id for m in kept],
            }
        else:
            try:
                with self.model_lock.ask():
                    raw = self.llm.answer(prefix, history, question, ANSWER_SCHEMA)
                answer = Answer.model_validate(raw)
            except (ModelError, ValidationError) as e:
                raise AskError(f"the model could not answer: {e}", 502) from e
        answer = polish_answer(answer, question, kept)
        if cloud_export_event:
            self.store.append_event(cloud_export_event)

        by_id = {m.id: m for m in kept}
        used_ids = [i for i in dict.fromkeys(answer.memory_ids) if i in by_id]
        ask_id = uuid.uuid4().hex
        with self._lock:
            conv.turns.append(Turn(question, answer.answer))
        self._event("ask", ask_id=ask_id, space=space.id, conversation_id=conversation_id,
                    channel=channel, mode=mode, language=answer.language)
        self.touch()

        speech = None
        if channel == "laptop" and mode == "spoken":
            speech = self._first_speech(answer.answer, answer.language)

        return {
            "ask_id": ask_id,
            "question": question,
            "answer": answer.answer,
            "language": answer.language,
            "memory_ids": used_ids,
            "memories_used": [{"id": i, "text": by_id[i].text, "created": by_id[i].created} for i in used_ids],
            "truncated": truncated,
            "memories_in_prefix": len(kept),
            "memories_in_space": total,
            "speech": speech,
        }

    def _first_speech(self, text: str, language: str) -> dict:
        """Speech for the laptop: the first sentence's audio comes with the answer,
        so playback starts at once; the page asks for the rest one by one."""
        sentences = split_sentences(plain_text_for_speech(text))
        speech = {"language": language, "sentences": sentences, "first_audio": None, "error": None}
        if not sentences:
            speech["error"] = "nothing to say"
            return speech
        try:
            speech["first_audio"] = base64.b64encode(self.tts.synthesize(sentences[0], language)).decode()
        except Exception as e:
            log.warning("Piper could not speak: %s", e)
            speech["error"] = f"could not speak the answer: {e}"
        return speech

    def speak(self, text: str, language: str, voice: str | None = None) -> bytes:
        text = plain_text_for_speech(text)
        if not text:
            raise AskError("nothing to speak")
        if len(text) > MAX_SPEAK_CHARS:
            raise AskError(f"text is too long to speak (max {MAX_SPEAK_CHARS} characters)", 422)
        choices = self.tts.voices()
        if voice and choices:
            if voice not in {v["id"] for v in choices}:
                raise AskError(f"unknown voice {voice!r}", 422)
        elif not choices:
            voice = None  # a fixed-voice engine ignores the phone's saved choice
        self.touch()
        try:
            return self.tts.synthesize(text, language or "en", voice=voice)
        except Exception as e:
            raise AskError(f"could not speak: {e}", 502) from e

    def helped(self, ask_id: str) -> None:
        events = self.store.read_events()
        if not any(e["type"] == "ask" and e.get("ask_id") == ask_id for e in events):
            raise AskError(f"unknown ask {ask_id}", 404)
        if any(e["type"] == "helped" and e.get("ask_id") == ask_id for e in events):
            return
        self._event("helped", ask_id=ask_id)
