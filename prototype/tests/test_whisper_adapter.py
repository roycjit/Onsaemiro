# SPDX-License-Identifier: Apache-2.0
"""Whisper adapter: default model and MPS-to-CPU fallback."""

from __future__ import annotations

from pathlib import Path

import faster_whisper
import pytest

from companion.adapters import ModelError
from companion.adapters.whisper import WhisperSpeechToText
from companion.config import Config


@pytest.fixture
def fake_constructor(monkeypatch):
    calls: list[tuple] = []
    fail_devices: set[str] = set()

    class FakeModel:
        def __init__(self, model, device="cpu", compute_type="int8", local_files_only=False, **kwargs):
            calls.append((model, device, compute_type, local_files_only))
            if device in fail_devices:
                raise RuntimeError(f"{device} unavailable")

    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeModel)
    return calls, fail_devices


def test_auto_prefers_mps_and_falls_back_to_cpu(fake_constructor, monkeypatch):
    calls, fail_devices = fake_constructor
    fail_devices.add("mps")
    monkeypatch.setattr("sys.platform", "darwin")
    stt = WhisperSpeechToText()
    assert stt._load() is not None
    assert calls == [
        ("large-v3-turbo", "mps", "float16", True),
        ("large-v3-turbo", "cpu", "int8", True),
    ]
    assert stt._load() is not None
    assert len(calls) == 2  # the loaded model is reused


def test_auto_uses_mps_when_available(fake_constructor, monkeypatch):
    calls, _ = fake_constructor
    monkeypatch.setattr("sys.platform", "darwin")
    WhisperSpeechToText()._load()
    assert calls == [("large-v3-turbo", "mps", "float16", True)]


def test_explicit_device_is_used_directly(fake_constructor):
    calls, _ = fake_constructor
    WhisperSpeechToText("small", device="cpu", compute_type="int8")._load()
    assert calls == [("small", "cpu", "int8", True)]


def test_all_devices_failing_reports_the_download_hint(fake_constructor, monkeypatch):
    calls, _ = fake_constructor

    # Replace the fake with one that always fails.
    def broken(model, device="cpu", compute_type="int8", local_files_only=False, **kwargs):
        calls.append((model, device, compute_type, local_files_only))
        raise RuntimeError("no model files")

    monkeypatch.setattr(faster_whisper, "WhisperModel", broken)
    monkeypatch.setattr("sys.platform", "darwin")
    with pytest.raises(ModelError, match="large-v3-turbo") as excinfo:
        WhisperSpeechToText()._load()
    assert "Download it once" in str(excinfo.value)
    assert [c[1] for c in calls] == ["mps", "cpu"]


def test_config_defaults_to_the_large_turbo_whisper_model():
    assert Config(library_dir=Path("/tmp"), token="t").whisper_model == "large-v3-turbo"


# --- language allow-list: stop Whisper misreading short phone clips as e.g. Icelandic ---

import types

import numpy as np

import faster_whisper.vad as faster_vad


class _Engine:
    def __init__(self, detected="is", all_probs=None):
        self.calls = []
        self.detected = detected
        self.all_probs = all_probs

    def transcribe(self, audio, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("language") is None:
            info = types.SimpleNamespace(language=self.detected, language_probability=0.96,
                                         all_language_probs=self.all_probs)
            return [types.SimpleNamespace(text="Það er smissið.", end=3.0)], info
        info = types.SimpleNamespace(language=kwargs["language"], language_probability=1.0,
                                     all_language_probs=None)
        return [types.SimpleNamespace(text="What is the infection?", end=3.0)], info


def _fake_audio(monkeypatch):
    monkeypatch.setattr(faster_whisper, "decode_audio", lambda buf, sampling_rate=16000: np.zeros(16000 * 3, dtype=np.float32))
    monkeypatch.setattr(faster_vad, "get_speech_timestamps", lambda samples, options: [{"start": 0, "end": 16000 * 3}])


def test_wrong_language_detection_retries_with_an_allowed_language(monkeypatch):
    _fake_audio(monkeypatch)
    engine = _Engine(all_probs=[("is", 0.96), ("en", 0.03), ("de", 0.01)])
    stt = WhisperSpeechToText("small", languages=["en", "de"])
    stt._model = engine
    result = stt.transcribe(b"audio", "question.m4a")
    assert result.text == "What is the infection?"
    assert result.language == "en"
    assert [call.get("language") for call in engine.calls] == [None, "en"]


def test_wrong_language_uses_the_best_probability_among_allowed_languages(monkeypatch):
    _fake_audio(monkeypatch)
    engine = _Engine(all_probs=[("is", 0.90), ("de", 0.06), ("en", 0.04)])
    stt = WhisperSpeechToText("small", languages=["en", "de"])
    stt._model = engine
    assert stt.transcribe(b"audio", "question.m4a").language == "de"
    assert engine.calls[-1]["language"] == "de"


def test_wrong_language_falls_back_to_the_first_allowed_language(monkeypatch):
    _fake_audio(monkeypatch)
    engine = _Engine(all_probs=None)
    stt = WhisperSpeechToText("small", languages=["en", "de"])
    stt._model = engine
    assert stt.transcribe(b"audio", "question.m4a").language == "en"


def test_an_allowed_detected_language_is_not_retried(monkeypatch):
    _fake_audio(monkeypatch)
    engine = _Engine(detected="de")
    stt = WhisperSpeechToText("small", languages=["en", "de"])
    stt._model = engine
    result = stt.transcribe(b"audio", "question.m4a")
    assert result.language == "de"
    assert len(engine.calls) == 1


def test_no_allowlist_keeps_unrestricted_auto_detection(monkeypatch):
    _fake_audio(monkeypatch)
    engine = _Engine()
    stt = WhisperSpeechToText("small", languages=[])
    stt._model = engine
    assert stt.transcribe(b"audio", "question.m4a").language == "is"
    assert len(engine.calls) == 1


def test_config_defaults_whisper_languages_to_english_and_german(tmp_path):
    from companion.config import Config
    assert Config(library_dir=tmp_path, token="t").whisper_languages == ["en", "de"]
