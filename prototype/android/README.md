# Onsaemiro for Android (test build)

A small Android shell around the existing Onsaemiro phone web app, so the same
Capture → Review → Ask → Report flow can be tested on an Android phone. It adds
no product behaviour: the APK loads the PWA served by the Mac Base
(`https://<Mac address>:8765/app/`) in a WebView. The prototype code is unchanged.

What the shell adds, and nothing else:

- **HTTPS with the home CA.** The build copies `prototype/certs/onsaemiro-ca.pem`
  into the APK (`res/raw/`) and trusts it only inside the app's WebView through
  `network_security_config.xml`. There is no need to install the CA system-wide
  on the phone (and no certificate warning to tap through). Cleartext HTTP is
  refused.
- **Microphone permission.** `getUserMedia` from the web app is granted after the
  Android RECORD_AUDIO permission prompt. `MODIFY_AUDIO_SETTINGS` is also declared
  (a normal permission) because Chromium WebView needs it to select the mic.
- **Camera and gallery.** **Take photo** opens the phone's camera and writes the
  picture into the app's private cache (it does not go into the phone's gallery);
  **From gallery** opens the system image picker. Photos wait in the Outbox with
  the other Captures, optionally with a note, and show up in Review.
- **Base address override.** Long-press the **Onsaemiro** header bar inside the
  app to open a "Onsaemiro Base" dialog. The same dialog appears if the Base does
  not answer or its certificate is rejected. Default is built from the Mac's
  current `ipconfig getifaddr en0` address.
- **Optional token hand-off.** A token passed as an intent extra is written into
  the app's `localStorage` and the app reloads on the Capture tab (see below).
- No backups (`allowBackup=false`), no external links. Permissions are only
  INTERNET, RECORD_AUDIO, and MODIFY_AUDIO_SETTINGS.

The app is Android 8+ (minSdk 26), debug-signed for sideloading only. Not a Play
Store build. Requires a modern Android System WebView (Chromium) for
MediaRecorder (`audio/webm`), IndexedDB and service workers.

## Prerequisites

1. The Base is running on the Mac with HTTPS and the certificate covers the
   Mac's current Wi-Fi address. On the Mac, in `prototype/`:

   ```sh
   ipconfig getifaddr en0                                  # the Mac's address today
   .venv/bin/python scripts/make_certs.py "$(ipconfig getifaddr en0)"
   curl -s https://127.0.0.1:8765/api/health                # must show "status":"ok"
   ```

   If `certs/` did not exist yet, trust the CA on the Mac after generating it
   (see [`../../docs/prototype-build/runbook-mac.md`](../../docs/prototype-build/runbook-mac.md),
   step 3a) and restart the service (`launchctl kickstart -k gui/$(id -u)/com.onsaemiro.base`).

2. The Android phone is on the same home Wi-Fi.

3. Build toolchain on the Mac (one-time):

   ```sh
   brew install openjdk@17
   # Android command-line tools from developer.android.com, unpacked into
   # ~/Library/Android/sdk/cmdline-tools/latest, then:
   yes | sdkmanager --licenses
   sdkmanager "platform-tools" "platforms;android-35" "build-tools;35.0.0"
   ```

   The build script looks in `~/Library/Android/sdk` (or `$ANDROID_HOME`) and
   finds the newest installed build-tools/platform automatically.

## Build

```sh
cd prototype/android
sh build.sh
```

Output: `prototype/android/dist/onsaemiro-android.apk`.

- Default Base URL: `https://<ipconfig getifaddr en0>:8765/app/`.
- Override it: `sh build.sh --base https://192.168.1.20:8765/app/`
- The script warns if `prototype/certs/base.pem` is not valid for the address in
  the Base URL.

## Install on the phone

With USB debugging enabled and the phone plugged in:

```sh
cd prototype/android
sh build.sh --install
# or: ~/Library/Android/sdk/platform-tools/adb install -r dist/onsaemiro-android.apk
```

Or copy `dist/onsaemiro-android.apk` to the phone (e.g. via a cloud drive or
local file transfer), open it, and allow "Install unknown apps" for the file
manager when asked.

## Connect

1. Open **Onsaemiro** on the phone. The header should show **At home** once the
   WebView reaches the Base. (The first launch shows the Connect to your Base
   token screen.)
2. Enter the `token` from `prototype/onsaemiro.yaml`. If the phone is connected
   by USB, the easy way is to skip typing it:

   ```sh
   cd prototype/android
   TOKEN=$(sed -n 's/^token: *//p' ../onsaemiro.yaml)
   ~/Library/Android/sdk/platform-tools/adb shell am start \
     -n com.onsaemiro.app/.MainActivity --es token "$TOKEN"
   ```

   This stores the token in the app and reloads onto Capture.
3. Tap the record button and allow the microphone prompt. If you denied it,
   re-enable it under **Settings › Apps › Onsaemiro › Permissions › Microphone**.

## Quick test pass

- Voice Capture, text Capture, and a photo from the gallery or camera (with and
  without a note) → all appear in the Outbox, then leave it and show in Review
  after Processing; the photo is shown in Review.
- Review: Approve, Move, Edit, Delete.
- Ask: typed and hold-to-talk (English and German); spoken answers play.
- Report: shows the five checks.
- Flight mode: Capture still saves to the Outbox (shows "Waiting"); turn flight
  mode off at home and reopen the app — the Outbox empties.
- Away from home (mobile data): Review/Ask/Report show "Not at home"; Capture
  still saves.

## Notes

- **Mac address changed?** Long-press the app header and enter the new
  `https://<address>:8765/app/` (or rebuild with `--base`). After generating a
  new `base.pem` for the new address, the bundled CA is unchanged, so no rebuild
  is needed — the app trusts the home CA itself, not the leaf certificate.
  Changing the Base URL starts a fresh origin, so the old outbox is not carried
  over; empty the outbox first (same rule as the iPhone guide).
- **Reinstalling:** the debug signing key is kept at
  `prototype/android/.debug.keystore` (git-ignored) so subsequent builds install
  over the existing app without uninstalling.
- **What is not in git:** `build/`, `dist/`, `.debug.keystore`, and
  `prototype/certs/`. The public home CA is copied into the APK at build time;
  the CA private key never leaves the Mac.
- **Why not a PWA install on Android?** Chrome can install the PWA on Android
  too, but the APK gives a predictable full-screen shell that trusts the home CA
  on its own and works regardless of Chrome's install/WebAPK behaviour with a
  self-signed home certificate. If you only want the quickest test, Chrome on
  the phone with the CA installed also works.

## Files

| File | What it holds |
| --- | --- |
| `AndroidManifest.xml` | Permissions (INTERNET, RECORD_AUDIO), activity, theme, network security config |
| `src/com/onsaemiro/app/MainActivity.java` | WebView shell, mic permission bridge, camera/gallery file chooser, Base dialog, token intent extra |
| `src/com/onsaemiro/app/CaptureFileProvider.java` | Private cache provider for photos taken with the camera |
| `res/xml/network_security_config.xml` | Trust system CAs + bundled home CA; no cleartext |
| `res/values*`, `res/mipmap-*` | App name, paper/dark colours, launcher icons |
| `build.sh` | aapt2 → javac → d8 → zipalign → apksigner → `dist/onsaemiro-android.apk` |
