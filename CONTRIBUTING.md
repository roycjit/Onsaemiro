# Contributing to Companion

Companion is an early alpha maintained by one person on a best-effort basis.
Small, focused pull requests with tests are the easiest to review.

## Ground rules

- **Local-first and private by default.** Core workflows must keep working
  with no cloud, no account and no telemetry. New network calls need a privacy
  review, an egress-log event and an update to `SECURITY.md`.
- **Synthetic data only.** Never commit real Library content, personal
  captures, API keys, tokens, certificates, model files, voice samples or
  personal paths. Tests use invented fixtures.
- **Use the glossary** in `CONTEXT.md` (Capture, Memory, Source, To-do, Brief,
  Space, Library, Base, Satellite).
- **Sign off commits (DCO):** `git commit -s`. By signing off you certify you
  wrote the change or have the right to submit it under Apache-2.0. No CLA.
- **One change per pull request.**

## Development setup

```sh
cd prototype
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q          # fast tests, fakes only
.venv/bin/python -m evals validate --golden evals/golden
```

Slow model-backed tests (need local models and voices):

```sh
.venv/bin/python -m pytest tests/test_slow_models.py --slow -s
```

Mac app (needs Xcode Command Line Tools and Go):

```sh
sh macapp/build.sh
```

## Adding a model adapter

- Interfaces and guide: [docs/adapters.md](docs/adapters.md) and
  `prototype/companion/adapters/__init__.py` (LanguageModel, SpeechToText,
  TextToSpeech; vision via `file_image`/`file_images`).
- Add a fake-based test first; adapters only translate calls — prompts, retries
  and schema validation stay in the worker/ask modules.
- `file_image` must raise a clear `ModelError` when the model has no vision.
- Never hardcode Space names or ids in prompts or guards; instructions are built
  from the user's `spaces.md`.

## Adding a network feature

1. Log what leaves to `events.jsonl` (never Memory text) and show it on the
   Trust page egress log.
2. Add tests proving it is blocked by default and allowed only by policy.
3. Update `SECURITY.md` and the README privacy model.
4. Block loopback/private/link-local addresses for public URL fetching unless
   explicitly intended; cap sizes and timeouts.

## Prompts, guards and evals

- Run the frozen synthetic golden suite before/after a change and include the
  scores in the pull request.
- Do not edit golden cases to make a failing change pass; add a new case or fix
  the code/prompt.
- Keep deterministic guards Space-agnostic: they must work for any user's
  `spaces.md`.

By contributing you agree your contribution is licensed under Apache-2.0.
