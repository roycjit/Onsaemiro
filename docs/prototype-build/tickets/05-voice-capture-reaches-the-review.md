# 05: A voice Capture reaches the review

**What to build:** When the phone hands off a voice Capture, the laptop transcribes it with Whisper, detects English or German on its own, files it like a typed Capture, and the review page shows the transcript.

**Blocked by:** 02 (A typed Capture reaches the review)

**Status:** ready-for-agent

**Spec:** [prototype build spec](../spec.md)

- [ ] Hand-off accepts an audio Capture in the format the iPhone records and stores it raw.
- [ ] The real Whisper adapter returns the transcript and the detected language; English and German both work without being told the language.
- [ ] The transcript and detected language are stored in the Capture's metadata and passed on to filing.
- [ ] The review page shows the transcript for voice Captures.
- [ ] Tests with the fake speech-to-text cover: the transcript reaches filing, the language is stored, the raw audio stays untouched.
- [ ] A slow test, skipped by default, runs one English, one German and one mixed sample through the real Whisper and prints the timings.
