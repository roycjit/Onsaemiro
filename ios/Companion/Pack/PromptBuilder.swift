// SPDX-License-Identifier: Apache-2.0
import Foundation

struct PromptBuildResult: Equatable, Sendable {
    let instructions: String
    let prompt: String
    let allowedCitationIDs: Set<String>
    let trimmed: Bool
    let refusedWithoutModel: Bool
    let refusalAnswer: String?
}

enum PromptBuilder {
    static let instructions = "You are Companion's offline quick chat. Answer only from the SPACE BRIEFS and EXCERPTS provided in the prompt. If they do not contain the answer, say plainly that the Pack does not contain it. Do not use outside knowledge. Be concise: one or two sentences. Cite the Memory ids you used in square brackets, like [m-work-1]. Copy ids exactly as they appear; never invent an id."
    static let refusalNotFound = "The Pack does not contain the answer."
    static let refusalTooLong = "That question is too long for the on-device model."
    static let refusalEmptyQuestion = "Type a question first."
    static let defaultTokenBudget = 4096
    static let reservedOutputTokens = 400

    static func estimateTokens(_ text: String) -> Int {
        guard !text.isEmpty else { return 0 }
        return Int(ceil(Double(text.count) / 3.0))
    }

    static func build(
        question: String,
        retrieval: RetrievalResult,
        tokenBudget: Int = defaultTokenBudget
    ) -> PromptBuildResult {
        if question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return refusal(refusalEmptyQuestion)
        }
        if retrieval.isRefusable {
            return refusal(refusalNotFound)
        }

        let inputBudget = tokenBudget - reservedOutputTokens
        let instructionTokens = estimateTokens(instructions)
        func fits(_ prompt: String) -> Bool {
            instructionTokens + estimateTokens(prompt) <= inputBudget
        }

        let minimal = render(question: question, briefs: [], excerpts: [], itemLimit: nil)
        guard fits(minimal) else {
            return refusal(refusalTooLong)
        }

        var briefs = retrieval.briefs
        var excerpts = retrieval.excerpts
        var itemLimit: Int?
        var trimmed = false
        var prompt = render(question: question, briefs: briefs, excerpts: excerpts, itemLimit: itemLimit)

        while !fits(prompt), excerpts.count > 1 {
            excerpts.removeLast()
            trimmed = true
            prompt = render(question: question, briefs: briefs, excerpts: excerpts, itemLimit: itemLimit)
        }

        if !fits(prompt), itemLimit != 3 {
            itemLimit = 3
            trimmed = true
            prompt = render(question: question, briefs: briefs, excerpts: excerpts, itemLimit: itemLimit)
        }
        if !fits(prompt), itemLimit != 1 {
            itemLimit = 1
            trimmed = true
            prompt = render(question: question, briefs: briefs, excerpts: excerpts, itemLimit: itemLimit)
        }

        while !fits(prompt), !briefs.isEmpty {
            briefs.removeLast()
            trimmed = true
            prompt = render(question: question, briefs: briefs, excerpts: excerpts, itemLimit: itemLimit)
        }
        while !fits(prompt), !excerpts.isEmpty {
            excerpts.removeLast()
            trimmed = true
            prompt = render(question: question, briefs: briefs, excerpts: excerpts, itemLimit: itemLimit)
        }

        guard fits(prompt) else {
            return refusal(refusalTooLong)
        }

        return PromptBuildResult(
            instructions: instructions,
            prompt: prompt,
            allowedCitationIDs: allowedCitationIDs(briefs: briefs, excerpts: excerpts, itemLimit: itemLimit),
            trimmed: trimmed,
            refusedWithoutModel: false,
            refusalAnswer: nil
        )
    }

    private static func refusal(_ message: String) -> PromptBuildResult {
        PromptBuildResult(
            instructions: instructions,
            prompt: "",
            allowedCitationIDs: [],
            trimmed: false,
            refusedWithoutModel: true,
            refusalAnswer: message
        )
    }

    private static func render(
        question: String,
        briefs: [PackSpace],
        excerpts: [ScoredMemory],
        itemLimit: Int?
    ) -> String {
        var lines = ["SPACE BRIEFS:"]
        if briefs.isEmpty {
            lines.append("(none)")
        } else {
            for space in briefs {
                lines.append("[\(space.name)] (\(space.kind))")
                let sections = space.brief.sections
                appendItems("decisions", sections.decisions, to: &lines, itemLimit: itemLimit)
                appendItems("facts", sections.facts, to: &lines, itemLimit: itemLimit)
                appendItems("preferences", sections.preferences, to: &lines, itemLimit: itemLimit)
                appendItems("ideas", sections.ideas, to: &lines, itemLimit: itemLimit)
                let todos = limited(sections.todos, by: itemLimit)
                if !todos.isEmpty {
                    lines.append("todos:")
                    lines.append(contentsOf: todos.map { "- \($0.text)" })
                }
            }
        }

        lines.append("")
        lines.append("EXCERPTS:")
        if excerpts.isEmpty {
            lines.append("(none)")
        } else {
            for excerpt in excerpts {
                let type = excerpt.memory.type ?? "memory"
                lines.append("[\(excerpt.memory.id)] (\(excerpt.space.name), \(type)) \(excerpt.memory.text)")
            }
        }

        lines.append("")
        lines.append("QUESTION: \(question)")
        lines.append("ANSWER:")
        return lines.joined(separator: "\n")
    }

    private static func appendItems(
        _ label: String,
        _ items: [PackBriefItem],
        to lines: inout [String],
        itemLimit: Int?
    ) {
        let included = limited(items, by: itemLimit)
        guard !included.isEmpty else { return }
        lines.append("\(label):")
        for item in included {
            if let id = item.id {
                lines.append("- [\(id)] \(item.text)")
            } else {
                lines.append("- \(item.text)")
            }
        }
    }

    private static func limited<T>(_ items: [T], by itemLimit: Int?) -> [T] {
        guard let itemLimit else { return items }
        return Array(items.prefix(max(0, itemLimit)))
    }

    private static func allowedCitationIDs(
        briefs: [PackSpace],
        excerpts: [ScoredMemory],
        itemLimit: Int?
    ) -> Set<String> {
        var ids = Set(excerpts.map(\.memory.id))
        for space in briefs {
            let sections = space.brief.sections
            let sectionsWithIDs: [[PackBriefItem]] = [
                sections.decisions,
                sections.facts,
                sections.preferences,
                sections.ideas,
            ]
            for items in sectionsWithIDs {
                for item in limited(items, by: itemLimit) {
                    if let id = item.id {
                        ids.insert(id)
                    }
                }
            }
        }
        return ids
    }
}
