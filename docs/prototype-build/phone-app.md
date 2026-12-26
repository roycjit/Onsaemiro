# Phone app guide

Read this to install the Onsaemiro app on the iPhone. The quickest path is the Mac app's **Connect iPhone** button: scan the QR code with the Camera app, let the one-time pairing code exchange for a device token automatically, then add the page to the Home Screen. No token copy-paste is needed. It needs Tailscale (embedded in the Mac app) or the home Wi-Fi certificate from `make_certs.py`; do the [Mac runbook](runbook-mac.md) first.

For Android, see the [Android test build](../../prototype/android/README.md): a small sideloadable APK that wraps the same phone web app.

The app is a web app that the Mac serves. It has 4 tabs: Capture, Review, Ask and Search. Capture works everywhere, also offline. The other tabs need the Base (home Wi-Fi or Tailscale). The validation Report is under Settings → Validation report.

## 1. Trust the home certificate (once)

1. On the Mac, open `prototype/certs` in the repository in Finder.
2. AirDrop `onsaemiro-ca.cer` to the iPhone. Do not send `onsaemiro-ca-key.pem`.
3. On the iPhone, tap **Allow**, then close the message. iOS keeps the file as a downloaded profile.
4. Open **Settings › General › VPN & Device Management**. Tap **Onsaemiro home CA**, then **Install**, and enter the passcode.
5. Open **Settings › General › About › Certificate Trust Settings**. Turn on **Onsaemiro home CA**, then tap **Continue**.

Warning: install only this file. The authority key stays on the Mac.

## 2. Add the app to the Home Screen

1. On home Wi-Fi, open Safari and go to `https://<Mac address>:8765/app/`. Safari must show the page without a warning. If it shows a warning, do step 1 again.
2. Tap **Share**, then **Add to Home Screen**, then **Add**.
3. Open **Onsaemiro** from the Home Screen. Do not use the Safari tab from now on: the Home Screen app has its own storage.

## 3. Connect

**Automatic (recommended):** in Onsaemiro on the Mac open **Connect iPhone** (toolbar phone icon or `⌘I`), scan the QR code with the iPhone Camera, and let Safari pair automatically. If the Home Screen app later asks to connect, tap **Base address & settings** and enter the short code shown under the QR in **Settings → Connection → Pairing code**.

**Manual fallback:** copy the `token` value from `onsaemiro.yaml` on the Mac, paste it into the token field, and tap **Connect**. The app opens on Capture, and the header shows **At home**.

## 4. Allow the microphone

1. Tap the record button. iOS asks for the microphone: tap **Allow**.
2. Tap again to save. The Capture shows "Waiting", then leaves the Outbox.

## How it works every day

- **Capture:** tap the record button to start and again to save, write a text and tap **Save**, or add a photo (tap **Take photo** or **From gallery**, add a note if you like, then tap **Save**). Each Capture goes into the Outbox on the phone first. A photo Capture's note is filed like typed text; a photo without a note waits in Unsure in Review so you can add a note there.
- **Sending:** the app sends the Outbox when it is open on home Wi-Fi: at start, when you return to it, and every 30 seconds. iOS does not let a web app send in the background, so open the app once when you come home.
- **Review:** tap **Approve**, **Move**, **Edit** or **Delete** on each item. Move and Edit also approve the item. Tap **Wanted this sooner** if you waited too long for a Capture. Photo Captures show their picture above the note and items.
- **Ask:** pick a Space. Type a question, or hold the microphone button while you speak and release it to send. A spoken question gets a spoken answer. Tap the answer to stop the voice. Tap **This helped** when an answer brings back something you forgot.
- **Report:** shows the 5 checks for week 1, week 2 and overall, and the verdict.

## Checks before go-live

- [ ] Flight mode on: make a voice Capture and a text Capture. Both show "Waiting". Close the app.
- [ ] Flight mode off, at home: open the app. The Outbox empties, and the Review tab shows both after Processing.
- [ ] Review: move one item, edit one, delete one.
- [ ] Ask from another room: hold to talk in English, then in German. Each answer is spoken in the right voice.
- [ ] Settings (gear): **Change token** shows the token screen.
- [ ] Away from home: Review, Ask and Report show "Not at home". Capture still saves.

## If something fails

| What you see | What to do |
| --- | --- |
| Safari warns that the connection is not private | Do step 1 again. Check that full trust is on for **Onsaemiro home CA**. |
| "The token does not match" | Copy the token from `onsaemiro.yaml` again and paste it. |
| The header shows **Away** at home | Check that the Mac is awake and the service runs: `curl https://127.0.0.1:8765/api/health` on the Mac. |
| "No microphone access" | Open **Settings › Apps › Safari › Microphone** and allow it, then open the app again. |
| A Capture shows "Rejected" | The Base refused it, and the message says why. Tap **Delete** after you read it. |
| The Mac's address must change | The app's Outbox belongs to the old address. First open the app at home until the Outbox is empty. Then run `scripts/make_certs.py` with the new address, restart the service, and add the app to the Home Screen again from the new address. The router reservation (Mac runbook, step 3) prevents this. |

## Browser and PWA updates

Open `https://<Mac address>:8765/app/` in Safari or a desktop browser to use
the PWA directly against the Base. The PWA is served live from
`prototype/onsaemiro/pages/app/`, so UI changes show up on reload without an
Xcode build; after changing the app shell files, bump `VERSION` in `sw.js` and
reload twice (the service worker auto-reloads on controller change). On the
device, the build-less PWA also pairs with the code from **Connect iPhone**
(QR scan opens `/pair#pair=CODE`; the installed Home Screen app can enter the
same code under Settings → Connection).

## Native iPhone app (in progress)

The first slice of the native SwiftUI iPhone app (Pack, Quick chat, offline
text/voice Capture) is installed for testing; see
[`ios/README.md`](../../ios/README.md). The PWA remains the stable phone app
for the full daily loop until the native slices cover it.
