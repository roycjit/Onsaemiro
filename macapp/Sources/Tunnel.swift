// SPDX-License-Identifier: Apache-2.0
import AppKit
import Foundation
import Darwin

struct ConnectionSettings: Codable {
    var routerEnabled: Bool = true
    var tailscaleEnabled: Bool = false
    var defaultRoute: String = "router-wireguard"
    var tailscaleAuthKey: String = ""
    var allowedSatellite: String = ""
}

struct TunnelStatusInfo {
    var state: String = "stopped"
    var url: String = ""
    var loginURL: String = ""
    var error: String = ""
}

/// Runs the bundled `companion-tunnel` helper (Go + tailscale.com/tsnet) as a
/// child process. No root, no system extension, no Tailscale login on the Mac
/// when an auth key is configured; quitting the app stops the tunnel.
final class TunnelManager {
    private(set) var settings: ConnectionSettings
    private var process: Process?
    private let appSupportDir: String
    private let settingsPath: String
    private let statusPath: String
    private let stateDir: String
    let allowedPeersPath: String
    let helperPath: String
    private var lastStart = Date.distantPast
    private var lastChildCheck = Date.distantPast

    init() {
        let home = NSHomeDirectory()
        appSupportDir = home + "/Library/Application Support/Companion"
        settingsPath = appSupportDir + "/connections.json"
        statusPath = appSupportDir + "/tunnel-status.json"
        stateDir = appSupportDir + "/tailscale"
        allowedPeersPath = appSupportDir + "/allowed-peers.json"
        helperPath = Bundle.main.bundlePath + "/Contents/Resources/companion-tunnel"
        try? FileManager.default.createDirectory(atPath: appSupportDir, withIntermediateDirectories: true)
        try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: appSupportDir)
        if let data = try? Data(contentsOf: URL(fileURLWithPath: settingsPath)),
           let loaded = try? JSONDecoder().decode(ConnectionSettings.self, from: data) {
            settings = loaded
        } else {
            settings = ConnectionSettings()
        }
    }

    func save() {
        if let data = try? JSONEncoder().encode(settings) {
            try? data.write(to: URL(fileURLWithPath: settingsPath), options: [.atomic])
            try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: settingsPath)
        }
    }

    func update(_ mutate: (inout ConnectionSettings) -> Void) {
        mutate(&settings)
        save()
    }

    func allowedPeers() -> [String] {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: allowedPeersPath)),
              let list = try? JSONDecoder().decode([String].self, from: data) else { return [] }
        return list
    }

    func addAllowedPeer(_ ip: String) {
        let value = ip.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return }
        var list = allowedPeers()
        if list.contains(value) { return }
        list.append(value)
        if let data = try? JSONEncoder().encode(list) {
            try? data.write(to: URL(fileURLWithPath: allowedPeersPath), options: [.atomic])
            try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: allowedPeersPath)
        }
    }

    func removeAllowedPeer(_ ip: String) {
        let value = ip.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return }
        let list = allowedPeers().filter { $0 != value }
        if let data = try? JSONEncoder().encode(list) {
            try? data.write(to: URL(fileURLWithPath: allowedPeersPath), options: [.atomic])
        }
    }

    func readStatus() -> TunnelStatusInfo {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: statusPath)),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return TunnelStatusInfo()
        }
        var st = TunnelStatusInfo()
        st.state = obj["state"] as? String ?? "unknown"
        st.url = obj["url"] as? String ?? ""
        st.loginURL = obj["login_url"] as? String ?? ""
        st.error = obj["error"] as? String ?? ""
        return st
    }

    var isRunning: Bool { process?.isRunning ?? false }

    func startIfEnabled() {
        if settings.tailscaleEnabled { start() }
    }

    func start() {
        stop()
        lastStart = Date()
        guard FileManager.default.isExecutableFile(atPath: helperPath) else {
            writeFixedStatus(state: "error", error: "companion-tunnel helper is missing from the app bundle")
            return
        }
        try? FileManager.default.createDirectory(atPath: stateDir, withIntermediateDirectories: true)
        try? FileManager.default.removeItem(atPath: statusPath)
        let config = CompanionConfig.load(prototypeDir: CompanionPaths.prototypeDir)
        var args = [
            "--hostname", "companion-base",
            "--state-dir", stateDir,
            "--status", statusPath,
            "--target", "https://127.0.0.1:\(config.port)",
            "--allowed-file", allowedPeersPath,
        ]
        let authKey = settings.tailscaleAuthKey.trimmingCharacters(in: .whitespacesAndNewlines)
        let allowed = settings.allowedSatellite.trimmingCharacters(in: .whitespacesAndNewlines)
        if !allowed.isEmpty { args += ["--allow", allowed] }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: helperPath)
        p.arguments = args
        var env = ProcessInfo.processInfo.environment
        if !authKey.isEmpty { env["COMPANION_TS_AUTHKEY"] = authKey }
        p.environment = env
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = pipe
        let logPath = NSHomeDirectory() + "/Library/Logs/Companion-tunnel.log"
        try? Data().write(to: URL(fileURLWithPath: logPath))
        pipe.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil; return }
            if let fh = try? FileHandle(forWritingTo: URL(fileURLWithPath: logPath)) {
                fh.seekToEndOfFile()
                fh.write(data)
                try? fh.close()
            }
        }
        do {
            try p.run()
            process = p
        } catch {
            writeFixedStatus(state: "error", error: error.localizedDescription)
        }
    }

    /// Called periodically from the app: kills any stuck child processes the
    /// helper may have forked (a macOS fork-safety bug in Tailscale's cert path)
    /// and restarts the helper if it is not running.
    func ensureRunning() {
        guard settings.tailscaleEnabled else { return }
        if let p = process, p.isRunning {
            if Date().timeIntervalSince(lastChildCheck) > 30 {
                lastChildCheck = Date()
                killHelperChildren(of: p.processIdentifier)
            }
            return
        }
        if Date().timeIntervalSince(lastStart) > 12 {
            start()
        }
    }

    private func killHelperChildren(of pid: Int32) {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/pgrep")
        p.arguments = ["-P", String(pid)]
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return }
        p.waitUntilExit()
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        guard let out = String(data: data, encoding: .utf8) else { return }
        for line in out.split(separator: "\n") {
            if let child = Int32(line.trimmingCharacters(in: .whitespaces)) {
                kill(child, SIGKILL)
            }
        }
    }

    private func writeFixedStatus(state: String, error: String) {
        let dict: [String: Any] = ["state": state, "error": error]
        if let data = try? JSONSerialization.data(withJSONObject: dict, options: []) {
            try? data.write(to: URL(fileURLWithPath: statusPath), options: [.atomic])
        }
    }

    func stop() {
        guard let p = process else { return }
        killHelperChildren(of: p.processIdentifier)
        if p.isRunning { p.terminate() }
        usleep(400_000)
        if p.isRunning { kill(p.processIdentifier, SIGKILL) }
        process = nil
    }
}

