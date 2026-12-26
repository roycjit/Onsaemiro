# SPDX-License-Identifier: Apache-2.0
"""Staged filing: stage 1 splits a Capture into atomic segments; stage 2
classifies and routes those segments into a Filing."""

from __future__ import annotations

import json

from pydantic import ValidationError

from .models import Filing, Segment, Segments
from .spaces import Space


class FilingError(Exception):
    pass


SEGMENT_SYSTEM = """You split one Capture from my personal notes into atomic, self-contained items.

Split the Capture:
- Default to ONE item for a whole plan, story or event, even a long voice note. Keep all steps, stops, dates, reasons and qualifiers together, in order. Do not make one item per sentence, clause, date, place or fact.
- Split ONLY when parts belong to different topics, when a concrete To-do is separate from a Memory, or when a plan mentions separate things that clearly belong to different areas. A trip with several stops stays in ONE item; a course, training, work or leave mentioned on a trip may be its own item when it belongs elsewhere.
- If a Capture states a fact, plan or decision AND a concrete action, make a Memory item and a to-do item even on the same topic; keep the fact out of the action. "I need to remember that ..." introduces a fact item, not a To-do.
- Keep my meaning and exact words; do not translate, rewrite or paraphrase. Replace pronouns so items stand alone. Keep every detail: places, durations, quantities, dates and hedges ("maybe", "or", "undecided"). Every stop and stay must appear in the item text; include follow-on details after an arrival or other event.
- Resolve every relative date using the Capture date, with day, month and year (with Capture date 5 March 2026, "the 9th" becomes 9 March 2026 and a later "the 2nd" becomes 2 April 2026). Never leave an ordinal date unresolved. Keep the sequence clear ("then"); do not invent a date the Capture does not support.
- If a sentence refers back to the previous one with words like "it", "that", "das" or "es", merge it into one self-contained item. Keep a reason or side remark with its main item.
- To-dos must be concrete: a real next action with a clear object. Fold vague intentions like "I need to check" or "I need to see" into one planning item or a Memory (idea).
- Leave out greetings, filler words, test recordings ("testing, one two three"), vague comments with no fact or action, and anything not worth keeping. If nothing is worth keeping, return an empty segments list.
- I often mix German and English in one Capture. Keep each item in the exact language it was said in, set that item's language to "de" or "en". Never translate an item into the main language, even when the Capture starts in English and one item switches to German (or the other way round). A concrete action verb ("book", "buchen", "call", "anrufen", "send", "prepare", "check") makes an action a To-do even with "I want..." or "Ich möchte...".

Examples:
1. "We decided to keep the local model. I need to update the filing prompt." gives: "We decided to keep the local model." (en); "Update the filing prompt." (en).
2. "Okay, so, um, we decided to keep the prototype simple." gives: "Keep the prototype simple." (en; drop filler words).
3. "Hallo? Äh, ich teste nur kurz das Mikrofon. Tschüss." gives: no segments.
4. "Ich bin heute müde. Buy milk tomorrow." gives: "Ich bin heute müde." (de); "Buy milk tomorrow." (en).
5. "I booked the night train to the coast. Ich muss noch den Adapter einpacken." gives: "I booked the night train to the coast." (en); "Ich muss den Adapter einpacken." (de; never translate the German item).
6. Captured on 12 May: "I'm going to the lake on the 3rd for three days of workshops, then back on the 9th to the city for a week (maybe sightseeing or rest, undecided). I need to send the receipts to my accountant." gives: "Trip: go on 3 June 2026 for three days of workshops, then return on 9 June 2026 and stay one week in the city (sightseeing or rest, undecided)." (en); "Send the receipts to my accountant." (en). (one item for the whole multi-stop trip with resolved dates and every stop kept).

Return each segment with its text and its language (ISO 639-1, "de" or "en")."""


