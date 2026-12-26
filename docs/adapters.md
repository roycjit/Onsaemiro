# Model, speech, vision and storage adapters

All model and media calls go through small interfaces in
`prototype/onsaemiro/adapters/__init__.py`. Onsaemiro ships local adapters for
Ollama and any OpenAI-compatible server (llama.cpp, vLLM, LM Studio, oMLX,
LiteLLM proxy) plus Whisper, Kokoro and Piper; a symmetric fake adapter set is
used by the fast tests.

## Interfaces

### LanguageModel

```python
class LanguageModel(ABC):
    def file(self, system: str, user: str, schema: dict) -> dict: ...
    def file_image(self, system: str, user: str, image: bytes, filename: str, schema: dict) -> dict: ...
    def file_images(self, system: str, user: str, images: list[tuple[bytes, str]], schema: dict) -> dict: ...
    def preload(self, prefix: str) -> None: ...
    def answer(self, prefix: str, history: list[Turn], question: str, schema: dict) -> dict: ...
    def is_loaded(self) -> bool: ...
    def is_up(self) -> bool: ...
```

- `file` — structured filing (returns parsed JSON matching `schema`).
- `file_image` — one image (photo Capture); `file_images` — multiple images
  (mixed Capture). Models without vision must raise `ModelError`.
- `preload` / `answer` — grounded Ask on a reusable prefix.
- Implementations: `ollama.py`, `openai_compat.py`, `fakes.py`.
- Built-in providers: `llm_api: ollama` with `ollama_url`, or `llm_api: openai`
  with `api_url` (OpenAI-compatible base URL, e.g. `http://127.0.0.1:8080/v1`).
  `oMLX`, Llama.cpp, LM Studio, vLLM and LiteLLM all use the OpenAI-compatible
  adapter. The optional cloud model uses the same adapter with explicit feature
  gates and egress logging.

### SpeechToText

```python
class SpeechToText(ABC):
    def transcribe(self, audio: bytes, filename: str) -> Transcript: ...
```

`Transcript(text, language)`. Implementation: `whisper.py` (faster-whisper,
local language allow-list/retry in config/worker).

### TextToSpeech

```python
class TextToSpeech(ABC):
    def synthesize(self, text: str, language: str, voice: str | None = None) -> bytes: ...
    def voices(self) -> list[dict]: ...
```

Implementation: `kokoro.py` (British English default), `piper.py` (German/fallback).

### Vision / OCR

There is no separate OCR interface yet: vision is part of `LanguageModel`
(`file_image` / `file_images`) so a vision-capable local model reads photos.
A future OCR adapter should follow the same pattern (small interface + fake +
tests) and store extracted text as a Source/transcript without changing the raw
Capture. OCR/vision must not send images outside the machine unless the user
explicitly enabled a cloud feature.

### Storage

`LibraryStore` in `prototype/onsaemiro/store.py` is the storage contract.
`FileLibraryStore` implements the plain-file Library (the stable
[Library format](product/library-format.md)); `InMemoryLibraryStore` is the
test double. All app modules go through `LibraryStore`; do not write Library
files directly elsewhere. Format migrations live in
`prototype/onsaemiro/library_format.py`.

## Adding an adapter

1. Implement the interface in `prototype/onsaemiro/adapters/`.
2. Add deterministic fake behavior in `fakes.py` and a fake-based test first.
3. Keep prompts, retries, schema validation and guards in `worker.py`/`ask.py`;
   adapters only translate requests and responses.
4. Run the synthetic evals (`python -m evals run ...` / `python -m evals pack run ...`).
5. Document any new network behavior in [SECURITY.md](../SECURITY.md),
   [threat-model.md](threat-model.md) and the Trust egress log/tests.

## CLI and MCP status

- **Base CLI**: `python -m onsaemiro onsaemiro.yaml [--log PATH]` runs the Base
  service. `python -m onsaemiro.library_format validate|migrate|export|restore`
  handles Library format operations.
- **Evals CLI**: `python -m evals validate|run|compare` for golden suites and
  `python -m evals pack validate|run|compare` for Intelligence Packs.
- **MCP**: a stdio MCP server exposing Library read/search/Ask tools is on the
  roadmap and not shipped yet. When added, it must use the same token/local-only
  boundaries, never log Memory text in errors, and follow the API contract in
  [adapter-and-api-contracts.md](product/adapter-and-api-contracts.md).
