// SPDX-License-Identifier: Apache-2.0
import Foundation

struct StoredPack: Equatable, Sendable {
    let pack: Pack
    let fetchedAt: Date
}

struct PackStore: Sendable {
    let directory: URL

    private struct Envelope: Codable {
        let fetchedAt: Date
        let pack: Pack
    }

    init(directory: URL) {
        self.directory = directory
    }

    private var fileURL: URL {
        directory.appendingPathComponent("pack.json")
    }

    func load() -> StoredPack? {
        guard let data = try? Data(contentsOf: fileURL) else { return nil }
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        guard let envelope = try? decoder.decode(Envelope.self, from: data) else { return nil }
        return StoredPack(pack: envelope.pack, fetchedAt: envelope.fetchedAt)
    }

    func save(pack: Pack, fetchedAt: Date) throws {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.keyEncodingStrategy = .convertToSnakeCase
        let data = try encoder.encode(Envelope(fetchedAt: fetchedAt, pack: pack))
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try data.write(to: fileURL, options: .atomic)
    }

    func clear() {
        try? FileManager.default.removeItem(at: fileURL)
    }
}
