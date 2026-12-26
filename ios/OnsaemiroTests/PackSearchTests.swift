// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

final class PackSearchTests: XCTestCase {
    func testSearchIsCaseInsensitiveAndReturnsMemoryHits() {
        let hits = PackSearch.search(TestFixtures.pack(), query: "SLEEP")
        let memoryHits = hits.filter { $0.kind == "memory" }
        XCTAssertEqual(memoryHits.map(\.id), ["m-health-1", "m-health-2"])
        XCTAssertTrue(memoryHits.allSatisfy { $0.spaceName == "Health" && $0.spaceID == "health" })
    }

    func testSearchFindsMemoryTodoAndBriefHitsInHomeOnly() {
        let hits = PackSearch.search(TestFixtures.pack(), query: "boiler")
        XCTAssertEqual(Set(hits.map(\.spaceID)), ["home"])
        XCTAssertTrue(hits.allSatisfy { $0.spaceName == "Home" })
        XCTAssertEqual(hits.map(\.kind), ["memory", "brief", "todo"])
        XCTAssertEqual(hits.map(\.id), ["m-home-1", "brief-home-0", "brief-todo-home-0"])
        XCTAssertEqual(hits.first { $0.kind == "memory" }?.text, "The boiler service is booked for 8 January.")
    }

    func testSearchFindsSpaceTodosWithStableIDs() {
        let space = PackSpace(
            id: "home",
            name: "Home",
            kind: "Area",
            description: "",
            brief: PackBrief(
                updated: "x",
                counts: [:],
                sections: PackBriefSections(decisions: [], facts: [], preferences: [], ideas: [], todos: [])
            ),
            memories: [],
            todos: [PackTodo(text: "Book boiler service", done: false)]
        )
        let pack = Pack(version: 1, generatedAt: "x", truncated: false, spaces: [space])
        XCTAssertEqual(PackSearch.search(pack, query: "  BOILER "), [
            PackSearch.Hit(
                id: "todo-home-0",
                spaceID: "home",
                spaceName: "Home",
                kind: "todo",
                text: "Book boiler service"
            ),
        ])
    }

    func testBlankQueryReturnsNoHits() {
        let pack = TestFixtures.pack()
        XCTAssertEqual(PackSearch.search(pack, query: ""), [])
        XCTAssertEqual(PackSearch.search(pack, query: "   "), [])
    }
}
