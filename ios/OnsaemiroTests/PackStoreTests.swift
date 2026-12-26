// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

final class PackStoreTests: XCTestCase {
    func testSaveLoadRoundTripAndClear() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("packstore-\(UUID().uuidString)")
        let store = PackStore(directory: dir)
        XCTAssertNil(store.load())
        let date = Date(timeIntervalSince1970: 1_800_000_000)
        try store.save(pack: TestFixtures.pack(), fetchedAt: date)
        let loaded = try XCTUnwrap(store.load())
        XCTAssertEqual(loaded.pack, TestFixtures.pack())
        XCTAssertEqual(loaded.fetchedAt.timeIntervalSince1970, date.timeIntervalSince1970, accuracy: 1)
        store.clear()
        XCTAssertNil(store.load())
    }

    func testFailedSaveLeavesPreviousPack() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("packstore-\(UUID().uuidString)")
        let store = PackStore(directory: dir)
        let old = TestFixtures.pack()
        try store.save(pack: old, fetchedAt: Date(timeIntervalSince1970: 1_800_000_000))
        try FileManager.default.setAttributes([.posixPermissions: 0o555], ofItemAtPath: dir.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: dir.path) }
        let changed = Pack(version: 1, generatedAt: "changed", truncated: false, spaces: old.spaces)
        XCTAssertThrowsError(try store.save(pack: changed, fetchedAt: Date()))
        XCTAssertEqual(store.load()?.pack.generatedAt, old.generatedAt)
    }

    func testCorruptPackReturnsNilAndSaveFailureThrows() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("packstore-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try Data("not json".utf8).write(to: dir.appendingPathComponent("pack.json"))
        XCTAssertNil(PackStore(directory: dir).load())
        let fileAsDir = FileManager.default.temporaryDirectory.appendingPathComponent("file-\(UUID().uuidString)")
        try Data("x".utf8).write(to: fileAsDir)
        XCTAssertThrowsError(try PackStore(directory: fileAsDir).save(pack: TestFixtures.pack(), fetchedAt: Date()))
        try FileManager.default.removeItem(at: fileAsDir)
    }
}
