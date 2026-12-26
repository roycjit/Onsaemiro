# Prompt: generate more synthetic golden cases with a bigger model

Use this with a stronger model (for example DeepSeek V4.1, Claude Opus or
Qwen Max through OpenRouter) to expand the synthetic golden suite. Run
**one suite per call** so the output stays valid JSON and is easy to audit.

After generating:

1. Save the returned JSON.
2. Split the arrays into the golden files (`filing_text.jsonl`,
   `ask_grounded.jsonl`, `ask_scenarios.json`, `filing_photo.jsonl`); one case
   per line for JSONL files.
3. Update `manifest.json` counts and bump `version`.
4. Validate:
   `cd prototype && .venv/bin/python -m evals validate --golden evals/golden`
5. Run `tests/test_evals.py`. Never put generated cases into distillation
   training data — the golden set is evaluation-only and must stay disjoint
   from any training data.

---

## Copy-paste prompt

```text
You are a senior evaluation-data author for Onsaemiro, a private personal
memory assistant. Your job is to write NEW synthetic golden evaluation cases
for one suite at a time.

CONFIG (fill these three lines before sending):
- TASK: {{filing_text | ask_grounded | filing_photo}}
- COUNT: {{e.g. 30}}
- ID_PREFIX: {{e.g. ft2 | ask2 | fp2}}
- SEED_FOCUS: {{optional theme, e.g. more mixed German/English and Space boundaries}}

FIXED STARTER SPACES (ids are slugs of the names; "unsure" is built in):
- id: projects | Projects | Project | in: project ideas, decisions, bugs and next steps | out: personal admin and other topics
- id: client-work | Client work | Project | in: client requests, meetings, deliverables and deadlines | out: internal admin
- id: travel | Travel | Project | in: plans, bookings, places to see and packing for a trip | out: trip expenses
- id: admin | Admin | Area | in: deadlines, documents, insurance and official paperwork | out: other money topics
- id: learning | Learning | Area | in: courses, feedback, ideas and skills to practice | out: day-to-day project tasks
- id: tools | Tools | Resource | in: software, models, prompts and tools to explore | out: my own projects
- id: unsure | Unsure | for items that fit no Space above

ABSOLUTE RULES
- Everything must be synthetic and invented: people, bookings, dates, amounts,
  project facts, memories. No real personal data, no real companies or clients.
- Write a mix of English, German and mixed German/English cases. Keep each
  item in the language it was said in; never translate items.
- Make cases discriminative and hard enough to separate models: include
  space boundaries, unsure cases, filler-only captures, multiple items in one
  capture, mixed-language captures, unanswerable Ask questions, wrong-language
  drift, pronoun/history follow-ups, exact-wording "what should I say" asks,
  and multi-Memory synthesis. Avoid near-duplicates of existing cases.
- Labels must be unambiguous and human-reviewed. Use type_accept/space_accept
  arrays when more than one label is genuinely acceptable. Do not require
  exact paraphrase wording: aliases should be lowercase alternatives that any
  correct answer/item would contain, including German and English variants.
  Never build labels that only test keyword echoing; a good case needs
  semantic correctness, grounding and usefulness.
- For an "answerable": false Ask case, allowed_cite must be [] and
  must_cite_any must be []; must_include_any must contain clear refusal phrases
  (e.g. "not covered", "keine Informationen") and must_not_include_any must
  block invented specifics.
- Every answerable Ask case MUST have non-empty must_cite_any, and every id in
  must_cite_any MUST appear in allowed_cite. Every allowed_cite id MUST exist in
  that case's scenario memories. Scenario memory ids must be unique.
- Every group in the *_any fields is a non-empty array of lowercase alias
  strings; outer array means AND, inner array means OR. Keep each alias short
  and word-boundary friendly (avoid punctuation at the start/end).
- Use captured_at like "2026-12-16 09:30" and created dates like "2026-11-02".
- provenance is always "synthetic". ids are ID_PREFIX-001, ID_PREFIX-002, ...,
  unique across the whole suite.
- Do NOT explain, do NOT use markdown fences. Return ONLY one valid JSON object.

SCHEMAS

1) If TASK=filing_text, return:
{"filing_text": [
  {
    "id": "ft2-001",
    "provenance": "synthetic",
    "kind": "text",                         // "text" or "voice"
    "captured_at": "2026-12-16 09:30",
    "text": "the synthetic capture transcript",
    "language": "en",                       // en or de, main language of capture
    "slices": ["en", "multi-item", "todo"],
    "expected_items": [
      {
        "kind": "memory",                   // "memory" or "todo"
        "type_accept": ["decision"],        // required for memory: subset of fact/preference/decision/idea
        "space_accept": ["projects"],
        "language": "en",
        "importance_accept": [2, 3],        // optional
        "people_any": [["anna"]],           // optional
        "things_any": [["demo", "prototype"]], // optional
        "must_include_any": [               // AND of OR-groups; each item must hit every group
          ["local model", "local ai"],
          ["onsaemiro"]
        ]
      }
    ]
  }
]}
For a todo expected item omit type_accept (or set it to null). For a genuine
filler-only capture use "expected_items": []. Include at least one slice per
case; good slices: "en", "de", "mixed-language", "multi-item", "multi-space",
"space-boundary", "unsure", "filler-only", "people-things", "decision", "todo",
"fact", "preference", "idea".

2) If TASK=ask_grounded, return:
{"ask_scenarios": {
   "scenario-key": {
     "id": "scenario-key",
     "space": {
       "id": "learning",
       "name": "Learning",
       "kind": "Area",
       "inside": "courses, feedback, ideas and skills to practice",
       "outside": "day-to-day project tasks"
     },
     "memories": [
       {
         "id": "m-key-1",
         "type": "fact",                  // fact/preference/decision/idea
         "text": "one synthetic memory sentence",
         "created": "2026-11-02",
         "importance": 3,                 // 1..3
         "people": ["Mia"],               // optional
         "things": ["labels"],            // optional
         "language": "en",
         "links": []                      // optional
       }
     ]
   }
 },
 "ask_grounded": [
   {
     "id": "ask2-001",
     "provenance": "synthetic",
     "scenario": "scenario-key",
     "question": "the user's question",
     "history": [                        // optional earlier turns for language-switch/context cases
       {"question": "earlier question", "answer": "earlier answer"}
     ],
     "slices": ["en", "reply-wording", "scenario-key"],
     "expect": {
       "answerable": true,
       "language": "en",                 // en or de: language of this question
       "must_cite_any": [["m-key-1", "m-key-2"]], // OR-group of acceptable cited ids; [] if unanswerable
       "allowed_cite": ["m-key-1", "m-key-2"],    // every id the answer may legitimately cite
       "must_include_any": [["required fact phrase", "german variant"]],
       "must_not_include_any": [["invented claim", "invented specific"]],
       "max_sentences": 3,
       "max_chars": null                  // optional integer
     }
   }
 ]}
Each scenario should contain 8–12 rich, overlapping synthetic Memories with
stable ids. Include 6–10 cases per scenario if possible.

3) If TASK=filing_photo, return:
{"filing_photo": [
  {
    "id": "fp2-001",
    "provenance": "synthetic",
    "image": "images/fp2-001.png",
    "note": null,                        // optional context note, must not become an item/todo
    "captured_at": "2026-12-16 10:00",
    "language": "en",
    "space_accept": ["learning"],
    "slices": ["en", "learning"],
    "summary_include_any": [["training", "workshop"], ["page", "notes"]],
    "key_points": [
      {"must_include_any": [["beobachtung"], ["konkret"]]}
    ],
    "min_items": 3,
    "max_items": 6,
    "forbidden_item_any": []             // lowercase phrases that must not become items (e.g. note text)
  }
 ],
 "photo_pages": {
   "fp2-001": {
     "title": "short page title",
     "lines": ["readable bullet one", "readable bullet two", "readable bullet three", "readable bullet four"]
   }
 }
}
For photo cases, make the page content self-contained and readable, give
3–5 key points, and include the photo_pages text so the page can be rendered
as a PNG. If a note is present, put its lowercase text in forbidden_item_any
and mention it in the page context so it is clearly only context.

QUALITY TARGETS
- Cover all six Spaces plus unsure across the batch.
- At least 25% German questions/items and some mixed-language captures.
- At least 4 unanswerable Ask cases across at least 2 scenarios for an Ask batch;
  include 1–2 language-switch follow-ups.
- No answer should be obtainable by quoting only a keyword: required facts
  must require understanding the Memory/Capture and applying it to the question.
- Avoid exact duplicate texts, questions or memory sets; vary dates, names,
  numbers and scenarios.

BEFORE YOU OUTPUT, SELF-CHECK
[ ] Output is a single valid JSON object with the exact top-level keys for TASK.
[ ] Every id is unique and uses ID_PREFIX.
[ ] Every Space id exists in the fixed list; "unsure" only when no Space fits.
[ ] Every *_any field is a non-empty array of non-empty arrays of lowercase strings.
[ ] Every answerable Ask expectation has non-empty must_cite_any and every cited id is in allowed_cite and exists in its scenario; unanswerable has [] allowed_cite and non-empty refusal groups in must_include_any.
[ ] Every memory item has type_accept; todo items have no type_accept.
[ ] German/English language fields are en or de; item language matches the language the item was said in.
Now produce the JSON.
```
