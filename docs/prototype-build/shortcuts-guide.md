# Shortcuts guide: the phone side of the prototype

> **Since 11 December 2026 the [phone app](phone-app.md) replaces these Shortcuts.** Keep this guide as a backup. If you use it, the Base serves HTTPS now: use `https://` in every URL, and trust the home certificate on the phone first (phone app guide, step 1).

Read this when you build the iPhone side (tickets 09 and 10). It covers the three Shortcuts, the Hand-off automation, and how to build them on the Mac. Set up the Base first ([Mac runbook](runbook-mac.md)): you need its address and the token. The Base is now the Mac, so wherever this guide says "laptop", use the Mac and its address.

## What you build

| Item | Starts from | Calls on the laptop |
| --- | --- | --- |
| **Capture by voice** | Action Button or a widget | nothing: saves to the phone only |
| **Capture by text** | a widget or Siri | nothing: saves to the phone only |
| **Hand-off** automation | joining home Wi-Fi | `POST /api/captures` once per waiting Capture |
| **Ask by voice** | a widget or Siri, at home | `GET /api/spaces`, `POST /api/ask/preload`, `POST /api/ask` |

Every call carries the header `X-Onsaemiro-Token: <token>`. The address is `http://<laptop-home-ip>:8765`, for example `http://192.168.1.20:8765`. Health (`GET /api/health`) is the only call that works without the token: open it in Safari on the phone to see that the laptop answers.

**Where Captures wait.** Captures wait as files in one folder on the phone: `On My iPhone › Onsaemiro › Outbox`. Do not use iCloud Drive for this folder: iCloud Drive uploads the files to Apple's cloud, and the prototype keeps everything on your own devices. A file's name (without its extension) is the Capture's id. Its creation date is the time you made it. A `.m4a` file is a voice Capture and a `.txt` file is a typed one.

## Build on the Mac, use on the iPhone

You can build all three Shortcuts on the Mac with a keyboard and a large screen. iCloud then syncs them to the iPhone.

1. Sign in to the Mac and the iPhone with the same Apple ID.
2. On both, turn on iCloud sync for Shortcuts. On the iPhone: Settings › [your name] › iCloud › Show All › Shortcuts. On the Mac: Shortcuts › Settings › General › Sync with iCloud.
3. On the Mac, open the Shortcuts app and build **Capture by voice**, **Capture by text** and **Ask by voice** as described below.
4. Wait a minute, then open Shortcuts on the iPhone. The three Shortcuts are there.

Some steps can only be done on the iPhone:

- **The Outbox folder.** The Mac cannot see `On My iPhone`. On the iPhone, open each Capture Shortcut and pick the folder in its *Save File* action, and in the Hand-off automation's *Get Contents of Folder* action.
- **The Hand-off automation.** Personal automations ("When I join Wi-Fi") exist only on the iPhone. Build it there (step 4 below).
- **Action Button and widgets.** Assign them on the iPhone.
- **Microphone permission.** The first run of each Shortcut on the iPhone asks for it. Allow it.

The token travels inside the Shortcuts through iCloud sync. The token works only on your home Wi-Fi, so this risk is small. Your Captures never go through iCloud, because they stay in `On My iPhone`.

You can also use the Mac to check the laptop before you touch the phone. In Terminal on the Mac, while both are on home Wi-Fi:

```sh
curl http://192.168.1.20:8765/api/health
curl -H "X-Onsaemiro-Token: <token>" http://192.168.1.20:8765/api/spaces
```

## One-time preparation on the iPhone

1. Open the Files app › Browse › On My iPhone. Make a folder `Onsaemiro` and inside it a folder `Outbox`.
2. Note the laptop's address and the token from `onsaemiro.yaml` on the laptop.

## 1. Capture by voice (ticket 09)

Make a new Shortcut named **Capture by voice** with these actions:

1. **Record Audio.** Audio Quality: Normal. Start Recording: Immediately. Finish Recording: On Tap.
2. **Format Date.** Date: Current Date. Format: Custom, `yyyyMMdd-HHmmss`.
3. **Random Number** between 1000 and 9999.
4. **Text:** `v-[Formatted Date]-[Random Number]` (insert the two variables). This is the Capture id.
5. **Set Name** of *Recorded Audio* to the Text from step 4. Keep the extension (`.m4a`).
6. **Save File.** File: *Renamed Item*. Turn off *Ask Where to Save*. Destination: `On My iPhone › Onsaemiro › Outbox` (pick it on the iPhone).
7. Optional: **Show Notification** "Captured".

Assign it to the Action Button (Settings › Action Button › Shortcut) or add a Shortcuts widget to the Home Screen or Lock Screen.

The Shortcut needs no signal: it only saves a file on the phone.

## 2. Capture by text (ticket 09)

Make a new Shortcut named **Capture by text**:

1. **Ask for Input.** Input type: Text. Prompt: "Capture".
2. **Format Date** and **Random Number** as in Capture by voice.
3. **Text:** `t-[Formatted Date]-[Random Number]`.
4. **Text:** the *Provided Input*.
5. **Set Name** of the Text from step 4 to `[id from step 3].txt`.
6. **Save File** to `On My iPhone › Onsaemiro › Outbox`, *Ask Where to Save* off.

