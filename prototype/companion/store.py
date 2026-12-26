# SPDX-License-Identifier: Apache-2.0
"""The Library store: the only module that touches the Library folder.

`LibraryStore` holds the behaviour every version shares. `FileLibraryStore` keeps
the Library as plain files (the layout below is a contract, because the folder is
opened in Obsidian). `InMemoryLibraryStore` is the same interface in memory, for
tests.

Library folder layout::

    spaces.md                    the Spaces, edited by hand
    Spaces/<space-id>/           one folder per Space, plus Spaces/unsure/
        <Space name>.md          Obsidian index note: links to every Memory in the Space
        <date>-<words>.md        one Memory: front matter + text
        To-dos.md                the Space's To-do checklist
    captures/<capture-id>/       one record per Capture
        meta.json                id, kind, captured_at, received_at, status, ...
        raw.txt | raw.<ext>      the raw content, never modified
    review/<capture-id>.json     the review queue: proposals of one Capture
    Sources/<source-id>.md      external material kept read-only and cited
    events.jsonl                 append-only event log, one JSON line each
"""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import __version__
from .library_format import ensure_marker
from .models import CaptureMeta, Memory, Proposal, ReviewAction, Source, Todo
from .spaces import TEMPLATE, UNSURE, UNSURE_ID, Space, parse_spaces, slugify

TODO_FILE = "To-dos.md"
SPACE_INDEX_PREFIX = "space-"
# A Capture id is also a folder and file name: no separators, no "..".
CAPTURE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
SOURCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")


def _check_source_id(source_id: str) -> str:
    if not SOURCE_ID.match(source_id or "") or ".." in source_id:
        raise NotFound(f"no Source {source_id}")
    return source_id


def _check_raw_filename(filename: str) -> None:
    if not filename or "/" in filename or "\\" in filename or filename in (".", ".."):
        raise StoreError(f"invalid raw filename {filename!r}")


def space_index_name(space: Space) -> str:
    """The Obsidian index note filename inside a Space's folder."""
    safe = re.sub(r'[/\\:*?"<>|]', "-", space.name).strip() or space.id
    if safe.lower() == "to-dos":
        safe += " Space"
    return f"{safe}.md"


def _link_label(text: str, limit: int = 80) -> str:
    cleaned = re.sub(r"[\[\]|]", " ", " ".join(text.split()))
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"


class StoreError(Exception):
    """A request the store refuses: unknown id, or an action that does not apply."""


class NotFound(StoreError):
    pass


class Conflict(StoreError):
    """The action no longer applies, e.g. the proposal was already approved."""


@dataclass
class ReviewResult:
    capture_id: str
    proposals: list[Proposal]
    # (proposal after the action, outcome) with outcome one of
    # "approved", "move", "edit", "delete".
    outcomes: list[tuple[Proposal, str]] = field(default_factory=list)


def proposal_id(capture_id: str, n: int) -> str:
    return f"{capture_id}~{n}"


def memory_id_for(p: Proposal) -> str:
    cid, n = p.id.rsplit("~", 1)
    return f"m-{cid}-{n}"


