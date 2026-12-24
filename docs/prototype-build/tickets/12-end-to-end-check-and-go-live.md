# 12: End-to-end check and go-live

**What to build:** The whole prototype works on my real phone and laptop, the models come close enough to their targets, and the 14-day test starts.

**Blocked by:** 04 (Review writes the Library), 06 (Processing never loses a Capture), 07 (Hands-free voice Ask on the laptop), 08 (Validation report), 09 (Phone: capture and Hand-off), 10 (Phone: Ask by voice at home), 11 (Laptop setup)

**Status:** ready-for-human

**Spec:** [prototype build spec](../spec.md)

- [ ] My 5–10 Spaces are in the Spaces file, each with its kind and its in/out lines.
- [ ] The manual checklist passes end to end: voice and text Capture, Hand-off, review, approve, the Memory file in Obsidian, an Ask on the laptop (typed and hands-free) and from the phone, "this helped", and the report showing all of these events.
- [ ] The slow model tests run on the laptop; the filing output matches the schema; timings are recorded against the targets (about 45 seconds to file a Capture, about 10 seconds to the first spoken answer, a few seconds for follow-ups).
- [ ] The start date in the config is set to the day this check passes, and the validation tracker in the prototype doc starts on that date.
