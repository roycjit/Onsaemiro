# Data format

The Library is the stable data contract of Onsaemiro and is designed to be
readable without the app (Obsidian-compatible Markdown + JSON in a folder the
user owns).

- Full specification: [Library format v1.0](product/library-format.md)
- In-code contract: `prototype/onsaemiro/models.py`, `store.py`,
  `library_format.py` (version marker, validation, migration, export/restore)
- Format marker: `Library/library.json`
  (`{"format":"onsaemiro-library","schema_version":"1.0",...}`)
- CLI:
  ```sh
  python -m onsaemiro.library_format validate <library-dir>
  python -m onsaemiro.library_format migrate  <library-dir>
  python -m onsaemiro.library_format export   <library-dir> --out backup.zip
  python -m onsaemiro.library_format restore  backup.zip <target-dir>
  ```
- The Base also exposes `GET /api/library/format` (marker + validation report)
  and `GET /api/export` (zip backup including the marker).

Versioning policy: `schema_version` follows `MAJOR.MINOR`; additive optional
fields do not require a major bump, breaking layout/field changes do. Migrations
live in `library_format.py` and run via `migrate` or on Base start. Exported
backups include the marker and can be validated and restored offline.

No personal Library content or secrets belong in this repository; the Library
lives in a user-chosen folder outside git.
