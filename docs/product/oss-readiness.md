# Open-source readiness: what to make concrete before leaving Onsaemiro open

Status: working checklist, 2026-12-24. Onsaemiro remains an early alpha; this
list covers the items that make the open-source base concrete and part of the
larger product. The internal launch/scrub checklist is kept outside the public
repo; this file and ADR 0006 describe the public boundary.

## 1. Contracts and specs (highest priority)

- [x] **Library format v1.0 frozen**: directory layout, front matter, schemas,
      IDs, events, sidecars, invariants, `library.json` marker + migration,
      validation, zip export and safe restore — see
      [library-format.md](library-format.md), `prototype/onsaemiro/library_format.py`,
      `tests/test_library_format.py`.
- [x] **Intelligence Pack / eval format v0.1 + runnable CLI**: manifest,
      provenance, workflow cases, rubrics/run/grading shapes in
      [intelligence-pack-format.md](intelligence-pack-format.md); implemented
      `prototype/evals/pack.py`, `python -m evals pack validate|run|compare`,
      tests, and reference pack `example-procurement-synthetic`. Still TODO:
      export/import, semantic judge/human-grading import, standard-suite pack run.
- [x] **Adapter/API/security contracts documented**:
      [adapter-and-api-contracts.md](adapter-and-api-contracts.md),
      [adapters.md](../adapters.md), [architecture.md](../architecture.md),
      [threat-model.md](../threat-model.md), [limitations.md](../limitations.md);
      OpenAPI is served at `/openapi.json`; CLI/MCP status documented (MCP roadmap).
- [x] Decide frozen contracts vs alpha interfaces: Library format **v1.0 stable**;
      Pack format **v0.1 open draft**; README/limitations updated.

## 2. Runnable, reproducible first-run experience

- [ ] Fresh clone -> one-command dev setup -> synthetic demo Library -> capture
      -> Review -> Ask -> export, verified on a clean machine.
- [ ] Works with Ollama / OpenAI-compatible server without oMLX-only
      assumptions; no hardcoded home IPs, Tailscale, or manual cert edits for
      the basic local loop; optional remote/phone steps documented separately.
- [ ] Pinned Python/deps, sample config (`onsaemiro.example.yaml`), generic
      `spaces.example.md`, synthetic demo data, model download notes.
- [ ] CI green on a clean checkout (fast tests + fakes); slow real-model tests
      documented and optional; lint/format; issue/PR templates.
- [ ] Clear maturity labels: PWA vs native iOS alpha slice vs Mac app vs
      Linux/Windows Base; alpha/no-SLA disclaimer.

## 3. Privacy and trust made verifiable

- [x] README/privacy model/security/threat model/limitations accurate:
      plaintext Library on disk, single-user, not audited, cloud opt-in only,
      no telemetry/account in Onsaemiro.
- [x] Tests/docs proving local-only default and no unexpected outbound calls;
      egress log, per-Space cloud policy, device token hashing/revocation,
      export/delete/backup (`tests/test_privacy_contract.py` and others).
- [ ] Consent/provenance fields for synthetic/permissioned data; no personal
      Library content or secrets in repo/history.
- [ ] Third-party license/NOTICE (models, voices, libraries, Obsidian
      compatibility); model weights not bundled unless license permits; check
      generated/training data terms before shipping.

## 4. Evals as an open primitive

- [x] `python -m evals run/compare/validate` and `pack validate|run|compare`
      documented and tested with synthetic data; README/CLI docs clear.
- [ ] Publish a reproducible baseline result/scorecard with date, dataset
      version, model, hardware, and known limits.
- [ ] Document the calibration protocol (human sample, judge validation,
      baseline controls) and that judged numbers are provisional until done.
- [ ] Human grading import/export for pack curation (can start as JSON/CSV;
      no product UI required).

## 5. Repository and community hygiene

- [x] Scrubbed the working tree and rebuilt local git history as a fresh
      single-commit repo (2026-12-24): excluded personal Library files, voice
      samples, configs/certs/model weights/logs/results/training artifacts,
      dev clutter (`packages-backup.txt`, `opencode.json`, `.impeccable/`,
      `.superpowers/`, `.DS_Store`), internal handover/agent plans, personal
      Space ids/stories, home-network/Tailscale/key strings. Publishing still
      requires adding a new public remote and verifying a fresh clone.
- [ ] Verify whole history with the scrub checklist grep/objects commands and
      a fresh clone; rotate any exposed tokens/keys.
- [x] Required files: LICENSE (Apache-2.0), NOTICE, SECURITY.md,
      CONTRIBUTING.md (DCO, no CLA), CODE_OF_CONDUCT.md, README, docs index,
      ADRs 0001–0006, architecture/evals/adapters/threat-model/limitations,
      CI, .gitignore, issue/PR templates.
- [ ] Check project name/trademark before launch; state brand/forks rule.
- [ ] Launch artifacts: 2-minute demo, architecture diagram, synthetic
      benchmark report, honest alpha post; no fake logos/testimonials.

## 6. Boundary with the commercial layer

- [ ] Keep Onsaemiro free/open with no paid tier, telemetry, account, or data
      resale; never gate local features, export, cloud opt-in, or Library
      format.
- [ ] Keep commercial team/enterprise features (RBAC/SSO/tenancy, connectors,
      compliance/audit, curation/marketplace, vertical/customer packs, private
      deployment, certification, support) in a separate repo/product; see
      [onsaemiro-base.md](onsaemiro-base.md) and ADR 0006.
- [ ] Ensure open formats/import-export let a user move between Onsaemiro and
      any commercial edition.
- [ ] No employer IP/data; own code rights confirmed; outside-employer
      clean-room boundary respected.

## 7. Launch order

1. Decide/record boundary (done: ADR 0006).
2. Freeze specs and clean/scrub fresh repo; verify clean-machine setup.
3. Publish docs/demo/synthetic benchmark + required community files.
4. Launch alpha honestly; collect users/issues/adapters/waitlist.
5. Only then invest in `onsaemiro-core` extraction, CLI/MCP, packaged builds,
   and commercial-layer prototypes.
