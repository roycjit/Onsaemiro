# 06: Processing never loses a Capture

**What to build:** Processing keeps every Capture safe and stays out of my way. Failed attempts are retried and, if they keep failing, shown as failed in the review with the reason. Processing times are recorded for the Waiting check. Ask has priority on the local model, and filing waits a short pause after a question so answers stay fast and the loaded Space isn't pushed out of the model's memory; transcription keeps running during that pause.

**Blocked by:** 02 (A typed Capture reaches the review), 03 (Typed Ask on the laptop)

**Status:** ready-for-agent

**Spec:** [prototype build spec](../spec.md)

- [ ] Model output that fails the schema, or a model or transcription error, counts as a failed attempt; the Capture is retried up to 3 times with growing gaps.
- [ ] After the last attempt the Capture is marked failed with its reason, "capture failed" is logged, and the review shows it with the reason.
- [ ] The raw Capture is never modified or deleted because of a failure.
- [ ] Processing waits only a short configured idle window after an Ask or preload (default 30 seconds) before calling the language model, and resumes afterwards; voice transcription still runs during the pause.
- [ ] Processed-at is recorded for every processed Capture, so the time from captured-at to filing is available.
- [ ] Tests with the fake model and the controllable clock cover: retry then success, retry then failure, the short post-Ask pause and resuming after it, transcription continuing during the pause, and Ask taking the model before queued Processing.
