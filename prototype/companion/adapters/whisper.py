# SPDX-License-Identifier: Apache-2.0
"""The real speech-to-text: faster-whisper on this laptop."""

from __future__ import annotations

import io
import logging
import sys
import threading

from . import ModelError, SpeechToText, Transcript

SAMPLE_RATE = 16000
MAX_PASSES = 8

log = logging.getLogger(__name__)


class WhisperSpeechToText(SpeechToText):
    """Loads the model on first use and detects the language on its own.

    Whisper stops early when the language changes inside one recording, for
    example German then English. So when the transcript ends before the speech
    does, the rest is transcribed again with a fresh language check, until all
    speech is covered. The Capture's language is the one with the most text.
    """

    def __init__(self, model_size: str = "large-v3-turbo", device: str = "auto", compute_type: str = "auto",
                 languages: list[str] | None = None):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        # Languages the user actually speaks. Short phone clips are often
        # misdetected (e.g. English as Icelandic); detection outside this list
        # retries with the best allowed language. Empty means unrestricted.
        self.languages = [str(lang).strip().lower() for lang in (languages or []) if str(lang).strip()]
        self._model = None
        self._lock = threading.Lock()

    def _allowed_language(self, detected: str, probs) -> str | None:
        if not self.languages or detected in self.languages:
            return None
        candidates = [(lang, p) for lang, p in (probs or []) if lang in self.languages]
        if candidates:
            return max(candidates, key=lambda pair: pair[1])[0]
        return self.languages[0]

    def _attempts(self) -> list[tuple[str, str]]:
        if self.device == "auto":
            plans = []
            if sys.platform == "darwin":
                plans.append(("mps", "float16"))  # Apple Silicon GPU: much faster than CPU
            plans.append(("cpu", "int8"))
            return plans
        compute = self.compute_type
        if compute == "auto":
            compute = "float16" if self.device == "mps" else "int8"
        return [(self.device, compute)]

    def _load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                errors = []
                for device, compute_type in self._attempts():
                    # Local files only: nothing leaves the laptop at run time.
                    try:
                        self._model = WhisperModel(
                            self.model_size, device=device, compute_type=compute_type, local_files_only=True
                        )
                        break
                    except Exception as e:
                        errors.append(f"{device}/{compute_type}: {e}")
                        if device != "cpu":
                            log.warning("Whisper could not start on %s/%s, trying the next device: %s",
                                        device, compute_type, e)
                if self._model is None:
                    raise ModelError(
                        f"Whisper model {self.model_size!r} is not on this machine. Download it once with: "
                        f"{sys.executable} -c \"from faster_whisper import WhisperModel; "
                        f"WhisperModel('{self.model_size}')\" ({'; '.join(errors)})"
                    )
        return self._model

    def transcribe(self, audio, filename):
        from faster_whisper import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        model = self._load()
        try:
            samples = decode_audio(io.BytesIO(audio), sampling_rate=SAMPLE_RATE)
            speech = get_speech_timestamps(samples, VadOptions())
            if not speech:
                raise ModelError(f"Whisper heard no speech in {filename}")
            speech_end = max(t["end"] for t in speech) / SAMPLE_RATE

            parts: list[tuple[str, str]] = []
            offset = 0.0
            for _ in range(MAX_PASSES):
                chunk = samples[int(offset * SAMPLE_RATE):]
                segments, info = model.transcribe(chunk, beam_size=5, vad_filter=True)
                segments = list(segments)
                retry = self._allowed_language(info.language, info.all_language_probs)
                if retry:
                    log.info("Whisper detected %r; retrying as %r", info.language, retry)
                    segments, info = model.transcribe(chunk, language=retry, beam_size=5, vad_filter=True)
                    segments = list(segments)
                if not segments:
                    break
                parts.append((info.language, " ".join(s.text.strip() for s in segments).strip()))
                offset += segments[-1].end
                if speech_end - offset < 1.0:
                    break
        except ModelError:
            raise
        except Exception as e:  # decoding errors from PyAV, model errors
            raise ModelError(f"Whisper could not transcribe {filename}: {e}") from e

        text = " ".join(t for _, t in parts if t).strip()
        if not text:
            raise ModelError(f"Whisper heard no speech in {filename}")
        by_language: dict[str, int] = {}
        for lang, t in parts:
            by_language[lang] = by_language.get(lang, 0) + len(t)
        return Transcript(text, max(by_language, key=by_language.get))
