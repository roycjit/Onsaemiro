# SPDX-License-Identifier: Apache-2.0
"""Model adapters: language model, speech-to-text and text-to-speech.

Each is a small interface. Real versions use Ollama, Whisper and Piper; the
fakes in `fakes.py` return configured results and record what they were sent.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class ModelError(Exception):
    """The model could not be reached, or returned something unusable."""


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str


class LanguageModel(ABC):
    @abstractmethod
    def file(self, system: str, user: str, schema: dict) -> dict:
        """Structured filing: returns the parsed JSON object the model wrote."""

    def file_image(self, system: str, user: str, image: bytes, filename: str, schema: dict) -> dict:
        """Structured filing from an image Capture. Models without vision refuse."""
        raise ModelError("this language model cannot read images")

    def file_images(self, system: str, user: str, images: list[tuple[bytes, str]], schema: dict) -> dict:
        """Structured filing from multiple images in one Capture."""
        if len(images) == 1:
            image, filename = images[0]
            return self.file_image(system, user, image, filename, schema)
        raise ModelError("this language model cannot read multiple images")

    @abstractmethod
    def preload(self, prefix: str) -> None:
        """Make the model read the prefix without asking for an answer."""

    @abstractmethod
    def answer(self, prefix: str, history: list[Turn], question: str, schema: dict) -> dict:
        """Answer on a reusable prefix, after the earlier turns of the conversation."""

    @abstractmethod
    def is_loaded(self) -> bool: ...

    def is_up(self) -> bool:
        """Whether the model server answers at all. A loaded check is separate."""
        return True


class SpeechToText(ABC):
    @abstractmethod
    def transcribe(self, audio: bytes, filename: str) -> Transcript: ...


class TextToSpeech(ABC):
    @abstractmethod
    def synthesize(self, text: str, language: str, voice: str | None = None) -> bytes:
        """Returns WAV audio in the voice for the language."""

    def voices(self) -> list[dict]:
        """Voices the speaker lets the caller choose, or [] when there is one fixed voice."""
        return []
