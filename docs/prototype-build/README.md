# Prototype build

The prototype as work for coding agents: the [spec](spec.md) and one ticket per file in [tickets](tickets/). Tickets are numbered so that blockers always come first.

| # | Ticket | Blocked by | Status |
| --- | --- | --- | --- |
| 01 | [Skeleton: the laptop answers the phone](tickets/01-skeleton-laptop-answers-the-phone.md) | — | done (code in `prototype/`) |
| 02 | [A typed Capture reaches the review](tickets/02-typed-capture-reaches-the-review.md) | 01 | done (code in `prototype/`) |
| 03 | [Typed Ask on the laptop](tickets/03-typed-ask-on-the-laptop.md) | 01 | done (code in `prototype/`) |
| 04 | [Review writes the Library](tickets/04-review-writes-the-library.md) | 02 | done (code in `prototype/`) |
| 05 | [A voice Capture reaches the review](tickets/05-voice-capture-reaches-the-review.md) | 02 | done (code in `prototype/`) |
| 06 | [Processing never loses a Capture](tickets/06-processing-never-loses-a-capture.md) | 02, 03 | done (code in `prototype/`) |
| 07 | [Hands-free voice Ask on the laptop](tickets/07-hands-free-voice-ask-on-the-laptop.md) | 03, 05 | done (code in `prototype/`) |
| 08 | [Validation report](tickets/08-validation-report.md) | 01 | done (code in `prototype/`) |
| 09 | [Phone: capture and Hand-off](tickets/09-phone-capture-and-hand-off.md) | 02, 05 | ready-for-human: guide written ([Shortcuts guide](shortcuts-guide.md)) |
| 10 | [Phone: Ask by voice at home](tickets/10-phone-ask-by-voice-at-home.md) | 03, 05 | ready-for-human: guide written ([Shortcuts guide](shortcuts-guide.md)) |
| 11 | [Laptop setup](tickets/11-laptop-setup.md) | 01 | ready-for-human: the Base is now the Mac ([Mac runbook](runbook-mac.md); Windows fallback: [runbook](runbook.md)) |
| 12 | [End-to-end check and go-live](tickets/12-end-to-end-check-and-go-live.md) | 04, 06, 07, 08, 09, 10, 11 | ready-for-human: list written ([go-live checklist](go-live-checklist.md)) |

## Running agents in parallel

A ticket can start as soon as everything it's blocked by is done.

1. **First:** 01 alone.
2. **After 01:** 02, 03, 08 and 11 at the same time.
3. **After 02:** 04 and 05. **After 02 and 03:** 06.
4. **After 03 and 05:** 07 and 10. **After 02 and 05:** 09.
5. **Last:** 12, once everything else is done.