class LibraryStore(ABC):
    def __init__(self):
        self._lock = threading.RLock()

    # --- primitives each version implements ----------------------------------
    @abstractmethod
    def _spaces_text(self) -> str: ...
    @abstractmethod
    def _write_spaces_text(self, text: str) -> None: ...
    @abstractmethod
    def _read_meta(self, capture_id: str) -> CaptureMeta | None: ...
    @abstractmethod
    def _write_meta(self, meta: CaptureMeta) -> None: ...
    @abstractmethod
    def _all_metas(self) -> list[CaptureMeta]: ...
    @abstractmethod
    def _write_file(self, meta: CaptureMeta, filename: str, content: bytes) -> None: ...
    @abstractmethod
    def _read_file(self, meta: CaptureMeta, filename: str) -> bytes: ...
    @abstractmethod
    def _write_raw(self, meta: CaptureMeta, raw: bytes) -> None: ...
    @abstractmethod
    def _read_raw(self, meta: CaptureMeta) -> bytes: ...
    @abstractmethod
    def _read_review(self, capture_id: str) -> dict | None: ...
    @abstractmethod
    def _write_review(self, capture_id: str, data: dict) -> None: ...
    @abstractmethod
    def _write_memory(self, memory: Memory) -> None: ...
    @abstractmethod
    def _append_todo(self, space_id: str, text: str) -> None: ...
    @abstractmethod
    def list_memories(self, space_id: str) -> list[Memory]:
        """A Space's Memories, read fresh each call so hand edits count."""
    @abstractmethod
    def list_todos(self, space_id: str) -> list[Todo]: ...
    def add_todo(self, space_id: str, text: str) -> None:
        self._append_todo(space_id, text)
        self.refresh_space_index(space_id)

    @abstractmethod
    def set_todo_done(self, space_id: str, index: int, done: bool) -> Todo:
        """Set the done state of one To-do, by its zero-based position in the Space's list."""

    @abstractmethod
    def _append_event_line(self, line: str) -> None: ...
    @abstractmethod
    def _event_lines(self) -> list[str]: ...

    def ensure_layout(self) -> None:
        """Create what a first start needs. Nothing to do in memory."""

    def _space_folders(self, spaces: list[Space]) -> None:
        """Make sure each Space has its folder. Nothing to do in memory."""

    # --- Obsidian index notes ---------------------------------------------------
    def refresh_space_index(self, space_id: str) -> None:
        """Write/refresh the Obsidian index note of one Space. Nothing to do in memory."""

    def refresh_indexes(self) -> None:
        for space in [*self.load_spaces(), UNSURE]:
            self.refresh_space_index(space.id)

    # --- Spaces --------------------------------------------------------------
    def load_spaces(self) -> list[Space]:
        spaces = parse_spaces(self._spaces_text())
        self._space_folders(spaces)
        return spaces

    def space_ids(self) -> list[str]:
        return [s.id for s in self.load_spaces()] + [UNSURE_ID]

    def ensure_space(self, space_id: str, name: str, kind: str, inside: str = "", outside: str = "") -> bool:
        """Add a Space to spaces.md if it does not exist yet. Returns True if created."""
        existing = {s.id for s in self.load_spaces()}
        if space_id in existing:
            return False
        if kind not in ("Project", "Area", "Resource"):
            kind = "Project"
        clean_name = " ".join(str(name or space_id).split()) or space_id
        clean_inside = " ".join(str(inside or "").split())
        clean_outside = " ".join(str(outside or "").split())
        block = f"## {clean_name}\n- kind: {kind}\n- in: {clean_inside or 'items for this Space'}\n- out: {clean_outside or 'other topics'}\n"
        current = self._spaces_text().rstrip()
        text = (current + "\n\n" + block) if current else ("# Spaces\n\n" + block)
        self._write_spaces_text(text)
        self.load_spaces()
        return True

    # --- Captures ------------------------------------------------------------
    def store_capture(self, meta: CaptureMeta, raw: bytes) -> str:
        """Store a raw Capture once. Returns "stored" or "duplicate"."""
        return self.store_capture_files(meta, {meta.raw_file: raw})

    def store_capture_files(self, meta: CaptureMeta, files: dict[str, bytes]) -> str:
        """Store one or more raw files of a Capture once. Returns "stored" or "duplicate"."""
        if not CAPTURE_ID.match(meta.id) or ".." in meta.id:
            raise StoreError(f"invalid capture id {meta.id!r}")
        if not files:
            raise StoreError("a Capture needs at least one raw file")
        with self._lock:
            if self._read_meta(meta.id) is not None:
                return "duplicate"
            for filename, content in files.items():
                _check_raw_filename(filename)
                self._write_file(meta, filename, content)
            self._write_meta(meta)
            return "stored"

    def get_capture(self, capture_id: str) -> CaptureMeta:
        if not CAPTURE_ID.match(capture_id or "") or ".." in capture_id:
            raise NotFound(f"no Capture {capture_id}")
        meta = self._read_meta(capture_id)
        if meta is None:
            raise NotFound(f"no Capture {capture_id}")
        return meta

    def read_raw(self, capture_id: str) -> bytes:
        meta = self.get_capture(capture_id)
        return self._read_raw(meta)

    def read_file(self, capture_id: str, filename: str) -> bytes:
        """Read one raw file of a Capture (validated against its raw_file/attachments)."""
        meta = self.get_capture(capture_id)
        _check_raw_filename(filename)
        allowed = {meta.raw_file, *(a.file for a in meta.attachments)}
        if filename not in allowed:
            raise NotFound(f"no raw file {filename} for Capture {capture_id}")
        return self._read_file(meta, filename)

    def save_cloud_analysis(self, capture_id: str, analysis: dict) -> CaptureMeta:
        return self._update_meta(capture_id, cloud_analysis=analysis)

    def proposals_for(self, capture_id: str) -> list[Proposal]:
        """All proposals in the review file for a Capture (any status)."""
        self.get_capture(capture_id)
        review = self._read_review(capture_id)
        return [Proposal.model_validate(p) for p in (review or {}).get("proposals", [])]

    def list_waiting(self) -> list[CaptureMeta]:
        return sorted((m for m in self._all_metas() if m.status == "waiting"), key=lambda m: m.captured_at)

    def count_waiting(self) -> int:
        return len(self.list_waiting())

    def _update_meta(self, capture_id: str, **changes) -> CaptureMeta:
        with self._lock:
            meta = self.get_capture(capture_id).model_copy(update=changes)
            self._write_meta(meta)
            return meta

    def mark_transcribed(self, capture_id: str, transcript: str, language: str | None) -> CaptureMeta:
        return self._update_meta(capture_id, transcript=transcript, language=language)

    def mark_processed(self, capture_id: str, processed_at: dt.datetime, language: str | None = None,
                       summary: str | None = None) -> CaptureMeta:
        meta = self.get_capture(capture_id)
        return self._update_meta(
            capture_id,
            status="processed",
            processed_at=processed_at,
            language=meta.language or language,
            summary=summary if summary is not None else meta.summary,
            failure_reason=None,
        )

    def list_captures(self) -> list[CaptureMeta]:
        """Every stored Capture, newest first (for global search)."""
        return sorted(self._all_metas(), key=lambda m: (m.captured_at, m.id), reverse=True)

    def record_failed_attempt(self, capture_id: str, reason: str, at: dt.datetime, final: bool) -> CaptureMeta:
        meta = self.get_capture(capture_id)
        return self._update_meta(
            capture_id,
            attempts=meta.attempts + 1,
            last_attempt_at=at,
            failure_reason=reason,
            status="failed" if final else "waiting",
        )

    # --- Review queue --------------------------------------------------------
    def add_proposals(self, capture_id: str, proposals: list[Proposal]) -> None:
        with self._lock:
            self._write_review(
                capture_id,
                {"capture_id": capture_id, "closed": False, "proposals": [p.model_dump(mode="json") for p in proposals]},
            )

    def _proposals(self, review: dict | None) -> list[Proposal]:
        return [Proposal.model_validate(p) for p in (review or {}).get("proposals", [])]

    def list_pending(self) -> list[tuple[CaptureMeta, list[Proposal]]]:
        """Processed or failed Captures not yet reviewed, with their pending proposals."""
        out = []
        for meta in self._all_metas():
            if meta.status == "waiting":
                continue
            review = self._read_review(meta.id)
            if review and review.get("closed"):
                continue
            if meta.status == "processed" and review is None:
                continue
            pending = [p for p in self._proposals(review) if p.status == "pending"]
            out.append((meta, pending))
        return sorted(out, key=lambda pair: pair[0].captured_at)

    def apply_review(self, action: ReviewAction) -> ReviewResult:
        with self._lock:
            if action.action == "approve_all":
                if not action.capture_id:
                    raise StoreError("approve_all needs a capture_id")
                capture_id = action.capture_id
                meta = self.get_capture(capture_id)
                if meta.status == "waiting":
                    raise StoreError(f"Capture {capture_id} has not been processed yet")
            else:
                if not action.proposal_id or "~" not in action.proposal_id:
                    raise NotFound(f"no proposal {action.proposal_id}")
                capture_id = action.proposal_id.rsplit("~", 1)[0]
                meta = self.get_capture(capture_id)

            review = self._read_review(capture_id) or {"capture_id": capture_id, "closed": False, "proposals": []}
            proposals = self._proposals(review)
            outcomes: list[tuple[Proposal, str]] = []

            if action.action == "approve_all":
                for i, p in enumerate(proposals):
                    if p.status == "pending":
                        proposals[i] = self._approve(p, meta)
                        outcomes.append((proposals[i], "approved"))
                review["closed"] = True
            else:
                idx = next((i for i, p in enumerate(proposals) if p.id == action.proposal_id), None)
                if idx is None:
                    raise NotFound(f"no proposal {action.proposal_id}")
                p = proposals[idx]
                if p.status != "pending":
                    raise Conflict(f"proposal {p.id} was already {p.status}")
                if action.action == "approve":
                    p = self._approve(p, meta)
                    outcomes.append((p, "approved"))
                elif action.action == "move":
                    if action.space not in self.space_ids():
                        raise StoreError(f"unknown Space {action.space!r}")
                    if action.space == p.space:
                        raise StoreError("the proposal is already in that Space")
                    p = p.model_copy(update={"space": action.space, "fixes": [*p.fixes, "move"]})
                    outcomes.append((p, "move"))
                elif action.action == "edit":
                    changes: dict = {}
                    if action.text is not None:
                        if not action.text.strip():
                            raise StoreError("text must not be empty; delete the proposal instead")
                        changes["text"] = action.text.strip()
                    if action.type is not None:
                        if action.type == "todo":
                            changes.update(kind="todo", type=None)
                        else:
                            changes.update(kind="memory", type=action.type)
                    if not changes:
                        raise StoreError("edit needs a new text or type")
                    changed = p.model_copy(update=changes)
                    if (changed.text, changed.kind, changed.type) == (p.text, p.kind, p.type):
                        raise StoreError("the edit changes nothing")
                    p = changed.model_copy(update={"fixes": [*p.fixes, "edit"]})
                    outcomes.append((p, "edit"))
                elif action.action == "delete":
                    p = p.model_copy(update={"status": "deleted", "fixes": [*p.fixes, "delete"]})
                    outcomes.append((p, "delete"))
                proposals[idx] = p
                if all(q.status != "pending" for q in proposals):
                    review["closed"] = True

            review["proposals"] = [q.model_dump(mode="json") for q in proposals]
            self._write_review(capture_id, review)
            return ReviewResult(capture_id, [q for q in proposals if q.status == "pending"], outcomes)

    def _approve(self, p: Proposal, meta: CaptureMeta) -> Proposal:
        if p.kind == "memory":
            self._write_memory(
                Memory(
                    id=memory_id_for(p),
                    type=p.type,
                    space=p.space,
                    people=p.people,
                    things=p.things,
                    importance=p.importance,
                    language=p.language,
                    created=meta.captured_at.date(),
                    source=meta.id,
                    text=p.text,
                )
            )
        else:
            self._append_todo(p.space, p.text)
        self.refresh_space_index(p.space)
        return p.model_copy(update={"status": "approved"})

    # --- Curation: find, create, edit, move and delete Memories --------------------
    def get_memory(self, memory_id: str) -> Memory:
        for space_id in self.space_ids():
            for memory in self.list_memories(space_id):
                if memory.id == memory_id:
                    return memory
        raise NotFound(f"no Memory {memory_id}")

    @abstractmethod
    def create_memory(self, memory: Memory) -> None: ...
    @abstractmethod
    def update_memory(self, memory_id: str, changes: dict) -> Memory: ...
    @abstractmethod
    def delete_memory(self, memory_id: str) -> Memory: ...

    # --- Sources ---------------------------------------------------------------
    @abstractmethod
    def save_source(self, source: Source) -> None: ...
    @abstractmethod
    def get_source(self, source_id: str) -> Source: ...
    @abstractmethod
    def list_sources(self) -> list[Source]: ...
    @abstractmethod
    def delete_source(self, source_id: str) -> Source: ...

    # --- Briefs (optional cached derived notes) ---------------------------------
    def save_brief(self, space_id: str, content: str) -> None:
        pass

    def read_brief(self, space_id: str) -> str | None:
        return None

    # --- Event log -----------------------------------------------------------
    def append_event(self, event: dict) -> None:
        if "type" not in event or "time" not in event:
            raise ValueError("an event needs a type and a time")
        with self._lock:
            self._append_event_line(json.dumps(event, ensure_ascii=False, default=str))

    def _parsed_events(self) -> list[dict]:
        return _parse_event_lines(self._event_lines())

    def read_events(self, start: dt.datetime | None = None, end: dt.datetime | None = None) -> list[dict]:
        out = []
        for event in self._parsed_events():
            try:
                when = dt.datetime.fromisoformat(event["time"])
            except (ValueError, KeyError, TypeError):
                continue
            if start is not None and when < start:
                continue
            if end is not None and when >= end:
                continue
            out.append(event)
        return out


