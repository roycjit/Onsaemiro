// SPDX-License-Identifier: Apache-2.0
import Foundation

enum ChatEngineID: String, CaseIterable, Codable, Sendable {
    case apple
    case base

    var displayName: String {
        switch self {
        case .apple:
            return "This iPhone"
        case .base:
            return "Your Mac"
        }
    }
}

enum ChatEngineAvailability: Equatable, Sendable {
    case available
    case unavailable(reason: String)

    var isAvailable: Bool {
        if case .available = self {
            return true
        }
        return false
    }
}

struct ChatSource: Equatable, Identifiable, Sendable {
    let id, text, spaceName, kind: String
    let fromBrief: Bool
}

struct ChatEngineReply: Equatable, Sendable {
    let text: String
    let citedIDs: [String]
    let sources: [ChatSource]
}

struct ChatEngineRequest: Equatable, Sendable {
    let question: String
    let spaceID: String?
    let conversationID: String
    let instructions: String
    let prompt: String
    let allowedCitationIDs: Set<String>
}

protocol ChatEngine: Sendable {
    var id: ChatEngineID { get }
    var usesPackPrompt: Bool { get }
    func availability() async -> ChatEngineAvailability
    func answer(_ request: ChatEngineRequest) async throws -> ChatEngineReply
}

struct ChatAnswer: Equatable, Sendable {
    let answer: String
    let citedIDs: [String]
    let sources: [ChatSource]
    let trimmed: Bool
    let refusedWithoutModel: Bool
    let engineID: ChatEngineID
}
