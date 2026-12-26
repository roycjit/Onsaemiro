// SPDX-License-Identifier: Apache-2.0
import SwiftUI

struct QuickChatView: View {
    @EnvironmentObject private var model: AppModel
    @StateObject private var chat = QuickChatModel()
    @State private var selectedSpaceID: String? = nil

    private var trimmedQuestion: String {
        chat.question.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var canSend: Bool {
        !trimmedQuestion.isEmpty && !chat.isAsking
    }

    private var availabilityTaskID: [String] {
        [
            model.selectedEngineID.rawValue,
            selectedSpaceID ?? "",
            "\(model.needsReconnect)",
            "\(model.isPaired)",
        ]
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                controls
                Divider()
                transcript
            }
            .navigationTitle("Ask")
            .safeAreaInset(edge: .bottom, spacing: 0) {
                inputBar
            }
            .task(id: availabilityTaskID) {
                let engineID = model.selectedEngineID
                let spaceID = selectedSpaceID
                await chat.refreshAvailability(engineID: engineID, app: model)
                if engineID == .base, !Task.isCancelled {
                    await model.preloadBase(
                        spaceID: spaceID,
                        conversationID: chat.conversationID.uuidString
                    )
                }
            }
            .onChange(of: model.pack?.spaces.map(\.id)) { _, spaceIDs in
                guard let selected = selectedSpaceID else { return }
                if !(spaceIDs ?? []).contains(selected) {
                    selectedSpaceID = nil
                }
            }
        }
    }

    private var controls: some View {
        VStack(alignment: .leading, spacing: 10) {
            Picker("Answer with", selection: $model.selectedEngineID) {
                ForEach(ChatEngineID.allCases, id: \.self) { engine in
                    Text(engine.displayName).tag(engine)
                }
            }
            .pickerStyle(.segmented)
            .frame(minHeight: 44)

            availabilityCaption

            HStack(spacing: 8) {
                Text("Space")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .accessibilityHidden(true)
                Spacer(minLength: 0)
                Picker("Space", selection: $selectedSpaceID) {
                    Text("All Spaces").tag(String?.none)
                    ForEach(model.pack?.spaces ?? []) { space in
                        Text(space.name).tag(Optional(space.id))
                    }
                }
                .pickerStyle(.menu)
                .labelsHidden()
                .accessibilityLabel("Space")
            }
            .frame(minHeight: 44)
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .padding(.bottom, 10)
    }

    @ViewBuilder
    private var availabilityCaption: some View {
        switch chat.availability {
        case .available:
            Text(availableCaption)
                .font(.footnote)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, alignment: .leading)
        case .unavailable(let reason):
            Text(reason)
                .font(.footnote)
                .foregroundStyle(.orange)
                .frame(maxWidth: .infinity, alignment: .leading)
        case .none:
            HStack(spacing: 6) {
                ProgressView()
                    .controlSize(.small)
                Text("Checking availability…")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var availableCaption: String {
        switch model.selectedEngineID {
        case .apple:
            return "On-device · nothing leaves this iPhone"
        case .base:
            return "Base at \(model.baseOrigin ?? "your Base") · uses the Base's local model"
        }
    }

    private var transcript: some View {
        ScrollViewReader { proxy in
            ScrollView {
                if chat.turns.isEmpty {
                    emptyState
                } else {
                    LazyVStack(alignment: .leading, spacing: 16) {
                        ForEach(chat.turns) { turn in
                            ChatTurnView(turn: turn)
                                .id(turn.id)
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 12)
                }
            }
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: chat.turns) { _, turns in
                guard let last = turns.last else { return }
                withAnimation(.easeOut(duration: 0.2)) {
                    proxy.scrollTo(last.id, anchor: .bottom)
                }
            }
        }
    }

    private var emptyState: some View {
        VStack(spacing: 12) {
            Image(systemName: "text.bubble")
                .font(.largeTitle)
                .foregroundStyle(.secondary)
                .accessibilityHidden(true)
            Text("Ask about your Library.")
                .font(.headline)
            Text("This iPhone answers from the offline copy, on-device. Your Mac uses its local model.")
                .font(.body)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
            Text("No cloud option here.")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 24)
        .padding(.top, 48)
        .padding(.bottom, 24)
    }

    private var inputBar: some View {
        HStack(alignment: .center, spacing: 8) {
            TextField("Ask about your Library…", text: $chat.question)
                .textFieldStyle(.roundedBorder)
                .submitLabel(.send)
                .onSubmit { send() }
                .frame(minHeight: 44)
                .accessibilityLabel("Question")
                .accessibilityHint("Ask about your Library")
            Button(action: send) {
                ZStack {
                    if chat.isAsking {
                        ProgressView()
                            .accessibilityHidden(true)
                    } else {
                        Image(systemName: "arrow.up.circle.fill")
                            .font(.title2)
                            .foregroundStyle(canSend ? Color.accentColor : Color.secondary)
                            .accessibilityHidden(true)
                    }
                }
                .frame(minWidth: 44, minHeight: 44)
            }
            .buttonStyle(.plain)
            .disabled(!canSend)
            .accessibilityLabel(chat.isAsking ? "Asking" : "Send question")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .background(.bar)
        .overlay(alignment: .top) {
            Divider()
        }
    }

    private func send() {
        guard canSend else { return }
        let spaceID = selectedSpaceID
        Task {
            await chat.ask(app: model, spaceID: spaceID)
        }
    }
}

private struct ChatTurnView: View {
    let turn: ChatTurn

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            questionBubble

            if turn.isPending {
                pendingBubble
            }

            if let answer = turn.answer {
                answerView(answer)
            }

            if let error = turn.error {
                errorView(error)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var questionBubble: some View {
        Text(turn.question)
            .font(.body)
            .multilineTextAlignment(.leading)
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(
                Color.accentColor.opacity(0.16),
                in: RoundedRectangle(cornerRadius: 16, style: .continuous)
            )
            .frame(maxWidth: .infinity, alignment: .trailing)
            .accessibilityLabel("You asked: \(turn.question)")
    }

    private var pendingBubble: some View {
        HStack(spacing: 8) {
            ProgressView()
                .controlSize(.small)
                .accessibilityHidden(true)
            Text("Thinking…")
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .background(
            Color.secondary.opacity(0.10),
            in: RoundedRectangle(cornerRadius: 16, style: .continuous)
        )
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Thinking")
    }

    @ViewBuilder
    private func answerView(_ answer: ChatAnswer) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            if answer.refusedWithoutModel {
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "info.circle")
                        .foregroundStyle(.secondary)
                        .accessibilityHidden(true)
                    Text(answer.answer)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(
                    Color.secondary.opacity(0.08),
                    in: RoundedRectangle(cornerRadius: 12, style: .continuous)
                )
                .accessibilityElement(children: .combine)
                .accessibilityLabel("Note: \(answer.answer)")
            } else {
                Text(answer.answer)
                    .font(.body)
                    .textSelection(.enabled)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 10)
                    .background(
                        Color.secondary.opacity(0.12),
                        in: RoundedRectangle(cornerRadius: 16, style: .continuous)
                    )
                    .frame(maxWidth: .infinity, alignment: .leading)
            }

            if answer.trimmed {
                Label("Trimmed to fit the on-device model.", systemImage: "info.circle")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }

            if !answer.sources.isEmpty {
                sourcesView(answer.sources)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func sourcesView(_ sources: [ChatSource]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(sources.count == 1 ? "Source" : "Sources")
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)
            ForEach(sources) { source in
                SourceRow(source: source)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func errorView(_ error: String) -> some View {
        Label {
            Text(error)
                .font(.subheadline)
        } icon: {
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(.red)
        }
        .foregroundStyle(.red)
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            Color.red.opacity(0.08),
            in: RoundedRectangle(cornerRadius: 12, style: .continuous)
        )
    }
}

private struct SourceRow: View {
    let source: ChatSource

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            if source.fromBrief || !source.spaceName.isEmpty {
                HStack(spacing: 6) {
                    if source.fromBrief {
                        Text("Brief")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.secondary)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 2)
                            .background(Color.secondary.opacity(0.15), in: Capsule())
                    }
                    if !source.spaceName.isEmpty {
                        Text(source.spaceName)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 0)
                }
            }
            Text(source.text)
                .font(.subheadline)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            Color.secondary.opacity(0.08),
            in: RoundedRectangle(cornerRadius: 10, style: .continuous)
        )
        .accessibilityElement(children: .combine)
        .accessibilityLabel(accessibilityLabel)
    }

    private var accessibilityLabel: String {
        var parts: [String] = []
        if source.fromBrief {
            parts.append("Brief")
        }
        if !source.spaceName.isEmpty {
            parts.append("from \(source.spaceName)")
        }
        if parts.isEmpty {
            return source.text
        }
        return parts.joined(separator: " ") + ": \(source.text)"
    }
}
