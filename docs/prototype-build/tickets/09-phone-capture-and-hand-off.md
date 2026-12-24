# 09: Phone: capture and Hand-off

**What to build:** A written guide to the iPhone Shortcuts, then the voice and text Capture shortcuts and the Hand-off automation built on my phone, so that whatever I capture anywhere reaches the laptop when I get home. An agent can draft the guide; I build and check the Shortcuts.

**Blocked by:** 02 (A typed Capture reaches the review), 05 (A voice Capture reaches the review)

**Status:** ready-for-human

**Spec:** [prototype build spec](../spec.md)

- [ ] A step-by-step guide covers the three items: what each action does, which API operation it calls, and where the token goes.
- [ ] The voice Capture shortcut starts from the Action Button or a widget, records until I tap, and saves the audio on the phone with a unique id and the time I made it.
- [ ] The text Capture shortcut asks for a line and saves it the same way.
- [ ] The Hand-off automation runs on joining home Wi-Fi without asking, sends each waiting Capture, and deletes it from the phone only on a "stored" or "duplicate" receipt.
- [ ] Checked: a Capture made in flight mode arrives after the phone joins home Wi-Fi.
- [ ] Checked: with the laptop asleep, Captures stay on the phone and go through on the next Hand-off.
- [ ] Checked: sending the same Capture twice stores it once.
