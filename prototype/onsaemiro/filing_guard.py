# SPDX-License-Identifier: Apache-2.0
"""Narrow, deterministic/conditional guards for text filing (Stage A2).

Two residual Qwen3.5-9B failures are handled without changing the model:
1. mixed-language captures where an item was silently translated: detected by
   low content-word overlap with the Capture, repaired by a focused language
   repair call (only text/language of the affected item is taken from it);
2. two Memory items that repeat/refers to each other with a dangling pronoun:
   merged deterministically into one self-contained Memory.
"""

from __future__ import annotations

import logging
import re

from .models import FiledItem, Filing

log = logging.getLogger(__name__)

GERMAN_HINTS = {
    "ich", "und", "der", "die", "das", "nicht", "mit", "für", "ist", "muss", "soll",
    "wir", "haben", "wird", "ein", "eine", "einen", "dem", "den", "aber", "auch",
    "noch", "möchte", "kann", "am", "im", "zum", "zur", "beim", "außerdem", "dass",
    "wenn", "wie", "was", "wo", "mein", "meine", "meinen", "von", "auf", "zu", "bei",
    "nach", "über", "unter", "vor", "bleibt", "wurde", "hat", "habe", "sind", "war",
    "waren", "können", "müssen", "sollen", "will", "wollen", "möchten", "heiße",
    "heißt", "sollte", "sollten", "würde", "würden", "diese", "dieser", "dieses",
}
ENGLISH_HINTS = {
    "the", "and", "is", "are", "was", "were", "with", "for", "to", "of", "in", "on",
    "at", "by", "from", "this", "that", "it", "we", "i", "you", "he", "she", "they",
    "have", "has", "need", "should", "will", "would", "can", "please", "before",
    "after", "about", "not", "but", "also", "my", "your", "our", "their", "be",
    "been", "do", "does", "did", "make", "would", "could", "must", "tomorrow",
    "today", "next", "week", "day", "one", "two", "three",
}
FUNCTION_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "has", "had", "are",
    "was", "were", "will", "would", "can", "could", "should", "must", "not", "but",
    "you", "your", "our", "their", "its", "his", "her", "they", "them", "there",
    "then", "than", "when", "where", "what", "which", "who", "how", "why", "into",
    "over", "under", "after", "before", "about", "also", "just", "some", "any",
    "all", "more", "most", "very", "too", "only", "still", "already", "again",
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem",
    "einer", "eines", "ich", "du", "er", "sie", "es", "wir", "ihr", "mein", "meine",
    "meinen", "meinem", "meiner", "und", "oder", "aber", "nicht", "kein", "keine",
    "mit", "für", "von", "zu", "zur", "zum", "im", "am", "an", "auf", "in", "ist",
    "sind", "war", "waren", "wird", "werden", "hat", "haben", "hatte", "hatten",
    "muss", "müssen", "soll", "sollen", "kann", "können", "will", "wollen", "möchte",
    "möchten", "noch", "schon", "auch", "nur", "sehr", "mehr", "wieder", "hier",
    "dort", "dann", "wenn", "dass", "weil", "wie", "was", "wo", "wer", "diese",
    "dieser", "dieses", "diesen", "diesem",
}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-zäöüß]+", (text or "").lower())


def language_hits(text: str) -> tuple[int, int]:
    tokens = _tokens(text)
    de = sum(1 for t in tokens if t in GERMAN_HINTS or any(ch in t for ch in "äöüß"))
    en = sum(1 for t in tokens if t in ENGLISH_HINTS)
    return de, en


def is_mixed_language(text: str) -> bool:
    de, en = language_hits(text)
    return de >= 2 and en >= 2


def content_words(text: str) -> set[str]:
    return {t for t in _tokens(text) if len(t) > 2 and t not in FUNCTION_WORDS}


def _rough_overlap(a: set[str], b: set[str]) -> float:
    if not a:
        return 1.0
    return len(a & b) / len(a)


