# SPDX-License-Identifier: Apache-2.0
"""Companion Library format v1.0: marker, migration, validation, backup/restore.

The Library is the stable open contract: plain Markdown and JSON files in a
folder the user owns. This module owns the version marker (`library.json`),
small in-place migrations, validation, zip export and safe restore.

CLI:
    python -m companion.library_format validate <library-dir>
    python -m companion.library_format migrate  <library-dir>
    python -m companion.library_format export   <library-dir> --out backup.zip
    python -m companion.library_format restore  backup.zip <target-dir>
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import sys
import zipfile
from pathlib import Path

FORMAT_NAME = "companion-library"
SCHEMA_VERSION = "1.0"
MARKER_FILE = "library.json"
REQUIRED_DIRS = ("Spaces", "captures", "review", "Sources")


class LibraryFormatError(ValueError):
    """The Library marker or directory is malformed or unsupported."""


def marker_path(root) -> Path:
    return Path(root) / MARKER_FILE


def _now_iso(clock=None) -> str:
    if clock is not None:
        try:
            return clock.now().isoformat()
        except Exception:
            pass
    return dt.datetime.now(dt.timezone.utc).isoformat()


def load_marker(root, *, required: bool = True) -> dict | None:
    path = marker_path(root)
    if not path.is_file():
        if required:
            raise LibraryFormatError(f"missing {MARKER_FILE} in {Path(root)}; run migrate first")
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise LibraryFormatError(f"invalid {MARKER_FILE}: {e}") from e
    if not isinstance(data, dict):
        raise LibraryFormatError(f"{MARKER_FILE} must be a JSON object")
    if data.get("format") != FORMAT_NAME:
        raise LibraryFormatError(f"unexpected Library format {data.get('format')!r}")
    version = str(data.get("schema_version") or "")
    if not version:
        raise LibraryFormatError(f"{MARKER_FILE} needs schema_version")
    try:
        major = int(version.split(".", 1)[0])
    except ValueError as e:
        raise LibraryFormatError(f"invalid schema_version {version!r}") from e
    if major > int(SCHEMA_VERSION.split(".", 1)[0]):
        raise LibraryFormatError(
            f"Library schema_version {version} is newer than this Companion supports ({SCHEMA_VERSION})"
        )
    return data


def ensure_marker(root, clock=None, *, app_version: str = "") -> dict:
    """Create library.json on first start, or return the existing marker."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    existing = load_marker(root, required=False)
    if existing is not None:
        return existing
    now = _now_iso(clock)
    data = {
        "format": FORMAT_NAME,
        "schema_version": SCHEMA_VERSION,
        "created_at": now,
        "updated_at": now,
        "app_version": app_version,
    }
    tmp = marker_path(root).with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(marker_path(root))
    return data


def migrate(root, clock=None, *, app_version: str = "") -> dict:
    """Bring an older Library up to the current schema version."""
    root = Path(root)
    existing = load_marker(root, required=False)
    if existing is None:
        marker = ensure_marker(root, clock, app_version=app_version)
        return {"from": None, "to": SCHEMA_VERSION, "migrated": True, "marker": marker}
    if existing.get("schema_version") == SCHEMA_VERSION:
        return {"from": SCHEMA_VERSION, "to": SCHEMA_VERSION, "migrated": False, "marker": existing}
    # Future structural migrations go here, incrementally by schema_version.
    # v1.0 has no file-layout changes beyond creating the marker itself.
    previous = existing.get("schema_version")
    existing["schema_version"] = SCHEMA_VERSION
    existing["updated_at"] = _now_iso(clock)
    marker_path(root).write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"from": previous, "to": SCHEMA_VERSION, "migrated": True, "marker": existing}


