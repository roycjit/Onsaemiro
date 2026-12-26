// SPDX-License-Identifier: Apache-2.0
import Foundation

enum QuickChatService {
    static func answer(
        question: String,
        spaceID: String?,
        pack: Pack,
        engine: ChatEngine,
        conversationID: String,
        tokenBudget: Int = PromptBuilder.defaultTokenBudget
    ) async throws -> ChatAnswer {
        let trimmedQuestion = question.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmedQuestion.isEmpty {
            return ChatAnswer(
                answer: PromptBuilder.refusalEmptyQuestion,
                citedIDs: [],
                sources: [],
                trimmed: false,
                refusedWithoutModel: true,
                engineID: engine.id
            )
        }

        if engine.usesPackPrompt {
            let retrieval = PackRetrieval.retrieve(
                in: pack,
                question: trimmedQuestion,
                spaceID: spaceID
            )
            let built = PromptBuilder.build(
                question: trimmedQuestion,
                retrieval: retrieval,
                tokenBudget: tokenBudget
            )
            if built.refusedWithoutModel {
                return ChatAnswer(
                    answer: built.refusalAnswer ?? PromptBuilder.refusalNotFound,
                    citedIDs: [],
                    sources: [],
                    trimmed: built.trimmed,
                    refusedWithoutModel: true,
                    engineID: engine.id
                )
            }

            let request = ChatEngineRequest(
                question: trimmedQuestion,
                spaceID: spaceID,
                conversationID: conversationID,
                instructions: built.instructions,
                prompt: built.prompt,
                allowedCitationIDs: built.allowedCitationIDs
            )
            let reply = try await engine.answer(request)
            let citedIDs = citations(in: reply.text, allowed: built.allowedCitationIDs)
            let lookup = sourceLookup(retrieval: retrieval)
            return ChatAnswer(
                answer: reply.text,
                citedIDs: citedIDs,
                sources: citedIDs.compactMap { lookup[$0] },
                trimmed: built.trimmed,
                refusedWithoutModel: false,
                engineID: engine.id
            )
        }

        let request = ChatEngineRequest(
            question: trimmedQuestion,
            spaceID: spaceID,
            conversationID: conversationID,
            instructions: "",
            prompt: "",
            allowedCitationIDs: []
        )
        let reply = try await engine.answer(request)
        return ChatAnswer(
            answer: reply.text,
            citedIDs: deduplicated(reply.citedIDs),
            sources: reply.sources,
            trimmed: false,
            refusedWithoutModel: false,
            engineID: engine.id
        )
    }

    static func citations(in text: String, allowed: Set<String>) -> [String] {
        guard !text.isEmpty, !allowed.isEmpty else {
            return []
        }
        let regex = try! NSRegularExpression(pattern: "\\[([A-Za-z0-9][A-Za-z0-9._-]*)\\]")
        let nsText = text as NSString
        let matches = regex.matches(in: text, range: NSRange(location: 0, length: nsText.length))
        var seen = Set<String>()
        var result: [String] = []
        for match in matches {
            let candidate = nsText.substring(with: match.range(at: 1))
            guard allowed.contains(candidate), !seen.contains(candidate) else {
                continue
            }
            seen.insert(candidate)
            result.append(candidate)
        }
        return result
    }

    private static func deduplicated(_ ids: [String]) -> [String] {
        var seen = Set<String>()
        var result: [String] = []
        for id in ids where !seen.contains(id) {
            seen.insert(id)
            result.append(id)
        }
        return result
    }

    private static func sourceLookup(retrieval: RetrievalResult) -> [String: ChatSource] {
        var lookup: [String: ChatSource] = [:]
        for space in retrieval.briefs {
            let sections = space.brief.sections
            let groups: [(String, [PackBriefItem])] = [
                ("decision", sections.decisions),
                ("fact", sections.facts),
                ("preference", sections.preferences),
                ("idea", sections.ideas),
            ]
            for (kind, items) in groups {
                for item in items {
                    guard let id = item.id else {
                        continue
                    }
                    lookup[id] = ChatSource(
                        id: id,
                        text: item.text,
                        spaceName: space.name,
                        kind: kind,
                        fromBrief: true
                    )
                }
            }
        }
        for excerpt in retrieval.excerpts {
            let memory = excerpt.memory
            lookup[memory.id] = ChatSource(
                id: memory.id,
                text: memory.text,
                spaceName: excerpt.space.name,
                kind: memory.type ?? "memory",
                fromBrief: false
            )
        }
        return lookup
    }
}
