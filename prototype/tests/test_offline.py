# SPDX-License-Identifier: Apache-2.0
"""Spec: nothing is sent outside the laptop at run time."""

import sys
import types

import pytest

from onsaemiro.adapters import ModelError


def test_whisper_loads_only_local_model_files(monkeypatch):
    seen = {}

    class FakeWhisperModel:
        def __init__(self, size, **kwargs):
            seen.update(kwargs, size=size)

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisperModel))
    from onsaemiro.adapters.whisper import WhisperSpeechToText

    WhisperSpeechToText("small")._load()
    assert seen["local_files_only"] is True


def test_whisper_without_a_downloaded_model_says_how_to_get_it(monkeypatch):
    class Missing:
        def __init__(self, size, **kwargs):
            raise RuntimeError("model not found locally")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Missing))
    from onsaemiro.adapters.whisper import WhisperSpeechToText

    with pytest.raises(ModelError, match="(?i)download"):
        WhisperSpeechToText("small")._load()
