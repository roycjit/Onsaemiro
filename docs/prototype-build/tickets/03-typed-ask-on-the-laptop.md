# 03: Typed Ask on the laptop

**What to build:** On the laptop's Ask page I pick a Space, and it starts loading that Space's Memories straight away. I type questions and get answers only from that Space, in my question's language, with the Memories used shown. Follow-up questions are quick because the loaded Space is reused, and I can tap "this helped" under an answer.

**Blocked by:** 01 (Skeleton: the laptop answers the phone)

**Status:** ready-for-agent

**Spec:** [prototype build spec](../spec.md)

- [ ] The Ask page lists the Spaces. Picking one calls preload, which sends the Space's prefix to the model without asking for an answer and returns at once.
- [ ] The prefix holds the instructions and every Memory file of that Space, read fresh from disk, oldest first, each with its date. Nothing from other Spaces is included.
- [ ] Ask with typed text returns the ask id, answer text, answer language and the ids of the Memories used, and the page shows them.
- [ ] Follow-up questions in the same conversation are appended after the same prefix, so the model reuses what it already read.
- [ ] When the Memories don't cover the question, the answer says so plainly.
- [ ] The answer is in the question's language.
- [ ] The context window comes from the config (default 16,000 tokens). If a Space doesn't fit, the newest Memories that fit are used and the page says so.
- [ ] "This helped" logs one event for that ask id. Every Ask is logged with channel "laptop" and mode "typed", and nothing is written as a Capture or Memory.
- [ ] The real Ollama adapter supports answering on a reusable prefix and preloading.
- [ ] Tests with the fake model, seeding Memory files in the layout from 01, cover: only the chosen Space's Memories reach the model; two turns send an identical prefix; an edit made directly in a Memory file shows up in the next Ask; Asks are never filed.
