# Spec: Projects (phase 0)

Status: ready-for-agent

> **Changed 10 December 2026:** the Base is now my Mac (Apple Silicon), not the Windows laptop. Read "laptop" below as "the Base". The Windows laptop is the fallback. See the decisions in [prototype.md](../prototype.md) and the [Mac runbook](runbook-mac.md).

> Built from the prototype definition, the feature list and the glossary in this repo (3–4 December 2026). Words with a capital letter (Library, Capture, Memory, To-do, Space, Base, Hand-off, Processing, Ask) are defined in the glossary, `CONTEXT.md`. The decision records describe the real build; the prototype deliberately skips most of them (see Further Notes).

## Problem Statement

I have ideas, decisions and to-dos all day, mostly when I'm away from my desk. They end up scattered across voice memos, notes apps and chats, or they get lost. The tools that organize them for me keep everything in their cloud, and the tools that keep data on my devices don't organize anything.

I want a private companion that files what I say into Spaces and answers from it later. But the full product is a large build: several devices, private sync and local models. Before investing in it, I need to find out cheaply:

- whether I actually capture every day when it costs one tap,
- whether a local model on my laptop files my Captures well enough,
- whether I come back and ask things, and the answers bring back what I'd forgotten,
- whether waiting until I'm home for Processing is tolerable,
- whether I use voice at all.

I have two weekends to build something and two weeks to live with it.

## Solution

A throwaway prototype in two halves, with nothing leaving my devices.

**On my iPhone**, Apple Shortcuts let me capture a voice note or a typed line in one tap, even with no signal. Captures wait on the phone. When the phone joins my home Wi-Fi, an automation hands them to my Windows laptop (the Base). The phone deletes each Capture only after the laptop confirms it has it. From home, I can also ask a Space a question by voice and hear the answer.

**On the laptop**, a small local service transcribes each Capture, splits it into Memories and To-dos, and files each item into one of the 5–10 Spaces I made by hand, or into Unsure. Everything is plain text files I can open in Obsidian. Once a day I review what was filed: approve, move, edit or delete. I ask questions about one Space at a time, by typing or hands-free voice; answers come only from that Space's Memories, in the language I asked in. The models (Qwen3.5 9B in Ollama, Whisper, Piper) run on the laptop.

**Every event behind the five validation checks is logged**, and a report shows week 1 and week 2 against the thresholds. The verdict on day 14 is a reading, not a guess.

## User Stories

### Setting up

1. As the user, I want to define my 5–10 Spaces in one plain text file, each with a name, a kind (Project, Area or Resource) and one line on what goes in and what stays out, so that the model files against my own descriptions.
2. As the user, I want to add a Space in the middle of the test, so that a theme that keeps landing in Unsure gets its own home from then on.
3. As the user, I want to choose where the Library folder lives on the laptop, so that I can keep it inside my personal documents.
4. As the user, I want the service to start when I log in to the laptop, so that Hand-off works without me remembering to start anything.
5. As the user, I want a health check my phone can call, so that I can see whether the laptop is reachable and the model is loaded.
6. As the user, I want every request from the phone to carry a shared secret, so that other devices on my home Wi-Fi can't add Captures or read my Memories.
7. As the user, I want the model to stay loaded, so that an Ask after a break doesn't wait 30–50 seconds for a reload.

### Capturing on the phone

8. As the user, I want one tap on the Action Button or a widget to start a voice Capture, so that capturing costs almost nothing.
9. As the user, I want to type a short Capture instead of speaking, so that I can capture where I can't talk.
10. As the user, I want capturing to work with no signal, so that I can capture anywhere.
11. As the user, I want each Capture stored on the phone with a unique id and the time I made it, so that it is handed off exactly once and dated correctly.
12. As the user, I want Capture and Ask to be separate shortcuts, so that a note is never mistaken for a question.

### Hand-off

13. As the user, I want waiting Captures handed to the laptop automatically when my phone joins home Wi-Fi, so that I never transfer anything by hand.
14. As the user, I want the phone to delete a Capture only after the laptop confirms it stored it, so that nothing is lost if a transfer fails midway.
15. As the user, I want a Capture sent twice to be stored once, so that a retried Hand-off doesn't create duplicates.
16. As the user, I want Captures to keep waiting on the phone while the laptop is asleep or off, so that they go through on the next Hand-off.
17. As the user, I want the raw Capture kept on the laptop exactly as it arrived, so that I can always go back to what I actually said.

