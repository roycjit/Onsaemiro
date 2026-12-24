# Product notes

Working notes for Companion as the open-source base of the full product.

- [`companion-base.md`](companion-base.md) — what Companion is as the
  open-source personal/local base; open vs commercial boundary; shared contracts.
- [`library-format.md`](library-format.md) — v0.1 draft contract for the
  Markdown/JSON Library layout, files, IDs, events and invariants.
- [`intelligence-pack-format.md`](intelligence-pack-format.md) — draft open
  spec for versioned Intelligence Packs and evals; validator in
  `prototype/evals/pack.py` (`python -m evals pack validate <dir>`).
- [`adapter-and-api-contracts.md`](adapter-and-api-contracts.md) — v0.1 draft
  adapter interfaces, HTTP API/security, pairing, and privacy/egress contracts.
- [`oss-readiness.md`](oss-readiness.md) — concrete checklist before leaving
  Companion open (contracts, reproducibility, privacy/trust, evals, repo scrub,
  commercial boundary).

Related: [ADR 0005](../adr/0005-open-source.md) and
[ADR 0006](../adr/0006-companion-as-base-and-commercial-layer.md).
