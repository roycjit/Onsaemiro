import SwiftUI

struct OnboardingView: View {
    var body: some View {
        NavigationStack {
            PairingForm(
                submitTitle: "Connect",
                initialBase: "",
                showsPrivacyNote: true
            )
            .navigationTitle("Connect your Base")
        }
    }
}

struct PairingView: View {
    @Environment(\.dismiss) private var dismiss
    @EnvironmentObject private var model: AppModel

    let title: String
    let initialBase: String

    init(title: String = "Reconnect your Base", initialBase: String = "") {
        self.title = title
        self.initialBase = initialBase
    }

    var body: some View {
        NavigationStack {
            PairingForm(
                submitTitle: title == "Reconnect your Base" ? "Reconnect" : "Connect",
                initialBase: initialBase,
                showsPrivacyNote: false
            ) {
                dismiss()
            }
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") {
                        dismiss()
                    }
                }
            }
        }
        .onAppear {
            if !model.pairingBusy {
                model.pairingError = nil
            }
        }
    }
}

struct PairingForm: View {
    @EnvironmentObject private var model: AppModel

    let submitTitle: String
    let initialBase: String
    let showsPrivacyNote: Bool
    let onPaired: (() -> Void)?

    @State private var baseRaw: String
    @State private var codeRaw = ""
    @State private var showingScanner = false

    init(
        submitTitle: String = "Connect",
        initialBase: String = "",
        showsPrivacyNote: Bool = false,
        onPaired: (() -> Void)? = nil
    ) {
        self.submitTitle = submitTitle
        self.initialBase = initialBase
        self.showsPrivacyNote = showsPrivacyNote
        self.onPaired = onPaired
        _baseRaw = State(initialValue: initialBase)
    }

    var body: some View {
        Form {
            if showsPrivacyNote {
                Section {
                    Text("This iPhone chat runs on-device. Nothing goes to cloud.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
            }

            Section {
                TextField("Base address", text: $baseRaw, prompt: Text("https://192.168.1.20:8765"))
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .textContentType(.URL)
                    .accessibilityLabel("Base address")
                TextField("Pairing code", text: $codeRaw, prompt: Text("8-character code"))
                    .textInputAutocapitalization(.characters)
                    .autocorrectionDisabled()
                    .textContentType(.oneTimeCode)
                    .font(.body.monospaced())
                    .accessibilityLabel("8-character pairing code")
            } header: {
                Text("Pairing")
            } footer: {
                Text("On the Mac, click the iPhone icon in Companion, then type the 8-character code under the QR code, paste the pairing link into Base address, or scan the QR code. If you leave this screen, waiting Captures for an earlier Base stay on this phone until that Base is paired again.")
            }

            if waitingForOtherBaseCount > 0 {
                Section {
                    Text(waitingForOtherBaseMessage)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }

            Section {
                Button {
                    connect()
                } label: {
                    HStack(spacing: 8) {
                        if model.pairingBusy {
                            ProgressView()
                        }
                        Text(model.pairingBusy ? "Connecting…" : submitTitle)
                            .fontWeight(.semibold)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44)
                }
                .disabled(model.pairingBusy)
                .accessibilityLabel(model.pairingBusy ? "Connecting to Base" : submitTitle)

                if QRScannerView.isAvailable {
                    Button {
                        showingScanner = true
                    } label: {
                        Label("Scan QR code", systemImage: "qrcode.viewfinder")
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    }
                    .disabled(model.pairingBusy)
                }
            }

            if let pairingError = model.pairingError {
                Section {
                    Text(pairingError)
                        .foregroundStyle(.red)
                        .accessibilityLabel("Error: \(pairingError)")
                }
            }
        }
        .sheet(isPresented: $showingScanner) {
            QRScannerView { code in
                showingScanner = false
                Task { @MainActor in
                    let paired = await model.pairFromLink(code)
                    if paired {
                        onPaired?()
                    }
                }
            }
        }
    }

    private var waitingForOtherBaseCount: Int {
        let target = BaseEndpoint(raw: baseRaw)?.origin ?? model.baseOrigin
        guard let target else { return model.outboxItems.count }
        return model.outboxItems.filter { $0.baseOrigin != target }.count
    }

    private var waitingForOtherBaseMessage: String {
        if waitingForOtherBaseCount == 1 {
            return "1 waiting Capture for another Base stays on this phone until that Base is paired again."
        }
        return "\(waitingForOtherBaseCount) waiting Captures for another Base stay on this phone until that Base is paired again."
    }

    private func connect() {
        Task {
            let paired: Bool
            if PairingLink.parse(baseRaw) != nil {
                paired = await model.pairFromLink(baseRaw)
            } else {
                paired = await model.pair(baseRaw: baseRaw, codeRaw: codeRaw)
            }
            if paired {
                onPaired?()
            }
        }
    }
}
