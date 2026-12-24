import Foundation

final class BaseChatEngine: ChatEngine {
    let id = ChatEngineID.base
    let usesPackPrompt = false
    let client: BaseClient

    init(client: BaseClient) {
        self.client = client
    }

    func availability() async -> ChatEngineAvailability {
        do {
            _ = try await client.health()
            return .available
        } catch BaseClientError.unauthorized {
            return .unavailable(reason: "Reconnect to your Base.")
        } catch {
            return .unavailable(reason: "Base is not reachable.")
        }
    }

    func answer(_ request: ChatEngineRequest) async throws -> ChatEngineReply {
        let result = try await client.ask(
            spaceID: request.spaceID ?? "all",
            conversationID: request.conversationID,
            question: request.question
        )
        return ChatEngineReply(
            text: result.answer,
            citedIDs: result.memoryIDs,
            sources: result.memoriesUsed.map {
                ChatSource(
                    id: $0.id,
                    text: $0.text,
                    spaceName: "",
                    kind: "memory",
                    fromBrief: false
                )
            }
        )
    }
}
