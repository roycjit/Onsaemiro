# Onsaemiro for iPhone (native app)

First slice of the native SwiftUI iPhone app in `ios/`: pair with the Base,
keep a Pack offline, ask grounded Quick chat questions with Apple's on-device
model or the Base's local model, and queue text and voice Captures offline.
It is built in slices; the phone web app (PWA) described in the
[phone app guide](../docs/prototype-build/phone-app.md) remains the stable
app for the full daily loop.

iPhone only, iOS 26.0 minimum, Swift 6, bundle id `com.onsaemiro.ios`, no
third-party Swift packages.

## Prerequisites

- Xcode 27.3 with an iOS 27.3 simulator (for example `iPhone 18 Pro`).
- A physical iPhone on iOS 26 or later needs Apple Intelligence enabled to use
  the **This iPhone** chat engine.
- A running Base over HTTPS (the same Base the PWA uses).
- No Go toolchain is needed for the iOS app; the embedded tunnel is only for
  the Mac app.
- If `xcode-select` points at CommandLineTools, use `DEVELOPER_DIR` as shown
  below, or point it at Xcode once:

```sh
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
# or
sudo xcode-select -s /Applications/Xcode.app
```

## Build and test (simulator)

Run from the repository root:

```sh
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
xcodebuild test -project ios/Onsaemiro.xcodeproj -scheme Onsaemiro \
  -destination 'platform=iOS Simulator,name=iPhone 18 Pro' \
  -derivedDataPath "${TMPDIR%/}/onsaemiro-ios-dd"
xcodebuild build -project ios/Onsaemiro.xcodeproj -scheme Onsaemiro \
  -destination 'platform=iOS Simulator,name=iPhone 18 Pro' \
  -derivedDataPath "${TMPDIR%/}/onsaemiro-ios-dd"
```

To run one test class, add `-only-testing:OnsaemiroTests/<Class>`.

## Run in the simulator

```sh
xcrun simctl boot "iPhone 18 Pro" || true
open -a Simulator
xcrun simctl install booted "${TMPDIR%/}/onsaemiro-ios-dd/Build/Products/Debug-iphonesimulator/Onsaemiro.app"
xcrun simctl launch booted com.onsaemiro.ios
```

The app opens on the onboarding screen **Connect your Base**.

## Run on a physical iPhone

1. On the iPhone, turn on Developer Mode under **Settings → Privacy & Security →
   Developer Mode** and restart when asked.
2. Open `ios/Onsaemiro.xcodeproj` in Xcode, select the **Onsaemiro** scheme and
   your iPhone as the run destination, choose a signing team under **Signing &
   Capabilities** (automatic signing), then Run.
3. Trust the developer if iOS asks after the first install.

Without Developer Mode and a signing team, use the simulator.

## Pair with your Base

1. Make sure the Base is running over HTTPS.
2. In Onsaemiro on the Mac, click **Connect iPhone**. It shows a QR code and an
   8-character pairing code underneath (shown as `XXXX-XXXX`). Codes expire
   after 5 minutes.
3. In the iPhone app's onboarding screen, enter the Base address and code, or on
   a device tap **Scan QR code** and scan the Mac's QR code.
   - Simulator: use `https://127.0.0.1:8765` (the Base on the same Mac).
   - Device: use the home Wi-Fi address `https://<mac-ip>:8765`, or the
     Tailscale URL `https://<machine>.<tailnet>.ts.net` shown in the Connect
     iPhone sheet (Tailscale must be on for the iPhone).
4. Tap **Connect**.
   - For loopback, private/LAN and other local hosts, the app fetches
     `/pair/ca.pem` while pairing, validates the Base's certificate chain
     against that home CA, stores the pin in the Keychain, and only then claims
     the one-time code. No system certificate profile is needed for the native
     app.
   - Tailscale `.ts.net` and other public hostnames use normal iOS system
     trust.
   - If a pinned Base later presents a changed or untrusted certificate, the app
     refuses the connection and tells you to **Forget Base and pair again**; it
     does not silently re-pin.
5. Pairing stores a per-device token, introduces the device to the Base,
   refreshes the Pack and flushes waiting Captures for that Base origin.

The token and pinned CA are stored in the Keychain
(`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`). The Base URL and
preferences are in UserDefaults; the Pack and Capture outbox are under
Application Support with atomic writes. Outbox items are bound to the
normalized Base origin and are never uploaded to a different Base.

## What works in this slice

