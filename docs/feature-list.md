# Personal AI companion: feature list (v0.2)

> Working name: Companion (not yet trademarked — see NOTICE)
> Status: the foundation is decided and the prototype is defined. Areas D, E, H and J (skills, sources, assistants, friends) have not been challenged yet.
> Last updated: 3 December 2026
> Related: [glossary](../CONTEXT.md) · [decision records](adr/) · [prototype](prototype.md) · [market and SWOT](market-and-swot.md)

---

## 1. Vision in one paragraph

A private AI companion that runs on my iPhone, iPad, Mac and Windows machines. It runs local models matched to each device, keeps a Library of my Memories organized into Spaces (what I'm working on), and lets me build skills and assistants that work in the background on my stronger machines. Results wait for me in the app, and a doorbell with no content tells me when something is ready. My data stays on my own devices and syncs only between them, on the same Wi-Fi. The cloud is optional, never required. I build it for myself first, then for friends.

## 2. Principles

Every feature is checked against these. If a feature breaks one, the conflict has to be written down. **When two principles conflict, the higher one wins.**

**Hard rule, never traded: Within the rules.** Every outside service (Claude, ChatGPT, Gemini, NotebookLM and so on) is used only in ways its terms allow.

1. **Private by default.** Nothing leaves my devices unless I chose that for this feature, skill, Space or Memory.
2. **I stay in control.** I can see, edit, export and delete every Memory, and I can see what was sent where.
3. **Local first, cloud optional.** Everything core works offline. Cloud models and cloud storage are add-ons.
4. **Capture is effortless, organizing is automatic.** I talk or snap. The app does the sorting, and every automatic filing is visible and can be undone.
5. **Works the same everywhere.** Same skills and the same way of working on every device. Each device holds what I allow and what it can afford. When something isn't on a device, it says so instead of answering as if it doesn't exist.
6. **Excessively optimized.** It feels fast on every device, never offers something the device can't run, and is careful with battery, heat and storage.

## 3. How to use and challenge this document

- Every feature has an **ID** (for example `C2`). Refer to features by ID.
- Every feature has a **status**:
  - `Idea`: captured, not yet challenged
  - `Challenged`: open challenges against it
  - `Agreed`: survived challenges, will be built
  - `Parked`: not now
  - `Dropped`: decided against, with the reason kept
  - `Built`
- Words with a capital letter (Capture, Memory, Space, Base and so on) are defined in the [glossary](../CONTEXT.md).
- **To challenge a feature**, add a row to the [Challenge log](#9-challenge-log) at the end. Include the feature ID, your name or the perspective you're arguing from, the challenge itself, and what would convince you otherwise.
- **To propose a new feature**, add it under the right area with the next free ID and status `Idea`.
- Decisions that are hard to reverse have a [decision record](adr/) with the reasoning.
- **Phases** are the build order (see [section 6](#6-build-order)). Phase 1 onwards only happens if the prototype's verdict is yes.

---

## 4. Features

### Area A: Local models on every device

#### A1 · Device-aware model catalog
**What:** The model list only shows models that will actually run well on this device, based on its memory, chip and free storage. Models that won't fit are hidden or clearly marked.
**Why:** This is the main gap in apps like PocketPal, which leave it to the user to guess which model fits. It matters for friends, not for me: I can pick a model by hand.
**Open questions:**
- Hide models that don't fit, or show them greyed out with the reason?
- How much safety margin to leave so the phone doesn't kill the app?
**Phase:** 6 · **Status:** Parked until friends (challenge 1)

#### A2 · Automatic model pick and download
**What:** On first launch (and when better models appear) the app picks the best model for this device and downloads it automatically, ideally only on Wi-Fi and while charging.
**Why:** Zero setup for a friend.
**Constraints:** If a download is needed on first launch, the App Store requires showing its size and asking first (guideline 4.2.3).
**Open questions:**
- Fully automatic, or a one-tap suggestion?
- How do I find out about new models? A curated list I maintain, or live search?
**Depends on:** A1 · **Phase:** 6 · **Status:** Parked until friends (challenge 1)

#### A3 · On-device benchmark and tuning
**What:** A short benchmark runs on first launch and after updates, measuring real speed and memory use. Recommendations are based on measured numbers, not guesses.
**Why:** Two devices with the same RAM can perform very differently. On my laptop, the graphics chip made the 9B model read 2.5 times faster but write slower than the processor did (section 7).
**Open questions:**
- Share results anonymously so friends' devices benefit, or keep them fully private?
**Depends on:** A1 · **Phase:** 6 · **Status:** Parked until friends. Until then I measure by hand.

#### A4 · Fastest way to run on each device
**What:** The app uses whichever method of running models is fastest on that device, which differs between iPhone, Mac and Windows. The user never has to know or choose.
**Why:** "Excessively optimized" requires different approaches per platform.
**Constraints:** On Windows, Ollama uses Intel's built-in graphics only through Vulkan, and only when `OLLAMA_IGPU_ENABLE=1` is set.
**Phase:** 1 · **Status:** Idea

#### A5 · Built-in zero-download model
**What:** Where the operating system ships its own model (Apple's on-device model), Satellites use it for quick things such as chat, so the app is useful before any download. Bases don't use it for Processing (ADR 0003).
**Answered:** Apple's model suits tagging and extraction (structured output, a tagging mode), with a 4,000–8,000 token window. It doesn't exist on Windows or on devices bought in mainland China. Not confirmed: whether it works on iPhones in the EU, where Siri AI is held back.
**Phase:** 1 · **Status:** Agreed

#### A6 · Battery, heat and storage awareness
**What:** The app drops to a smaller model when the phone is hot or in Low Power Mode, and suggests removing unused models when storage is low. Heavy work never runs on the phone in the background: iPhone doesn't allow it, and Processing happens on a Base anyway.
**Why:** Optimized means respecting the device, not just speed.
**Phase:** 1 · **Status:** Idea

---

### Area B: Chat and model choice

#### B1 · One chat window for local and cloud models
**What:** A single chat where I can use a local model or a cloud model (Claude, GPT, Gemini) and switch mid-conversation.
**Rules:**
- A cloud model sees nothing from the Library unless that Space allows it. Each Space has a cloud switch, off by default.
- Local-only items never go to a cloud model, even from an allowed Space.
- The "what left my devices" log (I2) ships with the first cloud chat.
**Why:** Stop jumping between separate apps.
**Constraints:** Cloud models are used through my own API keys. See [section 7](#7-known-external-constraints) for why subscription logins mostly can't be used.
**Phase:** 1 (local), 3 (cloud) · **Status:** Agreed (challenge 19)

#### B2 · Smart routing between local and cloud
**What:** Easy prompts go to the local model automatically, hard ones to a cloud model (if the Space allows it). I can always override.
**Why:** Saves money and keeps more data on the device.
**Open questions:**
- Who decides what's "hard": a rule, a small model, or me?
- Should the app always show which model answered?
**Depends on:** B1 · **Phase:** 3 · **Status:** Idea

#### B3 · Use my Base's model from my phone
**What:** When my phone is on the same Wi-Fi as a Base, it uses the bigger model there, and falls back to its own model when I'm away. Away from home it can't reach a Base (ADR 0001).
**Why:** Phone-sized convenience with desktop-sized intelligence, without any cloud.
**Depends on:** G2, G3 · **Phase:** 0 (voice Asks at home), 2 · **Status:** Agreed

#### B4 · Sign in with a subscription where officially allowed
**What:** Where a provider officially supports using your subscription inside other apps, offer that as an alternative to an API key.
**Constraints:** As of Dec 2026, only ChatGPT Plus and Pro offer this ("Sign in with ChatGPT"), and it needs approval from OpenAI. It does not cover ChatGPT Team/Business, Claude or Gemini. See [section 7](#7-known-external-constraints).
**Phase:** 6 · **Status:** Parked until rules change

#### B5 · Voice mode
**What:** Speak an Ask and hear the answer, or switch to typing, like PocketPal's voice mode. On a Base it's hands-free: it notices when I stop talking. On the phone (prototype) I tap to end each turn.
**Why:** Asking while walking, cooking or driving.
**Constraints:** Ollama's own text-to-speech runs only on Apple Silicon Macs, so on Windows the voice comes from Piper.
**Open questions:**
- Does voice earn its place? The prototype decides: if fewer than 1 in 4 Asks are spoken, voice leaves the first MVP.
**Phase:** 0 · **Status:** Challenged (the prototype decides)

---

### Area C: Memory library

Based on the ideas in *Building a Second Brain* (Tiago Forte): CODE (Capture, Organize, Distill, Express), PARA (Projects, Areas, Resources, Archives) and progressive summarization. Terms (Capture, Memory, Source, Space, Summary, Brief) are defined in the [glossary](../CONTEXT.md).

#### C1 · Small single-fact Memories with automatic labels
**What:** Every Capture is split into small Memories. Each Memory is a fact, a preference, a decision or an idea, and gets labels automatically:
- its home Space, plus links to other Spaces
- people and things mentioned
- importance
- date
- the Capture it came from
- sensitivity (private, normal or shareable), and Local-only where marked

To-dos are their own kind of item, not Memories. Outside material is a Source, not a Memory.
**Why:** Small labelled pieces can be picked precisely. Whole documents can't.
**Answered:** Labelling always happens on my own devices, never by a cloud model.
**Open questions:**
- What's the full list of labels? Can I add my own?
**Phase:** 0 (prototype), 1 · **Status:** Agreed (challenges 3, 5)

#### C2 · Memory organized into Spaces (PARA)
**What:** Memories are filed in Spaces: Projects (a goal and an end), Areas (ongoing, no end) and Resources (reference topics). Any Space can be archived; Archived is a state, not a fourth kind. Each Memory has one home Space and can be linked to others. Later, the app suggests a new Space when it sees a cluster forming.
**Why:** Unlike ChatGPT's single global memory, each Space gets only its own context.
**Answered:** One Memory in several Spaces: one home Space, plus links.
**Open questions:**
- Does an archived Space ever come back automatically?
**Depends on:** C1 · **Phase:** 0 (Spaces made by hand), 1 · **Status:** Agreed (challenge 7)

#### C3 · Layers of distillation
**What:** Everything exists at several levels:
- **L0:** the Capture, kept exactly as it came in and never edited
- **L1:** Memories
- **L2:** Summaries, rebuilt from Memories
- **L3:** a Brief per Space with the goal, current state, decisions, open questions and preferences, rebuilt from Memories

Summaries and Briefs are derived, not Memories. A Brief is never edited directly: a change I make in a Brief is saved as a Memory, and the Brief is rebuilt.
**Why:** Small models and small devices need the shortest, most useful version.
**Depends on:** C1, C2 · **Phase:** 4 · **Status:** Agreed (challenges 5, 17)

#### C4 · Pack for Satellites
**What:** Each Satellite holds a Pack: Briefs plus the most important Memories of active Spaces, within a size limit per device (default 2 GB on the phone). Raw Captures leave the phone at Hand-off; the phone keeps them as Spare copies until it needs the room.
**Storage rules:**
- Counts toward the limit: the app, its Pack, Captures waiting for Hand-off, Spare copies.
- Doesn't count: photos in the Photos library and Apple's built-in model. A downloaded model is shown separately.
- At 80% full: Spare copies go first, then the least important Memories leave the Pack.
- Never: a Capture that no Base has yet is never deleted, and capturing never stops. Past the limit I get a warning to visit a Base.

**Why:** Privacy, storage and speed on the phone.
**Open questions:**
- What decides what's "important enough" to go on the phone?
- Can I pin a Memory so it always goes to a device?
**Depends on:** C3, G4 · **Phase:** 4 · **Status:** Agreed (challenge 16)

#### C5 · Right Memories for the current task
**What:** When I start a chat, the app suggests a Space and shows it at the top. One tap changes it, and I can add a second Space. When it's unsure, it asks instead of guessing.
**Prototype:** I pick the Space, and all its Memories load at once, starting the moment I pick it. Follow-up answers then come within seconds, because the model reuses what it has already read. Searching for each question comes back when a Space outgrows that (around 100 Memories on my laptop).
**Why:** Good memory selection improves a small model more than a bigger model would.
**Depends on:** C2 · **Phase:** 0 (prototype), 1 (basic), 4 (full) · **Status:** Agreed

#### C6 · Consolidation
**What:** A regular job that:
- merges duplicates
- resolves contradictions (newer decision beats older)
- lets stale Memories fade
- rebuilds Briefs

Only the Primary base runs it (ADR 0002).
**Why:** Memory stays clean without manual work.
**Depends on:** C3, G6 · **Phase:** 4 · **Status:** Agreed (challenge 11)

#### C7 · Memory control panel
**What:** See, search, edit, delete, export and mark as Local-only any Memory. See which Capture each Memory came from.
**Why:** Principle 2. I stay in control.
**Prototype:** plain text files on the Base, one folder per Space, opened in any editor.
**Phase:** 0 (plain files), 1 · **Status:** Agreed

---

### Area D: Skills

*Not challenged yet.*

#### D1 · Skills
**What:** Reusable ways of working, such as "meeting prep", "LinkedIn writer" or "meal planner", each with its own instructions.
**Why:** I don't have to explain the same thing again in every chat.
**Phase:** 3 · **Status:** Idea

#### D2 · Choose which Memories a skill can use
**What:** For each skill I choose which Memories it may read (specific Spaces or labels) and what it may write back.
**Why:** Skills get the context they need and nothing else. Privacy by design.
**Open questions:**
- Is a skill tied to one Space, or does a general skill plug in whichever Space I'm in?
**Depends on:** D1, C2 · **Phase:** 3 · **Status:** Idea

#### D3 · Skills that learn how I like things done
**What:** Each skill keeps two kinds of memory. One is about the topic ("client X likes short decks"). The other is about how I like the skill done ("always shorten my intros"), learned from my corrections.
**Why:** Skills get better the more I use them.
**Open questions:**
- Should topic memory live in the Space as ordinary Memories, leaving the skill only its "how I like it" memory?
**Depends on:** D1 · **Phase:** 3 · **Status:** Idea

#### D4 · Create a skill from a conversation
**What:** Say "make what we just did a skill" and the app drafts the skill for me to review.
**Why:** Creating skills should be as easy as using them.
**Depends on:** D1 · **Phase:** 3 · **Status:** Idea

#### D5 · Big model writes the skill, small model runs it
**What:** A strong cloud model is used once to build and refine a skill's instructions, checklists and examples. A small local model then follows the skill day to day. Now and then the big model reviews the small model's results and improves the skill.
**Why:** Big-model quality at local-model cost and privacy.
**Open questions:**
- How often should reviews happen, and what data does the big model see during a review?
**Depends on:** D1, B1 · **Phase:** 5 · **Status:** Idea

#### D6 · Share skills with friends, not memories
**What:** A skill can be exported or shared with friends without any of my Memories attached.
**Why:** Friends benefit from good skills while my data stays mine.
**Depends on:** D1, J1 · **Phase:** 6 · **Status:** Idea

---

### Area E: Sources

*Not challenged yet. The definition of a Source is agreed ([glossary](../CONTEXT.md)).*

#### E1 · Sources, kept separate from Memories
**What:** Sources are material someone else wrote: PDFs, web pages, videos, notebooks, a photographed book page, a shared post. I attach them to a chat, a skill or a Space. The app reads and cites them but never changes them. Memories are what I've distilled myself; my own note about a Source is a Memory linked to it.
**Why:** It stays clear what came from outside and what is my own thinking. Answers can cite where they came from.
**Phase:** 3 · **Status:** Idea

#### E2 · Bring in Sources from anywhere
**What:** Add Sources from web links, files, photos of pages, YouTube and other notebook tools.
**Constraints:** NotebookLM's free and Pro versions have no official API (only NotebookLM Enterprise does), so NotebookLM is an import source rather than a live connection. See [section 7](#7-known-external-constraints).
**Depends on:** E1 · **Phase:** 3 · **Status:** Idea

#### E3 · Challenge mode for Sources and conclusions
> *From the note "a feature source which other people can challenge". This is my interpretation; confirm or correct it.*

**What:** Any Source, Memory or assistant conclusion can be challenged, either by friends I share it with or by a devil's-advocate model persona. Challenges are kept next to the item, together with how they were resolved.
**Why:** It stops the Library (and assistants like the investing one) from building on unchecked claims.
**Open questions:**
- Who can challenge: only friends I invite, or also AI personas?
- Does a challenged item get a visible "disputed" mark?
**Depends on:** E1, J2 · **Phase:** 6 · **Status:** Idea

---

### Area F: Capture anywhere

#### F1 · Voice capture, offline
**What:** Tap and talk, even with no signal. While I record, the phone makes a live transcript with Apple's on-device speech recognition, so the Capture is readable and searchable right away. The Base makes the final transcript.
**Why:** The most natural way to capture while walking or outside.
**Phase:** 0 (Shortcuts, no live transcript), 1 · **Status:** Agreed (challenge 15)

#### F2 · Photo capture
**What:** Take a picture of a whiteboard, receipt, business card, book page or label, and the app pulls out what matters.
- Photos taken with the app's own camera stay inside the app until Hand-off, then leave the phone.
- Photos shared in from the Photos library stay there, and the app links to them. The phone sends a copy to the Base at Hand-off.

**Why the split:** with iCloud Photos on, saving the app's photos to the library would upload every whiteboard and business card.
**Phase:** 1 (after the prototype) · **Status:** Agreed (challenge 15)

#### F3 · Quick text and share sheet
**What:** Type a line, or share a link, screenshot or file from any app into the companion.
**Phase:** 0 (typed text), 1 (share sheet) · **Status:** Idea

#### F4 · Inbox with automatic sorting
**What:** Every Capture lands in the Inbox. The app turns it into Memories and To-dos and files them into Spaces. Reminders and contacts are handed to Apple Reminders and Contacts. Expenses are parked.
**Why:** Capture now, never think about filing.
**Depends on:** C1, C2 · **Phase:** 0, 1 · **Status:** Agreed (challenge 6)

#### F5 · Review or fully automatic
**What:** I choose whether the app files things silently or shows a quick confirmation, like "From your voice note: 2 To-dos and 1 Memory for Project X. OK?" Automatic filing is always visible and can be undone (principle 4).
**Prototype:** every filed item is reviewed once a day, which also measures filing quality.
**Open questions:**
- One global setting, or per type of Capture?
**Depends on:** F4 · **Phase:** 0 (review everything), 1 · **Status:** Idea

#### F6 · Capture now, process later on a Base
**What:** The phone stores the raw Capture immediately and hands it to a Base when they are on the same Wi-Fi. This is the only design: an iPhone can't run models in the background, and Processing belongs to Bases.
**Why:** Fast capture on the go, quality processing at home, no cloud needed.
**Depends on:** G3, G6 · **Phase:** 0 · **Status:** Agreed

---

### Area G: My devices and private sync

#### G1 · Apps for iPhone, iPad, Mac and Windows
**What:** Native Swift apps for iPhone, iPad and Mac. The Windows PC is a Base with no screens beyond pairing and status. All of them share one core library (ADR 0004).
**Prototype:** Apple Shortcuts on the iPhone, a script on the Windows laptop.
**Open questions:**
- Android at all?
**Phase:** 0 (prototype), 1 (iPhone and a Base), 2 (Windows Base, iPad) · **Status:** Agreed (challenges 10, 18)

#### G2 · My private device group
**What:** My devices join a private group by pairing. I can see every device in the group and add new ones. Removing a device:
- The others refuse to sync with it from then on.
- If it ever meets a group device again, it learns it was removed and deletes its own data.
- Before removal, the app warns me if that device holds anything no other device has.

**Why:** Connectivity between my machines without trusting a server.
**Phase:** 2 · **Status:** Agreed (challenge 14)

#### G3 · Sync only between my devices, on the same Wi-Fi
**What:** Every device keeps a shared History of changes. When two of my devices are on the same Wi-Fi, each gives the other what it is missing. There is no cloud copy, no relay and no link from outside the local network (ADR 0001).
- Satellites sync only with Bases, never with each other.
- Two Bases in different places catch up through the phone. It carries the small changes (text Memories, edits, "processed by" marks). Raw audio and photos stay on the Base that has them until the Bases meet.

**Constraints:** iPhone background sync runs when the system decides, with no guaranteed delay (section 7).
**Depends on:** G2 · **Phase:** 2 · **Status:** Agreed (challenges 8, 9, 12)

#### G4 · Choose what each device gets
**What:** Per Satellite, I choose what syncs. For example: the phone gets its Pack, and a work laptop used as a Satellite gets work Spaces only. Bases get everything.
**Why:** Privacy between parts of my life, and right-sized data per device.
**Open questions:**
- Can a Base hold only some Spaces? A work laptop that processes Captures but must not hold private Spaces doesn't fit the Base definition today. The prototype runs on exactly such a laptop.
**Depends on:** G2, C2 · **Phase:** 2 · **Status:** Agreed, one open question

#### G5 · Optional cloud member or encrypted relay
**What:** The cloud is just another member of the device group, one I can add or never add. If added, it only stores encrypted data it can't read, unless I allow it to process specific things.
**Why:** Keeps "cloud library" possible without making it the default.
**Depends on:** G2 · **Phase:** 6 · **Status:** Parked (ADR 0001)

#### G6 · Device roles: Base, Primary base, Satellite
**What:**
- **Bases** (laptop, Windows PC) hold the whole Library and process the Captures they receive.
- **The Primary base** is the one Base I've chosen to run Consolidation and assistants. I can switch it any day.
- **Satellites** (phone, iPad) capture and hold a Pack.

**Answered:** While the Primary base is off, Satellites keep capturing and any Base keeps processing; nothing gets consolidated. There can be several Bases.
**Depends on:** G2 · **Phase:** 2 · **Status:** Agreed (ADR 0002, challenges 8, 11)

#### G7 · Edits on two devices while offline
**What:** When the same item was changed on two devices before they synced, the newer edit wins. The older one is kept in History and flagged for me. Every device applies this rule the same way, because the merge rules exist once, in the shared core (ADR 0004).
**Phase:** 2 · **Status:** Agreed (challenge 18)

---

### Area H: Assistants and background work

*Mostly not challenged yet. H3 and H5 changed with the sync decisions.*

#### H1 · Assistants
**What:** An assistant is a skill that has been given a job. It bundles:
- a skill
- memory scope
- Sources
- a schedule
- a model
- a delivery channel

Example: an **investing assistant** that every morning reads news and filings about my watchlist, applies my investing skill, files a brief into my "Investing" Area, and rings the doorbell on my phone.
**Why:** One idea covers news digests, investing, health tracking, research and more.
**Depends on:** D1, D2, E1 · **Phase:** 5 · **Status:** Idea

#### H2 · Schedules and triggers
**What:** Assistants run on a schedule (every morning at 7) or on a trigger (a watched stock moves more than 5%, a new Source appears).
**Depends on:** H1 · **Phase:** 5 · **Status:** Idea

#### H3 · Assistants run on the Primary base
**What:** Background work runs on the Primary base. If it's off or asleep, the job waits and catches up. The phone never runs assistants: an iPhone can't run models in the background.
**Depends on:** H1, G6 · **Phase:** 5 · **Status:** Agreed (ADR 0002)

#### H4 · Use my own agent tools on my laptop
**What:** A background assistant on my laptop can use cloud agent tools I already have, such as Claude Code, the way Orca does it: by running the official tool on my machine with my own subscription.
**Constraints:** Anthropic only allows subscription logins for normal use of Claude Code and Anthropic's own apps. Whether many scheduled, unattended runs count as normal use is a grey area to check. Scheduled runs also use up my plan's limits. Friends always use their own subscription or API key. See [section 7](#7-known-external-constraints).
**Depends on:** H3 · **Phase:** 5 · **Status:** Idea (needs rules check)

#### H5 · Delivery channels
**What:** Results are kept as a card in the assistant's Space in my app. Away from every Base, a **doorbell** (a Telegram bot message with no content) tells me something is waiting. The result itself can only be read on a Base's Wi-Fi.
**Constraints:**
- Telegram bot chats are never end-to-end encrypted, and bots can't use secret chats.
- Apple push would need a small relay I run, because sending needs my private Apple signing key. Apple can read payloads unless they're encrypted.

**Open questions:**
- Should assistant results travel to the phone encrypted, so I can read the 7am brief on the commute? Revisit when building H5.
**Depends on:** H1 · **Phase:** 5 · **Status:** Challenged (challenge 13)

#### H6 · Safety limits for assistants running unattended
**What:** Background assistants get limited permissions by default: they read their allowed Memories, write only to their own Space, and can't send anything out or change other data without my approval.
**Why:** An assistant reading websites unattended can be manipulated by text hidden in those pages. OpenClaw's skill marketplace has shown how real this risk is ([market and SWOT](market-and-swot.md)).
**Depends on:** H1 · **Phase:** 5 · **Status:** Idea

#### H7 · Inform or act
**What:** Each assistant is clearly marked as read-and-report only, or allowed to act (send a message, place an order, create an event). Acting always needs an explicit setting, and possibly a confirmation each time.
**Open questions:**
- Should the investing assistant ever act, or strictly inform?
**Depends on:** H1, H6 · **Phase:** 5 · **Status:** Idea

---

### Area I: Privacy and trust (applies to everything)

#### I1 · Local-only items and a cloud switch per Space
**What:** Any Memory, Source, skill or Space can be marked Local-only, meaning it never goes to a cloud model or a cloud device. Each Space also has a cloud switch, off by default.
**Phase:** 1 · **Status:** Agreed (challenge 19)

#### I2 · "What left my devices" log
**What:** A readable log of every time data was sent outside my devices: to which provider, by which skill or assistant, and what was sent.
**Why:** Trust you can check, not just trust you're promised.
**Phase:** ships with the first cloud chat (phase 3) · **Status:** Agreed (challenge 19)

#### I3 · Encrypted on every device
**What:** Memory and Sources are encrypted on every device and in any sync. The prototype skips this; it runs only on my own home Wi-Fi.
**Phase:** 2 · **Status:** Agreed

#### I4 · App lock on Satellites
**What:** Face ID or a code opens the app on the phone and iPad.
**Why:** A stolen phone can't be wiped remotely (G2), so the Pack needs its own lock.
**Phase:** 1 · **Status:** Agreed (challenge 14)

#### I5 · Kept out of iCloud Backup
**What:** The app's data is excluded from iCloud Backup.
**Why:** iCloud backups are end-to-end encrypted only with Advanced Data Protection turned on. The cost: a phone lost before its next Hand-off loses those Captures.
**Phase:** 1 · **Status:** Agreed (challenge 16)

---

### Area J: Friends

*Not challenged yet.*

#### J1 · Each friend has their own vault and their own keys
**What:** Every person has a fully separate Library, devices and model keys. No shared accounts, no shared subscriptions. Kept as a constraint from day one: nothing assumes one person's data is shared.
**Phase:** 6 · **Status:** Idea

#### J2 · Share skills, Sources and assistants, never Memories by default
**What:** Friends can share skills, Source collections and assistant setups with each other. Memories stay private unless explicitly shared as part of a shared Space.
**Depends on:** J1 · **Phase:** 6 · **Status:** Idea

#### J3 · Getting the app to friends
**What:** A simple way for friends to install the app on iPhone, Mac and Windows.
**Constraints:** Sharing an iPhone app outside the App Store needs the paid Apple Developer Program (TestFlight). An app built with a free Apple account has to be reinstalled every 7 days.
**Phase:** 6 · **Status:** Idea

---

## 5. Tensions to resolve

| # | Tension | Features involved | Resolution |
|---|---------|-------------------|------------|
| T1 | **Home-network-only sync vs being outside.** | G3, G5, B3, F6 | **Decided:** sync only on the same Wi-Fi. Away from home the phone captures and waits; two Bases catch up through the phone (ADR 0001). The prototype's Waiting check tests whether this is tolerable. |
| T2 | **Privacy vs cloud models.** Any skill or assistant using Claude, GPT or Gemini sends the Memories it reads to that provider. | B1, D2, H4, I1 | **Decided:** a cloud switch per Space, off by default; Local-only items never go; the I2 log ships with the first cloud chat. |
| T3 | **Privacy vs notifications.** Push and Telegram go through outside servers. | H5 | **Decided for now:** doorbell only, no content. Revisit when building H5. |
| T4 | **Automatic vs in control.** The more automatic the filing, labelling and Space creation, the more it can get wrong without me noticing. | C2, F4, F5, C7 | **Decided:** control ranks above automatic. Filing is always visible and undoable; the prototype reviews everything. |
| T5 | **Laptop as worker vs laptop being off.** | H3, G6, C6 | **Decided:** any Base processes; the Primary base consolidates and runs assistants, and I can switch it. Jobs wait while it's off (ADR 0002). |
| T6 | **Using my subscriptions vs provider rules.** What I already pay for mostly can't be used inside my own projects. | B4, H4 | Open |
| T7 | **Unattended agents vs safety.** Assistants reading the open web on a schedule can be manipulated. | H1, H6, H7 | Open |
| T8 | **One experience everywhere vs per-platform optimization.** | A4, G1 | **Decided:** native Swift on Apple devices, one shared core everywhere (ADR 0004). |

---

## 6. Build order

Each phase is usable on its own. Phase 1 onwards only happens if the prototype's verdict is yes.

| Phase | Goal | Features |
|-------|------|----------|
| 0 | **Prototype**: two weekends to build, two weeks of use, then a verdict against five checks. See the [prototype](prototype.md). | Subsets of F1, F3, F4, F5, F6, C1, C2, C5, C7, B3, B5 |
| 1 | **Capture and memory, for real**: a native iPhone app and one Base | F1–F5, C1, C2, C5 (basic), C7, A4–A6, B1 (local), I1, I4, I5 |
| 2 | **My devices**: shared core, pairing, Wi-Fi sync, roles, Windows Base, iPad | G1–G4, G6, G7, B3, F6, I3 |
| 3 | **Skills, Sources and cloud chat** | D1–D4, E1, E2, B1 (cloud), B2, I2 |
| 4 | **Full Library**: distillation, Packs, Consolidation | C3, C4, C5 (full), C6 |
| 5 | **Assistants**, starting with the investing assistant | H1–H7, D5 |
| 6 | **Friends, sharing, challenge mode** | J1–J3, D6, E3, A1–A3, B4, G5 |

---

## 7. Known external constraints

The first six rows were checked on 2 December 2026, the rest on 2–3 December 2026. These change often, so re-check before building on them.

| Topic | What we know | Source |
|-------|--------------|--------|
| Claude subscription in my own projects | Subscription sign-in is only for Claude Code and Anthropic's own apps. Third-party developers may not offer a Claude.ai login or route requests through users' plans. Use an API key. | [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance) |
| Gemini subscription in my own projects | Reusing the Gemini CLI's Google login in third-party software breaks Google's terms. Account suspensions have been reported. Use a Gemini API key. | [Gemini CLI terms](https://www.geminicli.com/docs/resources/tos-privacy) |
| ChatGPT subscription in my own projects | "Sign in with ChatGPT" lets Plus and Pro users spend their plan in approved apps (open-source projects and selected partners). Business/Team plans aren't mentioned. | [OpenAI Sign in with ChatGPT](https://developers.openai.com/siwc/quickstart) |
| NotebookLM | No official API for the free and Pro versions. NotebookLM Enterprise (Google Cloud) has one. Unofficial libraries exist but carry account risk. | [NotebookLM Enterprise API client](https://github.com/K-dash/nblm-rs) |
| Orca | A desktop app that runs official agent tools (Claude Code, Codex and others) side by side, using your own subscriptions, with a mobile companion app. | [Orca on GitHub](https://github.com/stablyai/orca) |
| PocketPal (reference app) | Open source (MIT), local models on the phone. No automatic check of what fits the device. Voice: on-device Whisper for listening, on-device neural voices for speaking, and hands-free voice conversation in the paid Plus version. | [PocketPal AI](https://github.com/a-ghorbani/pocketpal-ai) |
| iPhone background work | Refresh tasks get about 30 seconds when the system chooses; longer processing tasks run only while the phone is idle; background push is rate-limited and not guaranteed. So background sync is possible but opportunistic. Background GPU work is refused on iPhone. Not confirmed: whether any iPhone gets background GPU access in iOS 27. | [Choosing background strategies](https://developer.apple.com/documentation/backgroundtasks/choosing-background-strategies-for-your-app) · [Metal in the background](https://developer.apple.com/documentation/metal/preparing-your-metal-app-to-run-in-the-background) |
| Local network on iPhone | Needs the Local Network permission, asked in the foreground. Multipeer Connectivity is deprecated; Apple recommends the Network framework with QUIC/TLS and certificates exchanged at pairing. | [TN3179](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy) · [TN3213](https://developer.apple.com/documentation/technotes/tn3213-moving-from-multipeer-connectivity-to-network-framework) |
| Reaching home from outside | An iPhone runs one VPN at a time, so the app's own tunnel would clash with Tailscale or a work VPN. Not confirmed: whether App Review treats a private tunnel to my own Mac as a "VPN service" (guideline 5.4). | [NEVPNManager](https://developer.apple.com/documentation/networkextension/nevpnmanager/isenabled) |
| Apple push notifications | Apple can read payloads unless they're encrypted first. Sending needs the developer's private signing key, so a self-built app needs a small relay to send pushes. | [Generating a remote notification](https://developer.apple.com/documentation/usernotifications/generating-a-remote-notification) · [Token-based connection](https://developer.apple.com/documentation/usernotifications/establishing-a-token-based-connection-to-apns) |
| Telegram bots | Bot chats are ordinary cloud chats, not end-to-end encrypted. Only users can start secret chats, so bots can't use them. | [Telegram FAQ](https://telegram.org/faq) · [messages.requestEncryption](https://core.telegram.org/method/messages.requestEncryption) |
| Apple's on-device model | Runs on recent iPhones, M1-or-later iPads and Macs, OS 26 or later. Window of 4,000–8,000 tokens depending on device. Structured output, tool calling and a tagging mode. 16 languages including German. Rate-limited in the background. Not on devices bought in mainland China. | [TN3193](https://developer.apple.com/documentation/technotes/tn3193-managing-the-on-device-foundation-model-s-context-window) · [Apple support 121115](https://support.apple.com/121115) |
| Apple speech-to-text | SpeechTranscriber runs entirely on device; language files download once. Apple publishes no language list, so check at runtime. | [SpeechTranscriber](https://developer.apple.com/documentation/speech/speechtranscriber) |
| App Store and model downloads | Model weights are data, not code (interpretation; no guideline says so outright). A download needed on first launch must show its size and ask first (4.2.3). The Mac App Store is stricter about downloads that add functionality (2.4.5). | [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) |
| Shortcuts automations | On current iOS, a Wi-Fi-triggered automation can run without asking. Older versions always asked. | [Shortcuts automations](https://support.apple.com/guide/shortcuts/apdfbdbd7123/) |
| Ollama on Windows | Uses Intel's built-in graphics through Vulkan, but skips integrated graphics unless `OLLAMA_IGPU_ENABLE=1` is set. Ollama's own text-to-speech runs only on Apple Silicon Macs. | [Ollama GPU docs](https://docs.ollama.com/gpu) · [Notebookcheck](https://www.notebookcheck.net/Ollama-for-Mac-Local-text-to-speech-now-available-in-German-too.1435014.0.html) |
| My laptop, measured 3 Dec 2026 | HP ProBook 460 G11, Core Ultra 7 155U, 32 GB RAM, no separate graphics card. Tokens per second, reading 1,300 tokens / writing: Qwen3.5 4B on the processor 58 / 11.8, on the graphics chip 66 / 6.5; Qwen3.5 9B on the processor 29 / 7.1, on the graphics chip 75 / 5.3. Loading onto the graphics chip took 30–53 seconds. | Own measurement · [Qwen3.5 in Ollama](https://ollama.com/library/qwen3.5) |

---

## 8. Perspectives to grill from

Use these to challenge each feature. One perspective per pass.

1. **Me, outside with no signal.** Does this still work? Is it fast enough while walking?
2. **A non-technical friend.** Would they understand it without help? Would they trust it?
3. **The privacy skeptic.** Exactly what leaves the device, when, and who could read it?
4. **The attacker.** How could a web page, a shared Source or a stolen phone abuse this?
5. **The battery and storage.** What does this cost the phone every day?
6. **The wallet.** What does this cost per month in API fees or subscription limits?
7. **The provider's lawyer** (Anthropic, OpenAI, Google, Apple). Is this within the terms?
8. **The App Store reviewer.** Would Apple accept this app?
9. **Future me, two years and 50,000 Memories later.** Does it still stay clean and fast?
10. **The builder.** Is this worth building now, or is it a phase-6 idea dressed up as phase 1?
11. **The competitor.** Does PocketPal, ChatGPT, Obsidian, OpenClaw or Mem already do this well enough? What's actually different? See [market and SWOT](market-and-swot.md).

---

## 9. Challenge log

Add a row for every challenge. Keep resolved rows. They explain why things are the way they are. Rows 1–20 come from the grilling on 2–3 December 2026.

| # | Feature | Raised by / perspective | Challenge | What would change my mind | Response | Status |
|---|---------|-------------------------|-----------|---------------------------|----------|--------|
| 1 | A1–A3 | Grilling · the builder (10) | The device-aware catalog solves a friend's problem, not mine. I can pick a model by hand. | Friends join earlier than phase 6. | v1 is for me only. A1–A3 moved to phase 6. | Changed the feature |
| 2 | Phase 0 | Grilling · the competitor (11) | Local chat already exists (PocketPal, LM Studio, Ollama, Apple's model). The differentiator is memory organized by Space. | The prototype shows I don't capture or come back to Memories. | Capture → memory comes first. Phase 0 is now a prototype that tests it. | Changed the feature |
| 3 | Principles | Grilling · the builder (10) | Every tension is a collision between principles, with no rule for which wins. | — | Principles ranked; "Within the rules" became a hard rule. | Changed the feature |
| 4 | Principle 5 | Grilling · future me (9) | "Same memory everywhere" contradicts C4, G4 and G6. | — | Reworded: same way of working; each device holds what it's allowed and can afford, and says when something isn't there. | Changed the feature |
| 5 | C1, C3, E1 | Grilling · domain model | "Memory" meant three things: raw capture, single facts, and my own distilled thinking. | — | Capture, Memory and Source are separate ([glossary](../CONTEXT.md)). | Changed the feature |
| 6 | F4 | Grilling · the builder (10) | To-dos, reminders, contacts and expenses are each a product of their own. | — | The app owns Memories and To-dos; reminders and contacts go to Apple's apps; expenses parked. | Changed the feature |
| 7 | C2, H1 | Grilling · domain model | "Project" was used for ongoing things like Investing, which PARA calls an Area. | — | Space is the umbrella word; Archived is a state. | Changed the feature |
| 8 | G3, G6 | Grilling · the builder (10) | G3 described a mesh, G6 a hub. Two different architectures. | — | Every device keeps a shared History; Bases hold everything; Satellites sync only with Bases (ADR 0001). | Changed the feature |
| 9 | G3 | Grilling · me outside (1) | Same-Wi-Fi sync means the morning brief and outside Captures wait until home. | The prototype's Waiting check fails. | Accepted the delay for privacy (ADR 0001). | Answered |
| 10 | G1 | Grilling · the builder (10) | A full Windows app is a second codebase, while the PC is best used as a worker. | — | Windows is a Base with no screens beyond pairing and status, moved to phase 2. | Changed the feature |
| 11 | G6, C6 | Grilling · domain model | Two Bases rewriting the same Brief apart would force one result to be thrown away. | — | Any Base processes; only the Primary base consolidates (ADR 0002). | Changed the feature |
| 12 | G3 | Grilling · me outside (1) | Two Bases in different places never meet on the same Wi-Fi. | — | The phone carries small changes between them; raw media waits. | Changed the feature |
| 13 | H5 | Grilling · the privacy skeptic (3) | Notifications pass through Apple or Telegram, and with Wi-Fi-only sync the content can't follow. | Reading assistant results on the go turns out to matter. | Doorbell only for now; revisit when building H5. | Open |
| 14 | G2 | Grilling · the attacker (4) | A stolen phone can't be wiped remotely with Wi-Fi-only sync. | — | Removal rules in G2, app lock (I4), warning before removing a device that holds unique data. | Changed the feature |
| 15 | F1, F2 | Grilling · the privacy skeptic (3) | Photos saved to the Photos library get uploaded by iCloud Photos; voice notes away from a Base were unreadable. | — | App photos stay in the app; a live transcript on the phone. | Changed the feature |
| 16 | C4, I5 | Grilling · future me (9) | Before and after Hand-off, one device can hold the only copy. | — | Spare copies on the phone; app data kept out of iCloud Backup. | Changed the feature |
| 17 | C3 | Grilling · domain model | A Brief edited by hand would be overwritten at the next rebuild. | — | Briefs aren't edited directly; changes become Memories. | Changed the feature |
| 18 | G1, G7 | Grilling · the builder (10) | Merge rules written twice (Swift and Windows) would drift until devices disagree. | — | One shared core library (ADR 0004). | Changed the feature |
| 19 | B1, I1, I2 | Grilling · the privacy skeptic (3) | Cloud chat sends Memories to the provider. | — | Cloud switch per Space, off by default; Local-only never goes; I2 ships with the first cloud chat. | Changed the feature |
| 20 | A5, ADR 0003 | Grilling · the builder (10) | Two Bases using different models would label the same Capture differently. | — | Both Bases process with the same open model. | Changed the feature |

**Status values:** `Open`, `Answered`, `Changed the feature`, `Dropped the feature`, `Parked`

---

## 10. Glossary

The glossary lives in [CONTEXT.md](../CONTEXT.md), so it has one home. Its terms: Library, Capture, Memory, Source, To-do, Summary, Brief, Ask, Local-only, Space, Project, Area, Resource, Archived, Device group, Base, Primary base, Satellite, Pack, Spare copy, History, Hand-off, Processing, Consolidation, Doorbell.

---

## 11. Change history

| Date | Change |
|------|--------|
| 2026-12-02 | v0.1: first version, captured from the concept conversation |
| 2026-12-03 | v0.2: foundation decided through grilling. Principles ranked and reworded; Capture, Memory, Source and Space defined; sync model and device roles decided (ADR 0001–0004); new build order with a prototype as phase 0; voice mode (B5), app lock (I4) and backup exclusion (I5) added; "To verify" facts checked in section 7; challenge log filled |
| 2026-12-03 | Moved into the central Companion doc; this folder keeps reference copies in Markdown |
