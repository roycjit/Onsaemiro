# SPDX-License-Identifier: Apache-2.0
"""Local-first Deep Research: public web sources → cited facts/decisions for review.

Only the question, search terms and public page URLs leave the Mac. No Library
Memories are sent; the local model does the synthesis and accepted items are
written into the Library only after explicit acceptance.
"""

from __future__ import annotations

import re
import uuid
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import net_safety, sources as sources_mod
from .models import MEMORY_TYPES, Memory, Source
from .spaces import UNSURE
from .store import LibraryStore


class ResearchError(ValueError):
    pass


class ResearchItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = "memory"
    type: str | None = None
    text: str = Field(min_length=1)
    space: str = "unsure"
    source_indexes: list[int] = Field(default_factory=list)


class ResearchReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = ""
    items: list[ResearchItem] = Field(default_factory=list)


def _schema(space_ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "kind": {"type": "string", "enum": ["memory", "todo"]},
                        "type": {"type": ["string", "null"], "enum": [*MEMORY_TYPES, None]},
                        "space": {"type": "string", "enum": list(space_ids)},
                        "source_indexes": {"type": "array", "items": {"type": "integer"}},
                    },
                    "required": ["text", "kind", "type", "space", "source_indexes"],
                },
            },
        },
        "required": ["summary", "items"],
    }


class _SearchParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results: list[dict] = []
        self._current: dict | None = None
        self._capture: str | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "a" and "result__a" in classes:
            self._current = {"title": "", "url": attrs.get("href") or "", "snippet": ""}
            self._capture = "title"
        elif self._current is not None and "result__snippet" in classes:
            self._capture = "snippet"

    def handle_endtag(self, tag):
        if tag == "a" and self._capture == "title" and self._current is not None:
            self.results.append(self._current)
            self._current = None
            self._capture = None
        elif self._capture == "snippet":
            self._capture = None

    def handle_data(self, data):
        if self._current is not None and self._capture:
            self._current[self._capture] += data


def _clean_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg")
        if target:
            return unquote(target[0])
    return href


def search_web(query: str, limit: int = 4, get=None) -> list[dict]:
    getter = get or (lambda url, params=None: net_safety.fetch_public_get(
        url, params=params, timeout=20, headers={"User-Agent": "Onsaemiro/0.1 local research"}))
    try:
        response = getter("https://html.duckduckgo.com/html/", {"q": query})
        response.raise_for_status()
    except net_safety.UnsafeUrlError as e:
        raise ResearchError(f"web search blocked: {e}") from e
    except httpx.HTTPError as e:
        raise ResearchError(f"web search failed: {e}") from e
    parser = _SearchParser()
    parser.feed(response.text)
    out = []
    for row in parser.results:
        url = _clean_url(row.get("url") or "")
        if not re.match(r"^https?://", url):
            continue
        if any(url == seen["url"] for seen in out):
            continue
        out.append({"title": " ".join(row.get("title", "").split()), "url": url,
                    "snippet": " ".join(row.get("snippet", "").split())})
        if len(out) >= limit:
            break
    return out


def fetch_page(url: str, max_chars: int = 5000, get=None) -> dict:
    getter = get or (lambda target: net_safety.fetch_public_get(
        target, timeout=20, headers={"User-Agent": "Onsaemiro/0.1 local research"}))
    try:
        net_safety.validate_public_url(url)
        response = getter(url)
        response.raise_for_status()
    except net_safety.UnsafeUrlError as e:
        raise ResearchError(f"refusing to read {url}: {e}") from e
    except httpx.HTTPError as e:
        raise ResearchError(f"could not read {url}: {e}") from e
    content_type = response.headers.get("content-type", "")
    text_body = response.text
    if "html" in content_type or "<html" in text_body[:500].lower():
        title, text = sources_mod.extract_html(text_body)
    else:
        title, text = "", text_body.strip()
    return {"url": url, "title": title or url, "text": text[:max_chars]}


def _prompt(question: str, sources: list[dict], spaces) -> tuple[str, str]:
    system = """You research one question for my private Library using ONLY the public web sources below.

Rules:
- Use only facts stated in the sources. Do not invent. If the sources do not settle something, leave it out or state the uncertainty.
- Return a one-paragraph summary and a small list of items.
- Each item is a Memory (type fact, preference, decision or idea) or a To-do (concrete action), written in plain, self-contained words.
- Cite the supporting source numbers in source_indexes (1-based). Every item must cite at least one source.
- File each item into one Space using its description; use "unsure" if none fits.
- Prefer a few high-value facts/decisions over many fragments. Do not copy whole paragraphs.

My Spaces:
{spaces}
- id: unsure | Unsure | for anything that fits no Space above
"""
    blocks = []
    for index, source in enumerate(sources, 1):
        blocks.append(f"[{index}] {source['title']}\nURL: {source['url']}\n{source['text']}")
    user = f"Question: {question}\n\nPublic web sources:\n\n" + "\n\n---\n\n".join(blocks)
    from .worker import format_spaces
    return system.format(spaces=format_spaces(spaces)), user


