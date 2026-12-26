// SPDX-License-Identifier: Apache-2.0
import Foundation

enum CaptureKind: String, Codable, Equatable, Sendable {
    case text
    case voice
}

struct OutboxItem: Codable, Equatable, Identifiable, Sendable {
    let id: String
    let baseOrigin: String
    let kind: CaptureKind
    let capturedAt: String
    let text: String?
    let audioFilename: String?
    let durationSeconds: Double?
    var error: String?
}

enum OutboxError: Error, Equatable, LocalizedError {
    case emptyText
    case emptyAudio
    case storage(String)

    var errorDescription: String? {
        switch self {
        case .emptyText:
            return "Enter some text before saving the capture."
        case .emptyAudio:
            return "The voice recording is empty."
        case .storage(let message):
            return message
        }
    }
}

final class OutboxStore: @unchecked Sendable {
    let directory: URL
    private let lock = NSLock()

    init(directory: URL) {
        self.directory = directory
    }

    private var metadataURL: URL {
        directory.appendingPathComponent("outbox.json")
    }

    static func newCaptureID(now: Date = Date()) -> String {
        let milliseconds = Int64(now.timeIntervalSince1970 * 1000)
        let alphabet = Array("abcdefghijklmnopqrstuvwxyz0123456789")
        let suffix = String((0..<6).map { _ in alphabet.randomElement()! })
        return "p-\(milliseconds)-\(suffix)"
    }

    static func timestamp(_ date: Date = Date(), timeZone: TimeZone = .current) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = timeZone
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ssXXXXX"
        return formatter.string(from: date)
    }

    func load() throws -> [OutboxItem] {
        lock.lock()
        defer { lock.unlock() }
        return try loadUnlocked()
    }

    func pending(for origin: String) throws -> [OutboxItem] {
        lock.lock()
        defer { lock.unlock() }
        return try loadUnlocked()
            .filter { $0.baseOrigin == origin && $0.error == nil }
            .sorted { lhs, rhs in
                let left = Self.sortKey(for: lhs.id)
                let right = Self.sortKey(for: rhs.id)
                if left.milliseconds != right.milliseconds {
                    return left.milliseconds < right.milliseconds
                }
                if left.suffix != right.suffix {
                    return left.suffix < right.suffix
                }
                return lhs.id < rhs.id
            }
    }

    @discardableResult
    func addText(
        _ text: String,
        capturedAt: Date = Date(),
        baseOrigin: String,
        id: String? = nil
    ) throws -> OutboxItem {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { throw OutboxError.emptyText }
        let item = OutboxItem(
            id: id ?? Self.newCaptureID(),
            baseOrigin: baseOrigin,
            kind: .text,
            capturedAt: Self.timestamp(capturedAt),
            text: trimmed,
            audioFilename: nil,
            durationSeconds: nil,
            error: nil
        )
        lock.lock()
        defer { lock.unlock() }
        var items = try loadUnlocked()
        items.append(item)
        try writeMetadataUnlocked(items)
        return item
    }

    @discardableResult
    func addVoice(
        audioData: Data,
        durationSeconds: Double,
        capturedAt: Date = Date(),
        baseOrigin: String,
        id: String? = nil
    ) throws -> OutboxItem {
        guard !audioData.isEmpty else { throw OutboxError.emptyAudio }
        let item = OutboxItem(
            id: id ?? Self.newCaptureID(),
            baseOrigin: baseOrigin,
            kind: .voice,
            capturedAt: Self.timestamp(capturedAt),
            text: nil,
            audioFilename: "capture.m4a",
            durationSeconds: durationSeconds,
            error: nil
        )
        lock.lock()
        defer { lock.unlock() }
        var items = try loadUnlocked()
        items.append(item)
        let audioFile = audioURL(for: item.id)
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            try audioData.write(to: audioFile, options: .atomic)
        } catch {
            throw OutboxError.storage(error.localizedDescription)
        }
        do {
            try writeMetadataUnlocked(items)
        } catch {
            try? FileManager.default.removeItem(at: audioFile)
            throw error
        }
        return item
    }

    func audioURL(for itemID: String) -> URL {
        directory.appendingPathComponent("\(itemID).m4a")
    }

    func audioData(for item: OutboxItem) -> Data? {
        lock.lock()
        defer { lock.unlock() }
        return try? Data(contentsOf: audioURL(for: item.id))
    }

    func markRejected(id: String, message: String) throws {
        lock.lock()
        defer { lock.unlock() }
        var items = try loadUnlocked()
        guard let index = items.firstIndex(where: { $0.id == id }) else { return }
        items[index].error = message
        try writeMetadataUnlocked(items)
    }

    func remove(id: String) throws {
        lock.lock()
        defer { lock.unlock() }
        var items = try loadUnlocked()
        items.removeAll { $0.id == id }
        try writeMetadataUnlocked(items)
        try? FileManager.default.removeItem(at: audioURL(for: id))
    }

    func clear() throws {
        lock.lock()
        defer { lock.unlock() }
        let items = try loadUnlocked()
        do {
            if FileManager.default.fileExists(atPath: metadataURL.path) {
                try FileManager.default.removeItem(at: metadataURL)
            }
        } catch {
            throw OutboxError.storage(error.localizedDescription)
        }
        for item in items {
            try? FileManager.default.removeItem(at: audioURL(for: item.id))
        }
    }

    private func loadUnlocked() throws -> [OutboxItem] {
        let url = metadataURL
        guard FileManager.default.fileExists(atPath: url.path) else { return [] }
        guard let data = try? Data(contentsOf: url) else {
            if FileManager.default.fileExists(atPath: url.path) {
                try preserveCorruptMetadataUnlocked()
            }
            return []
        }
        do {
            return try JSONDecoder().decode([OutboxItem].self, from: data)
        } catch {
            try preserveCorruptMetadataUnlocked()
            return []
        }
    }

    private func preserveCorruptMetadataUnlocked() throws {
        let source = metadataURL
        guard FileManager.default.fileExists(atPath: source.path) else { return }
        let stamp = Int64(Date().timeIntervalSince1970 * 1000)
        var destination = directory.appendingPathComponent("outbox.corrupt-\(stamp).json")
        var suffix = 2
        while FileManager.default.fileExists(atPath: destination.path) {
            destination = directory.appendingPathComponent("outbox.corrupt-\(stamp)-\(suffix).json")
            suffix += 1
        }
        do {
            try FileManager.default.moveItem(at: source, to: destination)
        } catch {
            throw OutboxError.storage(error.localizedDescription)
        }
    }

    private func writeMetadataUnlocked(_ items: [OutboxItem]) throws {
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            let data = try JSONEncoder().encode(items)
            try data.write(to: metadataURL, options: .atomic)
        } catch {
            throw OutboxError.storage(error.localizedDescription)
        }
    }

    private static func sortKey(for id: String) -> (milliseconds: Int64, suffix: String) {
        let parts = id.split(separator: "-")
        let milliseconds = parts.count > 1 ? Int64(parts[1]) ?? 0 : 0
        let suffix = parts.count > 2 ? String(parts[2]) : ""
        return (milliseconds, suffix)
    }
}
