// SPDX-License-Identifier: Apache-2.0
import Combine
import Foundation

struct ChatTurn: Identifiable, Equatable, Sendable {
    let id: UUID
    let question: String
    var answer: ChatAnswer?
    var error: String?
    var isPending: Bool
}

@MainActor
final class QuickChatModel: ObservableObject {
    @Published var turns: [ChatTurn] = []
    @Published var question = ""
    @Published var isAsking = false
    @Published var availability: ChatEngineAvailability?
    let conversationID = UUID()

    private static let emptyPack = Pack(version: 1, generatedAt: "", truncated: false, spaces: [])

    func refreshAvailability(engineID: ChatEngineID, app: AppModel) async {
        availability = nil
        let result = await app.engineAvailability(for: engineID)
        guard !Task.isCancelled else { return }
        availability = result
    }

    func ask(app: AppModel, spaceID: String?) async {
        let trimmed = question.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, !isAsking else { return }
        guard let engine = makeEngine(app: app, question: trimmed) else { return }

        let pack = app.pack ?? Self.emptyPack
        let turn = ChatTurn(
            id: UUID(),
            question: trimmed,
            answer: nil,
            error: nil,
            isPending: true
        )
        turns.append(turn)
        question = ""
        isAsking = true
        defer { isAsking = false }

        do {
            let answer = try await QuickChatService.answer(
                question: trimmed,
                spaceID: spaceID,
                pack: pack,
                engine: engine,
                conversationID: conversationID.uuidString
            )
            updateTurn(turn.id) { updated in
                updated.answer = answer
                updated.isPending = false
            }
        } catch {
            updateTurn(turn.id) { updated in
                updated.error = error.localizedDescription
                updated.isPending = false
            }
            if let clientError = error as? BaseClientError, clientError == .unauthorized {
                app.needsReconnect = true
            }
        }
    }

    private func makeEngine(app: AppModel, question: String) -> ChatEngine? {
        switch app.selectedEngineID {
        case .apple:
            guard app.pack != nil else {
                appendErrorTurn(
                    question: question,
                    message: "Sync the offline copy first — open the Offline tab and refresh."
                )
                return nil
            }
            return AppleChatEngine()
        case .base:
            guard !app.needsReconnect else {
                appendErrorTurn(question: question, message: "Reconnect to your Mac.")
                return nil
            }
            guard let client = app.baseClient else {
                appendErrorTurn(question: question, message: "Pair with your Mac first.")
                return nil
            }
            return BaseChatEngine(client: client)
        }
    }

    private func appendErrorTurn(question: String, message: String) {
        turns.append(
            ChatTurn(
                id: UUID(),
                question: question,
                answer: nil,
                error: message,
                isPending: false
            )
        )
    }

    private func updateTurn(_ id: UUID, _ update: (inout ChatTurn) -> Void) {
        guard let index = turns.firstIndex(where: { $0.id == id }) else { return }
        var turn = turns[index]
        update(&turn)
        turns[index] = turn
    }
}