def _stem(word: str) -> str:
    return word[: max(4, len(word) - 2)]


def _invented_words(capture_text: str, item_text: str) -> list[str]:
    capture_words = content_words(capture_text)
    capture_stems = {_stem(word) for word in capture_words}
    return [word for word in content_words(item_text) if _stem(word) not in capture_stems]


def find_translated_items(capture_text: str, filing: Filing) -> list[int]:
    """Return 0-based indices of items whose text is not grounded in a
    mixed-language Capture (translated, or rewritten with new words)."""
    if not is_mixed_language(capture_text):
        return []
    capture_words = content_words(capture_text)
    if not capture_words:
        return []
    suspect: list[int] = []
    for index, item in enumerate(filing.items):
        item_words = content_words(item.text)
        if not item_words:
            continue
        overlap = _rough_overlap(item_words, capture_words)
        if overlap < 0.25 or _invented_words(capture_text, item.text):
            suspect.append(index)
    return suspect


_SOURCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def _closest_capture_sentence(capture_text: str, item_text: str) -> str | None:
    sentences = [part.strip() for part in _SOURCE_SPLIT.split(capture_text) if part.strip()]
    if not sentences:
        return None
    item_words = content_words(item_text)
    if not item_words:
        return None
    best = max(sentences, key=lambda sentence: len(item_words & content_words(sentence)))
    if len(item_words & content_words(best)) / len(item_words) < 0.5:
        return None
    return best


_ANAPHORA = re.compile(r"\b(das|es|dies|it|that)\b", re.IGNORECASE)


def _norm_list(values: list[str]) -> list[str]:
    out: list[str] = []
    for value in values:
        cleaned = " ".join(str(value).strip().split())
        if cleaned and cleaned.lower() not in {v.lower() for v in out}:
            out.append(cleaned)
    return out


def _merged_item(a: FiledItem, b: FiledItem) -> FiledItem:
    if a.type == "decision" or b.type == "decision":
        kind_type = "decision"
    elif a.type == "preference" or b.type == "preference":
        kind_type = "preference"
    elif a.type == "idea" or b.type == "idea":
        kind_type = "idea"
    else:
        kind_type = "fact"
    return FiledItem(
        kind="memory",
        type=kind_type,
        text=f"{a.text.rstrip()} {b.text.lstrip()}".strip(),
        space=a.space,
        people=_norm_list([*a.people, *b.people]),
        things=_norm_list([*a.things, *b.things]),
        importance=max(a.importance, b.importance),
        language=a.language or b.language,
    )


def is_anaphoric_pair(a: FiledItem, b: FiledItem) -> bool:
    if a.kind != "memory" or b.kind != "memory":
        return False
    if a.space != b.space or (a.language or "") != (b.language or ""):
        return False
    if not _ANAPHORA.search(b.text):
        return False
    a_norm = " ".join(a.text.lower().split())
    b_norm = " ".join(b.text.lower().split())
    if b_norm and b_norm in a_norm:
        return False
    a_tags = {t.lower() for t in [*a.things, *a.people] if t.strip()}
    b_tags = {t.lower() for t in [*b.things, *b.people] if t.strip()}
    shared_tags = a_tags & b_tags
    overlap = _rough_overlap(content_words(a.text), content_words(b.text))
    return bool(shared_tags) or overlap >= 0.45


def merge_anaphora(filing: Filing) -> Filing:
    """Merge adjacent Memory items where the second refers back to the first."""
    items = list(filing.items)
    # Drop exact duplicate items first (models occasionally repeat a decision).
    seen: set[tuple] = set()
    unique: list[FiledItem] = []
    for item in items:
        key = (item.kind, item.space, item.language, " ".join(item.text.lower().split()))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    items = unique
    changed = True
    while changed:
        changed = False
        for i in range(len(items) - 1):
            a, b = items[i], items[i + 1]
            if is_anaphoric_pair(a, b):
                items[i:i + 2] = [_merged_item(a, b)]
                changed = True
                break
    if len(items) == len(filing.items):
        return filing
    return Filing(language=filing.language, items=items, summary=filing.summary)


