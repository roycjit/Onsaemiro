// SPDX-License-Identifier: Apache-2.0
import SwiftUI

struct CaptureView: View {
    @EnvironmentObject private var model: AppModel
    @StateObject private var recorder = AudioRecorder()
    @State private var text = ""
    @State private var message: String?
    @State private var isMessageError = false
    @State private var voiceMessage: String?
    @State private var isVoiceMessageError = false
    @State private var isStartingRecording = false
    @State private var isFlushing = false

    private var trimmedText: String {
        text.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var currentOrigin: String {
        model.baseOrigin ?? ""
    }

    private var waitingItems: [OutboxItem] {
        model.outboxItems.filter { $0.error == nil && $0.baseOrigin == currentOrigin }
    }

    private var sortedOutboxItems: [OutboxItem] {
        model.outboxItems.sorted { lhs, rhs in
            if let leftDate = CaptureDateFormatting.date(lhs.capturedAt),
               let rightDate = CaptureDateFormatting.date(rhs.capturedAt),
               leftDate != rightDate {
                return leftDate > rightDate
            }
            if lhs.capturedAt != rhs.capturedAt {
                return lhs.capturedAt > rhs.capturedAt
            }
            return lhs.id > rhs.id
        }
    }

    private var elapsedText: String {
        let tenths = Int((max(0, recorder.elapsed) * 10).rounded(.down))
        let minutes = tenths / 600
        let seconds = (tenths % 600) / 10
        let fraction = tenths % 10
        return String(format: "%d:%02d.%d", minutes, seconds, fraction)
    }

    var body: some View {
        NavigationStack {
            List {
                textCaptureSection
                voiceCaptureSection
                outboxSection
            }
            .navigationTitle("Capture")
        }
    }

    // MARK: - Text Capture

    private var textCaptureSection: some View {
        Section("Text Capture") {
            ZStack(alignment: .topLeading) {
                if text.isEmpty {
                    Text("Type a thought to file later")
                        .foregroundStyle(.secondary)
                        .padding(.top, 8)
                        .padding(.leading, 5)
                        .accessibilityHidden(true)
                }
                TextEditor(text: $text)
                    .frame(minHeight: 110)
                    .scrollContentBackground(.hidden)
                    .accessibilityLabel("Thought to file later")
            }

            Button {
                saveText()
            } label: {
                Text("Save")
                    .fontWeight(.semibold)
                    .frame(minHeight: 44)
            }
            .disabled(trimmedText.isEmpty)
            .accessibilityHint("Saves this text to the outbox for your Mac")

            if let message {
                feedbackLabel(message, isError: isMessageError)
            }
        }
    }

    private func saveText() {
        guard !trimmedText.isEmpty else { return }
        do {
            try model.addTextCapture(text)
            text = ""
            message = "Saved to outbox"
            isMessageError = false
        } catch {
            message = error.localizedDescription
            isMessageError = true
        }
    }

    // MARK: - Voice Capture

    private var voiceCaptureSection: some View {
        Section("Voice Capture") {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Spacer(minLength: 0)
                    Button(action: toggleRecording) {
                        ZStack {
                            Circle()
                                .fill(recorder.isRecording ? Color.red : Color.accentColor)
                                .frame(width: 88, height: 88)
                            Image(systemName: recorder.isRecording ? "stop.fill" : "mic.fill")
                                .font(.system(size: 34, weight: .semibold))
                                .foregroundStyle(.white)
                                .accessibilityHidden(true)
                        }
                        .frame(minWidth: 44, minHeight: 44)
                    }
                    .buttonStyle(.plain)
                    .disabled(isStartingRecording)
                    .accessibilityLabel(recorder.isRecording ? "Stop recording" : "Start recording")
                    .accessibilityValue(recorder.isRecording ? "Elapsed \(elapsedText)" : "")
                    .accessibilityHint("Records a voice Capture that stays on this phone until your Mac receives it")
                    Spacer(minLength: 0)
                }

                Text(elapsedText)
                    .font(.title3.monospacedDigit())
                    .foregroundStyle(recorder.isRecording ? .primary : .secondary)
                    .frame(maxWidth: .infinity, alignment: .center)
                    .accessibilityLabel("Elapsed time")
                    .accessibilityValue(elapsedText)

                Text("Tap to record a voice Capture. It stays on this phone until your Mac receives it.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)

                if let voiceMessage {
                    feedbackLabel(voiceMessage, isError: isVoiceMessageError)
                } else if let recorderError = recorder.errorMessage {
                    feedbackLabel(recorderError, isError: true)
                }
            }
            .padding(.vertical, 8)
        }
    }

    private func toggleRecording() {
        recorder.errorMessage = nil
        voiceMessage = nil
        isVoiceMessageError = false
        if recorder.isRecording {
            finishRecording()
        } else {
            guard !isStartingRecording else { return }
            Task { await startRecording() }
        }
    }

    private func startRecording() async {
        guard !isStartingRecording, !recorder.isRecording else { return }
        isStartingRecording = true
        defer { isStartingRecording = false }

        let granted = await recorder.requestPermission()
        guard granted else {
            voiceMessage = "Allow microphone access in Settings to record."
            isVoiceMessageError = true
            return
        }

        do {
            try await recorder.start()
        } catch {
            if recorder.errorMessage == nil {
                voiceMessage = "Could not start recording. Try again."
                isVoiceMessageError = true
            }
        }
    }

