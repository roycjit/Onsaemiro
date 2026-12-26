# Security policy

Onsaemiro is an early alpha for personal use. It runs locally, stores the
Library as plaintext Markdown on disk, and uses a shared Base token plus
per-device tokens for API access. It has not been independently audited. Do not
use it for passwords, regulated data or other high-value secrets yet.

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's
**private vulnerability reporting** (Security → Report a vulnerability) on this
repository. Include:

- the affected version or commit and how you run it (Mac app, CLI, Base only);
- steps to reproduce, or a small proof of concept;
- the impact on confidentiality, integrity or availability;
- any suggested fix or mitigation.

This is a single-maintainer project with no SLA. You can expect an
acknowledgement as soon as reasonably possible, a best-effort fix and credit in
the release notes unless you prefer otherwise. Please allow up to 90 days
before public disclosure, coordinated with the maintainer.

## In scope

- API authentication bypass; leaking the Base token or a device token through
  pages, logs, error messages, URL parameters or command-line arguments.
- Path traversal or writes outside `library_dir` through the API, CLI, Source
  fetch or a future MCP server; symlink escapes.
- Server-side request forgery in Source URL fetch or public-web Research,
  including reaching loopback/private/link-local targets.
- XSS or script injection into the Base pages, phone app or Mac app from
  Capture text, model output, Source content or filenames.
- A cloud/egress bypass: Library content sent to a cloud model or third party
  when the Space policy does not allow it, or without being logged.
- Tunnel or allowlist bypass in the embedded Tailscale helper.
- Secrets or personal data leaking into logs, backups, test output or the
  public repository.

## Accepted limitations for the alpha

- Anyone with access to your user account or the Library folder can read the
  plaintext Library, config and device records.
- Model quality, hallucination, bias, refusal behaviour and prompt injection
  that only changes answer text without crossing a permission or network
  boundary.
- Very large Libraries, huge audio files or malformed inputs causing denial of
  service on a single-user local Base.
- Vulnerabilities in third-party models, model servers (Ollama, oMLX, vLLM,
  LM Studio), Whisper, Piper, Kokoro, Python or Go dependencies — report those
  upstream; dependency updates are welcome here.

## Security model (summary)

- **Single-user local Base.** Listens on loopback and configured private LAN
  addresses only; refuses public/unspecified bind addresses.
- **Tokens.** `/api/health`, `/api/pair/claim`, `/app/*` and `/pair*` are
  public; every other API call needs `X-Onsaemiro-Token`. The configured main
  token is for the Mac; paired devices get their own token stored hashed in
  `Library/devices.json` and can be revoked. Main-Mac-only endpoints (cloud
  settings/test, export, devices, pairing management, Library format, Graph,
  and cloud Capture comparison) reject paired device tokens with 403. Treat
  tokens like passwords.
- **Pairing.** One-time 8-character codes live in the QR URL fragment, expire
  after 5 minutes, are rate-limited and are idempotent for that window so iOS
  Safari and the installed Home Screen app (separate storage) can both claim
  the same device token. A tailnet peer is auto-allowed only after a successful
  claim.
- **Transport.** HTTPS with a local CA (generated on the machine) is the
  default for phone access; the Mac app pins the local CA inside its session.
  Tailscale provides a publicly trusted HTTPS endpoint when enabled.
- **Data at rest.** Library files and Captures are plaintext under
  `library_dir`; backups/exports are sensitive. Device token hashes are stored
  with mode 600 where the platform allows.
- **Cloud.** Off by default. Trust → Cloud intelligence stores provider/URL/model
  and a local API key in `Library/cloud-settings.json` (chmod 600; plaintext on
  disk, treated as a secret); settings are runtime-updated without restart.
  Separate feature toggles gate Cloud Ask (also per-Space policy), Review
  compare and Graph analysis. Cloud Ask logs `cloud_export`; confirmed Capture
  comparison logs `cloud_capture_analysis`; confirmed graph analysis logs
  `cloud_graph_analysis` (metadata/counts, never raw text); applying a graph
  proposal is local-only and logs `cloud_graph_applied`. Local-only items never
  go to cloud models.
- **Public web.** Research and Source URL fetches leave the machine and log
  `outbound_research` / `outbound_fetch`; Research must not send Library
  Memories.
- **Cloud-settings API key.** Never returned by `GET /api/cloud/settings` (only
  `api_key_set`); `/api/cloud/test` uses candidate settings without saving;
  keys are never logged or written to eval results. Library export zips redact
  `cloud-settings.json` (`api_key: ""`), so backups/downloads never contain the
  plaintext key; re-enter it after restoring if needed.
- **Public URL fetch.** Sources and Research validate scheme/host, resolve DNS
  and refuse loopback/private/link-local/CGNAT/Tailscale/reserved destinations,
  re-validate every redirect, reject URL credentials and cap response size.
- **Source IDs and paths.** Capture IDs, raw attachment names, Source IDs and
  restore zip members are validated against traversal; only the Capture's own
  files can be served.
- **Phone app.** Stores the Base/device token in localStorage for the Base
  origin; Captures queue in IndexedDB offline.
- **Mac app.** Injects the Base token into the WebView's localStorage for
  `127.0.0.1`/`localhost`; does not trust the home CA system-wide. Tailscale
  auth keys are passed to the helper through the environment, not argv.
- **Updates.** Dependencies are unpinned during alpha; CI runs tests and
  Dependabot alerts are enabled on the public repository.
