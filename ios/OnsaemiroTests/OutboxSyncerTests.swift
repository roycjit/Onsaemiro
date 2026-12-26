// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

private struct UploadCall: Equatable {
    let id: String
    let audioData: Data?
    let audioFilename: String?
}

private final class RecordingUploader: CaptureUploading, @unchecked Sendable {
    private let lock = NSLock()
    private var script: [Result<Void, Error>]
    private var recorded: [UploadCall] = []

    init(script: [Result<Void, Error>] = []) {
        self.script = script
    }

    func uploadCapture(item: OutboxItem, audioData: Data?, audioFilename: String?) async throws {
        try record(itemID: item.id, audioData: audioData, audioFilename: audioFilename).get()
    }

    private func record(
        itemID: String,
        audioData: Data?,
        audioFilename: String?
    ) -> Result<Void, Error> {
        lock.lock()
        defer { lock.unlock() }
        recorded.append(UploadCall(id: itemID, audioData: audioData, audioFilename: audioFilename))
        if script.isEmpty {
            return .success(())
        }
        return script.removeFirst()
    }

    var calls: [UploadCall] {
        lock.lock()
        defer { lock.unlock() }
        return recorded
    }
}

private final class RequestBox: @unchecked Sendable {
    private let lock = NSLock()
    private var request: URLRequest?
    private var body: Data?

    func record(_ request: URLRequest) {
        let body = request.outboxBodyData
        lock.lock()
        self.request = request
        self.body = body
        lock.unlock()
    }

    var recorded: (request: URLRequest, body: Data?)? {
        lock.lock()
        defer { lock.unlock() }
        guard let request else { return nil }
        return (request, body)
    }
}

private extension URLRequest {
    var outboxBodyData: Data? {
        if let httpBody {
            return httpBody
        }
        guard let stream = httpBodyStream else {
            return nil
        }
        stream.open()
        defer { stream.close() }
        var data = Data()
        let bufferSize = 4096
        let buffer = UnsafeMutablePointer<UInt8>.allocate(capacity: bufferSize)
        defer { buffer.deallocate() }
        while stream.hasBytesAvailable {
            let read = stream.read(buffer, maxLength: bufferSize)
            if read <= 0 {
                break
            }
            data.append(buffer, count: read)
        }
        return data
    }
}

private final class AddingDuringUploadUploader: CaptureUploading, @unchecked Sendable {
    let store: OutboxStore
    private let lock = NSLock()
    private var uploaded: [String] = []

    init(store: OutboxStore) {
        self.store = store
    }

    func uploadCapture(item: OutboxItem, audioData: Data?, audioFilename: String?) async throws {
        record(item.id)
        _ = try store.addText(
            "captured during flush",
            baseOrigin: item.baseOrigin,
            id: "p-3000-cccccc"
        )
    }

    private func record(_ id: String) {
        lock.lock()
        uploaded.append(id)
        lock.unlock()
    }

    var uploadedIDs: [String] {
        lock.lock()
        defer { lock.unlock() }
        return uploaded
    }
}

