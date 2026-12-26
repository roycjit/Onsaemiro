# SPDX-License-Identifier: Apache-2.0
"""Library format v1.0: marker, migration, validation, export/restore."""

from __future__ import annotations

import json
import zipfile

import pytest

from onsaemiro import library_format
from onsaemiro.store import FileLibraryStore


def test_library_marker_created_on_first_start_and_api_reports_v1(fh):
    marker = json.loads((fh.library_dir / "library.json").read_text())
    assert marker["format"] == "onsaemiro-library"
    assert marker["schema_version"] == "1.0"
    assert marker["created_at"] and marker["app_version"]
    r = fh.client.get("/api/library/format")
    assert r.status_code == 200
    data = r.json()
    assert data["marker"]["schema_version"] == "1.0"
    assert data["validation"]["ok"] is True
    assert data["validation"]["schema_version"] == "1.0"


def test_migrate_adds_marker_to_existing_library_and_validate_reports_errors(tmp_path):
    root = tmp_path / "old-library"
    root.mkdir()
    (root / "spaces.md").write_text("# Spaces\n\n## Work\n- kind: Project\n- in: work\n- out: home\n")
    for name in ("Spaces", "captures", "review", "Sources"):
        (root / name).mkdir()
    assert not (root / "library.json").exists()
    result = library_format.migrate(root)
    assert result["from"] is None and result["to"] == "1.0" and result["migrated"] is True
    report = library_format.validate_library(root)
    assert report["ok"] is True and report["counts"]["spaces"] == 1
    # Corrupt a capture and ensure validation catches a missing raw file.
    bad = root / "captures" / "c1"
    bad.mkdir()
    (bad / "meta.json").write_text(json.dumps({
        "id": "c1", "kind": "text", "captured_at": "2026-12-10T08:30:00+01:00",
        "received_at": "2026-12-10T08:30:00+01:00", "raw_file": "raw.txt",
    }))
    report = library_format.validate_library(root)
    assert report["ok"] is False
    assert any("missing raw file raw.txt" in e for e in report["errors"])


def test_library_export_includes_marker_and_restores_safely(fh, tmp_path):
    fh.llm.filing_results = [
        {"segments": [{"text": "Order tiles", "language": "en"}]},
        {"language": "en", "items": [{"kind": "todo", "type": None, "text": "Order tiles",
                                      "space": "kitchen-renovation", "people": [], "things": [],
                                      "importance": 2}]},
    ]
    fh.hand_off_text("c1", "Order tiles")
    fh.worker.run_once()
    r = fh.client.get("/api/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    backup = tmp_path / "backup.zip"
    backup.write_bytes(r.content)
    with zipfile.ZipFile(backup) as zf:
        names = set(zf.namelist())
        assert "library.json" in names and "captures/c1/meta.json" in names and "review/c1.json" in names
        assert zf.read("library.json") == (fh.library_dir / "library.json").read_bytes()

    target = tmp_path / "restored"
    report = library_format.restore_library_zip(backup.read_bytes(), target)
    assert report["restored_to"] == str(target)
    assert report["validation"]["ok"] is True
    assert (target / "captures" / "c1" / "raw.txt").read_text() == "Order tiles"
    assert library_format.validate_library(target)["schema_version"] == "1.0"
    # Non-empty target is refused unless replace=True.
    with pytest.raises(library_format.LibraryFormatError, match="not empty"):
        library_format.restore_library_zip(backup.read_bytes(), target)
    report = library_format.restore_library_zip(backup.read_bytes(), target, replace=True)
    assert report["validation"]["ok"] is True


def test_restore_rejects_zip_path_traversal(tmp_path):
    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../escape.txt", "bad")
    target = tmp_path / "restore"
    with pytest.raises(library_format.LibraryFormatError, match="unsafe zip member"):
        library_format.restore_library_zip(buf.getvalue(), target)
    assert not (tmp_path / "escape.txt").exists()


def test_restore_rejects_a_zip_bomb_before_extracting(tmp_path):
    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("spaces.md", "x" * 100)
    target = tmp_path / "restore"
    with pytest.raises(library_format.LibraryFormatError, match="larger"):
        library_format.restore_library_zip(buf.getvalue(), target, max_bytes=50)
    assert not (target / "spaces.md").exists()


def test_library_format_cli_validate_export_restore(tmp_path, capsys):
    root = tmp_path / "lib"
    FileLibraryStore(root).ensure_layout()
    assert library_format.main(["validate", str(root)]) == 0
    assert '"schema_version": "1.0"' in capsys.readouterr().out
    backup = tmp_path / "lib.zip"
    assert library_format.main(["export", str(root), "--out", str(backup)]) == 0
    target = tmp_path / "copy"
    assert library_format.main(["restore", str(backup), str(target)]) == 0
    assert library_format.validate_library(target)["ok"] is True


def test_validate_refuses_newer_major_schema(tmp_path):
    root = tmp_path / "lib"
    root.mkdir()
    (root / "library.json").write_text(json.dumps({
        "format": "onsaemiro-library", "schema_version": "2.0",
    }))
    with pytest.raises(library_format.LibraryFormatError, match="newer"):
        library_format.load_marker(root)
