# Onsaemiro

**Speak once. It files itself. Your Library stays yours.**

Onsaemiro is a private AI companion that turns voice notes, photos and typed
thoughts into a plain-Markdown Library organized into Spaces on your own Mac —
and answers from it without sending your life to anyone's cloud.

> **Status: early alpha.** One maintainer, best-effort support. App interfaces
> may change; the **Library format v1.0 is a stable contract** with versioning,
> migration, validation and backup/restore. Read [Caveats](#caveats) and
> [Limitations](docs/limitations.md) before trusting it with anything important.

## What it does

- **Capture** voice, photo or text from the Mac app, phone web app or a
  keyboard shortcut. The raw Capture is kept untouched.
- **File** automatically: a local model transcribes, splits out facts,
  preferences, decisions and To-dos, and proposes a Space. You review, edit,
  move or approve every item — nothing enters the Library silently.
- **Ask** questions by typing or talking; answers are grounded in the Space's
  Memories and show which Memories were used.
- **Keep** everything as Markdown and JSON in a folder you choose:
  `Spaces/<space-id>/`, `To-dos.md`, `Sources/`, `Brief.md`, `captures/`,
  `review/`, `events.jsonl`. Open it in Obsidian, edit by hand, back it up, zip
  it, keep it forever.
- **Connect your phone** by scanning a QR code on the `/pair` page: a one-time
  pairing code exchanges for a per-device token, and the phone app opens with
  no token pasting. The app pairs itself and can report when it is on the Home
  Screen.
- **Manage To-dos** in one place across Spaces, tick them offline, keep the
  checklist in `To-dos.md`.
- **Optional cloud and web features** are off by default, allowed per Space in
  Trust, and every outbound request is listed in the egress log. Research sends
  only the public question and URLs — never Library Memories.

## Why it is different

Cloud note-takers organize your life by keeping it in their cloud. Manual
vaults keep plain files but make you file everything by hand. Local chat apps
have no persistent Library; local agents are terminal-first and have no
capture-first phone flow. Onsaemiro combines capture-first input, automatic
filing into Spaces, local models on your own hardware, plain-file ownership,
and explicit per-Space cloud permission.

## Onsaemiro is the open-source base

Onsaemiro is the free, local-first base and reference implementation of an
owned-intelligence platform. It stays Apache-2.0 with no paid tier, telemetry,
account, or data resale; local features, export, cloud opt-in, and the
Markdown Library format are never gated. A separate commercial layer for teams
and regulated organizations may be built on top using the same open contracts
(Library format, Intelligence Pack/eval format, adapters, API).

See [`docs/product/onsaemiro-base.md`](docs/product/onsaemiro-base.md),
[`docs/product/intelligence-pack-format.md`](docs/product/intelligence-pack-format.md),
and [ADR 0006](docs/adr/0006-onsaemiro-as-base-and-commercial-layer.md).

## Quickstart

Fast path (creates the venv, installs dependencies, generates `onsaemiro.yaml` with a token, downloads voices and makes HTTPS certs):

```sh
cd prototype && sh scripts/bootstrap.sh
```

### See it work

From a fresh clone, walk the five-minute demo path. The demo seeds a small
**synthetic** Library **offline** — no capture, model or network needed — so you
can jump straight to Review and Ask. (The model pull is only used by the full
live capture pipeline.) If you already ran the fast path above, skip to step 4.

1. Enter the prototype folder and pull the default local model (for live
   capture and filing):
   ```sh
   cd prototype
   ollama pull qwen3.5:9b
   ```
2. Bootstrap the prototype (venv, dependencies, `onsaemiro.yaml`, voices, certs):
   ```sh
   sh scripts/bootstrap.sh
   ```
3. Optional: seed the synthetic demo Library. Bootstrap already does this by
   default, so you only need this if you ran with `SKIP_DEMO=1` or want to
   re-seed with `--force` (it refuses to seed a non-empty Library otherwise):
   ```sh
   .venv/bin/python -m onsaemiro.demo ~/Documents/Onsaemiro\ Library
   ```
4. Start the Base, then open the Review and Ask pages:
   ```sh
   .venv/bin/python -m onsaemiro onsaemiro.yaml
   ```
   Open `https://127.0.0.1:8765/` and go to **Review** and **Ask**.

Manual path:

Requirements: Python 3.11+ and an Apple Silicon Mac with 16 GB+ RAM for the full
local pipeline (Linux works for the Base service). You need a local model server:
Ollama (default) or any OpenAI-compatible server such as llama.cpp, LM Studio,
vLLM or oMLX.

```sh
git clone https://github.com/<your-org>/onsaemiro.git
cd onsaemiro/prototype
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m piper_tts.download_voices --download-dir voices en_US-lessac-medium de_DE-thorsten-medium
cp onsaemiro.example.yaml onsaemiro.yaml
```

Edit `onsaemiro.yaml`: generate and set `token`
(`python3 -c "import secrets; print(secrets.token_urlsafe(24))"`), set
`library_dir` if you want another folder, and make sure your model server
matches `llm_api` / `ollama_url` or `api_url` / `model`. The service refuses to
start while the token is still `change-me`.

```sh
.venv/bin/python -m onsaemiro onsaemiro.yaml          # Base on https://127.0.0.1:8765
.venv/bin/python -m pytest -q                         # fast tests, fakes only
```

To populate the Library with the synthetic demo data, run
`.venv/bin/python -m onsaemiro.demo ~/Documents/Onsaemiro\ Library`.

HTTPS (needed for the phone app's microphone and offline mode):

```sh
.venv/bin/python scripts/make_certs.py            # covers 127.0.0.1 + current LAN IP
security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db certs/onsaemiro-ca.pem
```

Start at `https://127.0.0.1:8765/`.

On your phone, open `https://<your-mac-ip>:8765/app/` and pair it (the `/pair`
page shows the QR code to scan). The detailed runbook is in
[`docs/prototype-build/runbook-mac.md`](docs/prototype-build/runbook-mac.md)
and [`docs/prototype-build/phone-app.md`](docs/prototype-build/phone-app.md).

Copy [`prototype/spaces.example.md`](prototype/spaces.example.md) to your
Library folder as `spaces.md` and edit the Spaces for yourself.

## Privacy model

- **Local by default.** No account, no telemetry, no analytics. Transcription,
  filing and Ask run against your model server. Your Library is plain files in
  the folder you configure.
- **Cloud is explicit.** Optional OpenAI-compatible cloud model (LiteLLM proxy
  or a direct provider such as DeepSeek), off by default. Configure it in
  **Trust → Cloud intelligence** and choose which features may use it: Cloud
  Ask in allowed Spaces, Review → Compare with cloud, and Graph → Restructure
  with cloud. Every outbound request is confirmed and logged; local-only items
  never go to a cloud model. `prototype/onsaemiro.yaml` cloud fields remain
  supported as defaults.
- **Transparent egress.** The Trust page lists cloud Ask exports, confirmed
  cloud Capture comparisons, cloud graph analyses, public-web research
  questions/URLs and source URL fetches.
- **Per-device access.** Phones receive their own revocable token; tokens are
  stored hashed in `Library/devices.json`.
- **No lock-in.** The Markdown Library is the contract; the app is replaceable.

## Caveats

- **Early alpha.** One maintainer, no SLA; back up with Export and expect
  changes.
- **Hardware and downloads.** Local models and voices need several GB of disk
  and a capable machine; first run downloads can be large.
- **Phone app.** The phone app is a PWA — open
  `https://<your-mac-ip>:8765/app/` in Safari and *Add to Home Screen*. It works
  on iPhone and Android. iOS Safari and the Home Screen app have separate
  storage; the pairing flow handles that with the code shown under the QR.
- **Offline on the phone.** Offline is Capture + outbox only; Review, Ask and
  Search need the Base. Captures wait on the phone and hand off when you're back
  on the same Wi-Fi.
- **Security.** The Library is plaintext on disk. The Base uses a shared token
  plus device tokens and local HTTPS; it is single-user and not audited. Do not
  store passwords or regulated secrets yet. See [`SECURITY.md`](SECURITY.md).
- **Quality.** Local models can misfile or miss details; Review exists for that
  reason. Main tested languages are English and German. Published evals use
  synthetic data; results are measured, not guaranteed.
- **Platforms.** macOS is the primary experience; Linux/Windows for the Base
  are less tested. Ollama and other OpenAI-compatible servers are used as
  external services. Calendar context reads an exported `.ics` file, not
  Calendar.app directly.
- **Third-party models and voices** have their own licenses and are downloaded
  separately; they are not bundled.

## Documentation

- [Glossary](CONTEXT.md) — Capture, Memory, Space, Library, Base, Satellite
- [Decision records](docs/adr/) — sync, primary Base, open model, shared core,
  open-source and base/commercial boundary (ADRs 0005–0006)
- [Onsaemiro as the open-source base](docs/product/onsaemiro-base.md)
- [Architecture](docs/architecture.md)
- [Library format v1.0 (stable contract)](docs/product/library-format.md) · [data format](docs/data-format.md)
- [Intelligence Pack and eval format](docs/product/intelligence-pack-format.md) · [evals](docs/evals.md)
- [Adapters and plugins](docs/adapters.md) · [adapter/API/privacy contracts](docs/product/adapter-and-api-contracts.md)
- [Threat model](docs/threat-model.md) · [Limitations](docs/limitations.md)
- [Open-source readiness checklist](docs/product/oss-readiness.md)
- [Market scan and SWOT](docs/market-and-swot.md)
- [Feature list](docs/feature-list.md) and [prototype validation plan](docs/prototype.md)
- [Security policy](SECURITY.md) · [Contributing](CONTRIBUTING.md)

## License

Apache License 2.0 — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). Onsaemiro
itself has no paid tier, no telemetry and no data resale. A separate commercial
team/enterprise layer may be built on top using the same open contracts; local
features, export, cloud opt-in and the Library format are never gated (ADR 0006).