final class OutboxSyncerTests: XCTestCase {
    private func tempDirectory() -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("outbox-sync-\(UUID().uuidString)", isDirectory: true)
        addTeardownBlock {
            try? FileManager.default.removeItem(at: dir)
        }
        return dir
    }

    func testFlushSendsOldestFirstAndRemovesSent() async throws {
        let store = OutboxStore(directory: tempDirectory())
        try store.addText("newer", baseOrigin: "https://a", id: "p-2000-bbbbb2")
        try store.addText("older", baseOrigin: "https://a", id: "p-1000-aaaaa1")
        let uploader = RecordingUploader(script: [.success(()), .success(())])
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: uploader)

        let summary = await syncer.flush()

        XCTAssertEqual(
            summary,
            OutboxSyncSummary(sent: 2, rejected: 0, stoppedByAuth: false, stoppedByNetwork: false)
        )
        XCTAssertTrue(try store.load().isEmpty)
        XCTAssertEqual(uploader.calls.map(\.id), ["p-1000-aaaaa1", "p-2000-bbbbb2"])
    }

    func testFlushUploadsVoiceAudioData() async throws {
        let store = OutboxStore(directory: tempDirectory())
        let item = try store.addVoice(
            audioData: Data([7, 8, 9]),
            durationSeconds: 1.25,
            baseOrigin: "https://a",
            id: "p-1000-aaaaa1"
        )
        let uploader = RecordingUploader(script: [.success(())])
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: uploader)

        let summary = await syncer.flush()

        XCTAssertEqual(summary.sent, 1)
        XCTAssertEqual(uploader.calls.count, 1)
        XCTAssertEqual(uploader.calls.first?.id, item.id)
        XCTAssertEqual(uploader.calls.first?.audioData, Data([7, 8, 9]))
        XCTAssertEqual(uploader.calls.first?.audioFilename, "capture.m4a")
        XCTAssertTrue(try store.load().isEmpty)
        XCTAssertFalse(FileManager.default.fileExists(atPath: store.audioURL(for: item.id).path))
    }

    func testRejected422MarksAndContinues() async throws {
        let store = OutboxStore(directory: tempDirectory())
        let first = try store.addText("first", baseOrigin: "https://a", id: "p-1000-aaaaa1")
        let second = try store.addText("second", baseOrigin: "https://a", id: "p-2000-bbbbb2")
        let uploader = RecordingUploader(script: [
            .failure(BaseClientError.http(status: 422, message: "bad")),
            .success(()),
        ])
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: uploader)

        let summary = await syncer.flush()

        XCTAssertEqual(
            summary,
            OutboxSyncSummary(sent: 1, rejected: 1, stoppedByAuth: false, stoppedByNetwork: false)
        )
        let remaining = try store.load()
        XCTAssertEqual(remaining.map(\.id), [first.id])
        XCTAssertEqual(remaining.first?.error, "bad")
        XCTAssertEqual(uploader.calls.map(\.id), [first.id, second.id])
    }

    func testRejected400MarksRejected() async throws {
        let store = OutboxStore(directory: tempDirectory())
        let item = try store.addText("first", baseOrigin: "https://a", id: "p-1000-aaaaa1")
        let uploader = RecordingUploader(script: [
            .failure(BaseClientError.http(status: 400, message: "invalid capture")),
        ])
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: uploader)

        let summary = await syncer.flush()

        XCTAssertEqual(
            summary,
            OutboxSyncSummary(sent: 0, rejected: 1, stoppedByAuth: false, stoppedByNetwork: false)
        )
        let remaining = try store.load()
        XCTAssertEqual(remaining.map(\.id), [item.id])
        XCTAssertEqual(remaining.first?.error, "invalid capture")
    }

    func testTransportFailureStopsAndKeepsWaitingForRetry() async throws {
        let store = OutboxStore(directory: tempDirectory())
        let first = try store.addText("first", baseOrigin: "https://a", id: "p-1000-aaaaa1")
        let second = try store.addText("second", baseOrigin: "https://a", id: "p-2000-bbbbb2")
        let failing = RecordingUploader(script: [.failure(BaseClientError.transport("offline"))])
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: failing)

        let summary = await syncer.flush()

        XCTAssertEqual(
            summary,
            OutboxSyncSummary(sent: 0, rejected: 0, stoppedByAuth: false, stoppedByNetwork: true)
        )
        XCTAssertEqual(failing.calls.map(\.id), [first.id])
        let waiting = try store.pending(for: "https://a")
        XCTAssertEqual(waiting.map(\.id), [first.id, second.id])
        XCTAssertTrue(waiting.allSatisfy { $0.error == nil })

        let retryUploader = RecordingUploader(script: [.success(()), .success(())])
        let retrySyncer = OutboxSyncer(store: store, origin: "https://a", uploader: retryUploader)
        let retrySummary = await retrySyncer.flush()

        XCTAssertEqual(
            retrySummary,
            OutboxSyncSummary(sent: 2, rejected: 0, stoppedByAuth: false, stoppedByNetwork: false)
        )
        XCTAssertEqual(retryUploader.calls.map(\.id), [first.id, second.id])
        XCTAssertTrue(try store.load().isEmpty)
    }

    func testUnauthorizedStopsWithAuthFlag() async throws {
        let store = OutboxStore(directory: tempDirectory())
        let first = try store.addText("first", baseOrigin: "https://a", id: "p-1000-aaaaa1")
        try store.addText("second", baseOrigin: "https://a", id: "p-2000-bbbbb2")
        let uploader = RecordingUploader(script: [.failure(BaseClientError.unauthorized)])
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: uploader)

        let summary = await syncer.flush()

        XCTAssertEqual(
            summary,
            OutboxSyncSummary(sent: 0, rejected: 0, stoppedByAuth: true, stoppedByNetwork: false)
        )
        XCTAssertEqual(uploader.calls.map(\.id), [first.id])
        let remaining = try store.load()
        XCTAssertEqual(remaining.map(\.id), [first.id, "p-2000-bbbbb2"])
        XCTAssertTrue(remaining.allSatisfy { $0.error == nil })
    }

    func testOtherOriginItemsNeverUploaded() async throws {
        let store = OutboxStore(directory: tempDirectory())
        try store.addText("A", baseOrigin: "https://a", id: "p-1000-aaaaa1")
        try store.addText("B", baseOrigin: "https://b", id: "p-2000-bbbbb2")
        let uploader = RecordingUploader()
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: uploader)

        let summary = await syncer.flush()

        XCTAssertEqual(
            summary,
            OutboxSyncSummary(sent: 1, rejected: 0, stoppedByAuth: false, stoppedByNetwork: false)
        )
        XCTAssertEqual(uploader.calls.map(\.id), ["p-1000-aaaaa1"])
        XCTAssertEqual(try store.load().map(\.id), ["p-2000-bbbbb2"])
    }

    func testMissingVoiceAudioIsRejectedWithoutUpload() async throws {
        let store = OutboxStore(directory: tempDirectory())
        let item = try store.addVoice(
            audioData: Data([1, 2, 3]),
            durationSeconds: 1.5,
            baseOrigin: "https://a",
            id: "p-1000-aaaaa1"
        )
        try FileManager.default.removeItem(at: store.audioURL(for: item.id))
        let uploader = RecordingUploader()
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: uploader)

        let summary = await syncer.flush()

        XCTAssertEqual(
            summary,
            OutboxSyncSummary(sent: 0, rejected: 1, stoppedByAuth: false, stoppedByNetwork: false)
        )
        XCTAssertTrue(uploader.calls.isEmpty)
        let remaining = try store.load()
        XCTAssertEqual(remaining.map(\.id), [item.id])
        XCTAssertEqual(remaining.first?.error, "Audio file is missing")
        XCTAssertTrue(try store.pending(for: "https://a").isEmpty)
    }

    func testCaptureAddedDuringFlushSurvivesSentItemRemoval() async throws {
        let store = OutboxStore(directory: tempDirectory())
        let first = try store.addText("first", baseOrigin: "https://a", id: "p-1000-aaaaa1")
        let uploader = AddingDuringUploadUploader(store: store)
        let syncer = OutboxSyncer(store: store, origin: "https://a", uploader: uploader)

        let summary = await syncer.flush()

        XCTAssertEqual(
            summary,
            OutboxSyncSummary(sent: 1, rejected: 0, stoppedByAuth: false, stoppedByNetwork: false)
        )
        XCTAssertEqual(uploader.uploadedIDs, [first.id])
        let remaining = try store.load()
        XCTAssertEqual(remaining.map(\.id), ["p-3000-cccccc"])
        XCTAssertEqual(remaining.first?.text, "captured during flush")
        XCTAssertEqual(try store.pending(for: "https://a").map(\.id), ["p-3000-cccccc"])
    }

    func testBaseClientConformanceUploadsUsingRawMultipart() async throws {
        let box = RequestBox()
        StubURLProtocol.handler = { request in
            box.record(request)
            let url = request.url ?? URL(string: "https://base.test:8765")!
            let response = HTTPURLResponse(
                url: url,
                statusCode: 200,
                httpVersion: "HTTP/1.1",
                headerFields: ["Content-Type": "application/json"]
            )!
            return (response, Data(#"{"ok":true}"#.utf8))
        }
        defer { StubURLProtocol.handler = nil }

        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubURLProtocol.self]
        let client = BaseClient(
            endpoint: BaseEndpoint(raw: "https://base.test:8765")!,
            token: "tok",
            trustMode: .system,
            configuration: configuration
        )
        let uploader: any CaptureUploading = client
        let item = OutboxItem(
            id: "p-1000000000000-aaaaaa",
            baseOrigin: "https://base.test:8765",
            kind: .voice,
            capturedAt: "2026-12-19T10:00:00+00:00",
            text: nil,
            audioFilename: "capture.m4a",
            durationSeconds: 2.5,
            error: nil
        )

        try await uploader.uploadCapture(item: item, audioData: Data([1, 2, 3]), audioFilename: "capture.m4a")

        let recorded = try XCTUnwrap(box.recorded)
        XCTAssertEqual(recorded.request.httpMethod, "POST")
        XCTAssertEqual(recorded.request.url?.path, "/api/captures")
        XCTAssertEqual(recorded.request.value(forHTTPHeaderField: "X-Onsaemiro-Token"), "tok")
        let contentType = try XCTUnwrap(recorded.request.value(forHTTPHeaderField: "Content-Type"))
        XCTAssertTrue(contentType.hasPrefix("multipart/form-data; boundary="))
        let bodyText = String(decoding: try XCTUnwrap(recorded.body), as: UTF8.self)
        XCTAssertTrue(bodyText.contains("name=\"capture_id\"\r\n\r\np-1000000000000-aaaaaa\r\n"))
        XCTAssertTrue(bodyText.contains("name=\"kind\"\r\n\r\nvoice\r\n"))
        XCTAssertTrue(bodyText.contains("name=\"captured_at\"\r\n\r\n2026-12-19T10:00:00+00:00\r\n"))
        XCTAssertFalse(bodyText.contains("name=\"text\""))
        XCTAssertTrue(
            bodyText.contains(
                "Content-Disposition: form-data; name=\"audio\"; filename=\"capture.m4a\"\r\nContent-Type: audio/mp4\r\n\r\n"
            )
        )
    }
}