### Processing

18. As the user, I want each voice Capture transcribed on the laptop, with English or German detected automatically, so that I never pick a language.
19. As the user, I want each Capture split into small Memories (fact, preference, decision or idea) and To-dos, so that each piece can be filed and found on its own.
20. As the user, I want each item filed into exactly one Space, or into Unsure when nothing fits, so that the model never forces a bad fit.
21. As the user, I want Memories kept in the language I spoke, so that translation never changes my meaning.
22. As the user, I want each Memory labelled with the people and things it mentions, its importance, its date and the Capture it came from, so that I can trace and search it.
23. As the user, I want Processing to start soon after Hand-off without me doing anything, so that the review is ready when I sit down.
24. As the user, I want a Capture that fails to process to be kept, marked and retried, so that a model hiccup never loses a Capture.
25. As the user, I want Processing to wait while I'm asking questions, so that my answers stay fast.
26. As the user, I want the time between recording a Capture and its filing recorded, so that the Waiting check has real numbers behind it.

### Daily review

27. As the user, I want one page on the laptop listing everything filed since my last review, grouped by Capture with its transcript, so that I can check it in one sitting.
28. As the user, I want to approve an item as it is, so that a correct filing costs one click.
29. As the user, I want to move an item to another Space, so that misfilings get fixed.
30. As the user, I want to edit an item's text or type, so that small mistakes are fixed without rewriting.
31. As the user, I want to delete an item, so that noise doesn't enter my Library.
32. As the user, I want to approve all remaining items of a Capture at once, so that a good Capture takes one click.
33. As the user, I want Unsure items to stand out in the review, so that I notice a missing Space.
34. As the user, I want to mark a Capture as "wanted this sooner", so that the Waiting check counts real frustration rather than guesses.
35. As the user, I want approved Memories to land as files in their Space's folder, so that I can browse and edit them in Obsidian.
36. As the user, I want To-dos to land in a per-Space checklist I can tick off in any editor, so that next actions live next to their Space.
37. As the user, I want edits I make directly in the files to be respected by later Asks, so that the files stay the source of truth.

### Asking on the laptop

38. As the user, I want to pick a Space at the top of the Ask page, so that answers come only from that Space.
39. As the user, I want the laptop to start reading the Space's Memories the moment I pick it, so that the first answer comes about 10 seconds after I stop talking.
40. As the user, I want follow-up questions in the same conversation answered within a few seconds, so that a conversation feels natural.
41. As the user, I want to type a question, so that I can ask silently.
42. As the user, I want a hands-free voice mode that notices when I stop talking, then transcribes, answers and reads the answer aloud, so that I can ask while doing something else.
43. As the user, I want to switch between talking and typing within one conversation, so that I use whichever fits the moment.
44. As the user, I want answers in the language I asked in, so that a German question gets a German answer.
45. As the user, I want the answer to say plainly when the Space has nothing on my question, so that I'm never given an invented answer.
46. As the user, I want to see which Memories an answer used, so that I can check it.
47. As the user, I want a "this helped" tap under each answer, so that the Payoff check counts answers that brought back something I'd forgotten.
48. As the user, I want Asks never to be filed as Captures, so that my questions don't pollute the Library.

### Asking from the phone

49. As the user, I want to ask by voice from my phone while at home (pick a Space, speak, tap to stop), so that I can ask from anywhere in the house.
50. As the user, I want the phone to read the answer aloud with its own voice, so that I don't need to look at the screen.
51. As the user, I want the phone's Ask to tell me plainly when the laptop can't be reached, so that I know it's a Wi-Fi or sleep problem, not a broken answer.

### Validation

52. As the user, I want to set the start date of the 14-day test, so that the report counts from the day the whole flow first worked.
53. As the user, I want a report page showing the five checks for week 1 and week 2, each with its value, its threshold and pass or fail, so that the verdict sitting is a reading.
54. As the user, I want Habit, Filing, Payoff, Waiting and Voice counted from logged events, so that I don't keep tallies by hand.
55. As the user, I want the event log to be a plain file in the Library folder, so that I can check the numbers myself.

### Privacy and the work laptop

56. As the user, I want nothing sent outside the laptop at run time, so that the prototype keeps principle 1.
57. As the user, I want the service reachable only from my home network and from the laptop itself, so that it isn't exposed anywhere else.

### Building it