def language_repair_prompt(filing: Filing, suspect: list[int]) -> str:
    listed = "\n".join(
        f"{i + 1}. {filing.items[i].text!r} (language currently {filing.items[i].language!r})"
        for i in suspect
    )
    return f"""You repair ONLY language errors in a JSON filing of a mixed German/English Capture.
These items were translated into the wrong language in the current filing:
{listed}
For each listed item, restore the original wording in the language it was spoken in inside the Capture (German stays German; set its "language" to "de"; English stays English; set "en"). Do not translate any item. Do not change item count, splits, kinds, types, Spaces, people, things or importance. Return the complete corrected Filing JSON; keep all other items exactly unchanged."""


def language_repair_user(capture_text: str, filing: Filing) -> str:
    import json

    return (
        f"CAPTURE:\n{capture_text.strip()}\n\n"
        f"CURRENT FILING (JSON):\n{json.dumps(filing.model_dump(exclude_none=False), ensure_ascii=False)}\n\n"
        "Return the corrected complete Filing JSON."
    )


def apply_language_repair(filing: Filing, repaired_raw: dict, suspect: list[int], space_ids: list[str]) -> Filing:
    """Keep the original filing structure and take only corrected text/language
    for the suspect items from the repair output."""
    try:
        repaired = Filing.model_validate(repaired_raw)
        unknown = {item.space for item in repaired.items} - set(space_ids)
        if unknown or len(repaired.items) != len(filing.items):
            return filing
    except Exception:
        return filing
    items = list(filing.items)
    for index in suspect:
        if 0 <= index < len(items):
            new = repaired.items[index]
            items[index] = items[index].model_copy(update={
                "text": new.text.strip() or items[index].text,
                "language": new.language or items[index].language,
            })
    return Filing(language=filing.language, items=items, summary=filing.summary)


ACTION_VERBS = {
    "call", "book", "send", "buy", "prepare", "check", "reserve", "email", "pack", "pay",
    "order", "write", "make", "ask", "clean", "renew", "extend", "sort", "transfer",
    "schedule", "cancel", "confirm", "review", "fix", "update", "print", "request",
    "submit", "download", "upload", "fill", "file", "reply", "return", "pick", "drop",
    "ruf", "rufe", "rief", "anrufen", "schick", "schicke", "schicken", "senden", "sende",
    "buch", "buche", "buchen", "kauf", "kaufe", "kaufen", "pack", "packe", "packen",
    "bereite", "vorbereiten", "prüf", "prüfe", "prüfen", "zahl", "zahle", "zahlen",
    "bestell", "bestelle", "bestellen", "schreib", "schreibe", "schreiben", "mach",
    "mache", "machen", "frag", "frage", "fragen", "räum", "aufräumen", "verlänger",
    "verlängere", "verlängern", "sortier", "sortiere", "sortieren", "überweis",
    "überweise", "überweisen", "vereinbare", "stornier", "storniere", "stornieren",
    "bestätige", "bestätigen", "aktualisier", "aktualisiere", "aktualisieren",
    "druck", "drucke", "drucken", "reich", "reiche", "einreichen", "hol", "hole",
    "abholen", "bring", "bringe", "bringen", "leg", "lege", "legen", "stell", "stelle",
    "stellen", "füll", "fülle", "ausfüllen", "lösche", "löschen", "kündige", "kündigen",
    "bezahl", "bezahle", "bezahlen", "trag", "trage", "eintragen", "erinnere",
}
_COMPOUND_TODO = re.compile(r"\s+(?:and|und)\s+", re.IGNORECASE)


def _tag_matches(tag: str, text: str) -> bool:
    tag_words = content_words(tag)
    return bool(tag_words and tag_words <= content_words(text)) or (tag.lower() in text.lower())


