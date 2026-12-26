# SPDX-License-Identifier: Apache-2.0
"""Test harness: drives the API in-process with fake adapters, a temporary Library
folder and a controllable clock."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from onsaemiro.adapters.fakes import FakeLanguageModel, FakeSpeechToText, FakeTextToSpeech
from onsaemiro.app import create_app
from onsaemiro.clock import FakeClock
from onsaemiro.config import Config
from onsaemiro.store import FileLibraryStore, InMemoryLibraryStore

TOKEN = "test-token"
TZ = ZoneInfo("Europe/Berlin")

SPACES_MD = """# Spaces

## Kitchen Renovation
- kind: Project
- in: plans, costs and trades for the kitchen
- out: other rooms

## Health
- kind: Area
- in: sleep, training, doctor visits
- out: family members' health
"""


def pytest_addoption(parser):
    parser.addoption("--slow", action="store_true", help="run the slow tests against the real models")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--slow"):
        return
    skip = pytest.mark.skip(reason="slow: run with --slow on the laptop")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)


class Harness:
    def __init__(self, tmp_path: Path, store_kind: str = "file"):
        self.library_dir = tmp_path / "library"
        self.clock = FakeClock(dt.datetime(2026, 12, 10, 9, 0, tzinfo=TZ))
        self.llm = FakeLanguageModel()
        self.stt = FakeSpeechToText()
        self.tts = FakeTextToSpeech()
        self.config = Config(
            library_dir=self.library_dir,
            token=TOKEN,
            timezone="Europe/Berlin",
            validation_start=dt.date(2026, 12, 7),
        )
        if store_kind == "file":
            self.library_dir.mkdir(parents=True)
            (self.library_dir / "spaces.md").write_text(SPACES_MD, encoding="utf-8")
            self.store = FileLibraryStore(self.library_dir, clock=self.clock)
        else:
            self.store = InMemoryLibraryStore(spaces_text=SPACES_MD)
        self.store_kind = store_kind
        self.app = create_app(
            self.config,
            store=self.store,
            llm=self.llm,
            stt=self.stt,
            tts=self.tts,
            clock=self.clock,
            background=False,
        )
        self.client = TestClient(self.app, headers={"X-Onsaemiro-Token": TOKEN})
        self.anon = TestClient(self.app)

    @property
    def services(self):
        return self.app.state.services

    @property
    def worker(self):
        return self.services.worker

    def write_spaces(self, text: str) -> None:
        if self.store_kind == "file":
            (self.library_dir / "spaces.md").write_text(text, encoding="utf-8")
        else:
            self.store.spaces_text = text

    def events(self, type_: str | None = None) -> list[dict]:
        events = self.store.read_events()
        return [e for e in events if type_ is None or e["type"] == type_]

    # --- helpers that use only the public API ---------------------------------
    def hand_off_text(self, capture_id="c1", text="Buy tiles for the kitchen", captured_at="2026-12-10T08:30:00+01:00"):
        return self.client.post(
            "/api/captures",
            data={"capture_id": capture_id, "kind": "text", "captured_at": captured_at, "text": text},
        )

    def hand_off_voice(self, capture_id="v1", audio=b"\x00\x01fake-m4a", captured_at="2026-12-10T08:30:00+01:00"):
        return self.client.post(
            "/api/captures",
            data={"capture_id": capture_id, "kind": "voice", "captured_at": captured_at},
            files={"audio": ("recording.m4a", audio, "audio/mp4")},
        )

    def hand_off_photo(self, capture_id="p1", image=b"\xff\xd8\xff\xe0fake-jpeg", note=None,
                       captured_at="2026-12-10T08:30:00+01:00", filename="photo.jpg"):
        data = {"capture_id": capture_id, "kind": "photo", "captured_at": captured_at}
        if note is not None:
            data["text"] = note
        return self.client.post(
            "/api/captures",
            data=data,
            files={"image": (filename, image, "image/jpeg")},
        )


@pytest.fixture(params=["file", "memory"])
def h(tmp_path, request) -> Harness:
    """Harness for each Library store: the file version and the in-memory version."""
    return Harness(tmp_path, request.param)


@pytest.fixture
def fh(tmp_path) -> Harness:
    """Harness with the file Library store only, for tests that look at the folder."""
    return Harness(tmp_path, "file")
