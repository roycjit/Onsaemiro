# Library format v0.1 (draft contract)

Status: draft specification, 2026-12-24. Reflects the current file-based
`FileLibraryStore` (`prototype/companion/store.py`, `models.py`, `spaces.py`)
and is the contract because the folder is opened in Obsidian. Some sidecar
files and experimental features may still change; a migration/version marker
is not implemented yet.

## Root layout

```
<Library>/
  spaces.md
  Spaces/
    <space-id>/
      <Space name>.md          # Obsidian index note (generated)
      <date>-<words>.md        # one Memory file: YAML front matter + text
      To-dos.md                # Markdown checklist
      Brief.md                 # derived one-page Brief (optional)
    unsure/                    # built-in Unsure Space
  captures/
    <capture-id>/
      meta.json
      raw.txt | raw.<ext>      # raw Capture, never modified
  review/
    <capture-id>.json          # pending/closed proposals for one Capture
  Sources/
    <source-id>.md             # read-only external material + front matter
  events.jsonl                 # append-only event log, one JSON object per line
  devices.json                 # paired devices (hashed tokens; optional)
  space-policies.json          # per-Space cloud policy (optional, default off)
  settings.json                # preferences (optional)
  challenges.json              # challenges (optional/experimental)
  assistants.json              # scheduled assistants (optional/experimental)
  templates.json               # custom capture templates (optional)
```

Directories are created on first start (`ensure_layout`): `spaces.md` (from
template if missing), `captures/`, `review/`, `Sources/`, `Spaces/unsure/`.

## IDs

- **Space id**: slug of the Space name (lowercase ASCII, umlauts transliterated
  `ä→ae`, `ö→oe`, `ü→ue`, `ß→ss`, non-alphanumerics collapsed to `-`).
  `unsure` is reserved and built-in. A Space named `Unsure` in `spaces.md` is
  ignored.
- **Capture id**: `^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$`, no `..`; also the folder
  name (`captures/<id>/`) and review filename.
- **Proposal id**: `<capture_id>~<n>` (zero-based index within the Capture).
- **Memory id**: `m-<capture_id>-<n>` for reviewed proposals; hand-created
  memories may use other ids.
- **Space index id**: `space-<space_id>`.

## `spaces.md`

Hand-edited Markdown. One block per Space: a `## <Name>` heading followed by
bullets (case-insensitive keys) `kind`, `in`, `out`:

```markdown
## Kitchen Renovation
- kind: Project
- in: plans, costs and trades for the kitchen
- out: other rooms
```

`kind` is `Project`, `Area`, or `Resource`. `in`/`out` describe what belongs.
New Spaces are picked up without restarting. `Unsure` is always appended by the
service.

## Memory files (`Spaces/<space-id>/<date>-<words>.md`)

Filename: `<created ISO date>-<first up to 6 words slug, max 48 chars>.md`,
collision suffix `-2`, `-3`, etc. A Memory is YAML front matter between `---`
lines plus Markdown body:

```yaml
---
id: m-cap-001-0
type: fact            # fact | preference | decision | idea
space: work
links: []
people: []
things: []
importance: 2         # 1-3
language: en
created: 2026-12-24
source: cap-001       # Capture id
---
Memory text in the Capture's language.
```

The folder determines the Memory's home Space: moving the file by hand moves
the Memory. Missing/unknown fields are tolerated on read. `Brief.md` and files
with front-matter `type: space`/`type: brief` or id starting `space-` are
derived notes, not Memories.

### Space index note (`<Space name>.md`)

Generated Obsidian index (front matter `id: space-<id>`, `type: space`,
`space`, `kind`; sections listing Memories as wikilinks and open To-dos). Do not
hand-edit; it is rebuilt. `Brief.md` is a derived cached Brief, never edited
directly (edits in a Brief become a Memory and rebuild).

## To-dos (`Spaces/<space-id>/To-dos.md`)

Markdown checklist lines: `- [ ] text` / `- [x] text` (also `*` bullets and
uppercase `X` accepted). To-dos belong to the Space folder; global `/api/todos`
aggregates across Spaces. A To-do is not a Memory. `Brief.md` optional.

## Captures (`captures/<capture-id>/`)

`meta.json` (`CaptureMeta`):

```json
{
  "id": "cap-001",
  "kind": "voice",              // voice | text | photo
  "captured_at": "2026-12-24T09:00:00+01:00",
  "received_at": "2026-12-24T09:01:00+01:00",
  "status": "waiting",          // waiting | processed | failed
  "attempts": 0,
  "last_attempt_at": null,
  "failure_reason": null,
  "transcript": null,
  "summary": null,
  "template": null,
  "context": null,
  "language": null,
  "note": null,
  "processed_at": null,
  "raw_file": "raw.m4a"
}
```