def validate_library(root) -> dict:
    """Check the Library marker, required folders, JSON sidecars and raw files."""
    from .models import CaptureMeta
    from .spaces import parse_spaces

    root = Path(root)
    errors: list[str] = []
    if not root.is_dir():
        return {"ok": False, "errors": [f"Library folder does not exist: {root}"], "format": FORMAT_NAME}
    try:
        marker = load_marker(root)
    except LibraryFormatError as e:
        marker = None
        errors.append(str(e))
    for name in REQUIRED_DIRS:
        if not (root / name).is_dir():
            errors.append(f"missing directory: {name}/")
    spaces_count = 0
    spaces_file = root / "spaces.md"
    if not spaces_file.is_file():
        errors.append("missing spaces.md")
    else:
        try:
            spaces_count = len(parse_spaces(spaces_file.read_text(encoding="utf-8")))
        except Exception as e:
            errors.append(f"invalid spaces.md: {e}")

    captures_count = 0
    captures_dir = root / "captures"
    if captures_dir.is_dir():
        for capture_dir in sorted(p for p in captures_dir.iterdir() if p.is_dir()):
            meta_path = capture_dir / "meta.json"
            if not meta_path.is_file():
                errors.append(f"capture {capture_dir.name}: missing meta.json")
                continue
            try:
                meta = CaptureMeta.model_validate_json(meta_path.read_text(encoding="utf-8"))
            except Exception as e:
                errors.append(f"capture {capture_dir.name}: invalid meta.json: {e}")
                continue
            captures_count += 1
            files = {meta.raw_file, *(a.file for a in meta.attachments)}
            for filename in sorted(f for f in files if f):
                if not (capture_dir / filename).is_file():
                    errors.append(f"capture {capture_dir.name}: missing raw file {filename}")
    reviews_count = 0
    review_dir = root / "review"
    if review_dir.is_dir():
        for path in sorted(review_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("not an object")
                reviews_count += 1
            except Exception as e:
                errors.append(f"review/{path.name}: invalid JSON: {e}")
    events_count = 0
    events_file = root / "events.jsonl"
    if events_file.is_file():
        for n, line in enumerate(events_file.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                if not isinstance(event, dict) or "type" not in event or "time" not in event:
                    raise ValueError("event needs type and time")
                events_count += 1
            except Exception as e:
                errors.append(f"events.jsonl:{n}: {e}")
    for name in ("devices.json", "space-policies.json", "settings.json", "challenges.json",
                 "assistants.json", "templates.json", "cloud-settings.json", "graph-analyses.json"):
        path = root / name
        if path.is_file():
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except Exception as e:
                errors.append(f"{name}: invalid JSON: {e}")
    return {
        "ok": not errors,
        "format": FORMAT_NAME,
        "schema_version": (marker or {}).get("schema_version"),
        "errors": errors,
        "counts": {
            "spaces": spaces_count,
            "captures": captures_count,
            "reviews": reviews_count,
            "events": events_count,
        },
    }


def export_library_zip(root) -> bytes:
    """Return a zip of the Library, including the format marker."""
    root = Path(root)
    if not root.is_dir():
        raise LibraryFormatError(f"Library folder does not exist: {root}")
    ensure_marker(root)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(root.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if rel == "cloud-settings.json":
                # Never put the cloud API key into a downloadable/exported backup.
                try:
                    settings = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(settings, dict):
                        settings["api_key"] = ""
                    zf.writestr(rel, json.dumps(settings, ensure_ascii=False, indent=2) + "\n")
                except (OSError, ValueError):
                    pass
                continue
            zf.write(path, rel)
    return buf.getvalue()


def _safe_zip_member(name: str) -> str:
    if not name or name.startswith("/") or "\\" in name:
        raise LibraryFormatError(f"unsafe zip member: {name!r}")
    parts = Path(name).parts
    if any(part == ".." for part in parts):
        raise LibraryFormatError(f"unsafe zip member: {name!r}")
    return name


def restore_library_zip(zip_bytes: bytes, target, *, replace: bool = False,
                        max_bytes: int = 256 * 1024 * 1024) -> dict:
    """Restore a Library backup into a non-empty-safe target folder."""
    target = Path(target)
    if target.exists() and any(target.iterdir()):
        if not replace:
            raise LibraryFormatError(f"target folder is not empty: {target}; pass replace=True to replace it")
        if target.is_file():
            raise LibraryFormatError(f"target is a file: {target}")
        for child in sorted(target.iterdir()):
            if child.is_dir() and not child.is_symlink():
                import shutil
                shutil.rmtree(child)
            else:
                child.unlink()
    target.mkdir(parents=True, exist_ok=True)
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as e:
        raise LibraryFormatError(f"not a valid zip archive: {e}") from e
    with zf:
        infos = zf.infolist()
        names = [_safe_zip_member(info.filename) for info in infos]
        declared = sum(max(0, int(info.file_size or 0)) for info in infos)
        if declared > max_bytes:
            raise LibraryFormatError(f"restore is larger than the {max_bytes} byte limit")
        extracted = 0
        for info in infos:
            safe_name = _safe_zip_member(info.filename)
            if info.is_dir():
                (target / safe_name).mkdir(parents=True, exist_ok=True)
                continue
            dest = target / safe_name
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = zf.read(info.filename)
            extracted += len(data)
            if extracted > max_bytes:
                raise LibraryFormatError(f"restore is larger than the {max_bytes} byte limit")
            dest.write_bytes(data)
    # Zip archives may omit empty required directories.
    for name in (*REQUIRED_DIRS, "Spaces/unsure"):
        (target / name).mkdir(parents=True, exist_ok=True)
    migrate(target)
    report = validate_library(target)
    if not report.get("ok"):
        raise LibraryFormatError("restored Library failed validation: " + "; ".join(report.get("errors", [])))
    return {"restored_to": str(target), "files": len(names), "validation": report}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m companion.library_format", description="Companion Library format tools")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="validate a Library folder against the v1.0 contract")
    validate.add_argument("path")
    migrate_p = sub.add_parser("migrate", help="create or migrate the Library format marker")
    migrate_p.add_argument("path")
    export_p = sub.add_parser("export", help="create a zip backup of the Library")
    export_p.add_argument("path")
    export_p.add_argument("--out", required=True)
    restore_p = sub.add_parser("restore", help="restore a zip backup into a target folder")
    restore_p.add_argument("zip_path")
    restore_p.add_argument("target")
    restore_p.add_argument("--replace", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            report = validate_library(args.path)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0 if report.get("ok") else 1
        if args.command == "migrate":
            result = migrate(args.path)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        if args.command == "export":
            data = export_library_zip(args.path)
            Path(args.out).write_bytes(data)
            print(f"wrote {args.out} ({len(data)} bytes)")
            return 0
        if args.command == "restore":
            report = restore_library_zip(Path(args.zip_path).read_bytes(), args.target, replace=args.replace)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0
    except LibraryFormatError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
