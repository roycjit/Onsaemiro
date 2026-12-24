# 07: Hands-free voice Ask on the laptop

**What to build:** The Ask page gets a talk/text switch. In talk mode it listens hands-free, notices when I stop talking, transcribes my question with Whisper, answers it, and reads the answer aloud with Piper in the answer's language.

**Blocked by:** 03 (Typed Ask on the laptop), 05 (A voice Capture reaches the review)

**Status:** ready-for-agent

**Spec:** [prototype build spec](../spec.md)

- [ ] The Ask page has a talk/text switch; switching keeps the same conversation.
- [ ] In talk mode the page records from the microphone and detects the end of speech by silence, without a click.
- [ ] Ask accepts audio, transcribes it with the speech-to-text adapter, and answers it like a typed question.
- [ ] The real Piper adapter speaks the answer with the English or German voice that matches the answer's language; playback starts as soon as the first sentence is ready.
- [ ] Spoken Asks are logged with mode "spoken" and channel "laptop".
- [ ] Tests with the fakes cover: an audio question goes through transcription; speech comes back in the answer's language; the mode is logged.
- [ ] Manual check on the laptop: one English and one German question asked hands-free are answered aloud.
