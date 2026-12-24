# 04: Review writes the Library

**What to build:** On the review page I approve, approve all, move, edit or delete proposals, and can mark a Capture "wanted this sooner". Approved Memories become files in their Space's folder, To-dos land in the Space's checklist, and every fix is logged for the Filing check.

**Blocked by:** 02 (A typed Capture reaches the review)

**Status:** ready-for-agent

**Spec:** [prototype build spec](../spec.md)

- [ ] Approving a Memory proposal writes one Markdown file in its Space's folder, with the front matter fields from the spec. Approving a To-do proposal adds an open item to that Space's checklist.
- [ ] Approve all approves every remaining proposal of one Capture.
- [ ] Move changes the Space; edit changes the text or type; delete removes the proposal without writing anything to the Library.
- [ ] Approving unchanged logs "item approved"; move, edit and delete log "item fixed" with which fix it was.
- [ ] "Wanted this sooner" logs one event per tap for that Capture.
- [ ] Unsure proposals are clearly marked on the page.
- [ ] Approved and deleted proposals leave the pending list.
- [ ] A Memory file opens in Obsidian as Markdown with readable front matter.
- [ ] Tests through the API cover each action's effect on the files and the event log, plus approve all.
