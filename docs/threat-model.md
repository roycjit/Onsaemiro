# Threat model

Onsaemiro is a single-user local application. This document summarizes assets,
trust boundaries, threats and mitigations; the security policy and reporting
process are in [SECURITY.md](../SECURITY.md).

## Assets

- The Library: Captures (voice/photo/text/mixed raw files), Memories, Sources,
  To-dos, Briefs, review queue, events, cloud/graph settings and analyses.
- Credentials: Base shared token, paired device tokens (stored hashed),
  optional cloud API key (stored locally in `Library/cloud-settings.json` with
  mode 600 or `onsaemiro.yaml`), TLS private keys.
- Local model servers and optional cloud provider access.
- The user's Mac/phone and local network.

## Trust boundaries

1. **Client ↔ Base API**: authenticated with `X-Onsaemiro-Token` or a paired
   device token; loopback/private LAN only; TLS for phone access.
2. **Base ↔ local models**: configured Ollama/OpenAI-compatible endpoint on the
   machine or private network; no external call in the default setup.
3. **Base ↔ optional cloud provider**: disabled by default; separate feature
   toggles in Trust; explicit confirmations for Capture comparison and Graph
   analysis; per-Space policy for cloud Ask; egress log; only configured
   endpoints are called.
4. **Base ↔ public web**: Research and Source URL fetch; public content only,
   logs `outbound_research`/`outbound_fetch`; never sends Library Memories.
5. **Disk / backups**: the Library folder and exports are plaintext; anyone
   with filesystem/backup access can read them. Device tokens are hashed;
   cloud API keys are stored in local settings/config and must be protected.

## Key threats and mitigations

| Threat | Mitigation |
| --- | --- |
| Unauthenticated API access | Every `/api/*` route except `/api/health` and `/api/pair/claim` requires token/device auth; tests cover token guard and revocation. |
| Device token theft / lost phone | Per-device tokens stored hashed; devices revocable from API/Mac; pairing codes short-lived/rate-limited and claimed-code idempotency requires the valid code; admin/secret routes reject device tokens; app lock planned/phone-level security. |
| Path traversal / symlink escapes | Capture IDs and raw attachment filenames validated; raw endpoints accept only the Capture's own files; restore rejects `..`/absolute zip members; tests cover invalid IDs/paths. |
| SSRF via URL fetch/Research | `net_safety.py` resolves hostnames and refuses private/loopback/link-local/CGNAT/Tailscale/reserved addresses, re-validates redirects, rejects URL credentials and caps response size; tests cover loopback/metadata/redirect cases. |
| XSS / prompt injection reaching UI | Pages escape model/document text; prompt injection only changes answer text, not permissions/network; Source content is treated as untrusted text. |
| Silent cloud egress | Cloud off by default; feature toggles in Trust; explicit confirmation for Capture/Graph; per-Space cloud policy for Ask; `cloud_export`, `cloud_capture_analysis`, `cloud_graph_analysis` events; egress tests assert no cloud calls on local processing. |
| Malicious pack/proposal files | Intelligence Pack paths must stay inside the pack; manifest/provenance/case schemas validated; Cloud graph proposals validate Memory/Space ids before apply. |
| Secret leakage in repo/logs/results | Personal-data scrub and `.gitignore`; tokens not logged; eval run metadata excludes API keys; Library export redacts the cloud API key; CI secret/scan policy; results git-ignored. |
| Malicious local model/server | User chooses local endpoint; model output is validated against strict schemas and shown in Review; raw Captures kept. |
| Supply-chain/dependencies | Apache-2.0, NOTICE, CI, Dependabot on public repo; unpinned alpha dependencies are a known risk to tighten before production. |

## Explicit non-guarantees for alpha

- Not independently audited; no multi-user isolation/encryption at rest.
- Plaintext Library/config/backups and cloud-settings key on disk.
- Local models can err; Review is required; no safety certification.
- Denial of service from huge files/malformed input on a single-user Base.
- Third-party model/voice licenses and provider terms are the user's
  responsibility.

## Verifying privacy claims

Run the fast test suite (`cd prototype && .venv/bin/python -m pytest -q`). Key
contract tests cover token enforcement, local-only default, no unexpected
outbound calls during local processing, per-Space cloud policy and egress
logging, confirmation requirements for cloud Capture/Graph analysis, feature
toggles, device revocation, path traversal, and Library export/restore safety.