def _parse_event_lines(lines: list[str]) -> list[dict]:
    out = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
            if not isinstance(event, dict) or "time" not in event:
                continue
            dt.datetime.fromisoformat(event["time"])
        except (ValueError, KeyError, TypeError):
            continue
        out.append(event)
    return out


# --- Memory files -------------------------------------------------------------


def render_memory(memory: Memory) -> str:
    front = {
        "id": memory.id,
        "type": memory.type,
        "space": memory.space,
        "links": memory.links,
        "people": memory.people,
        "things": memory.things,
        "importance": memory.importance,
        "language": memory.language,
        "created": memory.created,
        "source": memory.source,
    }
    fm = yaml.safe_dump(front, allow_unicode=True, sort_keys=False, default_flow_style=None)
    return f"---\n{fm}---\n\n{memory.text.strip()}\n"


def parse_memory(text: str, space_id: str, fallback_id: str, fallback_date: dt.date | None) -> Memory:
    front: dict = {}
    body = text
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            try:
                loaded = yaml.safe_load("\n".join(lines[1:end])) or {}
                if isinstance(loaded, dict):
                    front = loaded
                    body = "\n".join(lines[end + 1 :])
            except yaml.YAMLError:
                pass
    created = front.get("created")
    if isinstance(created, dt.datetime):
        created = created.date()
    elif isinstance(created, str):
        try:
            created = dt.date.fromisoformat(created)
        except ValueError:
            created = None
    importance = front.get("importance")

    def str_list(value) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(v) for v in value]
        return [str(value)]

    return Memory(
        id=str(front.get("id") or fallback_id),
        type=front.get("type"),
        space=space_id,  # the folder it is in: a Memory moved by hand moves Space
        links=str_list(front.get("links")),
        people=str_list(front.get("people")),
        things=str_list(front.get("things")),
        importance=importance if isinstance(importance, int) else None,
        language=front.get("language"),
        created=created if isinstance(created, dt.date) else fallback_date,
        source=front.get("source"),
        text=body.strip(),
    )