- `raw.txt` for text; `raw.<audio-ext>` for voice (`.m4a`, `.mp4`, `.aac`,
  `.caf`, `.wav`, `.mp3`, `.ogg`, `.webm`, `.flac`); `raw.<image-ext>` for photo
  (`.jpg`, `.jpeg`, `.png`, `.webp`, `.gif`, `.heic`, `.heif`; unknown defaults
  to `.gif`/`.jpg`/`.m4a`? Current code uses `.jpg` for unknown photo and `.m4a`
  for unknown voice).
- Raw bytes are **never modified** after storage. `capture_id` storage is
  idempotent: a repeat returns `{"result":"duplicate"}` without overwriting.
- A photo Capture may carry an optional `note` (context, not a to-do).
- Failed Captures stay with the raw Capture and retry up to a bound; failure
  reason is shown in review.

## Review queue (`review/<capture-id>.json`)

```json
{
  "capture_id": "cap-001",
  "closed": false,
  "proposals": [
    {
      "id": "cap-001~0",
      "capture_id": "cap-001",
      "kind": "memory",          // memory | todo
      "type": "fact",            // null for todo
      "text": "…",
      "space": "work",
      "people": [],
      "things": [],
      "importance": 2,
      "language": "en",
      "status": "pending",       // pending | approved | deleted
      "fixes": []                // move | edit | delete
    }
  ]
}
```

Review actions: approve, approve all for a Capture, move, edit text/type,
delete. Move/edit/delete add a fix; approving unchanged is no fix. On approval a
Memory is written to its Space folder (To-dos appended to `To-dos.md`). The
review is closed when no proposals are pending. Pending review lists processed
Captures with pending proposals and failed Captures.

## Sources (`Sources/<source-id>.md`)

Read-only external material (public URL fetch, pasted note, meeting import),
never Memories. Front matter:

```yaml
---
id: src-001
type: source
kind: web            # or note, meeting, etc.
title: Title
url: https://...
created: 2026-12-24T10:00:00+00:00
tags: []
metadata: {}
---
# <title>

<content>
```

## Events (`events.jsonl`)

Append-only JSON Lines, one event per line with at least `type` and `time`
(ISO 8601). Never clear or hand-edit this file during validation; the report
reads only this log. Event types in the current code include (non-exhaustive):
`capture_received`, `capture_processed`, `capture_failed`, `item_proposed`,
`item_approved`, `item_fixed`, `wanted_sooner`, `preload`, `ask`, `helped`,
`memory_consolidated`, `memory_curated`, `source_added`, `source_deleted`,
`outbound_research`, `outbound_fetch`, `cloud_export`, `research_accepted`,
`space_policy_changed`, `languages_changed`, `assistant_added`,
`assistant_removed`, `assistant_run`, `challenge_added`, `challenge_resolved`,
`todo_added`, `todo_updated`.

Egress events (shown in Trust): `outbound_research` (public question/URLs only),
`outbound_fetch` (Source URL), `cloud_export` (Space, question, model, memory
ids/count — only in a Space with cloud allowed).

## Sidecar files (experimental/optional)

- `space-policies.json`: `{ "<space_id>": { "cloud_allowed": true } }`; absent
  means cloud off. Toggled via Trust/API; change logged.
- `settings.json`: preferences (e.g. transcription languages).
- `challenges.json`, `assistants.json`, `templates.json`: Challenges, scheduled
  Assistants, custom capture templates.
- `devices.json`: paired device records; tokens stored hashed; revocation
  supported.
- `spaces` folders may contain generated files; hand edits to Memory Markdown
  and `To-dos.md` are respected (files are the source of truth).

## Invariants

1. Raw Captures are never modified after storage.
2. Hand-off is idempotent by `capture_id`; repeat returns `duplicate`.
3. Asks are never filed as Captures or Memories.
4. Every call except `/api/health` requires `X-Companion-Token` (plus paired
   device token flow).
5. Event names in `events.jsonl` are part of the validation report contract.
6. Moving/editing/deleting a Memory file by hand is respected; Memory files are
   read fresh for Ask.
7. The folder is Obsidian-compatible Markdown/JSON; app is replaceable.

## Not yet frozen / next steps

- Add an explicit schema/version marker (e.g. `library.json` or front matter)
  and migration tooling; the current README says the format may still change.
- Machine-readable JSON Schemas for `meta.json`, review, Memory front matter,
  event records, sidecars.
- Document compatibility for future multi-device History/sync and team edition
  (entitlements/encryption hooks); current format is single-user plaintext.
- Formal export/import format (the zip export is a backup, not a versioned
  migration format).
