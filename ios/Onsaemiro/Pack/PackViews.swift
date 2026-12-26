// SPDX-License-Identifier: Apache-2.0
import SwiftUI

struct PackView: View {
    @EnvironmentObject private var model: AppModel
    @State private var query = ""

    private var trimmedQuery: String {
        query.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    var body: some View {
        NavigationStack {
            List {
                if let pack = model.pack {
                    syncHeader(for: pack)
                    searchSection
                    if trimmedQuery.isEmpty {
                        spacesSection(for: pack)
                    } else {
                        PackSearchResultsView(hits: PackSearch.search(pack, query: query))
                    }
                } else {
                    emptyStateSection
                }
            }
            .navigationTitle("Offline copy")
            .navigationDestination(for: String.self) { spaceID in
                SpaceDetailView(spaceID: spaceID)
            }
            .refreshable {
                await model.refreshPack()
            }
        }
    }

    private func syncHeader(for pack: Pack) -> some View {
        Section {
            VStack(alignment: .leading, spacing: 10) {
                if let fetchedAt = model.packFetchedAt {
                    Text("Updated \(fetchedAt.formatted(date: .abbreviated, time: .shortened))")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                } else {
                    Text("Not synced yet")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }

                Text("\(pack.memoryCount) Memories · \(pack.openTodoCount) open To-dos")
                    .font(.headline)
                    .accessibilityLabel("\(pack.memoryCount) Memories, \(pack.openTodoCount) open To-dos")

                if pack.truncated {
                    Label(
                        "The offline copy was trimmed to fit the 5 MB limit. Lowest-ranked memories were left out.",
                        systemImage: "exclamationmark.triangle"
                    )
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                }

                if let packError = model.packError {
                    Label(packError, systemImage: "exclamationmark.triangle.fill")
                        .font(.footnote)
                        .foregroundStyle(.red)
                }

                refreshButton
            }
            .padding(.vertical, 4)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var emptyStateSection: some View {
        Section {
            VStack(alignment: .leading, spacing: 12) {
                Label("Nothing saved offline yet. Refresh from your Mac.", systemImage: "shippingbox")
                    .font(.body)
                if let packError = model.packError {
                    Label(packError, systemImage: "exclamationmark.triangle.fill")
                        .font(.footnote)
                        .foregroundStyle(.red)
                }
                refreshButton
            }
            .padding(.vertical, 4)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var searchSection: some View {
        Section {
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass")
                    .foregroundStyle(.secondary)
                    .accessibilityHidden(true)
                TextField("Search offline copy", text: $query)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.search)
                    .accessibilityLabel("Search offline copy")
                    .accessibilityHint("Searches Memories, Briefs and To-dos in this offline copy")
                if !query.isEmpty {
                    Button {
                        query = ""
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .foregroundStyle(.secondary)
                            .frame(minWidth: 44, minHeight: 44, alignment: .trailing)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Clear search")
                }
            }
            .frame(minHeight: 44)
        }
    }

    private func spacesSection(for pack: Pack) -> some View {
        Section("Spaces") {
            if pack.spaces.isEmpty {
                Text("No Spaces saved offline yet.")
                    .foregroundStyle(.secondary)
            } else {
                ForEach(pack.spaces) { space in
                    NavigationLink(value: space.id) {
                        SpaceRow(space: space)
                    }
                }
            }
        }
    }

    private var refreshButton: some View {
        Button {
            Task { await model.refreshPack() }
        } label: {
            HStack(spacing: 8) {
                if model.isSyncingPack {
                    ProgressView()
                        .controlSize(.small)
                        .accessibilityHidden(true)
                } else {
                    Image(systemName: "arrow.clockwise")
                        .accessibilityHidden(true)
                }
                Text(model.isSyncingPack ? "Refreshing…" : "Refresh")
                    .fontWeight(.semibold)
            }
            .frame(minHeight: 44)
        }
        .buttonStyle(.bordered)
        .disabled(model.isSyncingPack)
        .accessibilityLabel(model.isSyncingPack ? "Refreshing offline copy" : "Refresh offline copy")
        .accessibilityHint("Fetches the latest offline copy from your Mac")
    }
}

struct PackSearchResultsView: View {
    let hits: [PackSearch.Hit]

    var body: some View {
        Section("Search Results") {
            if hits.isEmpty {
                Text("No matches in this offline copy.")
                    .foregroundStyle(.secondary)
                    .frame(minHeight: 44, alignment: .leading)
            } else {
                ForEach(hits) { hit in
                    NavigationLink(value: hit.spaceID) {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack(spacing: 8) {
                                Text(kindLabel(for: hit.kind))
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(.secondary)
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 2)
                                    .background(Color.secondary.opacity(0.15), in: Capsule())
                                Text(hit.spaceName)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                Spacer(minLength: 0)
                            }
                            Text(hit.text)
                                .font(.body)
                        }
                        .frame(minHeight: 44, alignment: .leading)
                        .accessibilityElement(children: .combine)
                        .accessibilityLabel("\(kindLabel(for: hit.kind)) in \(hit.spaceName): \(hit.text)")
                    }
                }
            }
        }
    }

    private func kindLabel(for kind: String) -> String {
        switch kind {
        case "memory":
            return "Memory"
        case "brief":
            return "Brief"
        case "todo":
            return "To-do"
        default:
            return kind.capitalized
        }
    }
}

struct SpaceDetailView: View {
    @EnvironmentObject private var model: AppModel
    let spaceID: String

    private var space: PackSpace? {
        model.pack?.space(withID: spaceID)
    }

    var body: some View {
        Group {
            if let space {
                List {
                    briefSection(for: space)
                    todosSection(for: space)
                    memoriesSection(for: space)
                }
            } else {
                ContentUnavailableView(
                    "Space Not Available",
                    systemImage: "shippingbox",
                    description: Text("This Space is no longer in the offline copy on this phone.")
                )
            }
        }
        .navigationTitle(space?.name ?? "Space")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func briefSection(for space: PackSpace) -> some View {
        let sections = space.brief.sections
        let groups: [BriefGroup] = [
            BriefGroup(title: "Decisions", items: sections.decisions),
            BriefGroup(title: "Facts", items: sections.facts),
            BriefGroup(title: "Preferences", items: sections.preferences),
            BriefGroup(title: "Ideas", items: sections.ideas),
        ].filter { !$0.items.isEmpty }

        return Section {
            if let summary = briefSummary(for: space.brief) {
                Text(summary)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .accessibilityLabel("Brief contains \(summary.replacingOccurrences(of: " · ", with: ", "))")
            }
            if groups.isEmpty {
                Text("No Brief details yet.")
                    .foregroundStyle(.secondary)
            } else {
                ForEach(groups) { group in
                    VStack(alignment: .leading, spacing: 6) {
                        Text(group.title)
                            .font(.subheadline.weight(.semibold))
                            .accessibilityAddTraits(.isHeader)
                        ForEach(Array(group.items.enumerated()), id: \.offset) { _, item in
                            HStack(alignment: .firstTextBaseline, spacing: 8) {
                                Text("•")
                                    .accessibilityHidden(true)
                                Text(item.text)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                            }
                            .accessibilityElement(children: .combine)
                        }
                    }
                    .frame(minHeight: 44, alignment: .topLeading)
                }
            }
        } header: {
            Text("Brief")
        } footer: {
            if let footer = briefUpdatedFooter(for: space.brief) {
                Text(footer)
            }
        }
    }

    private func todosSection(for space: PackSpace) -> some View {
        Section("To-dos") {
            if space.todos.isEmpty {
                Text("No To-dos yet.")
                    .foregroundStyle(.secondary)
            } else {
                ForEach(Array(space.todos.enumerated()), id: \.offset) { _, todo in
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Image(systemName: todo.done ? "checkmark.circle.fill" : "circle")
                            .foregroundStyle(todo.done ? .secondary : .primary)
                            .accessibilityHidden(true)
                        Text(todo.text)
                            .foregroundStyle(todo.done ? .secondary : .primary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(minHeight: 44, alignment: .leading)
                    .accessibilityElement(children: .combine)
                    .accessibilityLabel("\(todo.text), \(todo.done ? "done" : "open")")
                }
            }
        }
    }

    private func memoriesSection(for space: PackSpace) -> some View {
        Section("Memories") {
            if space.memories.isEmpty {
                Text("No Memories yet.")
                    .foregroundStyle(.secondary)
            } else {
                ForEach(space.memories) { memory in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(alignment: .firstTextBaseline, spacing: 8) {
                            if let type = memoryTypeLabel(memory) {
                                Text(type)
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(.secondary)
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 2)
                                    .background(Color.secondary.opacity(0.15), in: Capsule())
                            }
                            Spacer(minLength: 0)
                            if let created = PackDateFormatting.day(memory.created) {
                                Text(created)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        Text(memory.text)
                            .font(.body)
                    }
                    .frame(minHeight: 44, alignment: .leading)
                    .accessibilityElement(children: .combine)
                    .accessibilityLabel(memoryAccessibilityLabel(memory))
                }
            }
        }
    }

    private func briefSummary(for brief: PackBrief) -> String? {
        let fields: [(key: String, singular: String, plural: String)] = [
            ("decisions", "Decision", "Decisions"),
            ("facts", "Fact", "Facts"),
            ("preferences", "Preference", "Preferences"),
            ("ideas", "Idea", "Ideas"),
            ("todos", "open To-do", "open To-dos"),
        ]
        let parts: [String] = fields.compactMap { field in
            let count = brief.counts[field.key] ?? 0
            guard count > 0 else { return nil }
            return "\(count) \(count == 1 ? field.singular : field.plural)"
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    private func briefUpdatedFooter(for brief: PackBrief) -> String? {
        let raw = brief.updated.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !raw.isEmpty else { return nil }
        let formatted = PackDateFormatting.dayAndTime(raw) ?? raw
        return "Brief updated \(formatted)"
    }

    private func memoryTypeLabel(_ memory: PackMemory) -> String? {
        guard let type = memory.type?.trimmingCharacters(in: .whitespacesAndNewlines),
              !type.isEmpty else {
            return nil
        }
        return type.capitalized
    }

    private func memoryAccessibilityLabel(_ memory: PackMemory) -> String {
        let meta = [memoryTypeLabel(memory), PackDateFormatting.day(memory.created)]
            .compactMap { $0 }
        guard !meta.isEmpty else { return memory.text }
        return "\(meta.joined(separator: ", ")): \(memory.text)"
    }
}

private struct SpaceRow: View {
    let space: PackSpace

    private var openTodoCount: Int {
        space.todos.filter { !$0.done }.count
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(space.name)
                .font(.headline)
            if !space.kind.isEmpty {
                Text(space.kind)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
            Text("\(space.memories.count) Memories · \(openTodoCount) open To-dos")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
        .frame(minHeight: 44, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityLabel(accessibilityLabel)
    }

    private var accessibilityLabel: String {
        var parts = [space.name]
        if !space.kind.isEmpty {
            parts.append(space.kind)
        }
        parts.append("\(space.memories.count) Memories")
        parts.append("\(openTodoCount) open To-dos")
        return parts.joined(separator: ", ")
    }
}

private struct BriefGroup: Identifiable {
    let title: String
    let items: [PackBriefItem]

    var id: String { title }
}

private enum PackDateFormatting {
    static func day(_ raw: String?) -> String? {
        guard let raw = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return nil
        }
        if let date = parseISO(raw) {
            return date.formatted(date: .abbreviated, time: .omitted)
        }
        let parser = DateFormatter()
        parser.locale = Locale(identifier: "en_US_POSIX")
        parser.dateFormat = "yyyy-MM-dd"
        if let date = parser.date(from: raw) {
            let display = DateFormatter()
            display.dateStyle = .medium
            display.timeStyle = .none
            return display.string(from: date)
        }
        return raw
    }

    static func dayAndTime(_ raw: String?) -> String? {
        guard let raw = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return nil
        }
        if let date = parseISO(raw) {
            return date.formatted(date: .abbreviated, time: .shortened)
        }
        return raw
    }

    private static func parseISO(_ raw: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        if let date = formatter.date(from: raw) {
            return date
        }
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter.date(from: raw)
    }
}
