# SPDX-License-Identifier: Apache-2.0
"""Sources: external material kept separate from Memories, stored as Markdown."""

from __future__ import annotations

import html
import re
import uuid
from html.parser import HTMLParser

import httpx

from . import net_safety
from .models import Source
from .store import LibraryStore


class SourceError(ValueError):
    pass


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip += 1
        if tag == "title":
            self.in_title = True
        if tag in ("p", "div", "li", "h1", "h2", "h3", "br", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title and not self.title.strip():
            self.title = data.strip()
        if not self.skip:
            self.parts.append(data)

    def text(self) -> str:
        raw = html.unescape("".join(self.parts))
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def extract_html(body: str) -> tuple[str, str]:
    parser = _TextExtractor()
    try:
        parser.feed(body)
    except Exception:
        pass
    text = parser.text().strip()
    if not text:
        text = " ".join(re.sub(r"<[^>]+>", " ", body).split())
    return parser.title.strip(), text


def fetch_url(url: str, timeout: float = 20.0) -> tuple[str, str]:
    if not re.match(r"^https?://", url or "", re.I):
        raise SourceError("url must start with http:// or https://")
    try:
        response = net_safety.fetch_public_get(
            url, timeout=timeout, headers={"User-Agent": "Onsaemiro/0.1 local reader"}
        )
        response.raise_for_status()
    except net_safety.UnsafeUrlError as e:
        raise SourceError(f"refusing to fetch {url}: {e}") from e
    except httpx.HTTPError as e:
        raise SourceError(f"could not fetch {url}: {e}") from e
    content_type = response.headers.get("content-type", "")
    text = response.text
    if "html" in content_type or "<html" in text[:500].lower():
        return extract_html(text)
    return "", text.strip()


def source_dict(source: Source, include_content: bool = False) -> dict:
    data = {
        "id": source.id,
        "title": source.title,
        "kind": source.kind,
        "url": source.url,
        "created": source.created.isoformat() if source.created else None,
        "tags": source.tags,
        "metadata": source.metadata,
        "chars": len(source.content),
    }
    if include_content:
        data["content"] = source.content
    return data


def list_sources(store: LibraryStore) -> dict:
    return {"sources": [source_dict(s) for s in store.list_sources()]}


def get_source(store: LibraryStore, source_id: str) -> dict:
    return {"source": source_dict(store.get_source(source_id), include_content=True)}


def create_source(store: LibraryStore, clock, data: dict) -> dict:
    if not isinstance(data, dict):
        raise SourceError("body must be a JSON object")
    kind = str(data.get("kind") or "note").strip().lower() or "note"
    if kind not in ("web", "pdf", "video", "meeting", "note", "file", "book"):
        raise SourceError("kind must be web, pdf, video, meeting, note, file or book")
    url = str(data.get("url") or "").strip() or None
    if url and not re.match(r"^https?://", url, re.I):
        raise SourceError("url must start with http:// or https://")
    title = str(data.get("title") or "").strip()
    text = str(data.get("text") or data.get("content") or "").strip()
    if not text and url:
        fetched_title, fetched_text = fetch_url(url)
        store.append_event({"type": "outbound_fetch", "time": clock.now().isoformat(), "url": url})
        title = title or fetched_title
        text = fetched_text
    if not text:
        raise SourceError("a Source needs text or a URL that returns readable text")
    if not title:
        title = (url or text.splitlines()[0])[:120]
    tags = data.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    now = clock.now()
    source = Source(
        id=f"src-{uuid.uuid4().hex[:10]}",
        title=title[:200],
        kind=kind,
        url=url,
        created=now,
        tags=[str(t) for t in tags],
        content=text,
        metadata=data.get("metadata") if isinstance(data.get("metadata"), dict) else {},
    )
    store.save_source(source)
    store.append_event({"type": "source_added", "time": now.isoformat(), "source_id": source.id, "kind": kind})
    return {"source": source_dict(source, include_content=True)}


def delete_source(store: LibraryStore, clock, source_id: str) -> dict:
    source = store.delete_source(source_id)
    store.append_event({"type": "source_deleted", "time": clock.now().isoformat(), "source_id": source.id})
    return {"ok": True}
