# Companion for Mac

A native AppKit window around the Companion Base's pages, plus the phone
pairing wizard and lifecycle helpers. It keeps the whole Mac side of the
Library in one place: Capture, Review, To-dos, Ask, Search, Spaces, Sources,
Research, Consolidate, Assistants, Trust, Context, Activity and Report.

## Build and install

Requires the Xcode Command Line Tools (`swiftc`) and Go (`brew install go`) for
the embedded `companion-tunnel` helper; no Xcode project is needed.

```sh
cd macapp
sh build.sh            # builds dist/Companion.app
sh build.sh --install  # builds and copies to /Applications/Companion.app
```

The checkout path is compiled into the app (`GeneratedPaths.swift`) so it knows
where `prototype/companion.yaml`, `certs/` and the Base live. Rebuild if the
repo moves. The app is ad-hoc signed for local use.

## Window layout

- A slim icon rail on the left: **Capture**, **Review**, **To-dos**, **Ask**,
  **Search**, **Spaces**, plus **More** for everything else. Expand it with the
  toolbar sidebar button, `⌘\` or **Window → Toggle Sidebar**; expanded, pages
  are grouped into Core / Library / Automate / System.
- A native unified toolbar with quick voice capture, **Connect iPhone**,
  a single status chip (click for Base / model / Remote details, Connections
  and Trust), Outbox, Settings, Obsidian, Library folder and Reload.
- `⌘K` opens a Go-to palette for every page and action.
- The phone app embedded in the Capture page hides its own bottom tabs and
  header; Outbox and Settings are in the toolbar.

### Quick voice capture

Press `⌃⌥Space` anywhere (or use the toolbar mic / **Companion → Quick Voice
Capture**), speak, and press `⌃⌥Space` again. Companion records a raw `.m4a` with
`AVAudioRecorder`, uploads it to the Base as a voice Capture, and opens Review.
**Companion → Hex Dictation to Review** is an optional path that uses installed
Hex (`hex dictation start --print --json` / stop) to create a text Capture.

### Connect iPhone

The toolbar phone icon (or **Companion → Connect iPhone…**, `⌘I`) opens a sheet
with one QR code and live status:

1. The app picks a route: embedded Tailscale if it is running, otherwise the
   current home Wi-Fi address. The Base supports `listen: [127.0.0.1, auto]` and
   renews its certificate when the LAN IP changes.
2. Scan the QR with the iPhone Camera. The PWA exchanges the one-time code in
   the URL fragment for a device token automatically — no token pasting.
3. Add the page to the Home Screen. If the installed app asks to connect, enter
   the short code shown under the QR in Settings → Pairing code (iOS gives
   Safari and the Home Screen app separate storage; the code stays claimable
   for its 5-minute lifetime and returns the same device token).
4. When opened from the Home Screen, the app sends a heartbeat and the sheet
   shows **✓ ready**.

Home Wi-Fi without Tailscale needs the local CA profile: use **Save iPhone
certificate…** in the sheet, install the profile on the iPhone and enable it in
Settings → General → About → Certificate Trust Settings before scanning again.
The `/pair` page on the Base has the same steps.

### Connections and paired devices

**Connections** (`⌘,` or the status chip) has the remote options:

- Embedded Tailscale node (userspace `tsnet`, no root or system extension).
  The auth key is stored locally (mode 600) and passed to the helper through
  the environment, never on its command line. Turning it off or quitting
  Companion stops the tunnel.
- Optional external WireGuard provision for a home router; leave off unless you
  use one.

Tailscale peers outside the static allowlist can only load the static pairing
shell and `/api/pair/claim`; after a valid claim the tunnel adds the
authenticated peer IP to `allowed-peers.json` and allows it from then on. The
**Paired devices** section lists devices from the Base with name, IP, Home
Screen status and **Revoke** (deletes the device token and removes its tunnel
entry).

### Model server

The app reads `prototype/companion.yaml`:

- `llm_api: openai` with `api_url` pointing at `127.0.0.1:8080` (oMLX): the app
  starts oMLX on launch, warms the configured model and stops it on quit.
- `llm_api: ollama` (default) or an external OpenAI-compatible server: the app
  leaves the server alone and only warms/checks it. Start Ollama or your server
  yourself.

The status chip shows Base, model and remote state. While the model server is
unreachable, Processing leaves Captures waiting instead of failing them.

## Obsidian

The Library folder is a plain-Markdown Obsidian vault. Each Space gets an index
note `Spaces/<space>/<Space name>.md` linking every Memory and the To-dos;
**Open Library in Obsidian** opens the vault (or the folder in Finder if
Obsidian is not installed). The app refreshes indexes after review approvals
and curation edits; **Refresh Obsidian links** in Spaces rewrites all of them.

## Files

| File | What it holds |
| --- | --- |
| `Sources/main.swift` | App entry point |
| `Sources/AppDelegate.swift` | Window, toolbar, sidebar rail, status menu, oMLX/Base lifecycle, Obsidian action |
| `Sources/QuickSwitcher.swift` | `⌘K` go-to palette |
| `Sources/ConnectPhoneWindowController.swift` | Connect iPhone QR sheet and pairing status |
| `Sources/Services.swift` | Config parsing, home-CA trust delegate, HTTP helpers, scanning |
| `Sources/Tunnel.swift` | Connections panel, embedded Tailscale settings/helper lifecycle, paired devices |
| `tunnel/main.go` | Go + `tsnet` helper: joins the tailnet, serves HTTPS for the node, proxies to the local Base, manages pairing allowlist |
| `build.sh` | Icon, Info.plist, `swiftc` build, ad-hoc sign, optional install |

Logs: `~/Library/Logs/Companion.log` (app lifecycle), `~/Library/Logs/Companion-tunnel.log`
(Tailscale helper), `prototype/companion.log` (Base requests).
