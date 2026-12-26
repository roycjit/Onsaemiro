# Architecture

Onsaemiro is a local-first, single-user application. The **Base** is a Python
service that owns the Library folder and runs local model pipelines; the Mac
app, desktop pages, phone PWA and native iPhone slice are clients of the Base
API. Nothing leaves the machine unless a feature explicitly opts in.

## Components

```
phone PWA / Mac app / desktop pages / CLI
                 │  HTTPS + X-Onsaemiro-Token (or paired device token)
                 ▼
      Base (FastAPI, prototype/onsaemiro/app.py)
                 │
   ┌─────────────┼──────────────┬────────────────┬─────────────────┐
   ▼             ▼              ▼                ▼                 ▼
LibraryStore   Intake/Worker  AskEngine     Review/Library    Evals + packs
(file or       (transcribe,   (preload,     (approve/move,    (filing/photo/
memory)         file, retry)   ground, TTS)  curation, graph)  ask + workflow)
   │                │              │
   └───────────────┴──────────────┴──► adapters (LLM, STT, TTS, vision)
                                           │
                              local Ollama/OpenAI-compatible/
                              llama.cpp/vLLM/oMLX (default)
                              optional cloud model only when explicitly allowed
```

### Main modules

| Area | Code | Responsibility |
| --- | --- | --- |
| API and wiring | `prototype/onsaemiro/app.py` | FastAPI routes, token guard, pairing/device auth, services wiring |
| Library storage | `prototype/onsaemiro/store.py` | The only module that reads/writes the Library; `FileLibraryStore` and `InMemoryLibraryStore` |
| Library format | `prototype/onsaemiro/library_format.py` | `library.json` version marker, migrations, validation, zip export and safe restore |
| Intake / Processing | `intake.py`, `worker.py`, `filing_guard.py` | Idempotent Capture Hand-off; transcription, vision, filing, retries, guardrails |
| Review / curation | `review.py`, `library.py`, `consolidate.py`, `briefs.py`, `search.py` | Proposal lifecycle, approve/move/edit/delete, Spaces/Briefs, consolidation |
| Ask | `ask.py` | Grounded answers from a Space's Memories, citations, cloud opt-in, speech |
| Trust / privacy | `trust.py`, `pairing.py` | Per-Space cloud policies, egress log, one-time pairing, device revocation |
| Optional intelligence | `analysis.py`, `graph.py`, `cloud_settings.py` | Explicit cloud Capture comparison, knowledge-graph analysis/apply, runtime cloud settings |
| Evals / packs | `prototype/evals/` | Synthetic golden suite, model runner/judge, standard-library-free pack validator/runner |
| Clients | `prototype/onsaemiro/pages/`, `macapp/`, `ios/` | Phone PWA, desktop pages, native Mac app, native iPhone slice |

## Data flow

1. A Capture (text, voice, photo or mixed text+audio+multiple photos) is sent to
   `POST /api/captures` and stored raw and immutable in `captures/<id>/`.
2. The worker transcribes audio, reads images with the local vision model, sends
   the structured filing request through the `LanguageModel` adapter, validates
   the result and writes pending proposals to `review/<id>.json`.
3. Review approves/moves/edits/deletes proposals; approved items become
   Markdown Memory files in `Spaces/<space-id>/`, checklists in `To-dos.md`, and
   append-only events in `events.jsonl`.
4. Ask builds a fixed Space prefix and answers from its Memories only; Asks are
   never filed as Captures or Memories.
5. Optional cloud features require a configured cloud model, an explicit
   feature toggle in Trust, and (for Capture/Graph analysis) a confirmation;
   every request appends an egress event.

## Trust boundaries

- **Local Base**: loopback/private LAN only; single-user token plus per-device
  tokens; local TLS for phone access.
- **Local models**: all core processing runs against the configured local model
  server; no telemetry or account.
- **Optional cloud**: disabled by default; per-feature toggles; explicit
  confirmation for Capture/Graph; per-Space policy for Ask; egress log. See
  [threat-model.md](threat-model.md) and [SECURITY.md](../SECURITY.md).
- **Public web**: Research and URL Sources fetch public pages only and log
  `outbound_research` / `outbound_fetch`; Library Memories are not sent.

## Contracts and extension points

- [Library format v1.0](product/library-format.md) — stable folder/JSON contract.
- [Intelligence Pack format](product/intelligence-pack-format.md) — portable
  evals/workflows format and CLI.
- [Adapter, API and privacy contracts](product/adapter-and-api-contracts.md) —
  model/STT/TTS interfaces, HTTP API, pairing, egress, local-only rules.
- [Adapters guide](adapters.md) — how to add a model/speech/vision adapter.

## Non-goals

Not a cloud workspace, multi-user server, general agent marketplace, or a
replacement for an EHR/ERP/CLM. Commercial team features (RBAC/SSO/tenancy,
curation studio, vertical packs, certification) are a separate layer; see
[onsaemiro-base.md](product/onsaemiro-base.md) and ADR 0006.
