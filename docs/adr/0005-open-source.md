---
status: amended by ADR 0006
---

# Open source the whole project under Apache-2.0, with no paid tier

> **Amended 2026-12-24 by [ADR 0006](0006-companion-as-base-and-commercial-layer.md).**
> Companion itself remains Apache-2.0, with no paid tier, telemetry, account,
> or data resale. A separate commercial team/enterprise layer may be built on
> top of Companion's open contracts; local features, export, cloud opt-in and
> the Library format are never gated. The "no paid tier" statements below apply
> to Companion itself, not to a separate product.

Decided on 19 December 2026. Companion is published as an experimental alpha
before the 14-day validation finishes; the validation continues in public and
its verdict decides the next phase, not whether the repository exists.

## Context

Companion's core promise is privacy: Captures, Memories, Sources and Briefs stay
in a plain-Markdown Library on my own devices, and nothing leaves them unless I
explicitly allow it. That promise cannot be verified from testimonials or a
privacy policy. People have to be able to read the code, run the model calls
locally, inspect the egress log and check what the network layer does.

The project has one maintainer and no revenue goal. A paid tier, open-core
boundary or hosted service would add support, billing and governance work that
works against the product's principles ("no account, no subscription, export
everything") without funding anything I need.

The strongest reason to publish is not code distribution. It is to attract
users who want an owned Library, developers who can add adapters and platforms,
and reviewers who can challenge the privacy and quality claims. The thinking —
the five validation checks, the decision records, the market gap and the
measured local-model results — is the part that makes the project legible.

## Decision

- **Audience.** First: privacy-conscious Mac users who already keep notes in
  Markdown or Obsidian. Second: developers and tinkerers who want a local memory
  engine through a CLI or MCP server. Third: contributors and researchers who
  want to test or extend local models against real filing and Ask tasks.
- **License.** Apache License 2.0 for the whole public repository: the core
  engine, CLI, MCP server, adapters, instructions and prompts, filing guards,
  web pages, evaluation harness, synthetic datasets and documentation. The
  license includes an explicit patent grant and is friendly to companies,
  universities and packaged distributions. No Contributor License Agreement:
  contributors keep their copyright and sign off commits with DCO
  (`Signed-off-by`).
- **What is open.** Everything that ships in the public repository, including
  the Markdown Library format, prompts, deterministic eval cases and the
  security model. Model weights, voices and third-party tools keep their own
  licenses and are downloaded by the user, not bundled unless their terms allow
  redistribution.
- **What is paid.** Nothing. There is no paid edition, no open-core boundary, no
  hosted tier, no advertising, no telemetry and no data resale. If an optional
  hosting or support offering ever appears, it needs a new ADR and must never
  gate local features, cloud opt-in, export or the Library format.
- **Who maintains it.** The project owner is the primary maintainer, on a
  best-effort basis with no SLA. Contributors take part through issues and pull
  requests; decisions that are hard to reverse are recorded as ADRs. Security
  reports go through the process in `SECURITY.md`. If other maintainers take on
  merge responsibility later, they are listed there and in the repository
  metadata.
- **Name and brand.** Apache-2.0 grants copyright and patent rights, not rights
  to the Companion name or logo. Forks are welcome but should use a different
  name and icon if they could be confused with official builds. Official
  packaged builds are signed by the maintainer.

## Why Apache-2.0

- **MIT** is shorter, but it has no explicit patent grant and no contributor
  patent language. With models, media codecs and cross-platform clients in the
  picture, the extra clarity is worth the extra page.
- **AGPL-3.0** is the usual choice when the risk is a closed hosted clone of a
  network service. Companion is local-first, has no service to protect and no
  monetisation to defend. Copyleft would raise friction for companies,
  integrations and packaged apps while buying nothing here.
- **Source-available or open-core** would contradict the auditability argument
  and the no-paid-tier decision.

## Consequences

- Before the first public commit, the repository history must be rebuilt from a
  clean tree and scrubbed of personal data (the internal scrub checklist is kept outside the public repo);
  deleting files in a new commit is not enough.
- `LICENSE`, `NOTICE` for third-party components, `SECURITY.md`, `CONTRIBUTING.md`,
  issue templates and CI become required repository files.
- There will be forks, clones and people running modified builds. That is
  accepted; compatibility of the Markdown Library is kept by documented format
  and tests, not by license restrictions.
- No paid support, no commercial roadmap commitments. Maintainer time is spent
  on the core loop, the data format and the docs.
- Existing private history remains in an offline backup; only the clean public
  repository is published.
