// SPDX-License-Identifier: Apache-2.0
import Foundation

enum PackSearch {
    struct Hit: Equatable, Identifiable, Sendable {
        let id, spaceID, spaceName, kind, text: String
    }

    static func search(_ pack: Pack, query: String) -> [Hit] {
        let needle = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !needle.isEmpty else { return [] }

        var hits: [Hit] = []
        for space in pack.spaces {
            for memory in space.memories where memory.text.lowercased().contains(needle) {
                hits.append(Hit(
                    id: memory.id,
                    spaceID: space.id,
                    spaceName: space.name,
                    kind: "memory",
                    text: memory.text
                ))
            }

            let sections = space.brief.sections
            let briefItems = sections.decisions + sections.facts + sections.preferences + sections.ideas
            for (position, item) in briefItems.enumerated() where item.text.lowercased().contains(needle) {
                hits.append(Hit(
                    id: "brief-\(space.id)-\(position)",
                    spaceID: space.id,
                    spaceName: space.name,
                    kind: "brief",
                    text: item.text
                ))
            }
            for (index, todo) in sections.todos.enumerated() where todo.text.lowercased().contains(needle) {
                hits.append(Hit(
                    id: "brief-todo-\(space.id)-\(index)",
                    spaceID: space.id,
                    spaceName: space.name,
                    kind: "todo",
                    text: todo.text
                ))
            }
            for (index, todo) in space.todos.enumerated() where todo.text.lowercased().contains(needle) {
                hits.append(Hit(
                    id: "todo-\(space.id)-\(index)",
                    spaceID: space.id,
                    spaceName: space.name,
                    kind: "todo",
                    text: todo.text
                ))
            }
        }
        return hits
    }
}
