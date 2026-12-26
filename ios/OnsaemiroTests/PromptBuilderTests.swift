// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

final class PromptBuilderTests: XCTestCase {
    func testPromptIncludesBriefsExcerptsAndAllowedCitations() {
        let pack = TestFixtures.pack()
        let retrieval = PackRetrieval.retrieve(in: pack, question: "pricing", spaceID: nil)
        let built = PromptBuilder.build(question: "What did the team decide about pricing?", retrieval: retrieval)
        XCTAssertFalse(built.refusedWithoutModel)
        XCTAssertFalse(built.trimmed)
        XCTAssertTrue(built.prompt.contains("SPACE BRIEFS:"))
        XCTAssertTrue(built.prompt.contains("[m-work-1]"))
        XCTAssertTrue(built.prompt.contains("The beta launch is planned"))
        XCTAssertTrue(built.prompt.contains("QUESTION: What did the team decide about pricing?"))
        XCTAssertTrue(built.allowedCitationIDs.contains("m-work-1"))
        XCTAssertTrue(built.prompt.contains("Send launch update") || built.prompt.contains("launch update"))
    }

    func testAllowedCitationsIncludeBriefMemoryIDsButNotTodoTextAsIDs() {
        let pack = TestFixtures.pack()
        let retrieval = PackRetrieval.retrieve(in: pack, question: "onboarding emails", spaceID: "work")
        let built = PromptBuilder.build(question: "Who owns onboarding emails?", retrieval: retrieval)
        XCTAssertTrue(built.allowedCitationIDs.contains("m-work-2"))
        XCTAssertTrue(built.prompt.contains("[m-work-2]"))
        XCTAssertFalse(built.allowedCitationIDs.contains("Send launch update"))
    }

    func testRefusableRetrievalRefusesWithoutPrompt() {
        let retrieval = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "capital of France", spaceID: nil)
        let built = PromptBuilder.build(question: "capital of France", retrieval: retrieval)
        XCTAssertTrue(built.refusedWithoutModel)
        XCTAssertEqual(built.refusalAnswer, PromptBuilder.refusalNotFound)
        XCTAssertTrue(built.prompt.isEmpty)
        XCTAssertTrue(built.allowedCitationIDs.isEmpty)
    }

    func testBlankQuestionIsRefused() {
        let retrieval = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "health", spaceID: "health")
        let built = PromptBuilder.build(question: "   ", retrieval: retrieval)
        XCTAssertTrue(built.refusedWithoutModel)
        XCTAssertEqual(built.refusalAnswer, PromptBuilder.refusalEmptyQuestion)
        XCTAssertTrue(built.prompt.isEmpty)
        XCTAssertTrue(built.allowedCitationIDs.isEmpty)
    }

    func testEstimateTokensIsConservativeCeilingOfCharsOverThree() {
        XCTAssertEqual(PromptBuilder.estimateTokens(""), 0)
        XCTAssertEqual(PromptBuilder.estimateTokens("abcd"), 2)
        XCTAssertEqual(PromptBuilder.estimateTokens("héllo"), 2)
    }

    func testTrimsToBudgetAndNeverExceedsIt() {
        var spaces: [PackSpace] = []
        for i in 0..<4 {
            let memory = PackMemory(id: "m-\(i)", type: "fact", space: "s", text: String(repeating: "long memory text ", count: 40),
                                    people: [], things: [], links: [], importance: 2, language: "en", created: "2026-12-01", source: nil)
            spaces.append(PackSpace(id: "s", name: "S", kind: "Area", description: "",
                                    brief: PackBrief(updated: "x", counts: [:], sections: PackBriefSections(
                                        decisions: [], facts: [PackBriefItem(id: "m-\(i)", text: String(repeating: "brief text ", count: 40), created: nil)],
                                        preferences: [], ideas: [], todos: [PackBriefTodo(text: String(repeating: "todo ", count: 20))])),
                                    memories: [memory], todos: []))
        }
        // one space with 4 memories instead of 4 spaces to exercise excerpts
        let all = spaces.flatMap(\.memories)
        let space = PackSpace(id: "s", name: "S", kind: "Area", description: "",
                              brief: PackBrief(updated: "x", counts: [:], sections: PackBriefSections(
                                  decisions: [], facts: all.enumerated().map { PackBriefItem(id: $0.element.id, text: String(repeating: "brief text ", count: 40), created: nil) },
                                  preferences: [], ideas: [], todos: [PackBriefTodo(text: String(repeating: "todo ", count: 20))])),
                              memories: all, todos: [])
        let pack = Pack(version: 1, generatedAt: "x", truncated: false, spaces: [space])
        let retrieval = PackRetrieval.retrieve(in: pack, question: "long memory text", spaceID: "s")
        let budget = 900
        let built = PromptBuilder.build(question: "long memory text", retrieval: retrieval, tokenBudget: budget)
        XCTAssertFalse(built.refusedWithoutModel)
        XCTAssertTrue(built.trimmed)
        let total = PromptBuilder.estimateTokens(built.instructions) + PromptBuilder.estimateTokens(built.prompt)
        XCTAssertLessThanOrEqual(total, budget - PromptBuilder.reservedOutputTokens)
        for id in built.allowedCitationIDs {
            XCTAssertTrue(built.prompt.contains("[\(id)]"))
        }
    }

    func testOverlongQuestionRefusedWithShortQuestionMessage() {
        let retrieval = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "health", spaceID: "health")
        let built = PromptBuilder.build(question: String(repeating: "a", count: 2000), retrieval: retrieval, tokenBudget: 500)
        XCTAssertTrue(built.refusedWithoutModel)
        XCTAssertEqual(built.refusalAnswer, PromptBuilder.refusalTooLong)
        XCTAssertTrue(built.prompt.isEmpty)
        XCTAssertTrue(built.allowedCitationIDs.isEmpty)
    }
}
