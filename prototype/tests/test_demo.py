# SPDX-License-Identifier: Apache-2.0
from onsaemiro import library_format
from onsaemiro.demo import main, seed_demo
from onsaemiro.store import FileLibraryStore

def test_demo_seeds_spaces_memories_and_todos(h):
    summary = seed_demo(h.store, h.clock)
    assert summary == {"spaces": 3, "memories": 4, "todos": 2}
    assert {s.id for s in h.store.load_spaces()} >= {
        "kitchen-renovation", "health", "learning"}
    texts = {m.text for m in h.store.list_memories("kitchen-renovation")}
    assert "Kitchen tiles will be white, matte." in texts
    assert "The plumber is Jonas." in texts
    assert [t.text for t in h.store.list_todos("health")] == ["Book the dentist"]

def test_demo_library_is_valid(fh):
    seed_demo(fh.store, fh.clock)
    report = library_format.validate_library(fh.library_dir)
    assert report["ok"] is True

def test_demo_memories_have_stable_ids_and_dates(fh):
    seed_demo(fh.store, fh.clock)
    by_id = {m.id: m for s in fh.store.load_spaces() for m in fh.store.list_memories(s.id)}
    assert set(by_id) >= {"m-demo-tiles", "m-demo-plumber", "m-demo-sleep", "m-demo-book"}
    assert all(m.created == fh.clock.now().date() for m in by_id.values())

def test_demo_does_not_duplicate_spaces(h):
    seed_demo(h.store, h.clock)
    seed_demo(h.store, h.clock)  # ensure_space is idempotent
    assert len(h.store.load_spaces()) == 3

def test_demo_cli_seeds_an_empty_dir(tmp_path):
    code = main([str(tmp_path / "lib")])
    assert code == 0
    assert (tmp_path / "lib" / "library.json").is_file()

def test_demo_cli_refuses_non_empty(tmp_path):
    target = tmp_path / "lib"
    assert main([str(target)]) == 0
    assert main([str(target)]) == 2  # already populated, no --force
    assert main([str(target), "--force"]) == 0  # explicit override

def test_demo_cli_creates_only_demo_spaces(tmp_path):
    assert main([str(tmp_path / "lib")]) == 0
    store = FileLibraryStore(tmp_path / "lib")
    assert {s.id for s in store.load_spaces()} == {
        "kitchen-renovation", "health", "learning"}
    assert not (tmp_path / "lib" / "Spaces" / "example-project").exists()

def test_demo_cli_keeps_existing_spaces(tmp_path):
    target = tmp_path / "lib"
    target.mkdir()
    (target / "spaces.md").write_text(
        "# Spaces\n\n## Garden\n- kind: Area\n- in: plants\n- out: work\n",
        encoding="utf-8",
    )
    assert main([str(target)]) == 0
    store = FileLibraryStore(target)
    assert {s.id for s in store.load_spaces()} == {
        "garden", "kitchen-renovation", "health", "learning"}
