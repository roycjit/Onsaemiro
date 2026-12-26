// SPDX-License-Identifier: Apache-2.0
import Foundation

struct ScoredMemory: Equatable, Identifiable, Sendable {
    let memory: PackMemory
    let space: PackSpace
    let score: Int

    var id: String { memory.id }
}

struct RetrievalResult: Equatable, Sendable {
    let excerpts: [ScoredMemory]
    let briefs: [PackSpace]
    let isRefusable: Bool
}

enum PackRetrieval {
    static let stopWords: Set<String> = [
        "the", "a", "an", "is", "are", "was", "were", "do", "does", "did",
        "what", "when", "where", "who", "why", "how", "on", "in", "at", "of",
        "to", "for", "and", "or", "my", "i", "me", "it", "with", "about",
        "that", "this", "can", "should", "will", "be", "have", "has", "after",
        "before", "from", "by", "as", "if", "there", "their", "they", "we",
        "you", "your", "best", "better",
    ]

    static func tokens(_ text: String) -> Set<String> {
        let parts = text.lowercased().split { !($0.isLetter || $0.isNumber) }
        return Set(parts.map(String.init).filter { $0.count > 1 && !stopWords.contains($0) })
    }

    static func retrieve(
        in pack: Pack,
        question: String,
        spaceID: String?,
        limit: Int = 4,
        maxBriefs: Int = 2
    ) -> RetrievalResult {
        let query = tokens(question)

        if let spaceID {
            guard let space = pack.space(withID: spaceID) else {
                return RetrievalResult(excerpts: [], briefs: [], isRefusable: true)
            }
            return RetrievalResult(
                excerpts: rankedExcerpts(in: [space], query: query, limit: limit),
                briefs: [space],
                isRefusable: false
            )
        }

        let excerpts = rankedExcerpts(in: pack.spaces, query: query, limit: limit)

        var briefMatches: [(space: PackSpace, order: Int, score: Int)] = []
        for (order, space) in pack.spaces.enumerated() {
            let score = overlap(query, briefTokens(space.brief))
            if score > 0 {
                briefMatches.append((space, order, score))
            }
        }
        briefMatches.sort { lhs, rhs in
            lhs.score != rhs.score ? lhs.score > rhs.score : lhs.order < rhs.order
        }
        let matchedBriefs = briefMatches.prefix(max(0, maxBriefs)).map(\.space)
        let matchedBriefIDs = Set(matchedBriefs.map(\.id))
        let excerptSpaceIDs = Set(excerpts.map(\.space.id))
        let briefs = pack.spaces.filter {
            matchedBriefIDs.contains($0.id) || excerptSpaceIDs.contains($0.id)
        }

        return RetrievalResult(
            excerpts: excerpts,
            briefs: briefs,
            isRefusable: excerpts.isEmpty && matchedBriefs.isEmpty
        )
    }

    private static func rankedExcerpts(
        in spaces: [PackSpace],
        query: Set<String>,
        limit: Int
    ) -> [ScoredMemory] {
        var scored: [ScoredMemory] = []
        for space in spaces {
            for memory in space.memories {
                let score = overlap(query, tokens(memory.text))
                if score > 0 {
                    scored.append(ScoredMemory(memory: memory, space: space, score: score))
                }
            }
        }
        return Array(
            scored
                .sorted { lhs, rhs in
                    lhs.score != rhs.score ? lhs.score > rhs.score : lhs.id < rhs.id
                }
                .prefix(max(0, limit))
        )
    }

    private static func overlap(_ query: Set<String>, _ candidate: Set<String>) -> Int {
        guard !query.isEmpty else { return 0 }
        return query.intersection(candidate).count
    }

    private static func briefTokens(_ brief: PackBrief) -> Set<String> {
        let sections = brief.sections
        let items = sections.decisions + sections.facts + sections.preferences + sections.ideas
        var result = Set<String>()
        for item in items {
            result.formUnion(tokens(item.text))
        }
        for todo in sections.todos {
            result.formUnion(tokens(todo.text))
        }
        return result
    }
}
