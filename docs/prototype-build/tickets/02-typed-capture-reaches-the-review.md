# 02: A typed Capture reaches the review

**What to build:** When the phone hands off a typed Capture, the laptop stores it exactly once, Qwen files it into Memories and To-dos in my Spaces or Unsure, and the review page lists those proposals under the Capture. This is the first path through every layer: Hand-off, Library store, Processing, the real language model and the review page.

**Blocked by:** 01 (Skeleton: the laptop answers the phone)

**Status:** ready-for-agent

**Spec:** [prototype build spec](../spec.md)

- [ ] Hand-off accepts a text Capture with capture id, kind, captured-at and text, and returns a receipt with the result "stored".
- [ ] Sending the same capture id again returns "duplicate" and stores nothing new.
- [ ] Missing or malformed fields are refused with a clear error, and nothing is stored.
- [ ] The raw Capture and its metadata are stored as the spec describes and never modified afterwards; "capture received" is logged.
- [ ] The Processing worker picks up waiting Captures on its own and sends the language model the Capture's text, every Space's name, kind and in/out lines, today's date and the Capture's time.
- [ ] The real Ollama adapter files with structured output against the filing schema: kind; for Memories a type (fact, preference, decision, idea); the text, in the Capture's language; a Space id or "unsure"; people; things; importance 1–3. Thinking is off and temperature is low.
- [ ] Proposals land in the review queue; "item proposed" and "capture processed" are logged, and the Capture's processed-at time is recorded.
- [ ] List pending review returns Captures and their proposals with the fields from the API contract.
- [ ] A review page on the laptop lists pending Captures with their text, captured time and proposals (Space, type, text). In this ticket it only shows; actions come in 04.
- [ ] Tests through the API with the fake model cover: stored, duplicate, refused, proposals created from the fake's output, Unsure kept, language kept as given.