58. As the builder, I want the API contract and the Library folder layout fixed in this spec, so that several coding agents can build intake, Processing, review, Ask and the report at the same time.
59. As the builder, I want the language model, speech-to-text and text-to-speech behind small adapters with fakes, so that every part can be tested quickly without the real models.
60. As the builder, I want a short, slow test set that runs against the real models on this laptop, so that prompts and output shapes are checked where they'll run.

## Implementation Decisions

### Shape of the system

- **One Python service on the Windows laptop (the Base).** It serves a local HTTP API, the review page and the Ask page, and runs the Processing worker in the background. The pages are plain HTML and JavaScript served by the service, with no build step.
- **The phone side is three Apple Shortcuts and one automation**, built by hand from a written guide. They only call the API.
- **Models run locally**: Qwen3.5 9B in Ollama on the laptop's graphics chip, for filing and for answering; Whisper for listening; Piper with one English and one German voice for speaking. Nothing calls the internet at run time.
- **Network**: the service listens on the laptop's home-network address and on localhost. Windows Firewall allows it on private networks only. Every call except health requires a shared token header, configured once on the laptop and once in the Shortcuts. There is no encryption; the prototype runs only on my own home Wi-Fi.
- **One configuration file** holds: the Library folder location, the token, the Ollama address and model name, the context window size, the Whisper model size, the two Piper voices, the validation start date, and the short idle window after which Processing files again.

### Modules

Each module is deep: a small interface hiding most of the work.

1. **Library store.** The only module that touches the Library folder. Operations: load Spaces; store a Capture (idempotent by capture id, returns "stored" or "duplicate"); list Captures waiting for Processing; mark a Capture processed or failed (with reason and attempt count); add proposals for a Capture; list pending proposals; apply a review action (approve, approve all for a Capture, move, edit, delete); list a Space's Memories (read fresh from disk, so my edits count); list a Space's To-dos; append an event; read events in a date range. Raw Captures are never modified after storage.
2. **Intake.** The Hand-off operation. Validates fields, stores the raw Capture through the Library store, logs "capture received" and returns a receipt.
3. **Processing worker.** Loops over waiting Captures: transcribes voice through the speech-to-text adapter; sends the transcript and the Spaces to the language-model adapter with a strict output schema; validates the result; stores proposals; logs events. A failed attempt is retried up to 3 times with growing gaps, then the Capture is marked failed and shown in the review. The worker keeps transcribing during a short post-Ask pause (an Ask or preload in the last 30 seconds, configurable) and only defers the language-model filing step, so Ask has priority while Captures keep moving.
4. **Review.** Operations and the review page. Shows pending proposals grouped by Capture: transcript, captured time, and each proposal with its Space, type and text. Supports the review actions plus "wanted this sooner" per Capture. Move, edit and delete count as fixes; approving unchanged counts as no fix. On approval, a Memory becomes a file in its Space's folder and a To-do is appended to its Space's checklist.
5. **Ask engine.** Operations and the Ask page. Preload a Space; answer a typed or spoken question within a conversation; return the answer text, its language, the Memories used and an ask id; record "this helped". For the laptop page it also returns speech audio from Piper; for the phone it returns plain text, which the phone speaks.
6. **Validation report.** Computes the five checks from the event log for week 1 and week 2, counted from the configured start date. Available as an operation and a page.
7. **Model adapters.** Three small interfaces: language model (structured filing; answering on a reusable prefix; preload), speech-to-text (audio in; text and detected language out) and text-to-speech (text and language in; audio out). Real implementations use Ollama, Whisper and Piper. Fakes for tests return configurable, deterministic results and record what they were sent.
8. **Phone Shortcuts (human-built).** Capture by voice, Capture by text, Ask by voice, and the Hand-off automation that runs on joining home Wi-Fi.
9. **Runbook (human).** Install and start at login; the firewall rule; Ollama settings (graphics chip on, model kept loaded); power settings (no sleep while plugged in, closing the lid does nothing); setting the token on the phone.

### API contract

The operations and their fields are fixed; route names are the builder's choice.

