// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

final class OutboxStoreTests: XCTestCase {
    private func tempDirectory() -> URL {
        FileManager.default.temporaryDirectory
            .appendingPathComponent("outbox-store-\(UUID().uuidString)", isDirectory: true)
    }

    func testNewCaptureIDAndTimestampShape() {
        let fixed = Date(timeIntervalSince1970: 1_800_000_000)
        let id = OutboxStore.newCaptureID(now: fixed)
        XCTAssertNotNil(id.range(of: #"^p-\d{13}-[a-z0-9]{6}$"#, options: .regularExpression))
        XCTAssertEqual(id.split(separator: "-").dropFirst().first.map(String.init), "1800000000000")

        let stamp = OutboxStore.timestamp(
            fixed,
            timeZone: TimeZone(secondsFromGMT: 3600)!
        )
        XCTAssertNotNil(
            stamp.range(
                of: #"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+01:00$"#,
                options: .regularExpression
            )
        )
        XCTAssertNotNil(ISO8601DateFormatter().date(from: stamp))
    }

    func testAddTextPersistsBoundOriginAndRejectsEmpty() throws {
        let dir = tempDirectory()
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = OutboxStore(directory: dir)
        let fixed = Date(timeIntervalSince1970: 1_800_000_000)

        let item = try store.addText("  hello  ", capturedAt: fixed, baseOrigin: "https://a")
        XCTAssertEqual(item.text, "hello")
        XCTAssertEqual(item.kind, .text)
        XCTAssertEqual(item.baseOrigin, "https://a")
        XCTAssertEqual(item.capturedAt, OutboxStore.timestamp(fixed))
        XCTAssertNil(item.audioFilename)
        XCTAssertNil(item.durationSeconds)
        XCTAssertNil(item.error)

        let reloaded = try OutboxStore(directory: dir).load()
        XCTAssertEqual(reloaded, [item])

        XCTAssertThrowsError(try store.addText("   ", baseOrigin: "https://a")) { error in
            XCTAssertEqual(error as? OutboxError, .emptyText)
        }
        XCTAssertEqual(try store.load(), [item])
    }

    func testAddVoiceWritesAudioAndRemoveDeletesBoth() throws {
        let dir = tempDirectory()
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = OutboxStore(directory: dir)
        let fixed = Date(timeIntervalSince1970: 1_800_000_000)
        let audio = Data([1, 2, 3])

        let item = try store.addVoice(
            audioData: audio,
            durationSeconds: 2.5,
            capturedAt: fixed,
            baseOrigin: "https://a"
        )
        XCTAssertEqual(item.kind, .voice)
        XCTAssertEqual(item.audioFilename, "capture.m4a")
        XCTAssertEqual(item.durationSeconds, 2.5)
        XCTAssertNil(item.text)
        XCTAssertEqual(store.audioData(for: item), audio)
        let audioURL = store.audioURL(for: item.id)
        XCTAssertEqual(audioURL.lastPathComponent, "\(item.id).m4a")
        XCTAssertTrue(FileManager.default.fileExists(atPath: audioURL.path))
        XCTAssertEqual(try store.pending(for: "https://a").map(\.id), [item.id])

        try store.markRejected(id: item.id, message: "bad")
        let rejected = try store.load()
        XCTAssertEqual(rejected.first?.error, "bad")
        XCTAssertTrue(try store.pending(for: "https://a").isEmpty)

        try store.remove(id: item.id)
        XCTAssertTrue(try store.load().isEmpty)
        XCTAssertFalse(FileManager.default.fileExists(atPath: audioURL.path))
        XCTAssertNil(store.audioData(for: item))

        XCTAssertThrowsError(
            try store.addVoice(audioData: Data(), durationSeconds: 1, baseOrigin: "https://a")
        ) { error in
            XCTAssertEqual(error as? OutboxError, .emptyAudio)
        }
        XCTAssertTrue(try store.load().isEmpty)
    }

    func testPendingFiltersOriginAndSortsOldestFirst() throws {
        let dir = tempDirectory()
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = OutboxStore(directory: dir)
        let fixed = Date(timeIntervalSince1970: 1_800_000_000)

        try store.addText(
            "newer",
            capturedAt: fixed.addingTimeInterval(10),
            baseOrigin: "https://a",
            id: "p-2000-bbbbb2"
        )
        try store.addText("older", capturedAt: fixed, baseOrigin: "https://a", id: "p-1000-aaaaa1")
        try store.addText("other", capturedAt: fixed, baseOrigin: "https://b", id: "p-0500-ccccc3")

        XCTAssertEqual(
            try store.pending(for: "https://a").map(\.id),
            ["p-1000-aaaaa1", "p-2000-bbbbb2"]
        )
        XCTAssertEqual(try store.pending(for: "https://b").map(\.id), ["p-0500-ccccc3"])
        XCTAssertTrue(try store.pending(for: "https://c").isEmpty)

        try store.addText("same-ms-z", capturedAt: fixed, baseOrigin: "https://c", id: "p-1000-zzzzz9")
        try store.addText("same-ms-a", capturedAt: fixed, baseOrigin: "https://c", id: "p-1000-aaaaa0")
        XCTAssertEqual(
            try store.pending(for: "https://c").map(\.id),
            ["p-1000-aaaaa0", "p-1000-zzzzz9"]
        )
    }

    func testClearRemovesItemsAndAudioFiles() throws {
        let dir = tempDirectory()
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = OutboxStore(directory: dir)

        try store.addText("hello", baseOrigin: "https://a")
        let voice = try store.addVoice(audioData: Data([4, 5]), durationSeconds: 1, baseOrigin: "https://a")
        let audioURL = store.audioURL(for: voice.id)
        XCTAssertTrue(FileManager.default.fileExists(atPath: audioURL.path))

        try store.clear()
        XCTAssertTrue(try store.load().isEmpty)
        XCTAssertFalse(FileManager.default.fileExists(atPath: audioURL.path))
    }

    func testUnwritableDirectoryThrowsForAddText() throws {
        let dir = tempDirectory()
        try Data("not a directory".utf8).write(to: dir)
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = OutboxStore(directory: dir)

        XCTAssertThrowsError(try store.addText("hello", baseOrigin: "https://a")) { error in
            guard let outboxError = error as? OutboxError, case .storage = outboxError else {
                XCTFail("Expected storage error, got \(error)")
                return
            }
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: dir.appendingPathComponent("outbox.json").path))
    }

    func testFailedWriteKeepsExistingItemsAndThrowsStorage() throws {
        let dir = tempDirectory()
        defer {
            try? FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: dir.path)
            try? FileManager.default.removeItem(at: dir)
        }
        let store = OutboxStore(directory: dir)
        let existing = try store.addText("first", baseOrigin: "https://a")
        try FileManager.default.setAttributes([.posixPermissions: 0o555], ofItemAtPath: dir.path)

        XCTAssertThrowsError(try store.addText("second", baseOrigin: "https://a")) { error in
            guard let outboxError = error as? OutboxError, case .storage = outboxError else {
                XCTFail("Expected storage error, got \(error)")
                return
            }
        }
        XCTAssertEqual(try store.load(), [existing])
    }

