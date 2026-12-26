# Go-live checklist

Read this on the day you start the 14-day test (ticket 12). Every earlier ticket must be done: the Base is set up ([Mac runbook](runbook-mac.md)) and the Shortcuts are built ([Shortcuts guide](shortcuts-guide.md)). The Base is the Mac, so "laptop" below means the Mac.

## Spaces

- [ ] `spaces.md` in the Library folder holds your 5–10 Spaces (start from `prototype/spaces.example.md`). Each has a heading with its name, a `kind` (Project, Area or Resource), an `in` line and an `out` line.

## End to end, on the real phone and laptop

- [ ] In the phone app, make a voice Capture and a text Capture away from home Wi-Fi. Both show "Waiting" in the Outbox.
- [ ] Open the app on home Wi-Fi: both leave the Outbox, and `/api/health` shows them waiting, then 0 after Processing.
- [ ] The Review tab shows both, with the voice Capture's transcript under "What you said".
- [ ] Approve one Memory: its Markdown file is in the Space's folder and opens in Obsidian with readable front matter.
- [ ] Approve one To-do: it is in the Space's `To-dos.md`.
- [ ] Move, edit and delete one item each. Tap "Wanted this sooner" once.
- [ ] Ask page, typed: pick the Space, ask about the approved Memory, see the answer and the Memories used. Tap "This helped".
- [ ] Ask page, talk mode: ask one question in English and one in German without a click. Both answers are spoken in the right voice. Switch to typing and ask a follow-up in the same conversation.
- [ ] Phone app, Ask tab from another room: hold to talk, release, and the phone speaks the answer.
- [ ] Report page with a start date of today: the Capture, the fixes, the "this helped" tap, the "wanted sooner" tap and the spoken Asks all appear in the numbers.

## Models against their targets

- [ ] Run the slow tests ([Mac runbook](runbook-mac.md#slow-model-tests)). The filing output matches the schema.
- [ ] Note the times: filing a Capture (target about 45 s), first spoken answer after you stop talking (target about 10 s), follow-ups (target a few seconds).

Measured during the build on 4 December 2026 on the Windows laptop, for comparison: filing 37–72 s (the first includes the model load), preload 10 s, answers 15–24 s, Whisper `small` about 15 s for a 5-second recording on the processor.

## Start

- [ ] Set `validation_start` in `onsaemiro.yaml` to today. Restart the service: `launchctl kickstart -k gui/$(id -u)/com.onsaemiro.base`.
- [ ] Start the validation tracker in the [prototype doc](../prototype.md) on the same date.

Test events from before the start date stay in `events.jsonl`. The report counts only days 1–14, so it ignores them.
