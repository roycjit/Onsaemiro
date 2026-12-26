// SPDX-License-Identifier: Apache-2.0
import AppKit
import CoreImage

final class ConnectPhoneWindowController: NSWindowController, NSWindowDelegate {
    private let http: CompanionHTTP
    private let config: CompanionConfig
    private let tunnel: TunnelManager

    private let routeLabel = NSTextField(wrappingLabelWithString: "")
    private let statusLabel = NSTextField(labelWithString: "")
    private let detailLabel = NSTextField(wrappingLabelWithString: "")
    private let qrImageView = NSImageView()
    private let qrHolder = NSView()
    private let codeLabel = NSTextField(labelWithString: "")
    private let spinner = NSProgressIndicator()
    private let newCodeButton = NSButton(title: "New code", target: nil, action: nil)
    private let certButton = NSButton(title: "Save iPhone certificate…", target: nil, action: nil)
    private var timer: Timer?
    private var pairCode = ""
    private var routeBase = ""
    private var routeIsTailscale = false
    private var polling = false
    private var lastState = ""

    init(http: CompanionHTTP, config: CompanionConfig, tunnel: TunnelManager) {
        self.http = http
        self.config = config
        self.tunnel = tunnel
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 470, height: 640),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.title = "Connect iPhone"
        window.center()
        window.isReleasedWhenClosed = false
        super.init(window: window)
        window.delegate = self
        buildUI()
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    private func label(_ text: String, size: CGFloat = 12.5, color: NSColor = .secondaryLabelColor) -> NSTextField {
        let l = NSTextField(wrappingLabelWithString: text)
        l.font = NSFont.systemFont(ofSize: size)
        l.textColor = color
        l.isSelectable = false
        return l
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
            stack.topAnchor.constraint(equalTo: content.topAnchor, constant: 20),
            stack.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 24),
            stack.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -24),
        ])

        let title = NSTextField(labelWithString: "Connect your iPhone")
        title.font = NSFont.systemFont(ofSize: 18, weight: .semibold)
        stack.addArrangedSubview(title)

        routeLabel.font = NSFont.systemFont(ofSize: 12, weight: .medium)
        routeLabel.textColor = .secondaryLabelColor
        stack.addArrangedSubview(routeLabel)

        qrHolder.translatesAutoresizingMaskIntoConstraints = false
        qrHolder.wantsLayer = true
        qrHolder.layer?.backgroundColor = NSColor.white.cgColor
        qrHolder.layer?.cornerRadius = 16
        qrHolder.layer?.borderWidth = 1
        qrHolder.layer?.borderColor = NSColor.separatorColor.cgColor
        qrImageView.translatesAutoresizingMaskIntoConstraints = false
        qrImageView.imageScaling = .scaleProportionallyUpOrDown
        qrImageView.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        qrHolder.addSubview(qrImageView)
        NSLayoutConstraint.activate([
            qrHolder.widthAnchor.constraint(equalToConstant: 236),
            qrHolder.heightAnchor.constraint(equalToConstant: 236),
            qrImageView.topAnchor.constraint(equalTo: qrHolder.topAnchor, constant: 14),
            qrImageView.bottomAnchor.constraint(equalTo: qrHolder.bottomAnchor, constant: -14),
            qrImageView.leadingAnchor.constraint(equalTo: qrHolder.leadingAnchor, constant: 14),
            qrImageView.trailingAnchor.constraint(equalTo: qrHolder.trailingAnchor, constant: -14),
        ])
        stack.addArrangedSubview(qrHolder)
        codeLabel.font = NSFont.monospacedSystemFont(ofSize: 13, weight: .medium)
        codeLabel.textColor = .labelColor
        codeLabel.alignment = .center
        codeLabel.isSelectable = true
        codeLabel.translatesAutoresizingMaskIntoConstraints = false
        codeLabel.widthAnchor.constraint(equalToConstant: 422).isActive = true
        stack.addArrangedSubview(codeLabel)
        stack.setCustomSpacing(10, after: codeLabel)

        let statusRow = NSStackView()
        statusRow.orientation = .horizontal
        statusRow.alignment = .centerY
        statusRow.spacing = 8
        spinner.style = .spinning
        spinner.controlSize = .small
        spinner.isDisplayedWhenStopped = false
        statusLabel.font = NSFont.systemFont(ofSize: 13, weight: .medium)
        statusRow.addArrangedSubview(spinner)
        statusRow.addArrangedSubview(statusLabel)
        stack.addArrangedSubview(statusRow)

        detailLabel.font = NSFont.systemFont(ofSize: 12.5)
        detailLabel.textColor = .secondaryLabelColor
        detailLabel.preferredMaxLayoutWidth = 420
        stack.addArrangedSubview(detailLabel)

        certButton.target = self
        certButton.action = #selector(saveCertificate)
        certButton.bezelStyle = .rounded
        certButton.controlSize = .small
        certButton.isHidden = true
        stack.addArrangedSubview(certButton)

        let spacer = NSView()
        spacer.translatesAutoresizingMaskIntoConstraints = false
        spacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        newCodeButton.target = self
        newCodeButton.action = #selector(newCode)
        newCodeButton.bezelStyle = .rounded
        newCodeButton.controlSize = .small
        let doneButton = NSButton(title: "Done", target: self, action: #selector(closeWindow))
        doneButton.bezelStyle = .rounded
        doneButton.controlSize = .small
        doneButton.keyEquivalent = "\r"
        let buttons = NSStackView(views: [newCodeButton, spacer, doneButton])
        buttons.orientation = .horizontal
        buttons.alignment = .centerY
        buttons.spacing = 8
        buttons.translatesAutoresizingMaskIntoConstraints = false
        stack.addArrangedSubview(buttons)
        buttons.widthAnchor.constraint(equalToConstant: 422).isActive = true
    }

    func present() {
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        startPairing()
    }

    func windowWillClose(_ notification: Notification) {
        timer?.invalidate()
        timer = nil
        Task { _ = await http.apiJSON("/api/pair/cancel", method: "POST") }
    }

    // --- Route ------------------------------------------------------------------------

    private func detectRoute() -> Bool {
        let status = tunnel.readStatus()
        if tunnel.settings.tailscaleEnabled && status.state == "running" && !status.url.isEmpty {
            var base = status.url
            if !base.hasSuffix("/app/") {
                if base.hasSuffix("/") { base += "app/" } else { base += "/app/" }
            }
            routeBase = base
            routeIsTailscale = true
            routeLabel.stringValue = "Route: Tailscale (works at home and away). Make sure Tailscale is on for this iPhone."
            certButton.isHidden = true
            return true
        }
        if let lan = config.lanBaseURL {
            routeBase = lan
            routeIsTailscale = false
            routeLabel.stringValue = "Route: Home Wi-Fi (\(currentLANIP() ?? "LAN")). The iPhone must be on this Wi-Fi; first time needs the certificate below."
            certButton.isHidden = false
            return true
        }
        if tunnel.settings.tailscaleEnabled && (status.state == "starting" || status.state == "login") {
            routeLabel.stringValue = "Route: Tailscale is starting — finish its login in Connections if asked, then tap New code."
        } else {
            routeLabel.stringValue = "No route ready. Open Connections (⌘,) and turn on Tailscale, then tap New code."
        }
        certButton.isHidden = true
        return false
    }

    // --- Pairing ----------------------------------------------------------------------

    @objc private func newCode() {
        startPairing()
    }

    private func startPairing() {
        timer?.invalidate()
        timer = nil
        pairCode = ""
        lastState = ""
        qrImageView.image = nil
        codeLabel.stringValue = ""
        guard detectRoute() else {
            statusLabel.stringValue = "Not ready"
            detailLabel.stringValue = "Companion could not find a working connection route. Turn on Tailscale in Connections, or run `sh scripts/bootstrap.sh` to set up HTTPS on your home Wi-Fi."
            spinner.stopAnimation(nil)
            return
        }
        spinner.startAnimation(nil)
        statusLabel.stringValue = "Generating code…"
        detailLabel.stringValue = "Scan this code with the iPhone Camera app. The token is exchanged automatically — nothing to paste."
        Task { [weak self] in
            guard let self else { return }
            let result = await self.http.apiJSON("/api/pair/start", method: "POST")
            await MainActor.run {
                guard let (status, obj) = result, status == 200, let code = obj?["code"] as? String else {
                    self.statusLabel.stringValue = "Base is not answering"
                    self.detailLabel.stringValue = "Wait for the Base to start, then tap New code."
                    self.spinner.stopAnimation(nil)
                    return
                }
                self.pairCode = code
                self.qrImageView.image = Self.qrImage(for: self.routeBase + "#pair=" + code)
                let pretty = code.count == 8 ? "\(code.prefix(4))-\(code.suffix(4))" : code
                self.codeLabel.stringValue = "Or enter code: \(pretty)"
                self.statusLabel.stringValue = "Waiting for iPhone to scan…"
                self.setupTimer()
                Task { await self.pollStatus() }
            }
        }
    }

    private func setupTimer() {
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            Task { await self?.pollStatus() }
        }
    }

    private func pollStatus() async {
        if polling { return }
        polling = true
        defer { polling = false }
        guard let result = await http.apiJSON("/api/pair/status") else {
            await MainActor.run {
                if self.lastState.isEmpty || self.lastState == "waiting" {
                    self.statusLabel.stringValue = "Waiting for Base…"
                }
            }
            return
        }
        let (code, obj) = result
        guard code == 200, let state = obj?["state"] as? String else { return }
        let device = obj?["device"] as? [String: Any]
        let name = device?["name"] as? String ?? "iPhone"
        let ip = device?["last_ip"] as? String ?? ""
        await MainActor.run {
            guard state != "idle" else { return }
            switch state {
            case "waiting":
                if self.lastState != "waiting" {
                    self.statusLabel.stringValue = "Waiting for iPhone to scan…"
                    self.spinner.startAnimation(nil)
                }
            case "claimed":
                if !ip.isEmpty { self.tunnel.addAllowedPeer(ip) }
                if self.lastState != "claimed" && self.lastState != "installed" {
                    self.statusLabel.stringValue = "Paired with \(name)"
                    self.statusLabel.textColor = NSColor.systemGreen
                    self.detailLabel.stringValue = "On the iPhone, tap Share → Add to Home Screen → Add, then open the Companion icon. If it asks to connect, enter the code above in Settings → Pairing code."
                    self.spinner.stopAnimation(nil)
                }
            case "installed":
                if !ip.isEmpty { self.tunnel.addAllowedPeer(ip) }
                if self.lastState != "installed" {
                    self.statusLabel.stringValue = "✓ \(name) is ready"
                    self.statusLabel.textColor = NSColor.systemGreen
                    self.detailLabel.stringValue = "The iPhone is paired and on the Home Screen. Keep Companion running on the Mac so the Base and tunnel stay available."
                    self.spinner.stopAnimation(nil)
                }
            case "expired":
                if self.lastState != "expired" {
                    self.statusLabel.stringValue = "Code expired"
                    self.statusLabel.textColor = NSColor.systemOrange
                    self.detailLabel.stringValue = "Tap New code to show a fresh QR code."
                    self.spinner.stopAnimation(nil)
                }
            default:
                break
            }
            self.lastState = state
        }
    }

    private static func qrImage(for string: String) -> NSImage? {
        guard let data = string.data(using: .utf8), let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
        filter.setValue(data, forKey: "inputMessage")
        filter.setValue("M", forKey: "inputCorrectionLevel")
        guard let output = filter.outputImage else { return nil }
        let scaled = output.transformed(by: CGAffineTransform(scaleX: 8, y: 8))
        let rep = NSCIImageRep(ciImage: scaled)
        let image = NSImage(size: rep.size)
        image.addRepresentation(rep)
        return image
    }

    // --- LAN certificate --------------------------------------------------------------

    @objc private func saveCertificate() {
        Task { [weak self] in
            guard let self else { return }
            guard let (status, data) = await self.http.getData("/pair/ca.mobileconfig"), status == 200 else {
                await MainActor.run {
                    self.detailLabel.stringValue = "Could not fetch the certificate profile from the Base (is HTTPS configured?)."
                }
                return
            }
            await MainActor.run {
                let panel = NSSavePanel()
                panel.title = "Save iPhone certificate profile"
                panel.nameFieldStringValue = "Companion-CA.mobileconfig"
                panel.canCreateDirectories = true
                panel.beginSheetModal(for: self.window!) { response in
                    guard response == .OK, let url = panel.url else { return }
                    do {
                        try data.write(to: url)
                        self.detailLabel.stringValue = "Saved \(url.lastPathComponent). AirDrop it to the iPhone, install it in Settings › Profile Downloaded, then enable it in Certificate Trust Settings."
                    } catch {
                        self.detailLabel.stringValue = "Could not save the profile: \(error.localizedDescription)"
                    }
                }
            }
        }
    }

    @objc private func closeWindow() {
        window?.close()
    }
}