final class ConnectionsWindowController: NSWindowController, NSTextFieldDelegate {
    private let tunnel: TunnelManager
    private let config: CompanionConfig
    private let http: CompanionHTTP
    private let onChanged: () -> Void

    private var defaultPopup: NSPopUpButton!
    private var routerCheck: NSButton!
    private var tailscaleCheck: NSButton!
    private var authField: NSSecureTextField!
    private var allowField: NSTextField!
    private var statusLabel: NSTextField!
    private var urlLabel: NSTextField!
    private var copyButton: NSButton!
    private var loginButton: NSButton!
    private var devicesStack: NSStackView!

    init(tunnel: TunnelManager, config: CompanionConfig, http: CompanionHTTP, onChanged: @escaping () -> Void) {
        self.tunnel = tunnel
        self.config = config
        self.http = http
        self.onChanged = onChanged
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 620, height: 780),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.title = "Connections"
        window.center()
        window.isReleasedWhenClosed = false
        super.init(window: window)
        buildUI()
        refresh()
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    private func label(_ text: String, size: CGFloat = 12.5, color: NSColor = .secondaryLabelColor) -> NSTextField {
        let l = NSTextField(wrappingLabelWithString: text)
        l.font = NSFont.systemFont(ofSize: size)
        l.textColor = color
        l.isSelectable = false
        return l
    }

