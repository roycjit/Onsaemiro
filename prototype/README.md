# Onsaemiro Base service

> The folder is named `prototype/` for historical reasons; this is the real,
> runnable Base. See the [project README](../README.md) for the pitch.

The Base is one local Python process: a FastAPI HTTP API, the desktop web pages,
the phone web app, and the Processing worker in a background thread. Local
models do the work: an LLM server (Ollama or any OpenAI-compatible server),
faster-whisper for speech-to-text, and Piper or Kokoro for spoken answers.
Everything is stored as plain files in the Library folder.

Read the [project README](../README.md) for the pitch and quickstart; the
[Mac runbook](../docs/prototype-build/runbook-mac.md) covers HTTPS and the phone
app. The [spec](../docs/prototype-build/spec.md) documents the contract.

## Commands

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q                              # fast tests, fakes only
.venv/bin/python -m pytest tests/test_slow_models.py --slow -s   # real models, by hand
.venv/bin/python -m evals validate --golden evals/golden   # synthetic golden dataset
.venv/bin/python -m onsaemiro onsaemiro.yaml               # run the Base
```

## Where to look

| File | What it holds |
| --- | --- |
| `onsaemiro/app.py` | Routes, token/device guard, pairing API, wiring of all modules |
| `onsaemiro/store.py` | Library store: the only code that touches the Library folder (layout in its docstring) |
| `onsaemiro/intake.py` | Hand-off: validation and idempotent storage |
| `onsaemiro/worker.py` | Processing: transcribe, filing prompt, retries, pause during Asks |
| `onsaemiro/filing_guard.py` | Deterministic guards for known local-model filing failures |
| `onsaemiro/ask.py` | Ask engine: prefix, preload, conversations, speech, "this helped" |
| `onsaemiro/pairing.py` | One-time pairing codes, per-device tokens, device heartbeat |
| `onsaemiro/report.py` | Validation report computed from the event log |
| `onsaemiro/library.py` | Spaces/Memories curation, Space context preview, activity feed |
| `onsaemiro/sources.py` | Read-only Sources and URL text extraction |
| `onsaemiro/research.py` | Public-web Research + acceptance into Spaces |
| `onsaemiro/trust.py` | Per-Space cloud policy and egress log |
| `onsaemiro/templates.py` | Built-in and custom Capture templates |
| `onsaemiro/pages/app/` | Phone PWA: Capture, Review, Ask, Search, offline outbox, service worker, manifest |
| `onsaemiro/pages/` | Desktop pages: review, todos, spaces, context, activity, ask, search, research, sources, consolidate, assistants, trust, report |
| `onsaemiro/adapters/` | Interfaces, fakes, Ollama, OpenAI-compatible, Whisper, Piper, Kokoro |
| `scripts/make_certs.py` | Home certificate authority and Base certificate for HTTPS |
| `tests/conftest.py` | Harness: API in-process, fakes, temporary Library folder, controllable clock |

## API basics

Every `/api/` call except `GET /api/health` and `POST /api/pair/claim` needs the
header `X-Onsaemiro-Token`; the configured main token or a paired device token
is accepted. Errors come back as `{"error": "..."}`. `/app/`, `/app/*` and
`/pair*` are served without a token.

Main groups:

| Group | Routes |
| --- | --- |
| Health | `GET /api/health` |
| Pairing | `POST /api/pair/start`, `GET /api/pair/status`, `POST /api/pair/claim`, `POST /api/pair/cancel`, `POST /api/client/hello`, `GET /api/devices`, `DELETE /api/devices/{id}` |
| Spaces and Library | `GET /api/spaces`, `GET /api/library/overview`, `GET /api/spaces/{id}/memories`, `POST /api/spaces/{id}/memories`, `PATCH`/`DELETE /api/memories/{id}`, `GET /api/spaces/{id}/brief`, `GET /api/spaces/{id}/context`, `POST /api/library/refresh-index`, `POST /api/spaces/{id}/policy`, `PUT /api/spaces/{id}/policy` |
| To-dos | `GET /api/todos`, `POST /api/todos`, `PATCH /api/todos` |
| Captures and Review | `POST /api/captures`, `GET /api/captures/{id}/raw`, `POST /api/captures/{id}/wanted-sooner`, `GET /api/review`, `POST /api/review/actions` |
| Ask and speech | `POST /api/ask/preload`, `POST /api/ask`, `POST /api/ask/{id}/helped`, `POST /api/speak`, `GET /api/tts` |
| Search and activity | `GET /api/search`, `GET /api/activity`, `GET /api/report` |
| Sources and research | `GET`/`POST /api/sources`, `GET`/`DELETE /api/sources/{id}`, `POST /api/research`, `POST /api/research/accept` |
| Extras | `GET`/`POST /api/templates`, `GET /api/consolidate`, `POST /api/consolidate/merge`, `POST /api/import/hex-meetings`, `GET /api/trust`, `GET /api/settings`, `PUT /api/settings/languages`, `GET`/`POST /api/challenges`, `POST /api/challenges/{id}/resolve`, `GET /api/calendar/now`, `GET /api/export`, `POST /api/share`, `POST /api/shortcut/capture`, `GET`/`POST`/`DELETE /api/assistants` |
| Pages | `GET /`, `/review`, `/todos`, `/spaces`, `/context`, `/activity`, `/ask`, `/search`, `/sources`, `/research`, `/consolidate`, `/assistants`, `/trust`, `/report`, `/pair`, `/app/` |

## Conventions

- Tests drive the HTTP API with fakes and assert what the API returns, what
  lands in the Library folder and what the event log holds. Most run against
  both Library store versions.
- Model calls go through `adapters/`. A new model behaviour gets a fake first,
  then a slow test against the real model.
- Nothing leaves the machine during local work. Whisper loads local files only,
  voices are local files, and the LLM runs on localhost/your LAN. Optional
  cloud features and public-web Research are off by default, per-Space, and
  logged in the egress log.
- Events are one JSON line each in `events.jsonl`: `capture_received`,
  `capture_processed`, `capture_failed`, `item_proposed`, `item_approved`,
  `item_fixed`, `wanted_sooner`, `preload`, `ask`, `helped`, `cloud_export`,
  `outbound_research`, `outbound_fetch`, `todo_added`, `todo_updated`,
  `assistant_run`, and pairing/device events.
