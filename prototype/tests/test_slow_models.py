# SPDX-License-Identifier: Apache-2.0
"""Slow tests against the real models on this laptop. Skipped by default.

Run by hand: .venv/Scripts/python -m pytest tests/test_slow_models.py --slow -s

Settings come from the environment, with these defaults:
COMPANION_OLLAMA_URL=http://127.0.0.1:11434, COMPANION_MODEL=qwen3.5:9b,
COMPANION_WHISPER=small, COMPANION_SAMPLES=tests/samples (en.m4a, de.m4a, mixed.m4a),
COMPANION_PIPER_EN / COMPANION_PIPER_DE = paths to the Piper .onnx voices.
For an OpenAI-compatible server instead of Ollama: COMPANION_LLM_API=openai
with COMPANION_API_URL=http://192.168.1.50:8000/v1.
"""

from __future__ import annotations

import datetime as dt
import os
import time
from pathlib import Path

import pytest

from companion.models import ANSWER_SCHEMA, Answer, Filing, filing_schema
from companion.spaces import parse_spaces
from companion.worker import FILING_SYSTEM, format_spaces

from .conftest import SPACES_MD

pytestmark = pytest.mark.slow

OLLAMA = os.environ.get("COMPANION_OLLAMA_URL", "http://127.0.0.1:11434")
LLM_API = os.environ.get("COMPANION_LLM_API", "ollama")
API_URL = os.environ.get("COMPANION_API_URL", "")
MODEL = os.environ.get("COMPANION_MODEL", "qwen3.5:9b")
SAMPLES = Path(os.environ.get("COMPANION_SAMPLES", Path(__file__).parent / "samples"))


@pytest.fixture(scope="module")
def llm():
    if LLM_API == "openai":
        from companion.adapters.openai_compat import OpenAICompatModel

        return OpenAICompatModel(API_URL, MODEL, 16000)
    from companion.adapters.ollama import OllamaModel

    return OllamaModel(OLLAMA, MODEL, 16000)


def _file(llm, text):
    spaces = parse_spaces(SPACES_MD)
    ids = [s.id for s in spaces] + ["unsure"]
    system = FILING_SYSTEM.format(today=dt.date.today().isoformat(), spaces=format_spaces(spaces))
    user = f"Captured at {dt.datetime.now():%Y-%m-%d %H:%M} (text):\n\n{text}"
    start = time.perf_counter()
    raw = llm.file(system, user, filing_schema(ids))
    seconds = time.perf_counter() - start
    filing = Filing.model_validate(raw)
    assert {i.space for i in filing.items} <= set(ids)
    return filing, seconds


@pytest.mark.parametrize(
    "text,language",
    [
        ("We decided the kitchen tiles will be white. I need to order them from Anna's shop by Friday.", "en"),
        ("Ich schlafe besser, wenn ich abends nicht mehr trainiere. Termin beim Hausarzt ausmachen.", "de"),
        ("Random thought: maybe I should learn pottery someday.", "en"),
    ],
)
def test_filing_output_matches_schema(llm, text, language):
    filing, seconds = _file(llm, text)
    print(f"\nfiled in {seconds:.1f} s (target about 45 s): {filing.model_dump()}")
    assert filing.items
    assert filing.language == language


def test_answer_on_a_reusable_prefix(llm):
    from companion.ask import build_prefix
    from companion.models import Memory

    memories = [
        Memory(id="m-1", type="decision", space="kitchen-renovation", text="Kitchen tiles will be white.",
               created=dt.date(2026, 12, 1)),
        Memory(id="m-2", type="fact", space="kitchen-renovation", text="The plumber is Jonas, he comes on Tuesdays.",
               created=dt.date(2026, 12, 2)),
    ]
    space = parse_spaces(SPACES_MD)[0]
    prefix, used, _ = build_prefix(space, memories, 16000)
    start = time.perf_counter()
    llm.preload(prefix)
    print(f"\npreload {time.perf_counter() - start:.1f} s")
    for question, lang in [("What colour are the tiles?", "en"), ("Wann kommt der Klempner?", "de"),
                           ("What did I decide about the garden?", "en")]:
        start = time.perf_counter()
        out = Answer.model_validate(llm.answer(prefix, [], question, ANSWER_SCHEMA))
        print(f"{time.perf_counter() - start:.1f} s  {question} -> {out.answer} [{out.language}] {out.memory_ids}")
        assert out.language == lang


@pytest.mark.parametrize("name", ["en", "de", "mixed"])
def test_whisper_transcribes_samples(name):
    from companion.adapters.whisper import WhisperSpeechToText

    path = next(iter(sorted(SAMPLES.glob(f"{name}.*"))), None)
    if path is None:
        pytest.skip(f"no sample {name}.* in {SAMPLES}")
    stt = WhisperSpeechToText(os.environ.get("COMPANION_WHISPER", "small"))
    start = time.perf_counter()
    result = stt.transcribe(path.read_bytes(), path.name)
    print(f"\n{name}: {time.perf_counter() - start:.1f} s [{result.language}] {result.text}")
    assert result.text.strip()
    if name in ("en", "de"):
        assert result.language == name
    else:  # nothing is lost when the language changes inside one recording
        assert "Hausarzt" in result.text and "tiles" in result.text


@pytest.mark.parametrize("language", ["en", "de"])
def test_piper_speaks(language):
    from companion.adapters.piper import PiperSpeech

    voice = os.environ.get(f"COMPANION_PIPER_{language.upper()}")
    if not voice:
        pytest.skip(f"set COMPANION_PIPER_{language.upper()} to a Piper voice")
    tts = PiperSpeech({language: voice})
    start = time.perf_counter()
    audio = tts.synthesize("Hello, this is a test." if language == "en" else "Hallo, das ist ein Test.", language)
    print(f"\n{language}: {time.perf_counter() - start:.2f} s, {len(audio)} bytes")
    assert audio[:4] == b"RIFF"


def test_filing_a_mixed_capture_does_not_translate(llm):
    text = ("Ich schlafe besser, wenn ich abends nicht mehr trainiere. "
            "We decided the kitchen tiles will be white. I need to order them by Friday.")
    filing, seconds = _file(llm, text)
    print(f"\nfiled in {seconds:.1f} s: {filing.model_dump()}")
    by_lang = {i.language for i in filing.items}
    assert {"de", "en"} <= by_lang
    english = " ".join(i.text for i in filing.items if i.language == "en").lower()
    assert "tiles" in english


def test_a_german_question_after_an_english_turn_gets_a_german_answer(llm):
    from companion.adapters import Turn
    from companion.ask import build_prefix
    from companion.models import Memory

    memories = [Memory(id="m-1", type="decision", space="kitchen-renovation", text="Kitchen tiles will be white.",
                       created=dt.date(2026, 12, 1))]
    prefix, _, _ = build_prefix(parse_spaces(SPACES_MD)[0], memories, 16000)
    history = [Turn("What colour are the tiles?", "The kitchen tiles will be white.")]
    out = Answer.model_validate(llm.answer(prefix, history, "Welche Farbe haben die Fliesen?", ANSWER_SCHEMA))
    print(f"\n{out.answer} [{out.language}]")
    assert out.language == "de"
    assert "weiß" in out.answer.lower() or "weiss" in out.answer.lower()
