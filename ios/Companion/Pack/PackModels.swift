// SPDX-License-Identifier: Apache-2.0
import Foundation

struct Pack: Codable, Equatable, Sendable {
    let version: Int
    let generatedAt: String
    let truncated: Bool
    let spaces: [PackSpace]
}

struct PackSpace: Codable, Identifiable, Equatable, Sendable {
    let id, name, kind, description: String
    let brief: PackBrief
    let memories: [PackMemory]
    let todos: [PackTodo]
}

struct PackBrief: Codable, Equatable, Sendable {
    let updated: String
    let counts: [String: Int]
    let sections: PackBriefSections
}

struct PackBriefSections: Codable, Equatable, Sendable {
    let decisions, facts, preferences, ideas: [PackBriefItem]
    let todos: [PackBriefTodo]

    private enum CodingKeys: String, CodingKey {
        case decisions, facts, preferences, ideas, todos
    }

    init(
        decisions: [PackBriefItem],
        facts: [PackBriefItem],
        preferences: [PackBriefItem],
        ideas: [PackBriefItem],
        todos: [PackBriefTodo]
    ) {
        self.decisions = decisions
        self.facts = facts
        self.preferences = preferences
        self.ideas = ideas
        self.todos = todos
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        decisions = try container.decodeIfPresent([PackBriefItem].self, forKey: .decisions) ?? []
        facts = try container.decodeIfPresent([PackBriefItem].self, forKey: .facts) ?? []
        preferences = try container.decodeIfPresent([PackBriefItem].self, forKey: .preferences) ?? []
        ideas = try container.decodeIfPresent([PackBriefItem].self, forKey: .ideas) ?? []
        todos = try container.decodeIfPresent([PackBriefTodo].self, forKey: .todos) ?? []
    }
}

struct PackBriefItem: Codable, Equatable, Sendable {
    let id: String?
    let text: String
    let created: String?
}

struct PackBriefTodo: Codable, Equatable, Sendable {
    let text: String
}

struct PackMemory: Codable, Identifiable, Equatable, Sendable {
    let id: String
    let type: String?
    let space: String?
    let text: String
    let people: [String]
    let things: [String]
    let links: [String]
    let importance: Int?
    let language: String?
    let created: String?
    let source: String?

    private enum CodingKeys: String, CodingKey {
        case id, type, space, text, people, things, links, importance, language, created, source
    }

    init(
        id: String,
        type: String?,
        space: String?,
        text: String,
        people: [String],
        things: [String],
        links: [String],
        importance: Int?,
        language: String?,
        created: String?,
        source: String?
    ) {
        self.id = id
        self.type = type
        self.space = space
        self.text = text
        self.people = people
        self.things = things
        self.links = links
        self.importance = importance
        self.language = language
        self.created = created
        self.source = source
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        type = try container.decodeIfPresent(String.self, forKey: .type)
        space = try container.decodeIfPresent(String.self, forKey: .space)
        text = try container.decode(String.self, forKey: .text)
        people = try container.decodeIfPresent([String].self, forKey: .people) ?? []
        things = try container.decodeIfPresent([String].self, forKey: .things) ?? []
        links = try container.decodeIfPresent([String].self, forKey: .links) ?? []
        importance = try container.decodeIfPresent(Int.self, forKey: .importance)
        language = try container.decodeIfPresent(String.self, forKey: .language)
        created = try container.decodeIfPresent(String.self, forKey: .created)
        source = try container.decodeIfPresent(String.self, forKey: .source)
    }
}

struct PackTodo: Codable, Equatable, Sendable {
    let text: String
    let done: Bool
}

extension Pack {
    var memoryCount: Int {
        spaces.reduce(0) { $0 + $1.memories.count }
    }

    var openTodoCount: Int {
        spaces.reduce(0) { $0 + $1.todos.filter { !$0.done }.count }
    }

    func space(withID id: String) -> PackSpace? {
        spaces.first { $0.id == id }
    }

    func memory(withID id: String) -> PackMemory? {
        for space in spaces {
            if let memory = space.memories.first(where: { $0.id == id }) {
                return memory
            }
        }
        return nil
    }
}
