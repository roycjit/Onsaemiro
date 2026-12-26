# SPDX-License-Identifier: Apache-2.0
"""KokoroSpeech: British English WAV synthesis, lazy loading, Piper fallback, config wiring."""

from __future__ import annotations

import io
import struct
import sys
import types
import wave

import numpy as np
import pytest

from onsaemiro.__main__ import build_adapters
from onsaemiro.adapters import ModelError
from onsaemiro.adapters.fakes import FakeTextToSpeech
from onsaemiro.adapters.kokoro import KokoroSpeech
from onsaemiro.adapters.piper import PiperSpeech
from onsaemiro.config import Config, ConfigError


@pytest.fixture
def kokoro(monkeypatch):
    class FakeKokoro:
        created: list = []
        fail_init: Exception | None = None
        fail_create: Exception | None = None

        def __init__(self, model_path, voices_path):
            self.args = (model_path, voices_path)
            self.calls = []
            if FakeKokoro.fail_init is not None:
                raise FakeKokoro.fail_init
            FakeKokoro.created.append(self)

        def create(self, text, voice="af_sarah", speed=1.0, lang="en-us"):
            self.calls.append((text, voice, speed, lang))
            if FakeKokoro.fail_create is not None:
                raise FakeKokoro.fail_create
            return np.array([0.0, 0.5, -0.5, 1.5, -2.0], dtype=np.float32), 24000

    FakeKokoro.created = []
    FakeKokoro.fail_init = None
    FakeKokoro.fail_create = None
    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=FakeKokoro))
    return FakeKokoro


def test_kokoro_speaks_british_english_as_24khz_wav(kokoro):
    tts = KokoroSpeech("model.onnx", "voices.bin")
    audio = tts.synthesize("Hello there.", "en")
    [engine] = kokoro.created
    assert engine.args == ("model.onnx", "voices.bin")
    assert engine.calls == [("Hello there.", "bm_george", 1.0, "en-gb")]
    with wave.open(io.BytesIO(audio)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 24000, 5)
        values = struct.unpack("<5h", w.readframes(5))
    assert values == (0, 16383, -16383, 32767, -32767)  # clipped to int16


def test_kokoro_loads_once_and_uses_the_configured_voice(kokoro):
    tts = KokoroSpeech("m", "v", voice="bf_emma")
    tts.synthesize("One.", "en")
    tts.synthesize("Two.", "en-GB")
    assert len(kokoro.created) == 1  # loaded once and reused
    assert [call[1] for call in kokoro.created[0].calls] == ["bf_emma", "bf_emma"]


def test_kokoro_accepts_a_per_request_british_voice(kokoro):
    tts = KokoroSpeech("m", "v")
    tts.synthesize("Hello.", "en", voice="bm_lewis")
    assert kokoro.created[0].calls[0][1] == "bm_lewis"


def test_kokoro_lists_the_british_voices_and_its_default(kokoro):
    tts = KokoroSpeech("m", "v", voice="bm_george")
    voices = tts.voices()
    ids = [v["id"] for v in voices]
    assert ids == ["bm_george", "bm_lewis", "bf_emma", "bf_isabella"]
    assert all(v["name"] and v["gender"] in ("male", "female") for v in voices)
    assert tts.default_voice == "bm_george"


def test_kokoro_rejects_an_unknown_voice(kokoro):
    tts = KokoroSpeech("m", "v")
    with pytest.raises(ModelError, match="voice"):
        tts.synthesize("Hello.", "en", voice="xx_nope")
    assert kokoro.created == []


def test_german_uses_the_piper_fallback_without_loading_kokoro(kokoro):
    fallback = FakeTextToSpeech()
    tts = KokoroSpeech("m", "v", fallback=fallback)
    assert tts.synthesize("Hallo", "de") == "RIFF-fake-de:Hallo".encode()
    assert fallback.calls == [("Hallo", "de")]
    assert kokoro.created == []


def test_without_a_fallback_other_languages_are_refused(kokoro):
    tts = KokoroSpeech("m", "v")
    with pytest.raises(ModelError, match="de"):
        tts.synthesize("Hallo", "de")
    assert kokoro.created == []


def test_load_and_synthesis_errors_are_model_errors(kokoro):
    kokoro.fail_init = RuntimeError("missing model.onnx")
    with pytest.raises(ModelError, match="could not load.*missing model.onnx"):
        KokoroSpeech("model.onnx", "voices.bin").synthesize("Hi.", "en")
    kokoro.fail_init = None
    kokoro.fail_create = RuntimeError("onnx boom")
    with pytest.raises(ModelError, match="could not speak.*onnx boom"):
        KokoroSpeech("model.onnx", "voices.bin").synthesize("Hi.", "en")


def test_config_requires_both_kokoro_paths(tmp_path):
    with pytest.raises(ConfigError, match="kokoro"):
        Config(library_dir=tmp_path, token="t", kokoro_model="m")
    with pytest.raises(ConfigError, match="kokoro"):
        Config(library_dir=tmp_path, token="t", kokoro_voices="v")
    config = Config(library_dir=tmp_path, token="t", kokoro_model="m", kokoro_voices="v")
    assert config.kokoro_voice == "bm_george"


def test_build_adapters_uses_kokoro_with_german_piper_fallback_when_configured(tmp_path):
    config = Config(
        library_dir=tmp_path,
        token="t",
        kokoro_model="m.onnx",
        kokoro_voices="v.bin",
        piper_voice_en="unused-en.onnx",
        piper_voice_de="de.onnx",
    )
    _, _, tts = build_adapters(config)
    assert isinstance(tts, KokoroSpeech)
    assert tts.voice == "bm_george"
    assert isinstance(tts.fallback, PiperSpeech)
    assert tts.fallback.paths == {"de": "de.onnx"}


def test_build_adapters_keeps_piper_when_kokoro_is_not_configured(tmp_path):
    config = Config(library_dir=tmp_path, token="t", piper_voice_en="en.onnx", piper_voice_de="de.onnx")
    _, _, tts = build_adapters(config)
    assert isinstance(tts, PiperSpeech)