- **Capture**: text and voice Captures save to a local outbox first, even when
  offline. The outbox flushes oldest first on save, when the app becomes
  active, when connectivity returns, every 30 seconds while active, and via
  **Flush now**. A Capture rejected by the Base (HTTP 400/422) stays marked
  **Rejected** with its reason and a **Delete** button; network failures keep it
  waiting and retry under the same id; a 401 stops the flush and shows the
  reconnect banner. Captures bound to another Base stay on the phone.
- **Ask (Quick chat)**: grounded in the Pack, with **All Spaces** or one Space.
  - **This iPhone** uses Apple's on-device Foundation Model
    (`SystemLanguageModel`) only, answers from the Pack with Memory/Brief
    sources, refuses when the Pack does not cover the question, and shows why
    when Apple Intelligence is unavailable.
  - **Base** asks the Base's local model over `POST /api/ask` and shows the
    Memories used.
  - There is no cloud option or automatic cloud fallback. Chat history is kept
    only for the app session.
- **Pack**: sync from `GET /api/pack`, then browse Spaces, Briefs, Memories and
  To-dos offline, search the Pack locally, and see last sync time, counts and
  any 5 MB truncation note. Refresh on pull, on foreground and when
  connectivity returns; a failed refresh keeps the old Pack.
- **Settings**: Base address/device, **Reconnect**, **Forget Base**, Pack
  stats and **Refresh Pack**, default chat engine with availability, outbox
  counts and **Flush now**. **Forget Base** clears the token, CA pin and Pack;
  with waiting Captures you choose **Forget Base & Delete Waiting Captures** or
  **Keep Waiting Captures** (kept ones stay bound to the old Base origin until
  that Base is paired again).

## Privacy

- No analytics, no telemetry, no cloud Ask, and no Apple Private Cloud Compute.
  **This iPhone** uses `SystemLanguageModel` on-device only and performs no
  network I/O. No models are downloaded.
- The app contacts only the paired Base, using these endpoints:
  - `GET /api/health`
  - `GET /pair/ca.pem`
  - `POST /api/pair/claim`
  - `POST /api/client/hello`
  - `GET /api/pack`
  - `POST /api/captures`
  - `POST /api/ask` and `POST /api/ask/preload` (Base engine only)
- `use_cloud` is never sent. Pack and Capture content are not logged.

## Not built yet

The PWA remains the stable fallback for the rest of the daily loop. Not in this
native slice yet:

- Review (approve, move, edit or delete filed items)
- online **Search** tab (Pack tab search covers only the phone Pack)
- To-dos editing (To-dos are read-only in the Pack)
- Report
- photo Capture
- voice questions and spoken answers / TTS
- a downloadable on-phone model
- full sync or chat history sync beyond the whole-Pack snapshot
- cloud context handoff and background upload

## Manual verification checklist

Use a test or synthetic Library when automating; pairing and on-device chat are
manual checks for the owner.

- [ ] Fresh install opens the **Connect your Base** onboarding screen without
      crashing.
- [ ] Pair with the Mac's **Connect iPhone** code (`https://127.0.0.1:8765` in
      the simulator; LAN `https://<mac-ip>:8765` or Tailscale URL on a device,
      or scan the QR). Pairing succeeds, survives relaunch, and local hosts need
      no system certificate profile.
- [ ] Pack syncs; Spaces, Briefs, Memories and To-dos browse; Pack search finds
      a Memory, Brief item or To-do; with the Base unreachable the saved Pack
      still browses.
- [ ] **This iPhone** answers an answerable question from the Pack with a
      cited source and refuses an unanswerable question ("The Pack does not
      contain the answer.").
- [ ] Offline Pack + Apple chat: turn off Wi-Fi/cellular (or stop the Base);
      Pack browsing and **This iPhone** chat still work; **Base** reports
      unavailable.
- [ ] Offline Capture → reconnect → sent: offline, save a text Capture and
      record a voice Capture; both show Waiting and survive relaunch; reconnect
      (or **Flush now**); the outbox empties and the Base receives each once.
- [ ] Rejected item Delete: a Capture rejected by the Base (HTTP 400/422) shows
      Rejected with its reason and **Delete**; Delete removes it.
- [ ] **Base** engine answers a question from the Base's local model and shows
      the Memories used; no cloud fallback.
- [ ] Forget Base keep/delete captures: with waiting Captures, **Forget Base**
      offers keep and delete. Keep returns to onboarding and shows the waiting
      captures; Delete clears them. Kept Captures upload only if that Base is
      paired again.
- [ ] Reconnect banner: revoke the iPhone in the Mac app's device list and bring
      the app to the foreground; the persistent banner offers **Reconnect**,
      while Pack browsing, **This iPhone** chat and Capture queueing still
      work. Reconnecting clears the banner and keeps the Pack and outbox.