TODO_LINE = re.compile(r"^(\s*[-*]\s+\[)( |x|X)(\]\s+)(.*)$")


def parse_todos(text: str, space_id: str) -> list[Todo]:
    todos = []
    for line in text.splitlines():
        m = re.match(r"^\s*[-*]\s+\[( |x|X)\]\s+(.*)$", line)
        if m:
            todos.append(Todo(space=space_id, text=m.group(2).strip(), done=m.group(1) != " "))
    return todos


# --- File version ---------------------------------------------------------------


class FileLibraryStore(LibraryStore):
    def __init__(self, root: str | Path, clock=None):
        super().__init__()
        self.root = Path(root)
        self.clock = clock
        # Parsed caches keyed by file mtime/size, so repeated reads (worker,
        # health poll, Ask, search) do not re-parse the whole Library.
        self._meta_cache: dict[str, tuple[int, int, CaptureMeta]] = {}
        self._memory_cache: dict[str, tuple[int, int, Memory]] = {}
        self._events_cache: tuple[int, int, list[dict]] | None = None

    @property
    def spaces_file(self) -> Path:
        return self.root / "spaces.md"

    @property
    def events_file(self) -> Path:
        return self.root / "events.jsonl"

    def space_dir(self, space_id: str) -> Path:
        return self.root / "Spaces" / space_id

    def ensure_layout(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        ensure_marker(self.root, self.clock, app_version=__version__)
        if not self.spaces_file.exists():
            self.spaces_file.write_text(TEMPLATE, encoding="utf-8")
        for sub in ("captures", "review", "Sources", f"Spaces/{UNSURE_ID}"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)
        self.events_file.touch(exist_ok=True)
        self.load_spaces()
        self.refresh_indexes()

    def _space_folders(self, spaces: list[Space]) -> None:
        for s in [*spaces]:
            d = self.space_dir(s.id)
            if not d.exists():
                d.mkdir(parents=True, exist_ok=True)
        self.space_dir(UNSURE_ID).mkdir(parents=True, exist_ok=True)

    def _spaces_text(self) -> str:
        if not self.spaces_file.exists():
            return ""
        return self.spaces_file.read_text(encoding="utf-8")

    def _write_spaces_text(self, text: str) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.spaces_file, text)

    def _capture_dir(self, capture_id: str) -> Path:
        return self.root / "captures" / capture_id

    def _read_meta(self, capture_id: str) -> CaptureMeta | None:
        path = self._capture_dir(capture_id) / "meta.json"
        try:
            stat_result = path.stat()
        except FileNotFoundError:
            return None
        with self._lock:
            cached = self._meta_cache.get(capture_id)
        if cached and cached[0] == stat_result.st_mtime_ns and cached[1] == stat_result.st_size:
            return cached[2]
        # On Windows a read during the atomic replace in _write_meta fails for a moment.
        for attempt in range(5):
            try:
                text = path.read_text(encoding="utf-8")
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.02)
        meta = CaptureMeta.model_validate_json(text)
        with self._lock:
            self._meta_cache[capture_id] = (stat_result.st_mtime_ns, stat_result.st_size, meta)
        return meta

    def _write_meta(self, meta: CaptureMeta) -> None:
        d = self._capture_dir(meta.id)
        d.mkdir(parents=True, exist_ok=True)
        _atomic_write(d / "meta.json", meta.model_dump_json(indent=2))

    def _all_metas(self) -> list[CaptureMeta]:
        base = self.root / "captures"
        if not base.exists():
            return []
        metas = []
        for d in base.iterdir():
            meta = self._read_meta(d.name) if d.is_dir() else None
            if meta is not None:
                metas.append(meta)
        return metas

    def _write_file(self, meta: CaptureMeta, filename: str, content: bytes) -> None:
        d = self._capture_dir(meta.id)
        d.mkdir(parents=True, exist_ok=True)
        (d / filename).write_bytes(content)

    def _read_file(self, meta: CaptureMeta, filename: str) -> bytes:
        return (self._capture_dir(meta.id) / filename).read_bytes()

    def _write_raw(self, meta: CaptureMeta, raw: bytes) -> None:
        self._write_file(meta, meta.raw_file, raw)

    def _read_raw(self, meta: CaptureMeta) -> bytes:
        return self._read_file(meta, meta.raw_file)

    def _review_path(self, capture_id: str) -> Path:
        return self.root / "review" / f"{capture_id}.json"

    def _read_review(self, capture_id: str) -> dict | None:
        path = self._review_path(capture_id)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _write_review(self, capture_id: str, data: dict) -> None:
        path = self._review_path(capture_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2))

    def _write_memory(self, memory: Memory) -> None:
        d = self.space_dir(memory.space)
        d.mkdir(parents=True, exist_ok=True)
        words = slugify(" ".join(memory.text.split()[:6]))[:48].strip("-") or "memory"
        stem = f"{memory.created.isoformat() if memory.created else 'undated'}-{words}"
        path = d / f"{stem}.md"
        n = 2
        while path.exists():
            path = d / f"{stem}-{n}.md"
            n += 1
        path.write_text(render_memory(memory), encoding="utf-8")

    def _append_todo(self, space_id: str, text: str) -> None:
        d = self.space_dir(space_id)
        d.mkdir(parents=True, exist_ok=True)
        path = d / TODO_FILE
        if not path.exists():
            path.write_text("# To-dos\n\n", encoding="utf-8")
        existing = path.read_text(encoding="utf-8")
        sep = "" if existing.endswith("\n") else "\n"
        with path.open("a", encoding="utf-8") as f:
            f.write(f"{sep}- [ ] {' '.join(text.split())}\n")

    def _memory_entries(self, space_id: str) -> list[tuple[Path, Memory]]:
        d = self.space_dir(space_id)
        if not d.is_dir():
            return []
        entries: list[tuple[Path, Memory]] = []
        for path in sorted(d.glob("*.md")):
            if path.name == TODO_FILE:
                continue
            try:
                stat_result = path.stat()
            except FileNotFoundError:
                continue
            key = str(path)
            with self._lock:
                cached = self._memory_cache.get(key)
            if cached and cached[0] == stat_result.st_mtime_ns and cached[1] == stat_result.st_size:
                memory = cached[2]
            else:
                mtime = dt.date.fromtimestamp(stat_result.st_mtime)
                memory = parse_memory(path.read_text(encoding="utf-8"), space_id, path.stem, mtime)
                with self._lock:
                    self._memory_cache[key] = (stat_result.st_mtime_ns, stat_result.st_size, memory)
            # Skip derived notes: the Space index and the Brief.
            if path.name == "Brief.md" or memory.type in ("space", "brief") or memory.id.startswith(SPACE_INDEX_PREFIX):
                continue
            entries.append((path, memory))
        return entries

    def list_memories(self, space_id: str) -> list[Memory]:
        return [memory for _, memory in self._memory_entries(space_id)]

    def _space_for_id(self, space_id: str) -> Space | None:
        for space in [*parse_spaces(self._spaces_text()), UNSURE]:
            if space.id == space_id:
                return space
        return None

    def refresh_space_index(self, space_id: str) -> None:
        with self._lock:
            space = self._space_for_id(space_id)
            if space is None:
                return
            d = self.space_dir(space_id)
            d.mkdir(parents=True, exist_ok=True)
            entries = sorted(self._memory_entries(space_id),
                             key=lambda pair: (pair[1].created or dt.date.min, pair[1].id))
            lines = [
                "---",
                f"id: {SPACE_INDEX_PREFIX}{space.id}",
                "type: space",
                f"space: {space.id}",
                f"kind: {space.kind}",
                "---",
                "",
                f"# {space.name}",
                "",
            ]
            if space.kind:
                lines.append(f"**Kind:** {space.kind}  ")
            if space.inside:
                lines.append(f"**In:** {space.inside}  ")
            if space.outside:
                lines.append(f"**Out:** {space.outside}")
            lines += ["", "## Memories", ""]
            if entries:
                for path, memory in entries:
                    date = memory.created.isoformat() if memory.created else ""
                    label = _link_label(memory.text)
                    link = f"[[Spaces/{space.id}/{path.stem}|{label}]]"
                    bits = [b for b in (memory.type or "memory", date) if b]
                    lines.append(f"- {link} · {' · '.join(bits)}")
            else:
                lines.append("_No Memories yet._")
            todos = self.list_todos(space.id)
            if todos:
                lines += ["", "## To-dos", ""]
                for todo in todos:
                    mark = "x" if todo.done else " "
                    lines.append(f"- [{mark}] {todo.text}")
                lines += ["", f"[[Spaces/{space.id}/To-dos|Open the To-do checklist]]"]
            index_path = d / space_index_name(space)
            index_text = "\n".join(lines).rstrip() + "\n"
            if index_path.is_file():
                try:
                    if index_path.read_text(encoding="utf-8") == index_text:
                        return
                except OSError:
                    pass
            _atomic_write(index_path, index_text)

    def _find_memory_path(self, memory_id: str) -> tuple[Path, Memory]:
        for space_id in self.space_ids():
            for path, memory in self._memory_entries(space_id):
                if memory.id == memory_id:
                    return path, memory
        raise NotFound(f"no Memory {memory_id}")

    def create_memory(self, memory: Memory) -> None:
        with self._lock:
            self._write_memory(memory)

    def update_memory(self, memory_id: str, changes: dict) -> Memory:
        with self._lock:
            path, old = self._find_memory_path(memory_id)
            updated = old.model_copy(update=changes)
            if updated.space == old.space:
                _atomic_write(path, render_memory(updated))
            else:
                d = self.space_dir(updated.space)
                d.mkdir(parents=True, exist_ok=True)
                target = d / path.name
                n = 2
                while target.exists():
                    target = d / f"{path.stem}-{n}{path.suffix}"
                    n += 1
                _atomic_write(target, render_memory(updated))
                path.unlink()
            return updated

    def delete_memory(self, memory_id: str) -> Memory:
        with self._lock:
            path, old = self._find_memory_path(memory_id)
            path.unlink()
            return old

    def list_todos(self, space_id: str) -> list[Todo]:
        path = self.space_dir(space_id) / TODO_FILE
        if not path.exists():
            return []
        return parse_todos(path.read_text(encoding="utf-8"), space_id)

    def set_todo_done(self, space_id: str, index: int, done: bool) -> Todo:
        with self._lock:
            known = {space.id for space in [*parse_spaces(self._spaces_text()), UNSURE]}
            if space_id not in known:
                raise NotFound(f"no Space {space_id!r}")
            path = self.space_dir(space_id) / TODO_FILE
            if not path.is_file():
                raise NotFound(f"no To-dos in Space {space_id!r}")
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            seen = -1
            for i, raw in enumerate(lines):
                newline = "\r\n" if raw.endswith("\r\n") else ("\n" if raw.endswith("\n") else "")
                body = raw[:-len(newline)] if newline else raw
                m = TODO_LINE.match(body)
                if not m:
                    continue
                seen += 1
                if seen == index:
                    mark = "x" if done else " "
                    text = m.group(4).strip()
                    lines[i] = f"{m.group(1)}{mark}{m.group(3)}{text}{newline}"
                    _atomic_write(path, "".join(lines))
                    return Todo(space=space_id, text=text, done=done)
            raise NotFound(f"no To-do {index} in Space {space_id!r}")

    def _source_path(self, source_id: str) -> Path:
        _check_source_id(source_id)
        return self.root / "Sources" / f"{source_id}.md"

    def save_source(self, source: Source) -> None:
        with self._lock:
            d = self.root / "Sources"
            d.mkdir(parents=True, exist_ok=True)
            front = {
                "id": source.id,
                "type": "source",
                "kind": source.kind,
                "title": source.title,
                "url": source.url,
                "created": source.created.isoformat() if source.created else None,
                "tags": source.tags,
                "metadata": source.metadata,
            }
            fm = yaml.safe_dump(front, allow_unicode=True, sort_keys=False, default_flow_style=None)
            body = source.content.strip()
            _atomic_write(self._source_path(source.id), f"---\n{fm}---\n\n# {source.title}\n\n{body}\n")

    def _parse_source(self, path: Path) -> Source:
        text = path.read_text(encoding="utf-8")
        front: dict = {}
        body = text
        lines = text.splitlines()
        if lines and lines[0].strip() == "---":
            end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
            if end is not None:
                try:
                    loaded = yaml.safe_load("\n".join(lines[1:end])) or {}
                    if isinstance(loaded, dict):
                        front = loaded
                        body = "\n".join(lines[end + 1 :])
                except yaml.YAMLError:
                    pass
        body = body.strip()
        if body.startswith(f"# {front.get('title')}"):
            body = body[len(f"# {front.get('title')}"):].lstrip()
        created = front.get("created")
        if isinstance(created, str):
            try:
                created = dt.datetime.fromisoformat(created)
            except ValueError:
                created = None
        elif isinstance(created, dt.date) and not isinstance(created, dt.datetime):
            created = dt.datetime.combine(created, dt.time())
        return Source(
            id=str(front.get("id") or path.stem),
            title=str(front.get("title") or path.stem),
            kind=str(front.get("kind") or "note"),
            url=front.get("url"),
            created=created if isinstance(created, dt.datetime) else None,
            tags=[str(t) for t in (front.get("tags") or [])] if isinstance(front.get("tags"), list) else [],
            content=body,
            metadata=front.get("metadata") if isinstance(front.get("metadata"), dict) else {},
        )

    def list_sources(self) -> list[Source]:
        d = self.root / "Sources"
        if not d.is_dir():
            return []
        sources = []
        for path in sorted(d.glob("*.md")):
            try:
                sources.append(self._parse_source(path))
            except (OSError, ValueError):
                continue
        sources.sort(key=lambda s: (s.created or dt.datetime.min.replace(tzinfo=dt.timezone.utc), s.id), reverse=True)
        return sources

    def get_source(self, source_id: str) -> Source:
        path = self._source_path(source_id)
        if not path.is_file():
            raise NotFound(f"no Source {source_id}")
        return self._parse_source(path)

    def delete_source(self, source_id: str) -> Source:
        with self._lock:
            source = self.get_source(source_id)
            self._source_path(source_id).unlink()
            return source

    def save_brief(self, space_id: str, content: str) -> None:
        d = self.space_dir(space_id)
        d.mkdir(parents=True, exist_ok=True)
        _atomic_write(d / "Brief.md", content)

    def read_brief(self, space_id: str) -> str | None:
        path = self.space_dir(space_id) / "Brief.md"
        return path.read_text(encoding="utf-8") if path.is_file() else None

    def _append_event_line(self, line: str) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.events_file.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def _event_lines(self) -> list[str]:
        if not self.events_file.exists():
            return []
        return self.events_file.read_text(encoding="utf-8").splitlines()

    def _parsed_events(self) -> list[dict]:
        path = self.events_file
        try:
            stat_result = path.stat()
        except FileNotFoundError:
            return []
        with self._lock:
            cached = self._events_cache
        if cached and cached[0] == stat_result.st_mtime_ns and cached[1] == stat_result.st_size:
            return list(cached[2])
        events = _parse_event_lines(path.read_text(encoding="utf-8").splitlines())
        with self._lock:
            self._events_cache = (stat_result.st_mtime_ns, stat_result.st_size, events)
        return list(events)


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# --- In-memory version -------------------------------------------------------------


