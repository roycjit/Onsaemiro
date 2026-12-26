# Adapter, API, and privacy/audit contracts v0.1

Status: working contract, 2026-12-24. Reflects current `prototype/onsaemiro`
code. FastAPI exposes machine-readable OpenAPI at `/openapi.json`; formal JSON
Schemas for Library files are in `library_format.py` validation and
`docs/product/library-format.md`. This document is the human contract; see also
[architecture.md](../architecture.md) and [adapters.md](../adapters.md).

## 1. Model adapters (`onsaemiro/adapters/__init__.py`)

All model calls go through small ABCs. Real implementations:
`ollama.py`, `openai_compat.py`, `whisper.py`, `kokoro.py`, `piper.py`; fakes
for tests in `fakes.py`. **Never call a model service outside the adapter layer.**

### `LanguageModel`
- `file(system: str, user: str, schema: dict) -> dict` — structured filing;
  returns parsed JSON object matching the schema.
- `file_image(system: str, user: str, image: bytes, filename: str, schema: dict) -> dict`
  — structured filing from an image; default raises `ModelError` ("cannot read
  images") for models without vision.
- `file_images(system: str, user: str, images: list[tuple[bytes, str]], schema: dict) -> dict`
  — structured filing from multiple images in one mixed Capture; default handles
  one image and otherwise raises `ModelError`.
- `preload(prefix: str) -> None` — make the model read the reusable prefix
  without asking for an answer.
- `answer(prefix: str, history: list[Turn], question: str, schema: dict) -> dict`
  — answer on the reusable prefix after earlier turns.
- `is_loaded() -> bool` — whether the model is loaded/ready.
- `is_up() -> bool` — whether the server answers at all (default `True`;
  separate from loaded state).

Helpers: `Turn(question, answer)`, transcript `Transcript(text, language)`,
`ModelError` for unreachable/unusable model output.

### `SpeechToText`
- `transcribe(audio: bytes, filename: str) -> Transcript` (text + detected
  language). Whisper allow-list/retry logic stays in the adapter/worker.

### `TextToSpeech`
- `synthesize(text: str, language: str, voice: str | None = None) -> bytes`
  (WAV audio in the voice for the language).
- `voices() -> list[dict]` — selectable voices or `[]` for one fixed voice.

Configuration: `llm_api` (`ollama` or OpenAI-compatible), `ollama_url`/`api_url`,
`model`, `num_ctx`, optional cloud endpoint/model/key (per-Space gate),
Whisper/Kokoro/Piper settings. A new adapter should be added with a fake first
and tests; see `CONTRIBUTING.md`.

## 2. HTTP API and security

Base serves local HTTP(S); every endpoint except `GET /api/health` requires the
shared token header `X-Onsaemiro-Token` (or a paired device token flow). The
service refuses to start with placeholder token `change-me`. Local HTTPS uses a
home CA; phone PWA and paired devices use https where microphone/offline need
it. Single-user, plaintext Library; not audited — do not store regulated
secrets/passwords yet.

### Device pairing and trust
- `POST /api/pair/start` — create one-time pairing code (5-min TTL, idempotent
  within window) for iOS Safari → Home Screen storage handoff.
- `GET /api/pair/status`, `POST /api/pair/cancel`
- `POST /api/pair/claim` — exchange one-time code for per-device token; token
  stored hashed in `Library/devices.json`; claims paired device.
- `POST /api/client/hello` — device heartbeat/status.
- `GET /api/devices`, `DELETE /api/devices/{device_id}` — list/revoke devices.
- `GET /api/connectivity` — Base/tunnel/connection status.
- `GET /api/trust`, `PUT /api/spaces/{space_id}/policy` — per-Space cloud policy
  (`cloud_allowed`, default false) and egress log summary.
- `GET /api/settings`, `PUT /api/settings/languages` — preferences; language
  allow-list update.
- `GET /api/cloud/settings`, `PUT /api/cloud/settings`, `POST /api/cloud/test` —
  Trust → Cloud intelligence settings (provider, URL, model, local key, feature
  toggles: Ask / Review compare / Graph analysis) and connection test; key is
  never returned by GET (only `api_key_set`).

### Library / capture / review
- `GET /api/health` (no auth; status/version/model loaded/waiting count)
- `GET /api/spaces`, `GET /api/spaces/{id}/memories`, `POST /api/spaces/{id}/memories`,
  `PATCH/DELETE /api/memories/{memory_id}`, `GET /api/library/overview`,
  `POST /api/library/refresh-index`, `GET /api/spaces/{id}/context`,
  `GET /api/spaces/{id}/brief`, `GET /api/activity`
- `POST /api/captures` (multipart text/photo/audio/mixed hand-off; repeated
  `images` + optional `audio` + `text`; idempotent by capture id),
  `GET /api/captures/{capture_id}/raw?file=<attachment>` (validated against the
  Capture's own files)
- `POST /api/captures/{capture_id}/cloud-compare` (requires `{"confirm": true}`,
  cloud configured, `review_compare` feature enabled; logs `cloud_capture_analysis`)
- `GET /api/graph?space_id=…`, `POST /api/graph/cloud` (requires confirm +
  `graph_analysis` feature; logs `cloud_graph_analysis`),
  `GET /api/graph/report?space_id=…`, `POST /api/graph/apply` (requires confirm;
  applies a stored proposal locally and logs `cloud_graph_applied`)
- `GET /api/library/format` (format marker + validation), `GET /api/export`
  (zip backup including `library.json`)
- `POST /api/shortcut/capture` (`{"text":"..."}` for Siri/Lock Screen Shortcuts)
- `POST /api/share` (title/text/url as text Capture)
- `GET /api/review`, `POST /api/review/actions` (approve/approve_all/move/edit/delete),
  `POST /api/captures/{capture_id}/wanted-sooner`
- `GET/POST /api/todos`, `PATCH /api/todos` (done state)
- `GET/POST /api/templates`
- `GET /api/search` (global search Memories/To-dos/Captures)
- `GET/POST/DELETE /api/assistants`, `POST /api/assistants/{id}/run`
- `GET/POST /api/challenges`, `POST /api/challenges/{id}/resolve`
- `GET/POST /api/sources`, `GET/DELETE /api/sources/{id}`,
  `POST /api/import/hex-meetings`
- `POST /api/research`, `POST /api/research/accept`, `GET /api/consolidate`,
  `POST /api/consolidate/merge`
- `GET /api/export` (zip Library), export/backups
- `GET /api/pack` (Pack export/summary endpoint; see app.py for current shape)

### Ask / voice
- `POST /api/ask/preload` (Space id + conversation id)
- `POST /api/ask` (Space id, conversation id, channel laptop/phone, mode
  typed/spoken, question text/audio) → ask id, answer text/language, cited
  memory ids, optional speech audio. Asks are logged, never filed as Captures.
- `POST /api/ask/{ask_id}/helped`
- `GET /api/tts`, `POST /api/speak` (voices, synthesis)
- `GET /api/report` (validation checks from `events.jsonl` only)

### UI pages (non-API)
`/`, `/app/` (phone PWA), `/review`, `/spaces`, `/todos`, `/context`,
`/activity`, `/ask`, `/search`, `/sources`, `/research`, `/consolidate`,
`/trust`, `/assistants`, `/graph`, `/pair`, `/report`.

### Response/error conventions
- JSON errors from FastAPI/store: 4xx for bad request/unknown id/conflict
  (`StoreError`, `NotFound`, `Conflict`, `IntakeError`); missing/invalid token
  401/403; model failures surface as failed Capture/error responses.
- Timestamps ISO 8601; captured-at requires offset from phone.
- Idempotency: capture id repeat returns `duplicate`.

## 3. Privacy / egress / local-only contract

- **Local by default:** Onsaemiro has no account, no telemetry, no analytics,
  no data resale. Local models process Capture/Review/Ask/synthesis.
- **Cloud opt-in per Space:** `space-policies.json` (`cloud_allowed` false by
  default); a cloud Ask only allowed for that Space and never for Local-only
  items; `cloud_export` event logged with Space/question/model/memory counts.
- **Cloud feature toggles:** Trust → Cloud intelligence stores local settings in
  `cloud-settings.json`; Cloud Ask, Review comparison (`cloud_capture_analysis`)
  and Graph analysis (`cloud_graph_analysis`) are separate feature flags checked
  server-side. Capture/Graph require explicit confirmation; Graph apply is local
  only (`cloud_graph_applied`, no egress).
- **Public web only for Research/Sources:** `outbound_research` logs public
  question/URLs and never Library Memories; `outbound_fetch` logs fetched URL;
  accepted Research writes Memory/To-do/Source only after explicit acceptance.
- **Egress log:** `GET /api/trust` returns Spaces policies and reversed egress
  events (`outbound_research`, `outbound_fetch`, `cloud_export`); UI Trust page
  shows them.
- **Raw Capture immutability; export/delete/backup** APIs exist; library files
  are plaintext on disk (documented caveat).
- **Tests to keep:** no unexpected outbound calls outside adapters; local-only
  is not sent to cloud; per-Space policy gates cloud Ask and logs `cloud_export`;
  research logs egress but never Library text.

## 4. Offline Hand-off / outbox contract

- Satellite (phone PWA/native) stores raw Captures locally with a unique id and
  captured_at offset; sends to Base `POST /api/captures`; Base stores raw once
  and returns `stored`/`duplicate`; satellite deletes only after confirmed
  receipt.
- Base retries processing up to a bound; failed Capture stays with reason; raw
  preserved. Ask and preload take priority on shared model; filing waits a
  short post-Ask idle window (default 30s).
- Full peer-to-peer History/multi-device sync is not built yet; ADR 0001 defines
  intended direction.

## 5. Not yet open-sourced contracts

These are internal/planned, not yet frozen. Do not build against them yet.

- OpenAPI JSON/schema is served at `/openapi.json` but not yet published under docs.
- JSON Schemas for CaptureMeta/review/Memory/events/sidecars are not yet published.
- An adapter plugin SDK (docs, example adapter, contract tests) is planned.
- A CLI/MCP server interface spec is planned after `onsaemiro-core` extraction.
- Tests proving egress/local-only invariants across every adapter/endpoint are planned.
