# Limitations and honest caveats (alpha)

Companion is an experimental local-first alpha. The [Library format v1.0](product/library-format.md)
is a stable open contract with migration tooling, but the apps and model
pipeline are still early.

## Product and platform

- **Early alpha, one maintainer, no SLA.** Back up with Export regularly.
- **Hardware**: the full local pipeline is aimed at Apple Silicon Macs with
  16 GB+ RAM; local models/voices need several GB of disk. Linux Base is less
  tested; Windows Base is not a primary target yet.
- **Phone apps**: Safari PWA/Home Screen is the stable full-loop phone client;
  Android is a thin WebView wrapper; the native iPhone app is an early slice
  (Pack sync/offline browsing/Quick chat/offline Capture) and not feature
  complete. iOS Safari and Home Screen storage are separate; pairing code flow
  handles that.
- **Offline phone**: PWA offline is Capture + outbox only; Review, Ask and
  Search need the Base. Native iOS has a limited offline Pack.
- **Single Base**: one Base at a time (sync between multiple devices/Bases is
  not built yet; ADR 0001 direction).
- **Calendar**: reads an exported `.ics` file, not Calendar.app directly.

## Local model quality and privacy

- Local models (filing, Ask, vision, transcription) can miss details, misfile,
  hallucinate or be slow. Every proposal is reviewed before entering the
  Library; the synthetic evals measure quality but do not guarantee it.
- Tested languages are mainly English and German; other languages depend on the
  chosen local model/voice.
- The Library is **plaintext** on disk (Markdown/JSON) and single-user; it is
  not encrypted, not independently audited, and must not hold passwords or
  regulated secrets yet.
- Optional cloud features are off by default, gated by feature toggles and
  confirmation, and logged in Trust. Cloud models can be inaccurate; DeepSeek
  text models cannot compare photos. Cloud API keys are stored locally in
  `Library/cloud-settings.json` (chmod 600) or `companion.yaml`.
- No account, telemetry, analytics or data resale; public-web Research/Sources
  only fetch public pages and log egress.

## Evals and packs

- Golden suites (`prototype/evals/golden`, `dev`) are synthetic only; human
  calibration of the semantic judge and real redacted cases are still to be
  added for a fully validated benchmark. Contract scores are regression checks,
  not an intelligence score.
- Intelligence Pack format/CLI is draft v0.1; `pack run` currently runs
  `workflow_cases.jsonl` with deterministic phrase/critical-item scoring, not a
  semantic judge or marketplace.
- Graph cloud restructuring is an independent read-only proposal until you
  explicitly apply it; applying creates new Spaces/moves/links and can be
  checked/undone via backups.

## Security/operations

- Single-user token model, local TLS with a local CA; not hardened for
  multi-user/enterprise use. See [SECURITY.md](../SECURITY.md) and
  [threat-model.md](threat-model.md).
- Dependencies are not fully pinned during alpha; updates are best-effort.
- Third-party models/voices have their own licenses and are downloaded
  separately, not bundled.
