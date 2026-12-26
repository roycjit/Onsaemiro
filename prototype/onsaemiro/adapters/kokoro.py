# SPDX-License-Identifier: Apache-2.0
"""The natural text-to-speech: Kokoro on this Mac, British English by default."""

from __future__ import annotations

import io
import threading
import wave

from . import ModelError, TextToSpeech

BRITISH_VOICES = [
    {"id": "bm_george", "name": "George", "gender": "male"},
    {"id": "bm_lewis", "name": "Lewis", "gender": "male"},
    {"id": "bf_emma", "name": "Emma", "gender": "female"},
    {"id": "bf_isabella", "name": "Isabella", "gender": "female"},
]


class KokoroSpeech(TextToSpeech):
    """Synthesizes English with a British Kokoro voice and returns a WAV file.

    The model is loaded on the first spoken answer. Other languages use the
    optional fallback (Piper) when one is given.
    """

    def __init__(
        self,
        model_path: str,
        voices_path: str,
        voice: str = "bm_george",
        language: str = "en-gb",
        speed: float = 1.0,
        fallback: TextToSpeech | None = None,
    ):
        self.model_path = model_path
        self.voices_path = voices_path
        self.voice = voice
        self.language = language
        self.speed = speed
        self.fallback = fallback
        self._engine = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._engine is None:
                try:
                    from kokoro_onnx import Kokoro

                    self._engine = Kokoro(self.model_path, self.voices_path)
                except Exception as e:
                    raise ModelError(
                        f"Kokoro could not load ({self.model_path}, {self.voices_path}): {e}"
                    ) from e
            return self._engine

    @property
    def default_voice(self) -> str:
        return self.voice

    def voices(self) -> list[dict]:
        return [dict(v) for v in BRITISH_VOICES]

    def synthesize(self, text, language, voice=None):
        lang = (language or "en").lower()
        if not lang.startswith("en"):
            if self.fallback is not None:
                return self.fallback.synthesize(text, language)
            raise ModelError(f"no voice configured for {language!r}")
        chosen = voice or self.voice
        if chosen not in {v["id"] for v in BRITISH_VOICES}:
            raise ModelError(f"unknown Kokoro voice {chosen!r}")
        engine = self._load()
        try:
            import numpy as np

            samples, sample_rate = engine.create(
                text, voice=chosen, speed=self.speed, lang=self.language
            )
            pcm = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
            pcm = (pcm * 32767.0).astype("<i2").tobytes()
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(int(sample_rate))
                wav.writeframes(pcm)
        except ModelError:
            raise
        except Exception as e:
            raise ModelError(f"Kokoro could not speak: {e}") from e
        return buf.getvalue()
