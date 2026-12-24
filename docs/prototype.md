# Prototype: definition and validation

> Prototype definition and validation notes, 3 December 2026. Terms are defined in the [glossary](../CONTEXT.md).

## What it must prove

In two weeks of real use, the prototype answers one question: will I capture every day, and come back to what I captured? Three checks decide whether there is an MVP at all; the other two decide whether Wi-Fi-only sync and voice mode stay.

| Check | Passes if | How it's counted | If it fails |
| --- | --- | --- | --- |
| Habit | I capture on at least 10 of 14 days | Capture dates, logged automatically | Stop or rethink |
| Filing | At least 4 of every 5 filed items need no fix | Fixes made in the daily review, logged automatically | Stop or rethink |
| Payoff | At least 3 times a week, an answer uses a Memory I'd forgotten | A "this helped" tap under the answer | Stop or rethink |
| Waiting | Fewer than 3 times, I wanted a capture processed sooner | A "wanted this sooner" tap in the review | Rethink Wi-Fi-only sync |
| Voice | At least 1 in 4 Asks are spoken, not typed | Ask log, automatic | Voice mode leaves the first MVP |

## How it works

![Captures wait on the phone; everything else happens on the laptop](images/prototype-flow.png)

Nothing is processed on the phone. A capture made away from home is filed once the phone is back on home Wi-Fi and the laptop is awake.

## Decisions

The prototype is throwaway. If the verdict is yes, the real build starts from the [decision records](adr/), not from this code.

| Part | Decision |
| --- | --- |
| Build | A web app on the phone (Capture, Review, Ask, Report), added to the Home Screen and served by the Base over home HTTPS. Changed 11 December 2026 from Apple Shortcuts, which were not good to use; they stay as a backup. A small script on the Base, with Ollama running the model |
| Base | My Mac (Apple Silicon), kept at home, plugged in and awake. Decided 10 December 2026: faster models on its graphics chip, and it is my own machine, so the work-laptop limits on content do not apply. The Windows laptop (HP ProBook 460 G11) is the fallback, by a cold switch only: one Base at a time, the Library folder copied across |
| Capture | Voice notes and typed text. Photos come after a yes |
| Hand-off | Runs when the app is open on home Wi-Fi. The app keeps each Capture in its outbox until the Base confirms it has it |
| Spaces | 5–10 made by hand before the start. The model files each item into one of them, or into Unsure. It never creates Spaces |
| What a capture becomes | Memories (fact, preference, decision, idea) and To-dos |
| Review | Every filed item, once a day on the laptop: approve, move, edit or delete |
| Where the Library lives | A folder of plain text files on the laptop, one folder per Space and one file per Memory. Any editor works, Obsidian included |
| Asking | On the laptop, a local page with a talk/text switch, hands-free. From the phone, by voice on home Wi-Fi only, with a tap to end each turn. I pick the Space at the top; its Memories load the moment I pick it, so only the first answer waits |
| Capture or Ask | Separate starting points, so it never guesses. An Ask is never filed |
| Languages | English and German. Memories stay in the language I spoke. Answers come back in the language I asked in |
| Models | Qwen3.5 9B in Ollama, on the Base's graphics chip, both files and answers, and stays loaded. Whisper listens and Piper speaks, in English and German. No cloud. Expected: about 45 seconds to file a capture; the first spoken answer about 10 seconds after I stop talking; follow-ups within a few seconds |

## Spaces to start with

A Space is where something gets filed, and what an Ask draws from. Pick 5–10 for the next two weeks, not for your whole life.

- **Two tests per Space:** you'll capture into it at least once a week, and you'd want to ask it something later.
- **Mix the kinds:** 2–4 Projects (a goal and an end), 2–4 Areas (ongoing, no end), 0–2 Resources (topics you collect on).
- **Easy to tell apart:** if you can't say which Space a sentence belongs to, the model can't either. Merge two that overlap, or sharpen what each is for.
- **One line each on what goes in and what stays out:** the model files by these lines more than by the names.
- **Not a Space:** a person (people are labels on Memories), a single task (a To-do), "Misc" (Unsure already catches what fits nowhere), or something as broad as "Work".

If the same theme keeps landing in Unsure during the first days, you're missing a Space; add it.

| Space | Kind | What goes in | What stays out |
| --- | --- | --- | --- |
| Projects | Project | Project ideas, decisions, bugs and next steps | Personal admin and other topics |
| Client work | Project | Client requests, meetings, deliverables and deadlines | Internal admin |
| Travel | Project (the current trip; ends when you're back) | Plans, bookings, places to see, packing | Trip expenses |
| Admin | Area | Deadlines, documents, insurance and official paperwork | Other money topics |
| Learning | Area | Courses, feedback, ideas and skills to practice | Day-to-day project tasks |
| Tools | Resource | Software, models, prompts and tools to explore | Your own projects |

The same list, ready for the Library folder: [`prototype/spaces.example.md`](../prototype/spaces.example.md). Copy it to `spaces.md` in the Library folder.

## Left out on purpose

None of these is needed to answer the question, so none gets built:

- The Mac, the iPad and a second Base
- Shared History and merging between devices, and the shared core library
- Packs, the 2 GB cap and Spare copies: away from home, the phone only captures
- Pairing, device removal and encryption. Captures cross home Wi-Fi unencrypted, which is fine on my own network but not on a shared or office one
- Consolidation, Briefs and Summaries
- Sources, skills, assistants and notifications
- Cloud models, friends, and the device-aware model catalog (A1–A3)

## Validation

The build gets two weekends at most, then I use it for 14 days, starting the day a capture first goes all the way from phone to answer. If the build runs longer, the prototype is too big: cut scope rather than extend.

| Check | Passes if | Week 1 | Week 2 | Verdict |
| --- | --- | --- | --- | --- |
| Habit | Captures on at least 10 of 14 days |  |  | Pending |
| Filing | At least 4 of every 5 filed items need no fix |  |  | Pending |
| Payoff | At least 3 useful answers a week |  |  | Pending |
| Waiting | Fewer than 3 "wanted this sooner" taps |  |  | Pending |
| Voice | At least 1 in 4 Asks spoken |  |  | Pending |

The verdict is one sitting at the end of day 14. Habit, Filing and Payoff decide whether there is an MVP. Waiting decides whether Wi-Fi-only sync stays, and Voice whether voice mode is in the first MVP.

Before blaming the idea, rule out two false alarms:

- **Capture fades:** the Shortcuts recording screen may be the problem, not the habit. Try a minimal native app before giving up. That needs a Mac to build.
- **Answers disappoint:** ask the same question once by hand through a cloud model, using only non-sensitive Memories. That shows whether the memory or the local model is at fault.

## Before building

The hardware is known. What's left is setup.

- [x] Turn on the graphics chip for Ollama (OLLAMA_IGPU_ENABLE=1) and check that `ollama ps` no longer says 100% CPU.
- [ ] Keep the model loaded: set OLLAMA_KEEP_ALIVE to -1, then restart Ollama.
- [ ] Check my employer's rules on personal data on this laptop, and keep the prototype's Spaces to things IT may see.
- [ ] Write down the 5–10 Spaces for this month, each marked as a Project, Area or Resource.
- [ ] Set the laptop not to sleep while plugged in, including with the lid closed, and let the phone reach it through the firewall on home Wi-Fi.
- [ ] On the phone, set up a Capture shortcut (voice or text) and an Ask shortcut (voice), and put Capture on the Action Button or a widget.
- [ ] Add a Wi-Fi automation for home Wi-Fi that runs the Hand-off without asking.