    private func finishRecording() {
        recorder.errorMessage = nil
        let url = recorder.stop()
        guard let url else {
            recorder.elapsed = 0
            voiceMessage = "Could not save this Capture. Try recording again."
            isVoiceMessageError = true
            return
        }
        let duration = recorder.elapsed
        defer { recorder.elapsed = 0 }

        do {
            let data = try Data(contentsOf: url)
            try model.addVoiceCapture(data: data, durationSeconds: duration)
            try? FileManager.default.removeItem(at: url)
            voiceMessage = "Saved to outbox"
            isVoiceMessageError = false
        } catch let error as OutboxError where error == .emptyAudio {
            try? FileManager.default.removeItem(at: url)
            voiceMessage = "The voice recording is empty. Try recording again."
            isVoiceMessageError = true
        } catch {
            // Keep the temporary file so a failed save never silently discards the recording.
            voiceMessage = "Could not save this Capture. Free some storage and try again."
            isVoiceMessageError = true
        }
    }

    private func feedbackLabel(_ value: String, isError: Bool) -> some View {
        Label {
            Text(value)
                .font(.footnote)
                .foregroundStyle(isError ? .red : .secondary)
        } icon: {
            Image(systemName: isError ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                .foregroundStyle(isError ? .red : .green)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }

    // MARK: - Outbox

    private var outboxSection: some View {
        Section("Outbox") {
            outboxHeader
            if sortedOutboxItems.isEmpty {
                Text("Nothing waiting.")
                    .foregroundStyle(.secondary)
                    .frame(minHeight: 44, alignment: .leading)
            } else {
                ForEach(sortedOutboxItems) { item in
                    OutboxRow(item: item, currentOrigin: currentOrigin) {
                        model.deleteOutboxItem(item.id)
                    }
                }
            }
        }
    }

    private var outboxHeader: some View {
        HStack(alignment: .center, spacing: 12) {
            Text("\(waitingItems.count) waiting")
                .font(.subheadline.weight(.semibold))
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityLabel(waitingCountAccessibilityLabel)
            flushButton
        }
        .frame(minHeight: 44)
    }

    private var waitingCountAccessibilityLabel: String {
        let count = waitingItems.count
        return "\(count) \(count == 1 ? "Capture" : "Captures") waiting to upload"
    }

    private var flushButton: some View {
        Button {
            guard !isFlushing, !waitingItems.isEmpty else { return }
            isFlushing = true
            Task { @MainActor in
                await model.flushOutbox()
                isFlushing = false
            }
        } label: {
            HStack(spacing: 6) {
                if isFlushing {
                    ProgressView()
                        .controlSize(.small)
                        .accessibilityHidden(true)
                } else {
                    Image(systemName: "arrow.up.circle")
                        .accessibilityHidden(true)
                }
                Text(isFlushing ? "Flushing…" : "Flush now")
                    .fontWeight(.semibold)
            }
            .frame(minHeight: 44)
        }
        .buttonStyle(.bordered)
        .disabled(waitingItems.isEmpty || isFlushing)
        .accessibilityLabel(isFlushing ? "Flushing outbox" : "Flush now")
        .accessibilityHint("Uploads waiting Captures to your Mac")
    }
}

private struct OutboxRow: View {
    let item: OutboxItem
    let currentOrigin: String
    let onDelete: () -> Void

    private var preview: String {
        switch item.kind {
        case .text:
            let value = item.text?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return value.isEmpty ? "Text Capture" : value
        case .voice:
            return "Voice · \(CaptureDateFormatting.duration(item.durationSeconds))"
        }
    }

    private var statusText: String {
        if let error = item.error {
            return "Rejected: \(error)"
        }
        if item.baseOrigin != currentOrigin {
            return "For another Base (\(item.baseOrigin))"
        }
        return "Waiting"
    }

    private var statusColor: Color {
        if item.error != nil { return .red }
        if item.baseOrigin != currentOrigin { return .orange }
        return .secondary
    }

    private var canDelete: Bool {
        item.error != nil || item.baseOrigin != currentOrigin
    }

    private var accessibilityLabel: String {
        let time = CaptureDateFormatting.shortTime(item.capturedAt)
        return "\(preview), \(time), \(statusText)"
    }

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text(preview)
                    .font(.body)
                    .lineLimit(4)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Text(CaptureDateFormatting.shortTime(item.capturedAt))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Text(statusText)
                    .font(.caption)
                    .foregroundStyle(statusColor)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(minHeight: 44, alignment: .topLeading)
            .accessibilityElement(children: .combine)
            .accessibilityLabel(accessibilityLabel)

            if canDelete {
                Button(role: .destructive, action: onDelete) {
                    Label("Delete", systemImage: "trash")
                        .frame(minHeight: 44)
                }
                .buttonStyle(.borderless)
                .tint(.red)
                .accessibilityLabel("Delete Capture")
                .accessibilityHint("Removes this Capture from the outbox")
            }
        }
        .frame(minHeight: 44, alignment: .leading)
    }
}

private enum CaptureDateFormatting {
    static func date(_ raw: String) -> Date? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let formatter = ISO8601DateFormatter()
        if let date = formatter.date(from: trimmed) {
            return date
        }
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter.date(from: trimmed)
    }

    static func shortTime(_ raw: String) -> String {
        guard let date = date(raw) else { return raw }
        return date.formatted(date: .abbreviated, time: .shortened)
    }

    static func duration(_ seconds: Double?) -> String {
        let total = Int(max(0, seconds ?? 0).rounded())
        return String(format: "%d:%02d", total / 60, total % 60)
    }
}
