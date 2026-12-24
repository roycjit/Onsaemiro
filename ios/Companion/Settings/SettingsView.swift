import SwiftUI

struct SettingsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var showingReconnect = false
    @State private var showingForgetDialog = false
    @State private var engineAvailability: ChatEngineAvailability?

    var body: some View {
        NavigationStack {
            List {
                baseSection
                packSection
                quickChatSection
                outboxSection
                aboutSection
            }
            .navigationTitle("Settings")
            .sheet(isPresented: $showingReconnect) {
                PairingView(title: "Reconnect your Base", initialBase: model.baseOrigin ?? "")
            }
            .confirmationDialog(
                "Forget Base?",
                isPresented: $showingForgetDialog,
                titleVisibility: .visible
            ) {
                Button("Forget Base & Delete Waiting Captures", role: .destructive) {
                    model.forgetBase(deleteOutbox: true)
                }
                Button("Keep Waiting Captures") {
                    model.forgetBase(deleteOutbox: false)
                }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("Kept Captures stay on this phone, bound to the old Base, until that Base is paired again.")
            }
            .task(id: [model.selectedEngineID.rawValue, "\(model.needsReconnect)", "\(model.isPaired)"]) {
                let engineID = model.selectedEngineID
                let needsReconnect = model.needsReconnect
                let isPaired = model.isPaired
                engineAvailability = nil
                let availability = await model.engineAvailability(for: engineID)
                guard !Task.isCancelled,
                      model.selectedEngineID == engineID,
                      model.needsReconnect == needsReconnect,
                      model.isPaired == isPaired else { return }
                engineAvailability = availability
            }
        }
    }

    private var baseSection: some View {
        Section("Base") {
            LabeledContent("Address") {
                Text(model.baseOrigin ?? "Not connected")
                    .multilineTextAlignment(.trailing)
                    .textSelection(.enabled)
            }
            if let deviceName = model.deviceName {
                LabeledContent("Device", value: deviceName)
            }
            Button("Reconnect") {
                showingReconnect = true
            }
            .frame(minHeight: 44)
            Button("Forget Base", role: .destructive) {
                showingForgetDialog = true
            }
            .frame(minHeight: 44)
            Text("Captures waiting to upload are bound to the Base they were recorded for. If you keep them when forgetting, they stay on this phone until that Base is paired again.")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }

    private var packSection: some View {
        Section("Pack") {
            if let pack = model.pack {
                if let fetchedAt = model.packFetchedAt {
                    LabeledContent("Last synced", value: fetchedAt.formatted(date: .abbreviated, time: .shortened))
                }
                LabeledContent("Spaces", value: "\(pack.spaces.count)")
                LabeledContent("Memories", value: "\(pack.memoryCount)")
                if pack.truncated {
                    Text("The Pack was trimmed to fit the 5 MB limit. Lowest-ranked memories were left out.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            } else {
                Text("No Pack on this phone yet.")
                    .foregroundStyle(.secondary)
            }

            Button {
                Task { await model.refreshPack() }
            } label: {
                HStack {
                    Text("Refresh Pack")
                    Spacer()
                    if model.isSyncingPack {
                        ProgressView()
                    }
                }
                .frame(minHeight: 44)
            }
            .disabled(model.isSyncingPack)

            if let packError = model.packError {
                Text(packError)
                    .font(.footnote)
                    .foregroundStyle(.red)
            }
        }
    }

    private var quickChatSection: some View {
        Section("Quick chat") {
            Picker("Answer with", selection: $model.selectedEngineID) {
                ForEach(ChatEngineID.allCases, id: \.self) { engine in
                    Text(engine.displayName).tag(engine)
                }
            }
            .frame(minHeight: 44)

            switch engineAvailability {
            case .available:
                Text(availableText(for: model.selectedEngineID))
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            case .unavailable(let reason):
                Text(reason)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            case .none:
                HStack(spacing: 8) {
                    ProgressView()
                    Text("Checking availability…")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }

            Text("This iPhone runs on-device. Base uses your Base's local model; no cloud option here.")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }

    private var outboxSection: some View {
        Section("Outbox") {
            LabeledContent("Waiting", value: "\(model.outboxWaitingCount)")
            LabeledContent("Rejected", value: "\(rejectedCount)")
            Button {
                Task { await model.flushOutbox() }
            } label: {
                Text("Flush now")
                    .frame(minHeight: 44, alignment: .leading)
            }
            Text("Each Capture is bound to its Base. Captures for another Base stay on this phone until that Base is paired again.")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }

    private var aboutSection: some View {
        Section("About") {
            Text("Companion 0.1.0 (1)")
            Text("No analytics, no telemetry. Quick chat on This iPhone never touches the network.")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }

    private var rejectedCount: Int {
        model.outboxItems.filter { $0.error != nil }.count
    }

    private func availableText(for id: ChatEngineID) -> String {
        switch id {
        case .apple:
            return "Available on this iPhone."
        case .base:
            return "Base is available."
        }
    }
}
