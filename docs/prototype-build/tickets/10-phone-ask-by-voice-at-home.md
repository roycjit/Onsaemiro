# 10: Phone: Ask by voice at home

**What to build:** An Ask shortcut on my phone for use at home: I pick a Space, speak, tap to stop, and the phone reads the answer aloud. If the laptop can't be reached, it tells me plainly.

**Blocked by:** 03 (Typed Ask on the laptop), 05 (A voice Capture reaches the review)

**Status:** ready-for-human

**Spec:** [prototype build spec](../spec.md)

- [ ] The Shortcuts guide covers the Ask shortcut.
- [ ] The shortcut fetches the Spaces from the laptop and lets me pick one; picking calls preload.
- [ ] It records until I tap, sends the audio with mode "spoken" and channel "phone", and speaks the returned text with the phone's own voice.
- [ ] If the laptop can't be reached, it says so instead of failing silently.
- [ ] Checked: one English and one German question asked from another room are answered aloud.
