# SPDX-License-Identifier: Apache-2.0
"""Deterministic fakes of the three adapters, for tests."""

from __future__ import annotations

from dataclasses import dataclass

from . import LanguageModel, ModelError, SpeechToText, TextToSpeech, Transcript, Turn


@dataclass
class FileCall:
    system: str
    user: str
    schema: dict


@dataclass
class ImageCall:
    system: str
    user: str
    image: bytes
    filename: str
    schema: dict


@dataclass
class ImagesCall:
    system: str
    user: str
    images: list[tuple[bytes, str]]
    schema: dict


@dataclass
class AnswerCall:
    prefix: str
    history: list[Turn]
    question: str
    schema: dict


class FakeLanguageModel(LanguageModel):
    """Filing results are taken from `filing_results` in order; when it is empty,
    `default_filing` is returned for classification and `default_segmentation`
    for segmentation. An Exception in the list is raised instead."""

    def __init__(self):
        self.loaded = True
        self.server_up = True
        self.filing_results: list = []
        self.default_filing: dict = {"language": "en", "items": []}
        self.default_segmentation: dict = {"segments": []}
        self.image_results: list = []
        self.default_image_filing: dict = {"language": "en", "items": [], "summary": None}
        self.answer_results: list = []
        self.default_answer: dict = {"answer": "I don't know.", "language": "en", "memory_ids": []}
        self.file_calls: list[FileCall] = []
        self.image_calls: list[ImageCall] = []
        self.images_calls: list[ImagesCall] = []
        self.preload_calls: list[str] = []
        self.answer_calls: list[AnswerCall] = []

    def file(self, system, user, schema):
        self.file_calls.append(FileCall(system, user, schema))
        if self.filing_results:
            result = self.filing_results.pop(0)
        elif "segments" in schema.get("properties", {}):
            result = self.default_segmentation
        else:
            result = self.default_filing
        if isinstance(result, Exception):
            raise result
        return result

    def file_image(self, system, user, image, filename, schema):
        self.image_calls.append(ImageCall(system, user, bytes(image), filename, schema))
        result = self.image_results.pop(0) if self.image_results else self.default_image_filing
        if isinstance(result, Exception):
            raise result
        return result

    def file_images(self, system, user, images, schema):
        self.images_calls.append(ImagesCall(system, user, [(bytes(image), filename) for image, filename in images], schema))
        result = self.image_results.pop(0) if self.image_results else self.default_image_filing
        if isinstance(result, Exception):
            raise result
        return result

    def preload(self, prefix):
        self.preload_calls.append(prefix)

    def answer(self, prefix, history, question, schema):
        self.answer_calls.append(AnswerCall(prefix, list(history), question, schema))
        result = self.answer_results.pop(0) if self.answer_results else self.default_answer
        if isinstance(result, Exception):
            raise result
        return result

    def is_loaded(self):
        return self.loaded

    def is_up(self):
        return self.server_up


class FakeSpeechToText(SpeechToText):
    def __init__(self, text: str = "Fake transcript", language: str = "en"):
        self.results: list = []
        self.default = Transcript(text, language)
        self.calls: list[tuple[bytes, str]] = []

    def transcribe(self, audio, filename):
        self.calls.append((bytes(audio), filename))
        result = self.results.pop(0) if self.results else self.default
        if isinstance(result, Exception):
            raise result
        return result


class FakeTextToSpeech(TextToSpeech):
    def __init__(self):
        self.calls: list[tuple] = []
        self.voice_options: list[dict] = []
        self.default_voice = ""

    def voices(self):
        return list(self.voice_options)

    def synthesize(self, text, language, voice=None):
        self.calls.append((text, language) if voice is None else (text, language, voice))
        return f"RIFF-fake-{language}:{text}".encode()


__all__ = ["FakeLanguageModel", "FakeSpeechToText", "FakeTextToSpeech", "ModelError"]