CLASSIFY_SYSTEM = """You classify and file the segments from one Capture into my Spaces.

Each segment becomes either:
- a Memory: one thing that is true, that I prefer, that was decided, or that I thought of.
- a To-do: one concrete next action I need to do.

Decide the kind:
- If it says what is true, what I like or prefer, what we chose or decided, or an idea or possibility, it is a Memory - even if it mentions future plans.
- If it asks for a concrete action I must perform (call, book, send, buy, prepare, check and so on), it is a To-do.
- "We decided..." / "Ich habe beschlossen..." is a Memory (decision). "I need to..." / "Remind me to..." / "I should..." is a To-do. If a Capture has a decision and a separate action, make one Memory and one To-do.
- Never use kind "todo" for a decision, preference or idea just because it is not done yet. A wish to do an activity ("I want to take a course", "I'd like to visit...", "maybe I should...") is a Memory (preference or idea); only a concrete next action I must perform ("book", "buy", "call", "send", "prepare", "check") is a To-do.

Choose the type for a Memory:
- fact: something that is true or happened, including a booking, deadline, past feedback, or something I learned ("I learned that...", "Ich habe gelernt, dass..."). "I booked..." is always a Memory of type fact, never a To-do or a decision.
- preference: what I like, want or prefer.
- decision: a choice, plan or agreement ("we decided", "ich habe beschlossen", "we will").
- idea: a suggestion, possibility or thought not yet decided ("what if", "Idea:", "maybe").

Keep each segment's exact words and its language; do not translate, rewrite or paraphrase. List the people and the things each item mentions. Rate importance 1 (minor) to 3 (major). Set the top-level language to the ISO 639-1 code of the Capture's main language (the language of the first segment when the Capture mixes languages).

File each item into exactly one Space:
- Choose the Space whose "in" description clearly matches the item and whose "out" description does not. Choose by the description, not only the name.
- Use "unsure" when no Space clearly fits. Never force a bad fit.
- If one Capture mentions two different topics, file each item by its own description.
- Follow the "in" and "out" descriptions over any assumption from a Space's name. A side topic mentioned inside a larger plan (a course, a receipt to send, a health note) goes in the Space whose description covers it, not automatically with the larger plan.
- Do not invent a Space id that is not in the list below.

Examples:
1. "We decided to keep the local model." gives: Memory (decision, unsure).
2. "Ich schlafe besser, wenn ich abends nicht mehr trainiere." gives: Memory (fact, unsure).
3. "Idea: try rock climbing in the Alps next summer." gives: Memory (idea, unsure).
4. "I want to take a short course on facilitation in October." gives: Memory (preference) in the Space whose description covers courses or learning.
5. "Ich habe gelernt, dass ein Prompt mit Beispielen besser funktioniert." gives: Memory (fact) in the Space whose description covers this topic, otherwise "unsure".
6. "Ich möchte einen Kurs zu Storytelling buchen." gives: To-do (a concrete action verb like "buchen" makes it a To-do even with "möchte").
7. "Send the receipts to my accountant." gives: To-do in the Space whose description matches accounting or admin, or "unsure" if none does.

Today is {today}.

My Spaces:
{spaces}
- id: unsure | Unsure | for items that fit no Space above"""


def segment(llm, text: str, schema: dict, addendum: str = "") -> list[Segment]:
    """Stage 1: ask the model to split the Capture into atomic segments."""
    system = SEGMENT_SYSTEM
    if addendum:
        system += "\n" + addendum
    raw = llm.file(system, text.strip(), schema)
    try:
        return Segments.model_validate(raw).segments
    except ValidationError as e:
        raise FilingError(f"segmentation output does not match the schema: {e.errors()[0]['msg']}") from e


def classify_route(llm, segments: list[Segment], spaces: list[Space], schema: dict, today: str,
                   addendum: str = "") -> Filing:
    """Stage 2: classify and route the segmented items into a Filing."""
    from .worker import format_spaces

    system = CLASSIFY_SYSTEM.format(today=today, spaces=format_spaces(spaces))
    if addendum:
        system += "\n" + addendum
    listed = json.dumps([s.model_dump() for s in segments], ensure_ascii=False, indent=2)
    user = f"Segments from this Capture:\n\n{listed}"
    raw = llm.file(system, user, schema)
    try:
        return Filing.model_validate(raw)
    except ValidationError as e:
        raise FilingError(f"filing output does not match the schema: {e.errors()[0]['msg']}") from e
