// SPDX-License-Identifier: Apache-2.0
import Foundation
import FoundationModels

final class AppleChatEngine: ChatEngine {
    let id = ChatEngineID.apple
    let usesPackPrompt = true

    static func mapAvailability(
        _ availability: SystemLanguageModel.Availability
    ) -> ChatEngineAvailability {
        switch availability {
        case .available:
            return .available
        case .unavailable(let reason):
            switch reason {
            case .deviceNotEligible:
                return .unavailable(reason: "This iPhone does not support Apple Intelligence.")
            case .appleIntelligenceNotEnabled:
                return .unavailable(
                    reason: "Turn on Apple Intelligence in Settings to use This iPhone chat, or choose Your Mac."
                )
            case .modelNotReady:
                return .unavailable(
                    reason: "The on-device model is still getting ready. Try again shortly or choose Your Mac."
                )
            @unknown default:
                return .unavailable(reason: "The on-device model is not available. Choose Your Mac.")
            }
        }
    }

    func availability() async -> ChatEngineAvailability {
        Self.mapAvailability(SystemLanguageModel.default.availability)
    }

    func answer(_ request: ChatEngineRequest) async throws -> ChatEngineReply {
        let session = LanguageModelSession(instructions: request.instructions)
        let response = try await session.respond(to: request.prompt)
        return ChatEngineReply(
            text: response.content.trimmingCharacters(in: .whitespacesAndNewlines),
            citedIDs: [],
            sources: []
        )
    }
}
