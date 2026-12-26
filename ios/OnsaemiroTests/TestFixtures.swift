// SPDX-License-Identifier: Apache-2.0
import Foundation
@testable import Onsaemiro

enum TestFixtures {
    static func pack() -> Pack {
        let workBrief = PackBrief(
            updated: "2026-12-19T10:00:00+00:00",
            counts: ["decisions": 1, "facts": 1, "preferences": 0, "ideas": 0, "todos": 1],
            sections: PackBriefSections(
                decisions: [
                    PackBriefItem(
                        id: "m-work-1",
                        text: "The beta launch is planned for 23 January; keep the pricing page out of scope until after launch.",
                        created: "2026-12-01"
                    ),
                ],
                facts: [
                    PackBriefItem(
                        id: "m-work-2",
                        text: "Priya owns the onboarding emails.",
                        created: "2026-12-02"
                    ),
                ],
                preferences: [],
                ideas: [],
                todos: [PackBriefTodo(text: "Send launch update")]
            )
        )
        let healthBrief = PackBrief(
            updated: "2026-12-19T10:00:00+00:00",
            counts: ["decisions": 0, "facts": 3, "preferences": 0, "ideas": 0, "todos": 0],
            sections: PackBriefSections(
                decisions: [],
                facts: [
                    PackBriefItem(
                        id: "m-health-1",
                        text: "I sleep best with lights-out at 10:30pm.",
                        created: "2026-12-03"
                    ),
                    PackBriefItem(
                        id: "m-health-2",
                        text: "Avoid caffeine after 2pm because it affects sleep.",
                        created: "2026-12-04"
                    ),
                    PackBriefItem(
                        id: "m-health-3",
                        text: "Physio is every Tuesday.",
                        created: "2026-12-05"
                    ),
                ],
                preferences: [],
                ideas: [],
                todos: []
            )
        )
        let homeBrief = PackBrief(
            updated: "2026-12-19T10:00:00+00:00",
            counts: ["decisions": 0, "facts": 1, "preferences": 0, "ideas": 0, "todos": 1],
            sections: PackBriefSections(
                decisions: [],
                facts: [
                    PackBriefItem(
                        id: "m-home-1",
                        text: "The boiler service is booked for 8 January.",
                        created: "2026-12-06"
                    ),
                ],
                preferences: [],
                ideas: [],
                todos: [PackBriefTodo(text: "Book boiler service")]
            )
        )

        let work = PackSpace(
            id: "work",
            name: "Work",
            kind: "Project",
            description: "In: launch planning. Out: personal.",
            brief: workBrief,
            memories: [
                PackMemory(
                    id: "m-work-1",
                    type: "decision",
                    space: "work",
                    text: "The beta launch is planned for 23 January; keep the pricing page out of scope until after launch.",
                    people: [],
                    things: [],
                    links: [],
                    importance: 3,
                    language: "en",
                    created: "2026-12-01",
                    source: nil
                ),
                PackMemory(
                    id: "m-work-2",
                    type: "fact",
                    space: "work",
                    text: "Priya owns the onboarding emails.",
                    people: [],
                    things: [],
                    links: [],
                    importance: 2,
                    language: "en",
                    created: "2026-12-02",
                    source: nil
                ),
            ],
            todos: []
        )
        let health = PackSpace(
            id: "health",
            name: "Health",
            kind: "Area",
            description: "In: sleep and physio. Out: work.",
            brief: healthBrief,
            memories: [
                PackMemory(
                    id: "m-health-1",
                    type: "fact",
                    space: "health",
                    text: "I sleep best with lights-out at 10:30pm.",
                    people: [],
                    things: [],
                    links: [],
                    importance: 3,
                    language: "en",
                    created: "2026-12-03",
                    source: nil
                ),
                PackMemory(
                    id: "m-health-2",
                    type: "fact",
                    space: "health",
                    text: "Avoid caffeine after 2pm because it affects sleep.",
                    people: [],
                    things: [],
                    links: [],
                    importance: 2,
                    language: "en",
                    created: "2026-12-04",
                    source: nil
                ),
                PackMemory(
                    id: "m-health-3",
                    type: "fact",
                    space: "health",
                    text: "Physio is every Tuesday.",
                    people: [],
                    things: [],
                    links: [],
                    importance: 2,
                    language: "en",
                    created: "2026-12-05",
                    source: nil
                ),
            ],
            todos: []
        )
        let home = PackSpace(
            id: "home",
            name: "Home",
            kind: "Area",
            description: "In: home maintenance. Out: work.",
            brief: homeBrief,
            memories: [
                PackMemory(
                    id: "m-home-1",
                    type: "fact",
                    space: "home",
                    text: "The boiler service is booked for 8 January.",
                    people: [],
                    things: [],
                    links: [],
                    importance: 2,
                    language: "en",
                    created: "2026-12-06",
                    source: nil
                ),
            ],
            todos: []
        )

        return Pack(
            version: 1,
            generatedAt: "2026-12-19T10:00:00+00:00",
            truncated: false,
            spaces: [work, health, home]
        )
    }
}