    func testCorruptMetadataIsPreservedBeforeNewAdd() throws {
        let dir = tempDirectory()
        defer { try? FileManager.default.removeItem(at: dir) }
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let metadataURL = dir.appendingPathComponent("outbox.json")
        let corruptData = Data("{ not valid json".utf8)
        try corruptData.write(to: metadataURL)
        let store = OutboxStore(directory: dir)

        XCTAssertTrue(try store.load().isEmpty)
        XCTAssertFalse(FileManager.default.fileExists(atPath: metadataURL.path))
        let preserved = try FileManager.default
            .contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)
            .filter { $0.lastPathComponent.hasPrefix("outbox.corrupt-") && $0.pathExtension == "json" }
        XCTAssertEqual(preserved.count, 1)
        let preservedURL = try XCTUnwrap(preserved.first)
        XCTAssertEqual(try Data(contentsOf: preservedURL), corruptData)

        let item = try store.addText("new capture", baseOrigin: "https://a")
        XCTAssertEqual(try store.load(), [item])
        XCTAssertEqual(try Data(contentsOf: preservedURL), corruptData)
    }

    func testConcurrentAddsDoNotLoseUpdates() throws {
        let dir = tempDirectory()
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = OutboxStore(directory: dir)
        let ids = (0..<40).map { index in
            "p-\(1000 + index)-aaaa\(String(format: "%02d", index))"
        }

        DispatchQueue.concurrentPerform(iterations: ids.count) { index in
            _ = try? store.addText(
                "capture \(index)",
                baseOrigin: "https://a",
                id: ids[index]
            )
        }

        let items = try store.load()
        XCTAssertEqual(items.count, ids.count)
        XCTAssertEqual(Set(items.map(\.id)), Set(ids))
        XCTAssertEqual(Set(items.map(\.text)), Set((0..<ids.count).map { "capture \($0)" }))
    }
}
