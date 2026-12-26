# SPDX-License-Identifier: Apache-2.0
"""The real text-to-speech: Piper, with one English and one German voice."""

from __future__ import annotations

import io
import threading
import wave

from . import ModelError, TextToSpeech


class PiperSpeech(TextToSpeech):
    """`voices` maps a language code to a Piper .onnx voice file. A language
    without a voice falls back to English."""

    def __init__(self, voices: dict[str, str]):
        self.paths = {lang: path for lang, path in voices.items() if path}
        self._voices: dict[str, object] = {}
        self._lock = threading.Lock()

    def _voice(self, language: str):
        lang = language if language in self.paths else "en"
        if lang not in self.paths:
            raise ModelError(f"no Piper voice configured for {language!r}")
        with self._lock:
            if lang not in self._voices:
                try:
                    from piper_tts import PiperVoice  # piper-tts 1.9+
                except ImportError:
                    from piper import PiperVoice

                self._voices[lang] = PiperVoice.load(self.paths[lang])
            return self._voices[lang]

    def synthesize(self, text, language, voice=None):
        voice = self._voice(language)
        buf = io.BytesIO()
        try:
            with wave.open(buf, "wb") as wav:
                if hasattr(voice, "synthesize_wav"):  # piper-tts 1.3+
                    voice.synthesize_wav(text, wav)
                else:  # piper-tts 1.2
                    voice.synthesize(text, wav)
        except Exception as e:
            raise ModelError(f"Piper could not speak: {e}") from e
        return buf.getvalue()