    private func row(_ views: [NSView], spacing: CGFloat = 8) -> NSStackView {
        let s = NSStackView(views: views)
        s.orientation = .horizontal
        s.alignment = .centerY
        s.spacing = spacing
        return s
    }

    private func buildUI() {
        guard let content = window?.contentView else { return }
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 10
        stack.translatesAutoresizingMaskIntoConstraints = false
        content.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.topAnchor.constraint(equalTo: content.topAnchor, constant: 22),
            stack.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 24),
            stack.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -24),
        ])

        let title = NSTextField(labelWithString: "How the satellite reaches this Base")
        title.font = NSFont.systemFont(ofSize: 17, weight: .semibold)
        stack.addArrangedSubview(title)
        stack.addArrangedSubview(label("Router WireGuard is the default provision when the router's WireGuard server is reachable. Tailscale is the built-in fallback that works without a router at home; both end at this Mac's Base."))

        defaultPopup = NSPopUpButton(frame: .zero, pullsDown: false)
        defaultPopup.addItems(withTitles: ["Router WireGuard (default)", "Tailscale (embedded)"])
        defaultPopup.selectItem(at: tunnel.settings.defaultRoute == "tailscale" ? 1 : 0)
        defaultPopup.target = self
        defaultPopup.action = #selector(defaultRouteChanged)
        stack.addArrangedSubview(row([label("Default route", size: 12.5, color: .labelColor), defaultPopup]))

        // --- Router WireGuard provision ---
        routerCheck = NSButton(checkboxWithTitle: "Router WireGuard provision", target: self, action: #selector(routerToggled))
        routerCheck.state = tunnel.settings.routerEnabled ? .on : .off
        stack.addArrangedSubview(routerCheck)
        stack.addArrangedSubview(label("Phone: WireGuard app → router → \(config.baseURL)/app/. Needs the router's WireGuard server enabled and any conflicting VPN client off; keep the Mac's LAN IP reserved."))

        let divider = NSBox()
        divider.boxType = .separator
        divider.translatesAutoresizingMaskIntoConstraints = false
        divider.widthAnchor.constraint(equalToConstant: 560).isActive = true
        stack.addArrangedSubview(divider)

        // --- Tailscale provision ---
        tailscaleCheck = NSButton(checkboxWithTitle: "Remote access via Tailscale (embedded)", target: self, action: #selector(tailscaleToggled))
        tailscaleCheck.state = tunnel.settings.tailscaleEnabled ? .on : .off
        stack.addArrangedSubview(tailscaleCheck)
        stack.addArrangedSubview(label("Runs a Tailscale node inside the app (userspace, no admin password, no system extension, no Tailscale app on this Mac). Turning the switch off or quitting Companion stops it."))

        authField = NSSecureTextField(frame: .zero)
        authField.placeholderString = "Auth key (optional: leave empty for a one-time browser login link)"
        authField.stringValue = tunnel.settings.tailscaleAuthKey
        authField.delegate = self
        authField.widthAnchor.constraint(equalToConstant: 560).isActive = true
        stack.addArrangedSubview(label("Tailscale auth key (stored locally, chmod 600)"))
        stack.addArrangedSubview(authField)

        allowField = NSTextField(frame: .zero)
        allowField.placeholderString = "Satellite machine name / 100.x / Tailscale public key (optional; empty = any tailnet device)"
        allowField.stringValue = tunnel.settings.allowedSatellite
        allowField.delegate = self
        allowField.widthAnchor.constraint(equalToConstant: 560).isActive = true
        stack.addArrangedSubview(label("Allow only this satellite device"))
        stack.addArrangedSubview(allowField)

        statusLabel = label("Off", size: 12.5)
        loginButton = NSButton(title: "Open login link", target: self, action: #selector(openLoginLink))
        loginButton.bezelStyle = .rounded
        loginButton.controlSize = .small
        loginButton.isHidden = true
        stack.addArrangedSubview(row([statusLabel, loginButton]))

        urlLabel = label("Turn on the switch to start the embedded Tailscale node.")
        urlLabel.isSelectable = true
        urlLabel.font = NSFont.monospacedSystemFont(ofSize: 11.5, weight: .regular)
        urlLabel.lineBreakMode = .byTruncatingMiddle
        copyButton = NSButton(title: "Copy URL", target: self, action: #selector(copyURL))
        copyButton.bezelStyle = .rounded
        copyButton.controlSize = .small
        copyButton.isEnabled = false
        stack.addArrangedSubview(row([urlLabel, copyButton], spacing: 10))

        let devicesTitle = NSTextField(labelWithString: "Paired devices")
        devicesTitle.font = NSFont.systemFont(ofSize: 13, weight: .semibold)
        stack.addArrangedSubview(devicesTitle)
        devicesStack = NSStackView()
        devicesStack.orientation = .vertical
        devicesStack.alignment = .leading
        devicesStack.spacing = 6
        devicesStack.translatesAutoresizingMaskIntoConstraints = false
        stack.addArrangedSubview(devicesStack)

        let keysButton = NSButton(title: "Create auth key ↗", target: self, action: #selector(openKeysPage))
        keysButton.bezelStyle = .rounded
        keysButton.controlSize = .small
        let doneButton = NSButton(title: "Done", target: self, action: #selector(closeWindow))
        doneButton.bezelStyle = .rounded
        doneButton.keyEquivalent = "\r"
        let spacer = NSView()
        spacer.translatesAutoresizingMaskIntoConstraints = false
        spacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        stack.addArrangedSubview(row([keysButton, label("Enable HTTPS for the tailnet in Tailscale admin → DNS, then connect the phone's Tailscale app.", size: 11.5), spacer, doneButton]))
    }

    func refresh() {
        guard statusLabel != nil else { return }
        Task { await loadDevices() }
        let st = tunnel.readStatus()
        if !tunnel.settings.tailscaleEnabled {
            statusLabel.stringValue = "Off"
            statusLabel.textColor = .secondaryLabelColor
            statusLabel.toolTip = nil
            urlLabel.stringValue = "Turn on the switch to start the embedded Tailscale node."
            copyButton.isEnabled = false
            loginButton.isHidden = true
            return
        }
        urlLabel.stringValue = st.url.isEmpty ? "Tailscale URL appears when the node is connected…" : st.url
        urlLabel.toolTip = st.url
        copyButton.isEnabled = !st.url.isEmpty
        loginButton.isHidden = st.loginURL.isEmpty
        statusLabel.toolTip = st.loginURL.isEmpty ? nil : st.loginURL
        switch st.state {
        case "running":
            statusLabel.stringValue = "Connected — the paired satellite can reach this Base over Tailscale."
            statusLabel.textColor = .systemGreen
        case "login":
            statusLabel.stringValue = "Login needed — finish signing in to Tailscale in your browser."
            statusLabel.textColor = .systemOrange
        case "starting":
            statusLabel.stringValue = "Starting Tailscale node…"
            statusLabel.textColor = .systemOrange
        case "error":
            statusLabel.stringValue = "Error: " + st.error
            statusLabel.textColor = .systemRed
        default:
            statusLabel.stringValue = "Stopped"
            statusLabel.textColor = .secondaryLabelColor
        }
    }

    private func loadDevices() async {
        guard let result = await http.apiJSON("/api/devices") else {
            await MainActor.run { self.renderDevices(nil) }
            return
        }
        let (status, obj) = result
        let devices = status == 200 ? (obj?["devices"] as? [[String: Any]] ?? []) : nil
        await MainActor.run { self.renderDevices(devices) }
    }

    private func renderDevices(_ devices: [[String: Any]]?) {
        guard devicesStack != nil else { return }
        for view in devicesStack.arrangedSubviews { devicesStack.removeArrangedSubview(view); view.removeFromSuperview() }
        guard let devices else {
            devicesStack.addArrangedSubview(label("Could not load paired devices.", size: 12))
            return
        }
        if devices.isEmpty {
            devicesStack.addArrangedSubview(label("No paired devices yet. Use Connect iPhone in the toolbar.", size: 12))
            return
        }
        for device in devices {
            let name = device["name"] as? String ?? "Device"
            let ip = device["last_ip"] as? String ?? ""
            let installed = (device["installed"] as? Bool ?? false) ? "on Home Screen" : "not installed yet"
            let id = device["id"] as? String ?? ""
            let info = label("\(name) · \(ip.isEmpty ? "no IP" : ip) · \(installed)", size: 12, color: .labelColor)
            info.lineBreakMode = .byTruncatingTail
            info.setContentHuggingPriority(.defaultLow, for: .horizontal)
            let revoke = NSButton(title: "Revoke", target: self, action: #selector(revokeDevice(_:)))
            revoke.bezelStyle = .rounded
            revoke.controlSize = .small
            revoke.identifier = NSUserInterfaceItemIdentifier(id)
            revoke.toolTip = ip
            let row = NSStackView(views: [info, revoke])
            row.orientation = .horizontal
            row.alignment = .centerY
            row.spacing = 8
            devicesStack.addArrangedSubview(row)
        }
    }

    @objc private func revokeDevice(_ sender: NSButton) {
        guard let id = sender.identifier?.rawValue, !id.isEmpty else { return }
        let ip = sender.toolTip ?? ""
        sender.isEnabled = false
        Task {
            _ = await http.apiJSON("/api/devices/\(id)", method: "DELETE")
            if !ip.isEmpty { tunnel.removeAllowedPeer(ip) }
            await MainActor.run {
                self.refresh()
                self.onChanged()
            }
        }
    }

    private func restartIfEnabled() {
        if tunnel.settings.tailscaleEnabled { tunnel.start() } else { tunnel.stop() }
        refresh()
        onChanged()
    }

    @objc private func defaultRouteChanged() {
        tunnel.update { $0.defaultRoute = defaultPopup.indexOfSelectedItem == 1 ? "tailscale" : "router-wireguard" }
        onChanged()
    }

    @objc private func routerToggled() {
        tunnel.update { $0.routerEnabled = (routerCheck.state == .on) }
        onChanged()
    }

    @objc private func tailscaleToggled() {
        tunnel.update { $0.tailscaleEnabled = (tailscaleCheck.state == .on) }
        restartIfEnabled()
    }

    func controlTextDidEndEditing(_ obj: Notification) {
        guard let field = obj.object as? NSTextField else { return }
        let value = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        if field === authField {
            if tunnel.settings.tailscaleAuthKey != value {
                tunnel.update { $0.tailscaleAuthKey = value }
                restartIfEnabled()
            }
        } else if field === allowField {
            if tunnel.settings.allowedSatellite != value {
                tunnel.update { $0.allowedSatellite = value }
                restartIfEnabled()
            }
        }
    }

    @objc private func copyURL() {
        let url = tunnel.readStatus().url
        guard !url.isEmpty else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(url, forType: .string)
    }

    @objc private func openLoginLink() {
        let link = tunnel.readStatus().loginURL
        if let url = URL(string: link) { NSWorkspace.shared.open(url) }
    }

    @objc private func openKeysPage() {
        if let url = URL(string: "https://login.tailscale.com/admin/settings/keys") {
            NSWorkspace.shared.open(url)
        }
    }

    @objc private func closeWindow() {
        window?.close()
    }
}
