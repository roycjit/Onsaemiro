# 01: Skeleton: the laptop answers the phone

**What to build:** The Base service runs on the Windows laptop, and the phone can reach it over home Wi-Fi: a health check, and the list of Spaces from my hand-edited Spaces file, protected by the shared token. This ticket also fixes the contracts every other ticket builds on (Library store interface, Library folder layout, model adapters with fakes, test harness), so the following tickets can run in parallel.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

**Spec:** [prototype build spec](../spec.md)

- [ ] The service runs on the laptop as one Python process and reads one configuration file: Library folder location, token, Ollama address and model name, context window size, Whisper model size, the two Piper voices, the validation start date, and the idle window after which Processing resumes.
- [ ] Health answers without a token: status, version, whether the model is loaded, and the number of Captures waiting.
- [ ] List Spaces returns each Space's id (the slug of its name), name, kind and description from the Spaces file, plus Unsure. A Space added to the file shows up without restarting the service.
- [ ] Every call except health is refused without the right token.
- [ ] The service listens only on the laptop's home-network address and on localhost.
- [ ] On first start, the Library folder is created with the layout from the spec: a folder per Space plus Unsure, a place for Captures, the review queue and the JSON-lines event log.
- [ ] The Library store interface exists with every operation named in the spec. Loading Spaces and appending and reading events work against real files; an in-memory version of the whole interface exists for tests.
- [ ] The three adapter interfaces exist (language model, speech-to-text, text-to-speech), each with a fake that returns configured results and records what it was sent. Real implementations come in later tickets.
- [ ] A test harness drives the API in-process with the fakes, a temporary Library folder and a controllable clock. Tests cover health, token refusal and listing Spaces.
- [ ] Slow tests against real models can be marked so they are skipped by default.
