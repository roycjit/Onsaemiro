import AppKit
import WebKit
import Security
import Darwin
import Carbon
import AVFoundation

private extension NSToolbarItem.Identifier {
    static let companionSidebar = NSToolbarItem.Identifier("companion.sidebar")
    static let companionCapture = NSToolbarItem.Identifier("companion.capture")
    static let companionPhone = NSToolbarItem.Identifier("companion.phone")
    static let companionStatus = NSToolbarItem.Identifier("companion.status")
    static let companionOutbox = NSToolbarItem.Identifier("companion.outbox")
    static let companionSettings = NSToolbarItem.Identifier("companion.settings")
    static let companionObsidian = NSToolbarItem.Identifier("companion.obsidian")
    static let companionLibrary = NSToolbarItem.Identifier("companion.library")
    static let companionReload = NSToolbarItem.Identifier("companion.reload")
}

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, NSToolbarDelegate {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var config: CompanionConfig!
    private var http: CompanionHTTP!
    private var sidebarView: NSVisualEffectView!
    private var sidebarStack: NSStackView!
    private var sidebarWidthConstraint: NSLayoutConstraint!
    private var moreWidthConstraint: NSLayoutConstraint!
    private var moreButton: NSButton!
    private var statusButton: NSButton!
    private var quickSwitcher: QuickSwitcherController?
    private var connectPhoneWindow: ConnectPhoneWindowController?
    private var sidebarExpanded = false
    private var currentPath = "/review"
    private var navButtons: [(button: NSButton, title: String, path: String, group: String, width: NSLayoutConstraint)] = []
    private var navGroupLabels: [(label: NSTextField, group: String)] = []
    private let navGroups: [(String, [(String, String, String)])] = [
        ("", [
            ("Capture", "mic.fill", "/app/"),
            ("Review", "tray.full", "/review"),
            ("To-dos", "checklist", "/todos"),
            ("Ask", "bubble.left", "/ask"),
            ("Search", "magnifyingglass", "/search"),
            ("Spaces", "square.stack.3d.up", "/spaces"),
        ]),
        ("Library", [
            ("Sources", "books.vertical", "/sources"),
            ("Consolidate", "arrow.triangle.2.circlepath", "/consolidate"),
        ]),
        ("Automate", [
            ("Research", "sparkles", "/research"),
            ("Assistants", "sparkle", "/assistants"),
        ]),
        ("System", [
            ("Trust", "lock.shield", "/trust"),
            ("Context", "eye", "/context"),
            ("Activity", "waveform.path.ecg", "/activity"),
            ("Report", "chart.bar", "/report"),
        ]),
    ]
    private var tunnel: TunnelManager!
    private var connectionsWindow: ConnectionsWindowController?
    private var lastOpenedLoginURL: String = ""
    private var timer: Timer?
    private var quickCaptureProcess: Process?
    private var quickCaptureItem: NSMenuItem?
    private var quickRecorder: AVAudioRecorder?
    private var quickRecordURL: URL?
    private var quickRecordStartedAt: Date?
    private var quickUploading = false
    private var hotKeyRef: EventHotKeyRef?
    private var hotKeyHandlerRef: EventHandlerRef?

    private var isTerminating = false
    private var pollInFlight = false
    private var hiddenSkips = 0
    private var pageLoaded = false
    private var pageFailed = false

    private var baseUp = false
    private var omlxRunning = false
    private var omlxStarting = false
    private var modelReady = false
    private var modelWarming = false
    private var lastWarmAttempt: Date?

    private let logPath = NSHomeDirectory() + "/Library/Logs/Companion.log"

    // --- Lifecycle -----------------------------------------------------------------

    func applicationDidFinishLaunching(_ notification: Notification) {
        config = CompanionConfig.load(prototypeDir: CompanionPaths.prototypeDir)
        http = CompanionHTTP(config: config)
        tunnel = TunnelManager()
        sidebarExpanded = UserDefaults.standard.bool(forKey: "CompanionSidebarExpanded")
        log("launch: base=\(config.baseURL) model=\(config.model) api=\(config.apiURL)")
        buildMenu()
        buildWindow()
        loadStartPage()
        startTimer()
        registerQuickCaptureHotkey()
        tunnel.startIfEnabled()
        Task { await bootstrap() }
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if isTerminating {
            return .terminateNow
        }
        isTerminating = true
        timer?.invalidate()
        let managesOMLX = config?.managesOMLX ?? true
        if managesOMLX { setStatus("Stopping oMLX…", color: NSColor.systemOrange) }
        let cli = config?.omlxCLI ?? (NSHomeDirectory() + "/.omlx/bin/omlx")
        DispatchQueue.global(qos: .userInitiated).async {
            self.tunnel?.stop()
            if managesOMLX {
                var result = runProcess(cli, ["stop", "--timeout", "15"], timeout: 20)
                if case .failure = result {
                    // Fallback if the oMLX app control socket is not answering.
                    _ = runProcess("/usr/bin/pkill", ["-x", "omlx-server"], timeout: 5)
                    result = .success("pkill fallback")
                }
                self.log("quit: omlx stop: \(result)")
            }
            DispatchQueue.main.async {
                NSApp.reply(toApplicationShouldTerminate: true)
            }
        }
        return .terminateLater
    }

    func applicationWillTerminate(_ notification: Notification) {
        log("terminated")
    }

    // --- Menu ------------------------------------------------------------------------

    private func buildMenu() {
        let mainMenu = NSMenu()

        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu(title: "Companion")
        appItem.submenu = appMenu
        let goToItem = NSMenuItem(title: "Go to Page…", action: #selector(showQuickSwitcher), keyEquivalent: "k")
        goToItem.target = self
        appMenu.addItem(goToItem)
        let connectItem = NSMenuItem(title: "Connect iPhone…", action: #selector(openConnectPhoneAction), keyEquivalent: "i")
        connectItem.target = self
        appMenu.addItem(connectItem)
        appMenu.addItem(.separator())
        let obsidianItem = NSMenuItem(title: "Open Library in Obsidian", action: #selector(openObsidianAction), keyEquivalent: "o")
        obsidianItem.target = self
        appMenu.addItem(obsidianItem)
        let folderItem = NSMenuItem(title: "Open Library Folder", action: #selector(openLibraryFolderAction), keyEquivalent: "O")
        folderItem.target = self
        appMenu.addItem(folderItem)
        let quickCapture = NSMenuItem(title: "Quick Voice Capture (⌃⌥Space)", action: #selector(quickVoiceCaptureAction), keyEquivalent: "")
        quickCapture.target = self
        appMenu.addItem(quickCapture)
        quickCaptureItem = quickCapture
        let hexCapture = NSMenuItem(title: "Hex Dictation to Review", action: #selector(hexQuickCaptureAction), keyEquivalent: "")
        hexCapture.target = self
        appMenu.addItem(hexCapture)
        appMenu.addItem(.separator())
        let connectionsItem = NSMenuItem(title: "Connections…", action: #selector(openConnectionsAction), keyEquivalent: ",")
        connectionsItem.target = self
        appMenu.addItem(connectionsItem)
        let reloadItem = NSMenuItem(title: "Reload", action: #selector(reloadAction), keyEquivalent: "r")
        reloadItem.target = self
        appMenu.addItem(reloadItem)
        appMenu.addItem(.separator())
        appMenu.addItem(NSMenuItem(title: "Quit Companion", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))

        let editItem = NSMenuItem()
        mainMenu.addItem(editItem)
        let editMenu = NSMenu(title: "Edit")
        editItem.submenu = editMenu
        for (title, selector, key) in [
            ("Undo", "undo:", "z"), ("Redo", "redo:", "Z"), ("Cut", "cut:", "x"),
            ("Copy", "copy:", "c"), ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a"),
        ] {
            if title == "Cut" { editMenu.addItem(.separator()) }
            let item = NSMenuItem(title: title, action: Selector(selector), keyEquivalent: key)
            item.target = nil
            editMenu.addItem(item)
        }

        let windowItem = NSMenuItem()
        mainMenu.addItem(windowItem)
        let windowMenu = NSMenu(title: "Window")
        windowItem.submenu = windowMenu
        let toggleItem = NSMenuItem(title: "Toggle Sidebar", action: #selector(toggleSidebarAction), keyEquivalent: "\\")
        toggleItem.target = self
        windowMenu.addItem(toggleItem)
        windowMenu.addItem(.separator())
        windowMenu.addItem(NSMenuItem(title: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m"))
        windowMenu.addItem(NSMenuItem(title: "Close Window", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w"))
        NSApp.windowsMenu = windowMenu

        NSApp.mainMenu = mainMenu
    }

    // --- Window and WebView ----------------------------------------------------------

    private func buildWindow() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1120, height: 720),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Companion"
        window.minSize = NSSize(width: 800, height: 520)
        window.center()
        window.setFrameAutosaveName("CompanionMacMainWindow")
        window.isReleasedWhenClosed = false
        window.toolbarStyle = .unified

        let toolbar = NSToolbar(identifier: "CompanionToolbar")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        toolbar.allowsUserCustomization = false
        window.toolbar = toolbar

        let container = NSView()

        let cfg = WKWebViewConfiguration()
        let controller = WKUserContentController()
        if !config.token.isEmpty {
            let source = "try{localStorage.setItem('companionToken', \(jsonStringLiteral(config.token)));}catch(e){}"
            controller.addUserScript(WKUserScript(source: source, injectionTime: .atDocumentStart, forMainFrameOnly: false))
        }
        controller.addUserScript(WKUserScript(source: "document.documentElement.classList.add('app-shell');",
                                              injectionTime: .atDocumentStart, forMainFrameOnly: true))
        cfg.userContentController = controller

        webView = WKWebView(frame: .zero, configuration: cfg)
        webView.translatesAutoresizingMaskIntoConstraints = false
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true

        sidebarView = NSVisualEffectView()
        sidebarView.material = .sidebar
        sidebarView.blendingMode = .behindWindow
        sidebarView.state = .active
        sidebarView.translatesAutoresizingMaskIntoConstraints = false
        sidebarStack = NSStackView()
        sidebarStack.orientation = .vertical
        sidebarStack.alignment = .centerX
        sidebarStack.spacing = 2
        sidebarStack.translatesAutoresizingMaskIntoConstraints = false
        sidebarView.addSubview(sidebarStack)
        NSLayoutConstraint.activate([
            sidebarStack.topAnchor.constraint(equalTo: sidebarView.topAnchor, constant: 10),
            sidebarStack.leadingAnchor.constraint(equalTo: sidebarView.leadingAnchor, constant: 8),
            sidebarStack.trailingAnchor.constraint(equalTo: sidebarView.trailingAnchor, constant: -8),
        ])
        navButtons = []
        navGroupLabels = []
        for (group, items) in navGroups {
            if !group.isEmpty {
                let label = NSTextField(labelWithString: group.uppercased())
                label.font = NSFont.systemFont(ofSize: 10.5, weight: .semibold)
                label.textColor = NSColor.secondaryLabelColor
                label.translatesAutoresizingMaskIntoConstraints = false
                label.isHidden = true
                sidebarStack.addArrangedSubview(label)
                sidebarStack.setCustomSpacing(4, after: label)
                navGroupLabels.append((label, group))
            }
            for (title, symbol, path) in items {
                let b = NSButton(title: title, target: self, action: #selector(sidebarNavClicked(_:)))
                b.isBordered = false
                b.alignment = .left
                b.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
                b.imagePosition = .imageLeading
                b.contentTintColor = NSColor.secondaryLabelColor
                b.identifier = NSUserInterfaceItemIdentifier(path)
                b.wantsLayer = true
                b.layer?.cornerRadius = 8
                b.layer?.backgroundColor = NSColor.clear.cgColor
                b.font = NSFont.systemFont(ofSize: 13, weight: .medium)
                b.translatesAutoresizingMaskIntoConstraints = false
                b.heightAnchor.constraint(equalToConstant: 32).isActive = true
                let width = b.widthAnchor.constraint(equalToConstant: 40)
                width.isActive = true
                b.toolTip = title
                sidebarStack.addArrangedSubview(b)
                navButtons.append((b, title, path, group, width))
            }
        }
        let more = NSButton(title: "More", target: self, action: #selector(moreMenuClicked(_:)))
        more.isBordered = false
        more.alignment = .center
        more.image = NSImage(systemSymbolName: "ellipsis.circle", accessibilityDescription: "All pages")
        more.imagePosition = .imageOnly
        more.contentTintColor = NSColor.secondaryLabelColor
        more.toolTip = "All pages"
        more.wantsLayer = true
        more.layer?.cornerRadius = 8
        more.translatesAutoresizingMaskIntoConstraints = false
        more.heightAnchor.constraint(equalToConstant: 32).isActive = true
        let moreWidth = more.widthAnchor.constraint(equalToConstant: 40)
        moreWidth.isActive = true
        sidebarStack.addArrangedSubview(more)
        moreButton = more
        moreWidthConstraint = moreWidth

        container.addSubview(sidebarView)
        container.addSubview(webView)
        sidebarWidthConstraint = sidebarView.widthAnchor.constraint(equalToConstant: sidebarExpanded ? 208 : 56)
        NSLayoutConstraint.activate([
            sidebarView.topAnchor.constraint(equalTo: container.topAnchor),
            sidebarView.leadingAnchor.constraint(equalTo: container.leadingAnchor),
            sidebarView.bottomAnchor.constraint(equalTo: container.bottomAnchor),
            sidebarWidthConstraint,
            webView.topAnchor.constraint(equalTo: container.topAnchor),
            webView.leadingAnchor.constraint(equalTo: sidebarView.trailingAnchor),
            webView.trailingAnchor.constraint(equalTo: container.trailingAnchor),
            webView.bottomAnchor.constraint(equalTo: container.bottomAnchor),
        ])
        window.contentView = container
        applySidebarAppearance()
        window.makeKeyAndOrderFront(nil)
        updateUI()
    }

    private func toolbarIconItem(_ id: NSToolbarItem.Identifier, label: String, symbol: String,
                                 tooltip: String, action: Selector) -> NSToolbarItem {
        let item = NSToolbarItem(itemIdentifier: id)
        item.label = label
        item.toolTip = tooltip
        item.image = NSImage(systemSymbolName: symbol, accessibilityDescription: label)
        item.target = self
        item.action = action
        return item
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.companionSidebar, .companionCapture, .flexibleSpace, .companionPhone, .companionStatus, .companionOutbox,
         .companionSettings, .companionObsidian, .companionLibrary, .companionReload]
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.companionSidebar, .companionCapture, .flexibleSpace, .companionPhone, .companionStatus, .companionOutbox,
         .companionSettings, .companionObsidian, .companionLibrary, .companionReload]
    }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier itemIdentifier: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        switch itemIdentifier {
        case .companionSidebar:
            return toolbarIconItem(itemIdentifier, label: "Sidebar", symbol: "sidebar.left",
                                   tooltip: "Toggle sidebar (⌘\\)", action: #selector(toggleSidebarAction))
        case .companionCapture:
            return toolbarIconItem(itemIdentifier, label: "Quick Capture", symbol: "mic.fill",
                                   tooltip: "Quick Voice Capture (⌃⌥Space)", action: #selector(quickVoiceCaptureAction))
        case .companionPhone:
            return toolbarIconItem(itemIdentifier, label: "Connect iPhone", symbol: "iphone",
                                   tooltip: "Connect iPhone", action: #selector(openConnectPhoneAction))
        case .companionOutbox:
            return toolbarIconItem(itemIdentifier, label: "Outbox", symbol: "tray.and.arrow.up",
                                   tooltip: "Phone Outbox", action: #selector(openEmbeddedOutboxAction))
        case .companionSettings:
            return toolbarIconItem(itemIdentifier, label: "Settings", symbol: "gearshape",
                                   tooltip: "Settings", action: #selector(openEmbeddedSettingsAction))
        case .companionObsidian:
            return toolbarIconItem(itemIdentifier, label: "Obsidian", symbol: "book.closed",
                                   tooltip: "Open Library in Obsidian", action: #selector(openObsidianAction))
        case .companionLibrary:
            return toolbarIconItem(itemIdentifier, label: "Library", symbol: "folder",
                                   tooltip: "Open Library Folder", action: #selector(openLibraryFolderAction))
        case .companionReload:
            return toolbarIconItem(itemIdentifier, label: "Reload", symbol: "arrow.clockwise",
                                   tooltip: "Reload", action: #selector(reloadAction))
        case .companionStatus:
            let item = NSToolbarItem(itemIdentifier: itemIdentifier)
            item.label = "Status"
            item.paletteLabel = "Status"
            let button = NSButton(title: "", target: self, action: #selector(statusClicked(_:)))
            button.isBordered = false
            button.setContentHuggingPriority(.required, for: .horizontal)
            button.setContentCompressionResistancePriority(.required, for: .horizontal)
            button.toolTip = "Base, model and remote status"
            statusButton = button
            item.view = button
            return item
        default:
            return nil
        }
    }

    private func setStatus(_ text: String, color: NSColor) {
        guard let button = statusButton else { return }
        let attr = NSMutableAttributedString(
            string: "● ",
            attributes: [.foregroundColor: color, .font: NSFont.systemFont(ofSize: 11, weight: .bold)]
        )
        attr.append(NSAttributedString(
            string: text,
            attributes: [.foregroundColor: NSColor.labelColor, .font: NSFont.systemFont(ofSize: 12, weight: .medium)]
        ))
        button.attributedTitle = attr
        button.invalidateIntrinsicContentSize()
    }

    private func modelSummary() -> String {
        if omlxStarting { return "oMLX starting…" }
        if omlxRunning {
            if modelReady { return "\(config.model) ready" }
            if modelWarming { return "loading \(config.model)…" }
            return "\(config.model) not loaded"
        }
        return config.managesOMLX ? "oMLX stopped" : "model server offline"
    }

    private func remoteSummary() -> String {
        guard let tunnel = tunnel, tunnel.settings.tailscaleEnabled else { return "Remote off" }
        switch tunnel.readStatus().state {
        case "running": return "Tailscale ready"
        case "login": return "Tailscale login"
        case "starting": return "Tailscale starting…"
        case "error": return "Tailscale error"
        default: return "Tailscale stopped"
        }
    }

    private func applySidebarAppearance() {
        guard sidebarWidthConstraint != nil else { return }
        sidebarWidthConstraint.constant = sidebarExpanded ? 208 : 56
        sidebarStack.alignment = sidebarExpanded ? .leading : .centerX
        for entry in navButtons {
            entry.button.isHidden = !(sidebarExpanded || entry.group.isEmpty)
            entry.button.imagePosition = sidebarExpanded ? .imageLeading : .imageOnly
            entry.button.alignment = sidebarExpanded ? .left : .center
            entry.width.constant = sidebarExpanded ? 192 : 40
        }
        for (label, _) in navGroupLabels { label.isHidden = !sidebarExpanded }
        moreButton?.isHidden = sidebarExpanded
        moreWidthConstraint?.constant = sidebarExpanded ? 192 : 40
        updateSidebarSelection(currentPath)
    }

    private func updateSidebarSelection(_ path: String) {
        currentPath = path
        for entry in navButtons {
            let selected = entry.path == path
            entry.button.layer?.backgroundColor = selected
                ? NSColor.controlAccentColor.withAlphaComponent(0.14).cgColor
                : NSColor.clear.cgColor
            if sidebarExpanded {
                entry.button.attributedTitle = NSAttributedString(
                    string: entry.title,
                    attributes: [
                        .foregroundColor: selected ? NSColor.controlAccentColor : NSColor.labelColor,
                        .font: NSFont.systemFont(ofSize: 13, weight: selected ? .semibold : .medium),
                    ]
                )
            } else {
                entry.button.title = ""
            }
            entry.button.contentTintColor = selected ? NSColor.controlAccentColor : NSColor.secondaryLabelColor
        }
    }

    @objc private func statusClicked(_ sender: NSButton) {
        let menu = NSMenu()
        let stateLine = NSMenuItem(
            title: "Base: \(baseUp ? "up" : "starting…") · \(modelSummary()) · \(remoteSummary())",
            action: nil, keyEquivalent: ""
        )
        stateLine.isEnabled = false
        menu.addItem(stateLine)
        menu.addItem(.separator())
        let connect = NSMenuItem(title: "Connect iPhone…", action: #selector(openConnectPhoneAction), keyEquivalent: "")
        connect.target = self
        menu.addItem(connect)
        let connections = NSMenuItem(title: "Connections…", action: #selector(openConnectionsAction), keyEquivalent: "")
        connections.target = self
        menu.addItem(connections)
        let trust = NSMenuItem(title: "Trust & export…", action: #selector(openTrustAction), keyEquivalent: "")
        trust.target = self
        menu.addItem(trust)
        menu.popUp(positioning: nil, at: NSPoint(x: 0, y: sender.bounds.height + 4), in: sender)
    }

    private func loadStartPage() {
        pageFailed = false
        pageLoaded = false
        webView.load(URLRequest(url: config.startURL))
    }

    private func loadPageIfNeeded() {
        if pageFailed {
            loadStartPage()
        }
    }

    // --- Starting Base and oMLX ------------------------------------------------------

    private func bootstrap() async {
        guard let http = http else { return }

        // 1. The Base service runs under launchd. Start it if it is not answering.
        var baseUpNow = await http.health() != nil
        if !baseUpNow {
            log("base not answering; starting launchd service")
            await MainActor.run {
                self.setStatus("Starting Base…", color: NSColor.systemOrange)
            }
            // No -k: never kill a Base that is already running or starting.
            let label = "gui/\(getuid())/com.companion.base"
            let kick = await runProcessAsync("/bin/launchctl", ["kickstart", label], timeout: 45)
            log("kickstart: \(kick)")
            if case .failure = kick {
                let plist = NSHomeDirectory() + "/Library/LaunchAgents/com.companion.base.plist"
                if FileManager.default.fileExists(atPath: plist) {
                    _ = await runProcessAsync("/bin/launchctl", ["bootstrap", "gui/\(getuid())", plist], timeout: 15)
                    _ = await runProcessAsync("/bin/launchctl", ["kickstart", label], timeout: 45)
                }
            }
            for _ in 0..<40 {
                if await http.health() != nil {
                    baseUpNow = true
                    break
                }
                try? await Task.sleep(nanoseconds: 500_000_000)
            }
        }
        log("base up: \(baseUpNow)")
        await MainActor.run {
            self.baseUp = baseUpNow
            self.updateUI()
            if baseUpNow { self.loadPageIfNeeded() }
        }

        // 2. Start oMLX when it is the configured local server; Ollama and
        // external OpenAI-compatible servers are managed outside the app.
        var runningNow = await http.omlxRunning()
        if runningNow {
            log("model server already running")
        } else if config.managesOMLX {
            log("start oMLX")
            await MainActor.run {
                self.omlxStarting = true
                self.updateUI()
            }
            let result = await runProcessAsync(config.omlxCLI, ["start", "--timeout", "60"], timeout: 70)
            log("omlx start: \(result)")
            runningNow = await http.omlxRunning()
        } else {
            log("external model server is not answering at \(config.apiURL)")
        }
        await MainActor.run {
            self.omlxStarting = false
            self.omlxRunning = runningNow
            self.updateUI()
        }
        if runningNow {
            await warmModel()
        }
    }

    private func warmModel() async {
        guard let http = http else { return }
        let shouldStart: Bool = await MainActor.run {
            if self.modelWarming { return false }
            self.modelWarming = true
            self.modelReady = false
            self.lastWarmAttempt = Date()
            self.updateUI()
            return true
        }
        if !shouldStart { return }
        log("warming model \(config.model)")
        let ok = await http.warmModel()
        log("warm model \(config.model): \(ok)")
        await MainActor.run {
            self.modelWarming = false
            self.modelReady = ok
            self.updateUI()
        }
    }

    private func startTimer() {
        timer = Timer.scheduledTimer(withTimeInterval: 10.0, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            Task { await self.poll() }
        }
        timer?.tolerance = 4.0
    }

    private func poll() async {
        if pollInFlight { return }
        pollInFlight = true
        defer { pollInFlight = false }
        guard let http = http else { return }
        // Keep the tunnel watchdog alive even when the window is hidden.
        await MainActor.run { self.tunnel.ensureRunning() }
        let windowVisible = (window?.isVisible ?? false) && (window?.occlusionState.contains(.visible) ?? false)
        if !windowVisible {
            hiddenSkips += 1
            if hiddenSkips < 4 { return }
            hiddenSkips = 0
        }
        let baseUpNow = await http.health() != nil
        let runningNow = await http.omlxRunning()
        await MainActor.run {
            self.baseUp = baseUpNow
            self.omlxRunning = runningNow
            if !runningNow { self.modelReady = false }
            self.updateUI()
            if baseUpNow { self.loadPageIfNeeded() }
            let tstatus = self.tunnel.readStatus()
            if self.tunnel.settings.tailscaleEnabled && tstatus.state == "login" && !tstatus.loginURL.isEmpty && tstatus.loginURL != self.lastOpenedLoginURL {
                self.lastOpenedLoginURL = tstatus.loginURL
                if let url = URL(string: tstatus.loginURL) { NSWorkspace.shared.open(url) }
            }
            self.connectionsWindow?.refresh()
            if runningNow && !self.modelReady && !self.modelWarming {
                let last = self.lastWarmAttempt ?? .distantPast
                if Date().timeIntervalSince(last) > 20 {
                    Task { await self.warmModel() }
                }
            }
        }
    }

    private func updateUI() {
        guard statusButton != nil else { return }
        if !baseUp {
            setStatus("Starting…", color: NSColor.systemOrange)
        } else if omlxStarting {
            setStatus("Model starting…", color: NSColor.systemOrange)
        } else if !omlxRunning {
            setStatus("Model stopped", color: NSColor.secondaryLabelColor)
        } else if modelReady {
            setStatus("Local · ready", color: NSColor.systemGreen)
        } else if modelWarming {
            setStatus("Model loading…", color: NSColor.systemOrange)
        } else {
            setStatus("Model not loaded", color: NSColor.systemOrange)
        }
        statusButton.toolTip = "Base: \(baseUp ? "up" : "starting") · \(modelSummary()) · \(remoteSummary())"
    }

    // --- Actions ---------------------------------------------------------------------

    private func navigate(to path: String) {
        guard let url = URL(string: "\(config.baseURL)\(path)") else { return }
        pageFailed = false
        webView.load(URLRequest(url: url))
    }

    @objc private func sidebarNavClicked(_ sender: NSButton) {
        guard let path = sender.identifier?.rawValue else { return }
        navigate(to: path)
    }

    @objc private func showQuickSwitcher() {
        if quickSwitcher == nil { quickSwitcher = QuickSwitcherController() }
        var entries: [QuickSwitcherEntry] = []
        for (group, items) in navGroups {
            for (title, symbol, path) in items {
                entries.append(QuickSwitcherEntry(title: title, subtitle: group.isEmpty ? "Page" : group,
                                                  symbol: symbol) { [weak self] in self?.navigate(to: path) })
            }
        }
        entries.append(QuickSwitcherEntry(title: "Connect iPhone", subtitle: "Action", symbol: "iphone") { [weak self] in
            self?.openConnectPhoneAction()
        })
        entries.append(QuickSwitcherEntry(title: "Connections", subtitle: "Remote access", symbol: "network") { [weak self] in
            self?.openConnectionsAction()
        })
        entries.append(QuickSwitcherEntry(title: "Quick Voice Capture", subtitle: "Action", symbol: "mic.fill") { [weak self] in
            self?.quickVoiceCaptureAction()
        })
        entries.append(QuickSwitcherEntry(title: "Open Library in Obsidian", subtitle: "Action", symbol: "book.closed") { [weak self] in
            self?.openObsidianAction()
        })
        entries.append(QuickSwitcherEntry(title: "Open Library Folder", subtitle: "Action", symbol: "folder") { [weak self] in
            self?.openLibraryFolderAction()
        })
        quickSwitcher?.show(entries: entries)
    }

    @objc private func toggleSidebarAction() {
        sidebarExpanded.toggle()
        UserDefaults.standard.set(sidebarExpanded, forKey: "CompanionSidebarExpanded")
        applySidebarAppearance()
    }

    @objc private func moreMenuClicked(_ sender: NSButton) {
        let menu = NSMenu()
        for (group, items) in navGroups {
            if !group.isEmpty {
                if menu.items.count > 0 { menu.addItem(.separator()) }
                let header = NSMenuItem(title: group, action: nil, keyEquivalent: "")
                header.isEnabled = false
                menu.addItem(header)
            }
            for (title, symbol, path) in items {
                let item = NSMenuItem(title: title, action: #selector(navMenuSelected(_:)), keyEquivalent: "")
                item.target = self
                item.representedObject = path
                item.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
                menu.addItem(item)
            }
        }
        menu.popUp(positioning: nil, at: NSPoint(x: 0, y: sender.bounds.height + 4), in: sender)
    }

    @objc private func navMenuSelected(_ sender: NSMenuItem) {
        guard let path = sender.representedObject as? String else { return }
        navigate(to: path)
    }

    @objc private func openTrustAction() {
        navigate(to: "/trust")
    }

    @objc private func openEmbeddedSettingsAction() {
        if currentPath.hasPrefix("/app") {
            webView.evaluateJavaScript("document.getElementById('open-settings')?.click()", completionHandler: nil)
        } else {
            navigate(to: "/app/?settings=1")
        }
    }

    @objc private func openEmbeddedOutboxAction() {
        if currentPath.hasPrefix("/app") {
            webView.evaluateJavaScript("document.getElementById('outbox-open')?.click()", completionHandler: nil)
        } else {
            navigate(to: "/app/?outbox=1")
        }
    }

    // --- Quick voice capture via Hex ---------------------------------------------------

    private func hexExecutable() -> String? {
        for path in ["/opt/homebrew/bin/hex", "/usr/local/bin/hex", "/Applications/Hex.app/Contents/MacOS/hex"] {
            if FileManager.default.isExecutableFile(atPath: path) { return path }
        }
        return nil
    }

    private func registerQuickCaptureHotkey() {
        var eventType = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(
            GetApplicationEventTarget(),
            { _, _, userData in
                guard let userData = userData else { return noErr }
                let delegate = Unmanaged<AppDelegate>.fromOpaque(userData).takeUnretainedValue()
                DispatchQueue.main.async { delegate.quickVoiceCaptureAction() }
                return noErr
            },
            1, &eventType, Unmanaged.passUnretained(self).toOpaque(), &hotKeyHandlerRef
        )
        let hotKeyID = EventHotKeyID(signature: OSType(0x434d504e), id: 1)
        RegisterEventHotKey(UInt32(kVK_Space), UInt32(controlKey | optionKey), hotKeyID,
                            GetApplicationEventTarget(), 0, &hotKeyRef)
    }

    // --- Native raw-audio quick capture (⌃⌥Space) --------------------------------------

    @objc private func quickVoiceCaptureAction() {
        if let recorder = quickRecorder, recorder.isRecording {
            stopQuickVoiceCapture()
            return
        }
        if quickUploading { return }
        let status = AVCaptureDevice.authorizationStatus(for: .audio)
        if status == .authorized {
            startQuickVoiceCapture()
        } else if status == .notDetermined {
            AVCaptureDevice.requestAccess(for: .audio) { [weak self] granted in
                DispatchQueue.main.async {
                    if granted { self?.startQuickVoiceCapture() }
                    else { self?.log("quick capture: microphone denied") }
                }
            }
        } else {
            log("quick capture: microphone unavailable (status \(status.rawValue))")
            window.title = "Companion — microphone permission needed"
        }
    }

    private func startQuickVoiceCapture() {
        let url = URL(fileURLWithPath: NSTemporaryDirectory())
            .appendingPathComponent("companion-quick-\(UUID().uuidString).m4a")
        let settings: [String: Any] = [
            AVFormatIDKey: Int(kAudioFormatMPEG4AAC),
            AVSampleRateKey: 44100.0,
            AVNumberOfChannelsKey: 1,
            AVEncoderAudioQualityKey: AVAudioQuality.high.rawValue,
        ]
        do {
            let recorder = try AVAudioRecorder(url: url, settings: settings)
            recorder.prepareToRecord()
            guard recorder.record() else {
                log("quick capture: recorder failed to start")
                return
            }
            quickRecorder = recorder
            quickRecordURL = url
            quickRecordStartedAt = Date()
            quickCaptureItem?.title = "Stop Quick Voice Capture (⌃⌥Space)"
            window.title = "Companion — recording…"
            log("quick capture: raw voice recording started")
        } catch {
            log("quick capture: recorder error \(error.localizedDescription)")
            window.title = "Companion"
        }
    }

    private func stopQuickVoiceCapture() {
        guard let recorder = quickRecorder else { return }
        let started = quickRecordStartedAt ?? Date()
        let url = quickRecordURL
        recorder.stop()
        quickRecorder = nil
        quickRecordURL = nil
        quickRecordStartedAt = nil
        quickCaptureItem?.title = "Quick Voice Capture (⌃⌥Space)"
        guard let url = url else { return }
        quickUploading = true
        window.title = "Companion — saving…"
        Task {
            let ok = await http.postVoiceCapture(audioURL: url, capturedAt: started)
            try? FileManager.default.removeItem(at: url)
            log("quick capture: raw voice upload \(ok)")
            await MainActor.run {
                self.quickUploading = false
                self.window.title = "Companion"
                if ok {
                    self.pageFailed = false
                    if let review = URL(string: "\(self.config.baseURL)/review") {
                        self.webView.load(URLRequest(url: review))
                    }
                    self.window.makeKeyAndOrderFront(nil)
                }
            }
        }
    }

    // --- Optional Hex text capture ------------------------------------------------------

    @objc private func hexQuickCaptureAction() {
        if let process = quickCaptureProcess, process.isRunning {
            quickCaptureItem?.title = "Quick Voice Capture (⌃⌥Space)"
            window.title = "Companion — saving…"
            if let hex = hexExecutable() {
                Task { _ = await runProcessAsync(hex, ["dictation", "stop"], timeout: 15) }
            }
            return
        }
        guard let hex = hexExecutable() else {
            openCapturePage()
            return
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: hex)
        process.arguments = ["dictation", "start", "--print", "--json"]
        let outPipe = Pipe()
        let errPipe = Pipe()
        process.standardOutput = outPipe
        process.standardError = errPipe
        process.terminationHandler = { [weak self] proc in
            let data = outPipe.fileHandleForReading.readDataToEndOfFile()
            let errData = errPipe.fileHandleForReading.readDataToEndOfFile()
            let stdout = String(data: data, encoding: .utf8) ?? ""
            let stderr = String(data: errData, encoding: .utf8) ?? ""
            DispatchQueue.main.async {
                self?.quickCaptureFinished(exitCode: proc.terminationStatus, stdout: stdout, stderr: stderr)
            }
        }
        do {
            try process.run()
            quickCaptureProcess = process
            quickCaptureItem?.title = "Stop Quick Voice Capture (⌃⌥Space)"
            window.title = "Companion — listening…"
            log("quick capture: Hex dictation started")
        } catch {
            log("quick capture start failed: \(error.localizedDescription)")
            openCapturePage()
        }
    }

    private func quickCaptureFinished(exitCode: Int32, stdout: String, stderr: String) {
        quickCaptureProcess = nil
        quickCaptureItem?.title = "Quick Voice Capture (⌃⌥Space)"
        window.title = "Companion"
        guard exitCode == 0 else {
            log("quick capture ended: exit \(exitCode) \(stderr.trimmingCharacters(in: .whitespacesAndNewlines))")
            return
        }
        var transcript = stdout.trimmingCharacters(in: .whitespacesAndNewlines)
        if let data = transcript.data(using: .utf8),
           let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let text = object["text"] as? String {
            transcript = text.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        guard !transcript.isEmpty else { return }
        log("quick capture: transcript \(transcript.count) chars; uploading")
        Task {
            let ok = await http.postTextCapture(text: transcript)
            log("quick capture upload: \(ok)")
            await MainActor.run {
                if ok {
                    self.pageFailed = false
                    if let url = URL(string: "\(self.config.baseURL)/review") {
                        self.webView.load(URLRequest(url: url))
                    }
                    self.window.makeKeyAndOrderFront(nil)
                }
            }
        }
    }

    private func openCapturePage() {
        pageFailed = false
        if let url = URL(string: "\(config.baseURL)/app/") {
            webView.load(URLRequest(url: url))
        }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func openConnectPhoneAction() {
        if connectPhoneWindow == nil {
            connectPhoneWindow = ConnectPhoneWindowController(http: http, config: config, tunnel: tunnel)
        }
        connectPhoneWindow?.present()
    }

    @objc private func openConnectionsAction() {
        if connectionsWindow == nil {
            connectionsWindow = ConnectionsWindowController(tunnel: tunnel, config: config, http: http) { [weak self] in
                self?.updateUI()
            }
        }
        connectionsWindow?.refresh()
        connectionsWindow?.showWindow(nil)
        connectionsWindow?.window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func openObsidianAction() {
        openInObsidian()
    }

    @objc private func openLibraryFolderAction() {
        guard let libraryDir = config?.libraryDir else { return }
        NSWorkspace.shared.open(URL(fileURLWithPath: libraryDir))
    }

    @objc private func reloadAction() {
        if baseUp {
            webView.reload()
        } else {
            loadStartPage()
        }
    }

    private func openInObsidian() {
        guard let libraryDir = config?.libraryDir else { return }
        let folder = URL(fileURLWithPath: libraryDir)
        let appURL = URL(fileURLWithPath: "/Applications/Obsidian.app")
        if FileManager.default.fileExists(atPath: appURL.path) {
            NSWorkspace.shared.open([folder], withApplicationAt: appURL,
                                    configuration: NSWorkspace.OpenConfiguration()) { _, error in
                if let error = error {
                    self.log("open in Obsidian failed: \(error.localizedDescription)")
                }
            }
        } else {
            NSWorkspace.shared.open(folder)
        }
    }

    // --- WKNavigationDelegate --------------------------------------------------------

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        if let path = webView.url?.path { updateSidebarSelection(path) }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        pageLoaded = true
        pageFailed = false
        if let path = webView.url?.path { updateSidebarSelection(path) }
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        pageFailed = true
        log("navigation failed: \(error.localizedDescription)")
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        pageFailed = true
        log("provisional navigation failed: \(error.localizedDescription)")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        log("web content process terminated; reloading")
        webView.reload()
    }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        if origin.host == "127.0.0.1" || origin.host == "localhost" {
            decisionHandler(.grant)
        } else {
            decisionHandler(.deny)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }
        if url.scheme == "companion" {
            let target = url.host ?? url.path
            if target == "obsidian" || target == "open-obsidian" {
                openInObsidian()
            } else if target == "library" {
                openLibraryFolderAction()
            }
            decisionHandler(.cancel)
            return
        }
        if url.scheme == "https" || url.scheme == "http" {
            if url.host == "127.0.0.1" || url.host == "localhost" {
                decisionHandler(.allow)
            } else {
                NSWorkspace.shared.open(url)
                decisionHandler(.cancel)
            }
            return
        }
        if url.scheme == "about" || url.scheme == "data" || url.scheme == "blob" {
            decisionHandler(.allow)
            return
        }
        NSWorkspace.shared.open(url)
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
           let trust = challenge.protectionSpace.serverTrust {
            var error: CFError?
            if SecTrustEvaluateWithError(trust, &error) {
                completionHandler(.performDefaultHandling, nil)
                return
            }
            if let cert = certificateFromFile(config.caCertPath) {
                SecTrustSetAnchorCertificates(trust, [cert] as CFArray)
                SecTrustSetAnchorCertificatesOnly(trust, true)
                var anchoredError: CFError?
                if SecTrustEvaluateWithError(trust, &anchoredError) {
                    completionHandler(.useCredential, URLCredential(trust: trust))
                    return
                }
            }
        }
        completionHandler(.performDefaultHandling, nil)
    }

    // --- WKUIDelegate: JavaScript alerts and confirms ---------------------------------

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = "Companion"
        alert.informativeText = message
        alert.addButton(withTitle: "OK")
        if let window = self.window, window.isVisible {
            alert.beginSheetModal(for: window) { _ in completionHandler() }
        } else {
            alert.runModal()
            completionHandler()
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = "Companion"
        alert.informativeText = message
        alert.addButton(withTitle: "OK")
        alert.addButton(withTitle: "Cancel")
        if let window = self.window, window.isVisible {
            alert.beginSheetModal(for: window) { response in
                completionHandler(response == .alertFirstButtonReturn)
            }
        } else {
            completionHandler(alert.runModal() == .alertFirstButtonReturn)
        }
    }

    // --- Logging ---------------------------------------------------------------------

    private func log(_ message: String) {
        let line = "[\(Date())] \(message)\n"
        let url = URL(fileURLWithPath: logPath)
        let directory = url.deletingLastPathComponent()
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        if let handle = try? FileHandle(forWritingTo: url) {
            defer { try? handle.close() }
            handle.seekToEndOfFile()
            if let data = line.data(using: .utf8) {
                handle.write(data)
            }
        } else {
            try? line.write(to: url, atomically: true, encoding: .utf8)
        }
    }
}
