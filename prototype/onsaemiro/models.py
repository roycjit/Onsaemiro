# SPDX-License-Identifier: Apache-2.0
"""Data types shared by the modules: Captures, proposals, Memories, To-dos and
the output the filing model must return."""

from __future__ import annotations

import datetime as dt
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MemoryType = Literal["fact", "preference", "decision", "idea"]
MEMORY_TYPES = ("fact", "preference", "decision", "idea")
CaptureKind = Literal["voice", "text", "photo", "mixed"]
CaptureStatus = Literal["waiting", "processed", "failed"]


class CaptureAttachment(BaseModel):
    """One raw file stored in a multi-modal Capture (mixed kind)."""

    kind: Literal["image", "audio", "text"]
    file: str
    filename: str | None = None


class CaptureMeta(BaseModel):
    id: str
    kind: CaptureKind
    captured_at: dt.datetime
    received_at: dt.datetime
    status: CaptureStatus = "waiting"
    attempts: int = 0
    last_attempt_at: dt.datetime | None = None
    failure_reason: str | None = None
    transcript: str | None = None
    summary: str | None = None
    template: str | None = None
    context: str | None = None
    language: str | None = None
    # Optional note attached to a photo or mixed Capture; kept as it arrived.
    note: str | None = None
    processed_at: dt.datetime | None = None
    raw_file: str
    # Multi-modal raw files (images/audio/text) for kind="mixed". Legacy
    # voice/text/photo Captures keep their single raw_file and leave this empty.
    attachments: list[CaptureAttachment] = Field(default_factory=list)
    # Optional stored local-vs-cloud comparison for the Review page.
    cloud_analysis: dict | None = None


class Proposal(BaseModel):
    id: str
    capture_id: str
    kind: Literal["memory", "todo"]
    type: MemoryType | None = None
    text: str
    space: str
    people: list[str] = Field(default_factory=list)
    things: list[str] = Field(default_factory=list)
    importance: int = 2
    language: str | None = None
    status: Literal["pending", "approved", "deleted"] = "pending"
    fixes: list[str] = Field(default_factory=list)


def short_summary(text: str | None, limit: int = 160) -> str | None:
    """One-line summary from a transcript: its first sentence, truncated cleanly."""
    if not text:
        return None
    clean = " ".join(str(text).split())
    if not clean:
        return None
    parts = re.split(r"(?<=[.!?…])\s+", clean, maxsplit=1)
    first = parts[0]
    if len(first) > limit:
        cut = first[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
        first = cut + "…"
    return first


class Memory(BaseModel):
    id: str
    type: str | None = None
    space: str
    links: list[str] = Field(default_factory=list)
    people: list[str] = Field(default_factory=list)
    things: list[str] = Field(default_factory=list)
    importance: int | None = None
    language: str | None = None
    created: dt.date | None = None
    source: str | None = None
    text: str


class Source(BaseModel):
    id: str
    title: str
    kind: str = "web"
    url: str | None = None
    created: dt.datetime | None = None
    tags: list[str] = Field(default_factory=list)
    content: str = ""
    metadata: dict = Field(default_factory=dict)


class Todo(BaseModel):
    space: str
    text: str
    done: bool = False


class ReviewAction(BaseModel):
    action: Literal["approve", "approve_all", "move", "edit", "delete"]
    proposal_id: str | None = None
    capture_id: str | None = None
    space: str | None = None
    text: str | None = None
    type: Literal["fact", "preference", "decision", "idea", "todo"] | None = None


# --- What the filing model must return ---------------------------------------


class Segment(BaseModel):
    """One atomic, self-contained item split out of a Capture's text."""

    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1)
    language: str | None = None


class Segments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    segments: list[Segment]


def segmentation_schema() -> dict:
    """JSON schema for stage 1: split a Capture into text+language segments."""
    return {
        "type": "object",
        "properties": {
            "segments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "language": {
                            "type": "string",
                            "description": "ISO 639-1 code of the language this item was said in",
                        },
                    },
                    "required": ["text", "language"],
                },
            },
        },
        "required": ["segments"],
    }


class FiledItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["memory", "todo"]
    type: MemoryType | None = None
    text: str = Field(min_length=1)
    space: str
    people: list[str] = Field(default_factory=list)
    things: list[str] = Field(default_factory=list)
    importance: int = Field(ge=1, le=3)
    # ISO 639-1 code of the language the item was said in; a mixed Capture has several.
    language: str | None = None

    @model_validator(mode="after")
    def memory_has_a_type(self):
        if self.kind == "memory" and self.type is None:
            raise ValueError("a Memory needs a type")
        if self.kind == "todo":
            self.type = None
        return self


class Filing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str = Field(min_length=2)
    items: list[FiledItem]
    # One short sentence saying what a photo shows; unused for text and voice.
    summary: str | None = None


def filing_schema(space_ids: list[str], require_summary: bool = False) -> dict:
    """JSON schema for structured output. Property order is the order
    the model writes in: each item's text comes before its language, and the
    Capture's main language comes last, so it cannot steer the items.
    Photos require the one-line summary; text and voice Captures do not."""
    required = ["items", "language"] + (["summary"] if require_summary else [])
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "language": {"type": "string", "description": "ISO 639-1 code of the language this item was said in"},
                        "kind": {"type": "string", "enum": ["memory", "todo"]},
                        "type": {"type": ["string", "null"], "enum": [*MEMORY_TYPES, None]},
                        "space": {"type": "string", "enum": list(space_ids)},
                        "people": {"type": "array", "items": {"type": "string"}},
                        "things": {"type": "array", "items": {"type": "string"}},
                        "importance": {"type": "integer", "enum": [1, 2, 3]},
                    },
                    "required": ["text", "language", "kind", "type", "space", "people", "things", "importance"],
                },
            },
            "summary": {"type": "string", "description": "One short sentence saying what a photo shows"},
            "language": {"type": "string", "description": "ISO 639-1 code of the Capture's main language, e.g. en or de"},
        },
        "required": required,
    }


ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "language": {"type": "string", "description": "ISO 639-1 code of the question's language"},
        "memory_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["answer", "language", "memory_ids"],
}


class Answer(BaseModel):
    answer: str = Field(min_length=1)
    language: str = Field(min_length=2)
    memory_ids: list[str] = Field(default_factory=list)
