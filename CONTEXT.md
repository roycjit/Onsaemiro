# Personal AI companion

A private companion that turns what I capture into organized memory and runs on my own devices, which sync only with each other.

## Capturing and distilling

**Library**:
Everything in my Device group: Captures, Memories, Sources, To-dos, Summaries and Briefs.
_Avoid_: vault, knowledge base, database

**Capture**:
Anything I put in (a voice note, a photo, a typed line, something shared from another app), kept exactly as it came in. A Capture is never edited.
_Avoid_: raw memory, L0 memory, note, entry

**Memory**:
One distilled, labelled item that came out of a Capture: a fact, a preference, a decision or an idea. It has one home Space, can be linked to others, and can be edited.
_Avoid_: item, chunk, note, "fact" as the name for all of them, "reference" as a kind of Memory

**Source**:
Material someone else wrote, such as a PDF, a web page, a video or a photographed book page, kept to read and cite but never changed. A Capture of someone else's words becomes a Source, not Memories.
_Avoid_: reference, attachment, document

**To-do**:
A next action that belongs to a Space and is either open or done. A To-do is not a Memory.
_Avoid_: task, action item

**Summary**:
A short write-up of one topic, rebuilt from several Memories. It is derived, never a Memory itself.
_Avoid_: L2, digest

**Brief**:
A one-page picture of a Space (its goal, current state, decisions, open questions and preferences), rebuilt from that Space's Memories. It is never edited directly: a change I make to a Brief is saved as a Memory, and the Brief is rebuilt.
_Avoid_: L3, project summary, overview

**Ask**:
A question I put to the Library, typed or spoken, answered from my Memories. An Ask is never filed as a Capture.
_Avoid_: query, prompt

**Local-only**:
A mark on an item that keeps it away from every cloud model, even in a Space that allows cloud models.
_Avoid_: private, secret

## Organizing

**Space**:
Whatever Captures, Memories, chats, skills and assistants are filed under: a Project, an Area or a Resource. Any Space can be archived.
_Avoid_: "project" for the general case, context, task, folder, workspace

**Project**:
A Space with a goal and an end, such as a kitchen renovation.
_Avoid_: calling ongoing things projects

**Area**:
A Space for an ongoing responsibility with no end, such as Health or Investing.

**Resource**:
A Space for a topic I collect reference material on.

**Archived**:
The state of a Space I'm no longer working in. Any Space can be archived; it is not a fourth kind of Space.
_Avoid_: Archive as a kind of Space

## Devices and sync

**Device group**:
My own paired devices, which sync only with each other. Every person has their own.
_Avoid_: account, cluster

**Base**:
A device that holds the whole Library and processes Captures, such as my laptop or my Windows PC.
_Avoid_: home base, server, node, worker

**Primary base**:
The one Base I have chosen to run Consolidation and assistants. I can switch it at any time.
_Avoid_: home base, master, main device

**Satellite**:
A device I carry that captures and holds only a Pack, such as my phone or iPad. Apart from a live transcript while I record, it leaves all Processing to a Base.
_Avoid_: client, mobile device

**Spare copy**:
A raw Capture a Satellite keeps after Hand-off, deleted oldest first when the device needs the room.

**Pack**:
The part of my Memories and Briefs a Satellite holds: what matters for active Spaces, within that device's size limit.
_Avoid_: distilled pack, offline pack, cache

**History**:
The shared record of every change (each Capture, Memory and edit) that two of my devices compare and complete whenever they are on the same Wi-Fi.
_Avoid_: ledger, blockchain, chain

**Hand-off**:
A Satellite giving its new Captures to a Base. After a Hand-off, the Base holds the original.

**Processing**:
Turning a Capture into Memories by transcribing, splitting, labelling and filing it. Any Base can do it.

**Consolidation**:
Reworking what is already stored: merging duplicates, settling contradictions, letting stale Memories fade and rebuilding Briefs. Only the Primary base does it.
_Avoid_: sleep job, nightly job, cleanup

**Doorbell**:
A notification that only says something new is waiting, with none of the content.