Capture and Ask are separate Shortcuts, so a note is never mistaken for a question.

## 3. Hand-off automation (ticket 09)

Build this on the iPhone: Shortcuts › Automation › New Automation › **Wi-Fi** › choose your home network › **Run Immediately** (not "Run After Confirmation") › New Blank Automation.

1. **Get Contents of Folder:** `On My iPhone › Onsaemiro › Outbox`.
2. **Repeat with Each** item in *Contents of Folder*:
   1. **Get Details of Files:** *Name* of *Repeat Item* → this is the capture id.
   2. **Get Details of Files:** *File Extension* of *Repeat Item*.
   3. **Get Details of Files:** *Creation Date* of *Repeat Item*.
   4. **Format Date:** *Creation Date*, Format **ISO 8601**, *Include ISO 8601 Time* on. This gives `2026-12-14T08:30:00+01:00`, with the phone's offset.
   5. **If** *File Extension* is `txt`:
      - **Get Text from Input** of *Repeat Item*.
      - **Get Contents of URL**: `http://<laptop-ip>:8765/api/captures`, Method **POST**, Header `X-Onsaemiro-Token` = token, Request Body **Form**: `capture_id` = Name, `kind` = `text`, `captured_at` = Formatted Date, `text` = Text.
   6. **Otherwise:**
      - **Get Contents of URL**: the same URL, method and header, Request Body **Form**: `capture_id` = Name, `kind` = `voice`, `captured_at` = Formatted Date, `audio` = **File** › *Repeat Item*.
   7. **End If.**
   8. **Get Dictionary Value** `result` from *Contents of URL*.
   9. **If** *Dictionary Value* is `stored` **or** `duplicate` (use two Ifs, or "has any value" with a Text match): **Delete Files** *Repeat Item*, with *Confirm Before Deleting* off.
3. **End Repeat.**

How it stays safe:

- The laptop answers `stored` the first time and `duplicate` after that. The phone deletes a Capture only on one of these two answers.
- If the laptop sleeps or is off, *Get Contents of URL* fails and the automation stops. The Captures stay in the Outbox and go through on the next Hand-off. To send them earlier, run the automation by hand when the laptop is awake.
- If a transfer breaks midway, the next Hand-off sends the Capture again, and the laptop stores it once.

## 4. Ask by voice (ticket 10)

Make a new Shortcut named **Ask by voice**. It works only at home.

1. **Get Network Details:** *Network Name* of Wi-Fi.
2. **If** *Network Name* is not your home network: **Speak Text** "You are not on home Wi-Fi, so I cannot reach the laptop." then **Stop This Shortcut**. **End If.**
3. **Get Contents of URL:** `http://<laptop-ip>:8765/api/spaces`, Method GET, Header `X-Onsaemiro-Token`.
4. **Get Dictionary Value** `spaces`.
5. **Choose from List** with **Repeat with Each** › *Get Dictionary Value* `name` (build a list of names), then find the chosen Space's `id`. A simpler way: make a **Dictionary** action by hand that maps each Space name to its id (copy them from `/api/spaces`), **Choose from List** of its keys, then **Get Dictionary Value** for the chosen key. Update it when you add a Space.
6. **Format Date** (`yyyyMMddHHmmss`) and **Text** `phone-[Formatted Date]` → the conversation id.
7. **Get Contents of URL:** `.../api/ask/preload`, Method POST, Header token, Request Body **JSON**: `space_id` = the id, `conversation_id` = the Text from step 6. The laptop starts to read the Space while you speak.
8. **Record Audio:** Start Immediately, Finish On Tap.
9. **Get Contents of URL:** `.../api/ask`, Method POST, Header token, Request Body **Form**: `space_id`, `conversation_id`, `channel` = `phone`, `mode` = `spoken`, `audio` = File › *Recorded Audio*.
10. **Get Dictionary Value** `answer`, then **Speak Text** *Dictionary Value*. If your iOS version lets you set the language from a variable, use the `language` value from the same answer. Otherwise leave the language on its default.

What the phone says when the laptop cannot be reached:

- Not on home Wi-Fi: the Shortcut says so in step 2.
- On home Wi-Fi but the laptop is asleep or off: Shortcuts shows its own error, "Could not connect to the server". Shortcuts has no way to catch this error, so this is the prototype's plain message for "the laptop is asleep".

To ask a follow-up question, run the Shortcut again. Each run is a new conversation.

## Checks

Ticket 09:

- [ ] Put the phone in flight mode, make one voice and one text Capture, turn flight mode off at home: both arrive on the laptop's review page after Processing.
- [ ] With the laptop asleep, make a Capture and join home Wi-Fi: it stays in the Outbox. Wake the laptop and run the automation: it arrives.
- [ ] Turn off the *Delete Files* action, make one Capture, run the automation twice, then turn *Delete Files* on again: the laptop stores the Capture once (the review page shows it once).

Ticket 10:

- [ ] From another room, ask one question in English and one in German: the phone speaks both answers.
- [ ] Off home Wi-Fi, the Shortcut says that it cannot reach the laptop.