def run_research(store: LibraryStore, clock, llm, question: str, *, max_sources: int = 4,
                 search_fn=None, fetch_fn=None, lock=None) -> dict:
    q = " ".join(str(question or "").split())
    if len(q) < 3:
        raise ResearchError("ask a longer research question")
    limit = max(1, min(int(max_sources), 8))
    search_fn = search_fn or search_web
    fetch_fn = fetch_fn or fetch_page
    results = search_fn(q, limit=limit)
    if not results:
        raise ResearchError("no public web results found for that question")
    fetched: list[dict] = []
    for result in results:
        try:
            page = fetch_fn(result["url"])
        except Exception:
            continue
        text = (page.get("text") or "").strip()
        if not text:
            continue
        fetched.append({
            "title": page.get("title") or result.get("title") or result["url"],
            "url": result["url"],
            "text": text,
        })
        if len(fetched) >= limit:
            break
    if not fetched:
        raise ResearchError("I could not read any public web result for that question")
    store.append_event({
        "type": "outbound_research", "time": clock.now().isoformat(), "question": q,
        "urls": [s["url"] for s in fetched],
    })
    spaces = [*store.load_spaces(), UNSURE]
    space_ids = [s.id for s in spaces]
    system, user = _prompt(q, fetched, spaces)
    try:
        if lock is not None and hasattr(lock, "ask"):
            with lock.ask():
                raw = llm.file(system, user, _schema(space_ids))
        else:
            raw = llm.file(system, user, _schema(space_ids))
        report = ResearchReport.model_validate(raw)
    except (ValidationError, Exception) as e:
        raise ResearchError(f"the model could not produce a research report: {e}") from e
    items = []
    for item in report.items:
        if item.kind not in ("memory", "todo"):
            continue
        if item.kind == "todo":
            item_type = None
        else:
            item_type = item.type if item.type in MEMORY_TYPES else "fact"
        if item.space not in space_ids:
            item.space = "unsure"
        items.append({
            "kind": item.kind, "type": item_type, "text": " ".join(item.text.split()),
            "space": item.space,
            "source_indexes": sorted({i for i in item.source_indexes if 1 <= i <= len(fetched)}),
        })
    return {
        "id": uuid.uuid4().hex[:12],
        "question": q,
        "summary": " ".join(report.summary.split()),
        "items": items,
        "sources": [{"index": i, "title": s["title"], "url": s["url"]} for i, s in enumerate(fetched, 1)],
        "created": clock.now().isoformat(),
        "local_only": True,
    }


def accept_research(store: LibraryStore, clock, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ResearchError("body must be a JSON object")
    question = " ".join(str(data.get("question") or "").split()) or "Research"
    summary = str(data.get("summary") or "").strip()
    raw_sources = data.get("sources") or []
    raw_items = data.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise ResearchError("select at least one item to accept")
    space_ids = set(store.space_ids())
    now = clock.now()
    source_id = f"src-research-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4]}"
    source_lines = [f"# Research: {question}", "", summary, "", "## Sources", ""]
    for index, src in enumerate(raw_sources, 1):
        if isinstance(src, dict):
            source_lines.append(f"{index}. [{src.get('title') or src.get('url')}]({src.get('url', '')})")
    source = Source(
        id=source_id, title=f"Research: {question}"[:200], kind="note", url=None, created=now,
        tags=["research"], content="\n".join(source_lines).strip(),
        metadata={"question": question, "sources": raw_sources},
    )
    store.save_source(source)
    accepted = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        text = " ".join(str(raw.get("text") or "").split())
        if not text:
            continue
        space = str(raw.get("space") or "unsure")
        if space not in space_ids:
            space = "unsure"
        kind = str(raw.get("kind") or "memory")
        if kind == "todo":
            store.add_todo(space, text)
            accepted.append({"kind": "todo", "type": None, "text": text, "space": space})
        else:
            item_type = raw.get("type") if raw.get("type") in MEMORY_TYPES else "fact"
            links = [f"[[Sources/{source_id}|Research: {question}]]"]
            memory = Memory(
                id=f"m-research-{uuid.uuid4().hex[:10]}", type=item_type, space=space, text=text,
                links=links, created=now.date(), source=source_id, language=None,
            )
            store.create_memory(memory)
            store.refresh_space_index(space)
            accepted.append({"kind": "memory", "type": item_type, "text": text, "space": space, "id": memory.id})
    store.append_event({
        "type": "research_accepted", "time": now.isoformat(), "source_id": source_id,
        "items": len(accepted), "question": question,
    })
    return {"source_id": source_id, "accepted": accepted}
