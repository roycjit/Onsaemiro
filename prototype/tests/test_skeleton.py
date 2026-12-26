# SPDX-License-Identifier: Apache-2.0
"""Ticket 01: health, token refusal, listing Spaces, first-start layout, config."""

import datetime as dt

import pytest

from onsaemiro.config import Config, ConfigError
from onsaemiro.store import FileLibraryStore



def test_health_answers_without_a_token(h):
    r = h.anon.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["version"]
    assert body["model_loaded"] is True
    assert body["captures_waiting"] == 0


def test_health_reports_model_not_loaded(h):
    h.llm.loaded = False
    assert h.anon.get("/api/health").json()["model_loaded"] is False


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/spaces"),
        ("post", "/api/captures"),
        ("get", "/api/review"),
        ("post", "/api/review/actions"),
        ("post", "/api/captures/c1/wanted-sooner"),
        ("post", "/api/ask/preload"),
        ("post", "/api/ask"),
        ("post", "/api/ask/a1/helped"),
        ("post", "/api/speak"),
        ("get", "/api/report"),
    ],
)
def test_every_call_except_health_refuses_without_token(h, method, path):
    assert getattr(h.anon, method)(path).status_code == 401
    wrong = getattr(h.anon, method)(path, headers={"X-Onsaemiro-Token": "nope"})
    assert wrong.status_code == 401


def test_list_spaces_returns_spaces_file_plus_unsure(h):
    r = h.client.get("/api/spaces")
    assert r.status_code == 200
    spaces = r.json()["spaces"]
    assert [s["id"] for s in spaces] == ["kitchen-renovation", "health", "unsure"]
    kitchen = spaces[0]
    assert kitchen["name"] == "Kitchen Renovation"
    assert kitchen["kind"] == "Project"
    assert "plans, costs and trades" in kitchen["description"]
    assert "other rooms" in kitchen["description"]


def test_space_added_to_file_shows_without_restart(h):
    from .conftest import SPACES_MD

    h.write_spaces(SPACES_MD + "\n## Gärten & Balkon\n- kind: Resource\n- in: plants\n- out: furniture\n")
    ids = [s["id"] for s in h.client.get("/api/spaces").json()["spaces"]]
    assert "gaerten-balkon" in ids


def test_first_start_creates_the_library_layout(tmp_path):
    from onsaemiro.clock import FakeClock

    library = tmp_path / "new-library"
    store = FileLibraryStore(library, clock=FakeClock(dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)))
    store.ensure_layout()
    assert (library / "spaces.md").is_file()
    assert (library / "Spaces" / "unsure").is_dir()
    assert (library / "captures").is_dir()
    assert (library / "review").is_dir()
    assert (library / "events.jsonl").is_file()


def test_layout_gets_a_folder_per_space(fh):
    fh.client.get("/api/spaces")
    assert (fh.library_dir / "Spaces" / "kitchen-renovation").is_dir()
    assert (fh.library_dir / "Spaces" / "health").is_dir()


def test_events_append_and_read_back_by_range(h):
    t0 = dt.datetime(2026, 12, 10, 9, 0, tzinfo=dt.timezone.utc)
    h.store.append_event({"type": "preload", "time": t0.isoformat()})
    h.store.append_event({"type": "helped", "time": (t0 + dt.timedelta(days=2)).isoformat()})
    assert len(h.store.read_events()) == 2
    later = h.store.read_events(start=t0 + dt.timedelta(days=1))
    assert [e["type"] for e in later] == ["helped"]


def test_config_loads_from_yaml(tmp_path):
    path = tmp_path / "onsaemiro.yaml"
    path.write_text(
        "library_dir: C:/Library\n"
        "token: abc\n"
        "listen: [127.0.0.1, 192.168.1.20]\n"
        "ollama_url: http://127.0.0.1:11434\n"
        "model: qwen3.5:9b\n"
        "num_ctx: 16000\n"
        "whisper_model: small\n"
        "piper_voice_en: voices/en.onnx\n"
        "piper_voice_de: voices/de.onnx\n"
        "validation_start: 2026-12-07\n"
        "ask_idle_seconds: 30\n",
        encoding="utf-8",
    )
    c = Config.load(path)
    assert c.token == "abc"
    assert c.listen == ["127.0.0.1", "192.168.1.20"]
    assert c.validation_start == dt.date(2026, 12, 7)
    assert c.ask_idle_seconds == 30
    assert c.piper_voice_de == "voices/de.onnx"


def test_config_load_tightens_a_world_readable_file(tmp_path):
    import os
    import stat

    if os.name == "nt":
        pytest.skip("POSIX permissions only")
    path = tmp_path / "onsaemiro.yaml"
    path.write_text("library_dir: /tmp/lib\ntoken: abc\n", encoding="utf-8")
    os.chmod(path, 0o644)
    Config.load(path)
    assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0


@pytest.mark.parametrize("address", ["0.0.0.0", "::", "8.8.8.8"])
def test_config_refuses_addresses_outside_home_network_and_localhost(tmp_path, address):
    with pytest.raises(ConfigError):
        Config(library_dir=tmp_path, token="abc", listen=[address])


def test_config_needs_a_token(tmp_path):
    with pytest.raises(ConfigError):
        Config(library_dir=tmp_path, token="")


def test_config_defaults_to_the_ollama_api(tmp_path):
    c = Config(library_dir=tmp_path, token="abc")
    assert c.llm_api == "ollama"
    assert c.api_url == ""


def test_config_openai_api_needs_a_url(tmp_path):
    with pytest.raises(ConfigError):
        Config(library_dir=tmp_path, token="abc", llm_api="openai")
    c = Config(library_dir=tmp_path, token="abc", llm_api="openai", api_url="http://192.168.1.50:8000/v1")
    assert c.api_url == "http://192.168.1.50:8000/v1"


def test_config_refuses_an_unknown_llm_api(tmp_path):
    with pytest.raises(ConfigError):
        Config(library_dir=tmp_path, token="abc", llm_api="anthropic")


def test_example_config_loads_without_placeholder_token(tmp_path):
    from pathlib import Path

    example = Path(__file__).parent.parent / "onsaemiro.example.yaml"
    with pytest.raises(ConfigError, match="placeholder"):
        Config.load(example)
    path = tmp_path / "onsaemiro.yaml"
    path.write_text(example.read_text(encoding="utf-8").replace("token: change-me", "token: generated-secret"), encoding="utf-8")
    c = Config.load(path)
    assert c.model == "qwen3.5:9b"
    assert c.num_ctx == 16000
    assert c.retry_gaps_minutes == [1, 5, 15]
    assert "auto" in c.listen
    assert not str(c.library_dir).startswith("C:")
    assert c.validation_start is None
    assert c.timezone == ""


def test_config_expands_home_in_library_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    c = Config(library_dir="~/Documents/Onsaemiro Library", token="abc")
    assert c.library_dir == tmp_path / "Documents" / "Onsaemiro Library"


def test_config_refuses_example_placeholder_tokens(tmp_path):
    for token in ("change-me", "token", "replace-me"):
        with pytest.raises(ConfigError):
            Config(library_dir=tmp_path, token=token)