class InMemoryLibraryStore(LibraryStore):
    def __init__(self, spaces_text: str = ""):
        super().__init__()
        self.spaces_text = spaces_text
        self.metas: dict[str, CaptureMeta] = {}
        self.raws: dict[str, bytes] = {}
        self.raw_files: dict[str, dict[str, bytes]] = {}
        self.reviews: dict[str, dict] = {}
        self.memories: dict[str, list[Memory]] = {}
        self.todos: dict[str, list[Todo]] = {}
        self.sources: dict[str, Source] = {}
        self.briefs: dict[str, str] = {}
        self.event_lines: list[str] = []

    def _spaces_text(self) -> str:
        return self.spaces_text

    def _write_spaces_text(self, text: str) -> None:
        self.spaces_text = text

    def _read_meta(self, capture_id):
        return self.metas.get(capture_id)

    def _write_meta(self, meta):
        self.metas[meta.id] = meta

    def _all_metas(self):
        return list(self.metas.values())

    def _write_file(self, meta, filename, content):
        self.raw_files.setdefault(meta.id, {})[filename] = bytes(content)

    def _read_file(self, meta, filename):
        return self.raw_files[meta.id][filename]

    def _write_raw(self, meta, raw):
        self.raws[meta.id] = bytes(raw)
        self._write_file(meta, meta.raw_file, raw)

    def _read_raw(self, meta):
        if meta.id in self.raws:
            return self.raws[meta.id]
        return self.raw_files[meta.id][meta.raw_file]

    def _read_review(self, capture_id):
        review = self.reviews.get(capture_id)
        return json.loads(json.dumps(review)) if review is not None else None

    def _write_review(self, capture_id, data):
        self.reviews[capture_id] = json.loads(json.dumps(data))

    def _write_memory(self, memory):
        self.memories.setdefault(memory.space, []).append(memory)

    def create_memory(self, memory):
        self._write_memory(memory)

    def _memory_slot(self, memory_id: str):
        for space_id, memories in self.memories.items():
            for i, memory in enumerate(memories):
                if memory.id == memory_id:
                    return space_id, i, memory
        raise NotFound(f"no Memory {memory_id}")

    def update_memory(self, memory_id, changes):
        space_id, i, old = self._memory_slot(memory_id)
        updated = old.model_copy(update=changes)
        if updated.space == space_id:
            self.memories[space_id][i] = updated
        else:
            del self.memories[space_id][i]
            self.memories.setdefault(updated.space, []).append(updated)
        return updated

    def delete_memory(self, memory_id):
        space_id, i, old = self._memory_slot(memory_id)
        del self.memories[space_id][i]
        return old

    def save_source(self, source):
        _check_source_id(source.id)
        self.sources[source.id] = source.model_copy(deep=True)

    def get_source(self, source_id):
        _check_source_id(source_id)
        if source_id not in self.sources:
            raise NotFound(f"no Source {source_id}")
        return self.sources[source_id].model_copy(deep=True)

    def list_sources(self):
        return sorted((s.model_copy(deep=True) for s in self.sources.values()),
                      key=lambda s: (s.created or dt.datetime.min.replace(tzinfo=dt.timezone.utc), s.id), reverse=True)

    def delete_source(self, source_id):
        source = self.get_source(source_id)
        del self.sources[source_id]
        return source

    def save_brief(self, space_id, content):
        self.briefs[space_id] = content

    def read_brief(self, space_id):
        return self.briefs.get(space_id)

    def _append_todo(self, space_id, text):
        self.todos.setdefault(space_id, []).append(Todo(space=space_id, text=" ".join(text.split())))

    def list_memories(self, space_id):
        return list(self.memories.get(space_id, []))

    def list_todos(self, space_id):
        return list(self.todos.get(space_id, []))

    def set_todo_done(self, space_id, index, done):
        with self._lock:
            todos = self.todos.get(space_id, [])
            if index < 0 or index >= len(todos):
                raise NotFound(f"no To-do {index} in Space {space_id!r}")
            todo = todos[index].model_copy(update={"done": done})
            todos[index] = todo
            return todo

    def _append_event_line(self, line):
        self.event_lines.append(line)

    def _event_lines(self):
        return list(self.event_lines)