| Operation | Request | Response | Notes |
| --- | --- | --- | --- |
| Health | nothing | status, version, whether the model is loaded, number of Captures waiting | The only call without a token |
| List Spaces | nothing | each Space's id, name, kind and description, plus Unsure | The phone's Ask uses it for its menu |
| Hand-off a Capture | capture id (unique, made on the phone), kind (voice or text), captured-at (phone local time with offset), and either the text or the audio file as recorded | capture id and result: "stored" or "duplicate" | Idempotent. The phone deletes its copy on either result |
| List pending review | nothing | Captures with transcript, captured-at and processed-at, each with proposals: id, kind, type, text, Space, people, things, importance, language | Failed Captures appear here with their reason |
| Review action | proposal id and action (approve, move, edit, delete), plus the new Space, text or type where needed; or a capture id for approve-all | the updated proposals | Logs approve or fix events |
| Wanted this sooner | capture id | ok | Logs one event per tap |
| Preload a Space | Space id, conversation id | ok as soon as reading has started | Returns at once |
| Ask | Space id, conversation id, channel (laptop or phone), mode (typed or spoken), and the question as text or audio | ask id, answer text, answer language, ids of the Memories used, and speech audio for laptop spoken mode | Never filed as a Capture |
| This helped | ask id | ok | Logs one event |
| Report | optional start date | for each check and each week: value, threshold, pass or fail; plus the overall verdict | Reads only the event log |

### Library folder layout

This layout is a contract, because I open the folder in Obsidian.

- **Spaces file:** a list I edit by hand. Each Space has a name, a kind and what goes in and what stays out. A Space's id is the slug of its name.
- **One folder per Space, plus one for Unsure.** Each holds one Markdown file per Memory and one To-do checklist in Markdown.
- **A Memory file** has front matter with: id, type (fact, preference, decision, idea), home Space, links to other Spaces, people, things, importance (1–3), language, created date and source capture id. The body is the Memory's text.
- **Captures:** one record per Capture holding its raw content (audio file or text) and its metadata: id, kind, captured-at, received-at, status (waiting, processed, failed), attempts, failure reason, transcript, detected language, processed-at.
- **Review queue:** pending proposals per Capture, managed by the service.
- **Event log:** append-only, one JSON line per event with its time and type. Types: capture received, capture processed, capture failed, item proposed, item approved, item fixed (move, edit or delete), wanted sooner, preload, ask (with channel and mode), helped.
- Moving, editing or deleting a Memory file by hand is respected; the store reads the files fresh at each Ask.

### What the filing model must return

- A list of items. Each item has: kind (Memory or To-do); for a Memory, its type (fact, preference, decision, idea); its text, in the Capture's language; a Space id from the given list, or "unsure"; people; things; importance from 1 to 3.
- Enforced with Ollama's structured output against a JSON schema, with thinking off and a low temperature. Output that fails the schema counts as a failed attempt.
- The prompt gives each Space's name, kind and in/out lines, plus today's date and the Capture's time. It never asks for translation.

### Asking

- **One reusable prefix per conversation:** the instructions (answer only from the Memories below; say plainly when they don't cover the question; answer in the question's language; keep it short enough to speak) followed by every Memory in the chosen Space in a fixed order, oldest first, each with its date. Questions and answers are appended turn by turn, so the prefix stays identical and Ollama reuses what it has already read.
- **Preload** sends that prefix without asking for an answer, so the reading happens while I'm still speaking.
- **Context window:** raised so a whole Space fits, starting at 16,000 tokens. If a Space doesn't fit, the newest Memories that fit are used and the page says so. Searching per question is out of scope.
- **Voice on the laptop:** the page records from the microphone, detects the end of speech by silence and sends the audio. Piper speaks the answer in the answer's language, starting as soon as the first sentence is ready.
- **Voice from the phone:** the Shortcut fetches the Spaces, lets me pick one, records until I tap, sends the audio with mode "spoken" and channel "phone", and speaks the returned text with the phone's own voice. If the laptop can't be reached, it says so.
- Asks and answers produce events only; they are never written as Captures or Memories.

### Validation checks

- **Window:** day 1 is the configured start date. Week 1 is days 1–7, week 2 is days 8–14. Days are calendar days on the laptop; Captures are counted by their captured-at time.
- **Habit:** at least one Capture on at least 10 of the 14 days. Each week shows its own count, with 5 of 7 as on track.
- **Filing:** items approved without a fix, divided by all reviewed items, is at least 0.8. Move, edit and delete count as fixes.
- **Payoff:** at least 3 "this helped" taps in each week.
- **Waiting:** fewer than 3 "wanted this sooner" taps over the 14 days. Week 1 shows the running count.
- **Voice:** spoken Asks divided by all Asks is at least 0.25.
- **Verdict:** Habit, Filing and Payoff together decide whether there is an MVP. Waiting decides whether Wi-Fi-only sync stays, and Voice whether voice mode is in the first MVP.

