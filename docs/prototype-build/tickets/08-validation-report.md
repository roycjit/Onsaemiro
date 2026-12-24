# 08: Validation report

**What to build:** A report page shows the five checks for week 1 and week 2, worked out from the event log and the configured start date. Each check shows its value, its threshold and pass or fail, followed by the verdict, so the day-14 sitting is a reading.

**Blocked by:** 01 (Skeleton: the laptop answers the phone)

**Status:** ready-for-agent

**Spec:** [prototype build spec](../spec.md)

- [ ] Day 1 is the configured start date, which a request can override. Week 1 is days 1–7 and week 2 is days 8–14. Days are calendar days on the laptop; Captures count by their captured-at time.
- [ ] Habit: the number of days with at least one Capture, passing at 10 of 14; each week shows its own count, with 5 of 7 as on track.
- [ ] Filing: items approved without a fix divided by all reviewed items, passing at 0.8 or more; move, edit and delete count as fixes.
- [ ] Payoff: "this helped" taps per week, passing at 3 or more in each week.
- [ ] Waiting: "wanted this sooner" taps, passing below 3 over the 14 days; week 1 shows the running count.
- [ ] Voice: spoken Asks divided by all Asks, passing at 0.25 or more.
- [ ] Verdict: an MVP if Habit, Filing and Payoff all pass; Waiting decides whether Wi-Fi-only sync stays, and Voice whether voice mode is in the first MVP.
- [ ] The report reads only the event log.
- [ ] Tests use synthetic event logs that sit exactly on each threshold, and check the week split and the start date.