def split_compound_todos(filing: Filing) -> Filing:
    """Split one To-do holding two clear action clauses joined by 'and'/'und'."""
    out: list[FiledItem] = []
    changed = False
    for item in filing.items:
        if item.kind != "todo":
            out.append(item)
            continue
        parts = [p.strip() for p in _COMPOUND_TODO.split(item.text) if p.strip()]
        if len(parts) < 2 or not all(any(t in ACTION_VERBS for t in _tokens(part)) for part in parts):
            out.append(item)
            continue
        changed = True
        for part in parts:
            out.append(item.model_copy(update={
                "text": part[:1].upper() + part[1:] if part else part,
                "people": [p for p in item.people if _tag_matches(p, part)],
                "things": [t for t in item.things if _tag_matches(t, part)],
            }))
    if not changed:
        return filing
    return Filing(language=filing.language, items=out, summary=filing.summary)


_REMEMBER_ACTION = re.compile(
    r"^(?P<lead>(?:I\s+(?:need to|have to|should)\s+remember(?:\s+that)?|remember(?:\s+that)?|note(?:\s+that)?|"
    r"ich\s+(?:muss|sollte)\s+mir\s+merken,?\s+dass|merke(?:\s+dir)?,?\s+dass)\s+)"
    r"(?P<fact>.+?)\s*,?\s+(?:and|und)\s+"
    r"(?P<action>(?:i\s+(?:should|need to|must|have to)|ich\s+(?:sollte|muss|habe))\s+.+)$",
    re.IGNORECASE | re.DOTALL,
)
_ACTION_LEAD = re.compile(
    r"^(?:i\s+(?:should|need to|must|have to)|ich\s+(?:sollte|muss|habe))\s+",
    re.IGNORECASE,
)


def _sentence(text: str) -> str:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return cleaned
    cleaned = cleaned[0].upper() + cleaned[1:]
    if cleaned[-1] not in ".!?":
        cleaned += "."
    return cleaned


def _matching_tags(tags: list[str], text: str) -> list[str]:
    matched = [tag for tag in tags if _tag_matches(tag, text)]
    return matched or list(tags)


def split_memory_actions(filing: Filing) -> Filing:
    """Split a Memory that says 'remember that <fact>, and I should <action>'
    into a fact Memory and a concrete To-do."""
    out: list[FiledItem] = []
    changed = False
    for item in filing.items:
        if item.kind != "memory":
            out.append(item)
            continue
        match = _REMEMBER_ACTION.match(item.text)
        if not match:
            out.append(item)
            continue
        fact_text = _sentence(match.group("fact"))
        action_text = _sentence(_ACTION_LEAD.sub("", match.group("action")))
        if not fact_text or not action_text:
            out.append(item)
            continue
        changed = True
        out.append(item.model_copy(update={
            "text": fact_text,
            "things": _matching_tags(item.things, fact_text),
            "people": _matching_tags(item.people, fact_text),
        }))
        out.append(item.model_copy(update={
            "kind": "todo",
            "type": None,
            "text": action_text,
            "things": _matching_tags(item.things, action_text),
            "people": _matching_tags(item.people, action_text),
        }))
    if not changed:
        return filing
    return Filing(language=filing.language, items=out, summary=filing.summary)


_PREFERENCE_CUE = re.compile(
    r"\b(?:i|ich)\s+(?:like|love|prefer|want|enjoy|hate|dislike|would like|'d like|mag|möchte|bevorzuge|will)\b",
    re.IGNORECASE,
)
_DECLARATIVE_STATE = re.compile(
    r"\b(?:is|are|was|were|has|have|had|closes|opens|starts|ends|changes|costs|takes|means|works)\b",
    re.IGNORECASE,
)


def normalize_memory_types(filing: Filing) -> Filing:
    """A declarative statement about how something is ('X is closed on
    Sundays') is a fact, not a preference, unless it expresses my liking."""
    changed = False
    items: list[FiledItem] = []
    for item in filing.items:
        if (
            item.kind == "memory"
            and item.type == "preference"
            and not _PREFERENCE_CUE.search(item.text)
            and _DECLARATIVE_STATE.search(item.text)
        ):
            item = item.model_copy(update={"type": "fact"})
            changed = True
        items.append(item)
    if not changed:
        return filing
    return Filing(language=filing.language, items=items, summary=filing.summary)