### Concurrency and timing

- One model handles one request at a time. Asks and preloads go first; Processing keeps transcribing, and filing waits a short idle window after an Ask so the Space stays in the model's cache.
- Expected on this laptop: about 45 seconds to file a Capture; the first answer about 10 seconds after I stop talking, for a Space of about 40 Memories; follow-ups within a few seconds. These are targets to measure, not test assertions.

### Work split for parallel agents

- **First, one small contract ticket:** the Library store interface with an in-memory version, the three adapter interfaces with their fakes, the API contract and the folder layout. Everything else codes against these.
- **Then in parallel:** Intake; Processing (with the filing prompt and the real Ollama and Whisper adapters); Review (operations and page); Ask engine (operations, preload, real Piper adapter) and Ask page with voice; Validation report; the file-based Library store behind the agreed interface.
- **Human tickets, in parallel:** the Shortcuts guide and building the Shortcuts; the runbook and laptop setup.
- **Last:** the end-to-end manual checklist on the real laptop and phone.

## Testing Decisions

- **A good test** drives the service through its HTTP API in-process, with fake adapters, a temporary Library folder and a controllable clock. It asserts what the API returns, what lands in the Library folder and what appears in the event log. It never tests private functions or which internal module called which; it describes behaviour I would notice.
- **Intake:** stores once per capture id and answers "duplicate" on a repeat; rejects missing fields; stores voice and text raw; refuses calls without the token.
- **Processing:** sends the transcript and Spaces to the filing call; creates proposals that match the schema; honours Unsure; keeps the language as given; retries invalid model output, then marks the Capture failed with the raw Capture untouched; transcribes during the short post-Ask pause and defers only filing; Ask and preload take the model before queued Processing.
- **Review:** each action's effect on files and events; approve-all; fix counting; "wanted this sooner".
- **Ask:** the fake model receives only the chosen Space's Memories; two turns of one conversation send an identical prefix; an edit made directly in a Memory file shows up in the next Ask; preload starts reading; Asks are logged with channel and mode and never filed; "this helped" is logged.
- **Report:** synthetic event logs that sit exactly on each threshold (10 days, a 0.8 ratio, 3 taps, 1 in 4 spoken), the week split and the start date.
- **Library store:** covered through the API, plus one layout check that a Memory file reads as Markdown with front matter.
- **Slow model tests,** skipped by default and run by hand on the laptop: a few English, German and mixed voice samples through the real Whisper and Qwen; the filing output matches the schema; timings are printed against the targets.
- **Manual checklist:** the Shortcuts (capture offline, Hand-off on joining Wi-Fi, laptop asleep, the same Capture sent twice), the review page, and the Ask page (hands-free voice, switching between talk and text).
- **Prior art:** none; the repo holds docs only, so the first tests set the pattern.

## Out of Scope

- A native iPhone app, the iPad, the Mac and a second Base
- Shared History, merging between devices, the shared core library, pairing and device removal
- Packs, the 2 GB cap, Spare copies and the live transcript on the phone
- Encryption, and use on any network other than my home Wi-Fi
- Photos, the share sheet and Sources
- Consolidation, Briefs, Summaries and automatic suggestions for new Spaces
- Searching for Memories per question; links between Spaces beyond what the model proposes
- Handing reminders and contacts to Apple's apps; expenses
- Skills, assistants, notifications and the doorbell
- Cloud models, the "what left my devices" log, friends, and the device-aware model catalog

## Further Notes

- **Throwaway by design.** If the verdict is yes, the real build starts from the feature list and the decision records, not from this code.
- **Decision records:** the prototype skips shared History and merging (0001), the Primary base split (0002) and the shared core (0004) on purpose. 0003 holds trivially: one Base, one model.
- **Work laptop:** the prototype runs on an employer's laptop, so Spaces hold only what IT may see. For Taxes, amounts, IDs and documents stay out.
- **Unsure** is a prototype-only filing target, not a Space kind; it shows up in the review so missing Spaces get noticed.
- **Measured on this laptop (3 December 2026):** Qwen3.5 9B on the graphics chip reads about 75 tokens a second and writes about 5; the first load takes 30–50 seconds, which is why the model stays loaded.
