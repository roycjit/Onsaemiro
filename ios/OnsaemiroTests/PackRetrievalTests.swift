// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

final class PackRetrievalTests: XCTestCase {
    func testDecodesSnakeCasePackAndDefaultsMissingSections() throws {
        let json = """
        {"version":1,"generated_at":"2026-12-19T10:00:00+00:00","truncated":false,
         "spaces":[{"id":"health","name":"Health","kind":"Area","description":"In: sleep. Out: work.",
          "brief":{"updated":"2026-12-19T10:00:00+00:00","counts":{"facts":1},
            "sections":{"facts":[{"id":"m-1","text":"Sleep early","created":"2026-12-01"}]}},
          "memories":[{"id":"m-1","type":"fact","text":"Sleep early","created":"2026-12-01"}],
          "todos":[{"text":"Book dentist","done":false}]}]}
        """
        let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
        let pack = try decoder.decode(Pack.self, from: Data(json.utf8))
        XCTAssertEqual(pack.spaces[0].brief.sections.decisions, [])
        XCTAssertEqual(pack.spaces[0].brief.sections.todos, [])
        XCTAssertEqual(pack.spaces[0].memories[0].people, [])
        XCTAssertEqual(pack.spaces[0].memories[0].text, "Sleep early")
        XCTAssertEqual(pack.memoryCount, 1)
        XCTAssertEqual(pack.openTodoCount, 1)
    }

    func testTokensDropStopWordsAndLowercase() {
        XCTAssertEqual(PackRetrieval.tokens("What did the team decide about pricing?"),
                       ["team", "decide", "pricing"])
        XCTAssertEqual(PackRetrieval.tokens(""), [])
    }

    func testSelectedSpaceIncludesItsBriefAndOnlyItsMemories() {
        let result = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "What helps me sleep?", spaceID: "health")
        XCTAssertEqual(result.briefs.map(\.id), ["health"])
        XCTAssertEqual(result.excerpts.map(\.id), ["m-health-1", "m-health-2"])
        XCTAssertFalse(result.isRefusable)
    }

    func testAllSpacesRanksTopFourAndIncludesBriefsOfExcerptSpaces() {
        let result = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "sleep", spaceID: nil)
        XCTAssertEqual(result.excerpts.map(\.id), ["m-health-1", "m-health-2"])
        XCTAssertEqual(result.briefs.map(\.id), ["health"])
        XCTAssertFalse(result.isRefusable)
    }

    func testBriefOnlyMatchAndRefusal() {
        let result = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "boiler service", spaceID: nil)
        XCTAssertEqual(result.excerpts.map(\.id), ["m-home-1"])
        XCTAssertTrue(result.briefs.contains { $0.id == "home" })
        let briefMatch = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "send update", spaceID: nil)
        XCTAssertTrue(briefMatch.isRefusable == false)
        XCTAssertTrue(briefMatch.excerpts.isEmpty)
        XCTAssertTrue(briefMatch.briefs.contains { $0.id == "work" })
        let none = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "capital of France", spaceID: nil)
        XCTAssertTrue(none.excerpts.isEmpty && none.briefs.isEmpty && none.isRefusable)
        let stopOnly = PackRetrieval.retrieve(in: TestFixtures.pack(), question: "what is the", spaceID: nil)
        XCTAssertTrue(stopOnly.isRefusable)
    }

    func testPackLookupsAndCodableRoundTrip() throws {
        let pack = TestFixtures.pack()
        XCTAssertEqual(pack.space(withID: "health")?.name, "Health")
        XCTAssertNil(pack.space(withID: "missing"))
        XCTAssertEqual(pack.memory(withID: "m-work-2")?.text, "Priya owns the onboarding emails.")
        XCTAssertNil(pack.memory(withID: "missing"))

        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let roundTripped = try decoder.decode(Pack.self, from: encoder.encode(pack))
        XCTAssertEqual(roundTripped, pack)
    }
}