_TODO_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_ACTION_START = re.compile(
    r"^(?:i\s+(?:will|'ll|need to|should|must|have to)|ich\s+(?:werde|muss|sollte|habe)|"
    r"remember to|remind me to|please)\b",
    re.IGNORECASE,
)


def _is_action_sentence(sentence: str) -> bool:
    text = sentence.strip()
    if not text:
        return False
    if _ACTION_START.search(text):
        return True
    words = _tokens(text)
    return bool(words and words[0] in ACTION_VERBS)


def split_todo_background(filing: Filing) -> Filing:
    """A To-do that starts with a background fact sentence ('Meeting with
    Anna: ... She wants ... I will prepare slides.') becomes a Memory for the
    background and a To-do for the action."""
    out: list[FiledItem] = []
    changed = False
    for item in filing.items:
        if item.kind != "todo":
            out.append(item)
            continue
        sentences = [part.strip() for part in _TODO_SENTENCE_SPLIT.split(item.text) if part.strip()]
        if len(sentences) < 2:
            out.append(item)
            continue
        first_action = next((i for i, sentence in enumerate(sentences) if _is_action_sentence(sentence)), None)
        if first_action is None or first_action == 0:
            out.append(item)
            continue
        background = " ".join(sentences[:first_action])
        action = " ".join(sentences[first_action:])
        changed = True
        out.append(item.model_copy(update={
            "kind": "memory",
            "type": "fact",
            "text": background,
            "things": _matching_tags(item.things, background),
            "people": _matching_tags(item.people, background),
        }))
        out.append(item.model_copy(update={
            "kind": "todo",
            "type": None,
            "text": action,
            "things": _matching_tags(item.things, action),
            "people": _matching_tags(item.people, action),
        }))
    if not changed:
        return filing
    return Filing(language=filing.language, items=out, summary=filing.summary)


def normalize_top_language(filing: Filing) -> Filing:
    """Top-level language is the language of the first item (the Capture's
    main language); the model sometimes picks a later item's language instead."""
    if not filing.items:
        return filing
    main = (filing.items[0].language or filing.language or "").strip().lower()
    if not main or main == filing.language:
        return filing
    return filing.model_copy(update={"language": main})


def guard_filing(llm, filing: Filing, capture_text: str, space_ids: list[str], lock=None) -> Filing:
    """Apply the narrow text-filing guards. Any repair failure keeps the
    original (merged) filing rather than losing a Capture."""
    from .models import filing_schema

    filing = merge_anaphora(filing)
    suspect = find_translated_items(capture_text, filing)
    if suspect:
        prompt = language_repair_prompt(filing, suspect)
        user = language_repair_user(capture_text, filing)
        try:
            if lock is not None:
                with lock:
                    raw = llm.file(prompt, user, filing_schema(space_ids))
            else:
                raw = llm.file(prompt, user, filing_schema(space_ids))
            filing = apply_language_repair(filing, raw, suspect, space_ids)
        except Exception as e:  # repair must never lose the Capture
            log.warning("filing language repair failed: %s", e)
        repaired_items = list(filing.items)
        for index in suspect:
            if 0 <= index < len(repaired_items) and _invented_words(capture_text, repaired_items[index].text):
                source = _closest_capture_sentence(capture_text, repaired_items[index].text)
                if source:
                    repaired_items[index] = repaired_items[index].model_copy(update={"text": source})
        filing = Filing(language=filing.language, items=repaired_items, summary=filing.summary)
    filing = merge_anaphora(filing)
    filing = split_memory_actions(filing)
    filing = split_todo_background(filing)
    filing = normalize_memory_types(filing)
    filing = split_compound_todos(filing)
    return normalize_top_language(filing)
