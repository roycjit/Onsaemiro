// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

private final class SuspendedHTTPRequests: @unchecked Sendable {
    static let shared = SuspendedHTTPRequests()

    private let lock = NSLock()
    private var pending: [SuspendedURLProtocol] = []

    func reset() {
        lock.lock()
        pending.removeAll()
        lock.unlock()
    }

    func enqueue(_ request: SuspendedURLProtocol) {
        lock.lock()
        pending.append(request)
        lock.unlock()
    }

    var pendingCount: Int {
        lock.lock()
        defer { lock.unlock() }
        return pending.count
    }

    @discardableResult
    func resumeNext(status: Int = 200, json: String) -> Bool {
        lock.lock()
        guard !pending.isEmpty else {
            lock.unlock()
            return false
        }
        let request = pending.removeFirst()
        lock.unlock()
        request.deliver(status: status, data: Data(json.utf8))
        return true
    }
}

private final class SuspendedURLProtocol: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { true }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        SuspendedHTTPRequests.shared.enqueue(self)
    }

    override func stopLoading() {}

    func deliver(status: Int, data: Data) {
        guard let url = request.url else {
            client?.urlProtocol(self, didFailWithError: URLError(.badURL))
            return
        }
        let response = HTTPURLResponse(
            url: url,
            statusCode: status,
            httpVersion: "HTTP/1.1",
            headerFields: ["Content-Type": "application/json"]
        )!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: data)
        client?.urlProtocolDidFinishLoading(self)
    }
}

private final class FakeSecretsStore: SecretsStoring {
    var stored: PairingSecrets?

    init(_ stored: PairingSecrets? = nil) {
        self.stored = stored
    }

    func read() throws -> PairingSecrets? {
        stored
    }

    func write(_ secrets: PairingSecrets) throws {
        stored = secrets
    }

    func clear() throws {
        stored = nil
    }
}

private func testJSONResponse(
    for request: URLRequest,
    status: Int,
    json: String
) throws -> (HTTPURLResponse, Data) {
    guard let url = request.url,
          let response = HTTPURLResponse(
              url: url,
              statusCode: status,
              httpVersion: "HTTP/1.1",
              headerFields: ["Content-Type": "application/json"]
          ) else {
        throw URLError(.badURL)
    }
    return (response, Data(json.utf8))
}

@MainActor
final class AppModelTests: XCTestCase {
    private struct TempStores {
        let root: URL
        let pack: PackStore
        let outbox: OutboxStore

        func cleanUp() {
            try? FileManager.default.removeItem(at: root)
        }
    }

    private func makeTempStores() -> TempStores {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("app-model-tests-\(UUID().uuidString)", isDirectory: true)
        return TempStores(
            root: root,
            pack: PackStore(directory: root.appendingPathComponent("Pack", isDirectory: true)),
            outbox: OutboxStore(directory: root.appendingPathComponent("Outbox", isDirectory: true))
        )
    }

    private func makeDefaults() throws -> UserDefaults {
        try XCTUnwrap(UserDefaults(suiteName: "AppModelTests-\(UUID().uuidString)"))
    }

    private func suspendedConfiguration() -> URLSessionConfiguration {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [SuspendedURLProtocol.self]
        return configuration
    }

    private func waitForSuspendedRequest() async {
        let deadline = Date().addingTimeInterval(2)
        while SuspendedHTTPRequests.shared.pendingCount == 0, Date() < deadline {
            try? await Task.sleep(for: .milliseconds(10))
        }
        XCTAssertEqual(SuspendedHTTPRequests.shared.pendingCount, 1)
    }

    private func encodedPackJSON() throws -> String {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        return String(decoding: try encoder.encode(TestFixtures.pack()), as: UTF8.self)
    }

    func testInitialStateIsOnboardingWithoutToken() throws {
        let secrets = FakeSecretsStore()
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer { stores.cleanUp() }

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox
        )

        XCTAssertFalse(model.isPaired)
        XCTAssertFalse(model.needsReconnect)
        XCTAssertNil(model.pack)
        XCTAssertNil(model.packFetchedAt)
        XCTAssertTrue(model.outboxItems.isEmpty)
        XCTAssertNil(model.baseClient)
        XCTAssertNil(model.baseEndpoint)
        XCTAssertNil(model.baseOrigin)
        XCTAssertNil(model.deviceName)
        XCTAssertEqual(model.selectedEngineID, .apple)
        XCTAssertNil(secrets.stored)
    }

    func testPairedStateLoadsRetainedPackAndOutbox() throws {
        let token = "test-token"
        let secrets = FakeSecretsStore(PairingSecrets(token: token, caPEM: nil))
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer { stores.cleanUp() }

        let origin = "https://base.test:8765"
        defaults.set(origin, forKey: "onsaemiro.baseURL")
        defaults.set("system", forKey: "onsaemiro.trustMode")
        defaults.set("Roy's iPhone", forKey: "onsaemiro.deviceName")

        let fetchedAt = Date(timeIntervalSince1970: 1_800_000_000)
        try stores.pack.save(pack: TestFixtures.pack(), fetchedAt: fetchedAt)
        try stores.outbox.addText("remember this", baseOrigin: origin)

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox
        )

        XCTAssertTrue(model.isPaired)
        XCTAssertFalse(model.needsReconnect)
        XCTAssertEqual(model.pack, TestFixtures.pack())
        XCTAssertNotNil(model.packFetchedAt)
        XCTAssertEqual(model.outboxItems.count, 1)
        XCTAssertEqual(model.outboxItems.first?.baseOrigin, origin)
        XCTAssertNotNil(model.baseClient)
        XCTAssertEqual(model.baseClient?.token, token)
        XCTAssertEqual(model.baseEndpoint?.origin, origin)
        XCTAssertEqual(model.baseOrigin, origin)
        XCTAssertEqual(model.deviceName, "Roy's iPhone")
    }

    func testForgetBaseKeepsWaitingCapturesByDefaultAndCanDeleteThem() throws {
        let origin = "https://old-base.test:8765"

        // Keep waiting Captures.
        do {
            let secrets = FakeSecretsStore(PairingSecrets(token: "token-1", caPEM: nil))
            let defaults = try makeDefaults()
            let stores = makeTempStores()
            defer { stores.cleanUp() }

            defaults.set(origin, forKey: "onsaemiro.baseURL")
            defaults.set("system", forKey: "onsaemiro.trustMode")
            defaults.set("iPhone", forKey: "onsaemiro.deviceName")
            try stores.pack.save(pack: TestFixtures.pack(), fetchedAt: Date())
            try stores.outbox.addText("waiting capture", baseOrigin: origin)

            let model = AppModel(
                secrets: secrets,
                defaults: defaults,
                packStore: stores.pack,
                outboxStore: stores.outbox
            )
            XCTAssertTrue(model.isPaired)

            model.forgetBase(deleteOutbox: false)

            XCTAssertFalse(model.isPaired)
            XCTAssertFalse(model.needsReconnect)
            XCTAssertNil(model.pack)
            XCTAssertNil(model.packFetchedAt)
            XCTAssertNil(model.baseOrigin)
            XCTAssertNil(model.deviceName)
            XCTAssertNil(model.baseClient)
            XCTAssertNil(secrets.stored)
            XCTAssertNil(defaults.string(forKey: "onsaemiro.baseURL"))
            XCTAssertNil(defaults.string(forKey: "onsaemiro.trustMode"))
            XCTAssertNil(defaults.string(forKey: "onsaemiro.deviceName"))
            XCTAssertNil(stores.pack.load())
            XCTAssertEqual(model.outboxItems.map(\.baseOrigin), [origin])
            XCTAssertEqual(try stores.outbox.load().map(\.baseOrigin), [origin])
        }

        // Delete waiting Captures.
        do {
            let secrets = FakeSecretsStore(PairingSecrets(token: "token-2", caPEM: nil))
            let defaults = try makeDefaults()
            let stores = makeTempStores()
            defer { stores.cleanUp() }

            defaults.set(origin, forKey: "onsaemiro.baseURL")
            defaults.set("system", forKey: "onsaemiro.trustMode")
            try stores.outbox.addText("waiting capture", baseOrigin: origin)

            let model = AppModel(
                secrets: secrets,
                defaults: defaults,
                packStore: stores.pack,
                outboxStore: stores.outbox
            )
            XCTAssertEqual(model.outboxItems.count, 1)

            model.forgetBase(deleteOutbox: true)

            XCTAssertFalse(model.isPaired)
            XCTAssertNil(secrets.stored)
            XCTAssertTrue(model.outboxItems.isEmpty)
            XCTAssertTrue(try stores.outbox.load().isEmpty)
        }
    }

    func testEngineSelectionPersists() throws {
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer { stores.cleanUp() }

        let first = AppModel(
            secrets: FakeSecretsStore(),
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox
        )
        XCTAssertEqual(first.selectedEngineID, .apple)

        first.selectedEngineID = .base
        XCTAssertEqual(defaults.string(forKey: "onsaemiro.quickChatEngine"), "base")

        let second = AppModel(
            secrets: FakeSecretsStore(),
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox
        )
        XCTAssertEqual(second.selectedEngineID, .base)
    }

    func testPairingRejectsInvalidInputWithoutSavingSecrets() async throws {
        let secrets = FakeSecretsStore()
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer { stores.cleanUp() }

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox
        )

        let badBase = await model.pair(baseRaw: "http://insecure.test", codeRaw: "ABCD2345")
        XCTAssertFalse(badBase)
        XCTAssertNotNil(model.pairingError)
        XCTAssertFalse(model.pairingBusy)
        XCTAssertFalse(model.isPaired)
        XCTAssertNil(secrets.stored)
        XCTAssertNil(defaults.string(forKey: "onsaemiro.baseURL"))

        let badCode = await model.pair(baseRaw: "https://base.tail123.ts.net", codeRaw: "SHORT")
        XCTAssertFalse(badCode)
        XCTAssertNotNil(model.pairingError)
        XCTAssertFalse(model.pairingBusy)
        XCTAssertNil(secrets.stored)

        let badLink = await model.pairFromLink("not a pairing link")
        XCTAssertFalse(badLink)
        XCTAssertNotNil(model.pairingError)
        XCTAssertFalse(model.pairingBusy)
        XCTAssertNil(secrets.stored)
    }

    func testEngineAvailabilityForBaseIsUnavailableWhenReconnectNeeded() async throws {
        let origin = "https://base.test:8765"
        let secrets = FakeSecretsStore(PairingSecrets(token: "token", caPEM: nil))
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer { stores.cleanUp() }

        defaults.set(origin, forKey: "onsaemiro.baseURL")
        defaults.set("system", forKey: "onsaemiro.trustMode")
        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox
        )
        XCTAssertTrue(model.isPaired)
        XCTAssertNotNil(model.baseClient)

        model.needsReconnect = true
        let availability = await model.engineAvailability(for: .base)

        XCTAssertEqual(availability, .unavailable(reason: "Reconnect to your Base."))
    }

    func testRefreshPackResultAfterForgetIsDiscarded() async throws {
        let origin = "https://base.test:8765"
        SuspendedHTTPRequests.shared.reset()
        let secrets = FakeSecretsStore(PairingSecrets(token: "token", caPEM: nil))
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer {
            SuspendedHTTPRequests.shared.reset()
            stores.cleanUp()
        }

        defaults.set(origin, forKey: "onsaemiro.baseURL")
        defaults.set("system", forKey: "onsaemiro.trustMode")
        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox,
            sessionConfiguration: suspendedConfiguration()
        )

        let refreshTask = Task { await model.refreshPack() }
        await waitForSuspendedRequest()
        model.forgetBase(deleteOutbox: false)
        XCTAssertTrue(
            SuspendedHTTPRequests.shared.resumeNext(status: 200, json: try encodedPackJSON())
        )
        await refreshTask.value

        XCTAssertNil(stores.pack.load())
        XCTAssertNil(model.pack)
        XCTAssertNil(model.packFetchedAt)
        XCTAssertNil(model.packError)
        XCTAssertFalse(model.needsReconnect)
        XCTAssertFalse(model.isPaired)
        XCTAssertFalse(model.isSyncingPack)
    }

    func testRefreshPackUnauthorizedAfterForgetDoesNotSetNeedsReconnect() async throws {
        let origin = "https://base.test:8765"
        SuspendedHTTPRequests.shared.reset()
        let secrets = FakeSecretsStore(PairingSecrets(token: "token", caPEM: nil))
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer {
            SuspendedHTTPRequests.shared.reset()
            stores.cleanUp()
        }

        defaults.set(origin, forKey: "onsaemiro.baseURL")
        defaults.set("system", forKey: "onsaemiro.trustMode")
        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox,
            sessionConfiguration: suspendedConfiguration()
        )

        let refreshTask = Task { await model.refreshPack() }
        await waitForSuspendedRequest()
        model.forgetBase(deleteOutbox: false)
        XCTAssertTrue(
            SuspendedHTTPRequests.shared.resumeNext(
                status: 401,
                json: #"{"error":"unauthorized"}"#
            )
        )
        await refreshTask.value

        XCTAssertFalse(model.needsReconnect)
        XCTAssertNil(model.packError)
        XCTAssertNil(model.pack)
        XCTAssertNil(stores.pack.load())
        XCTAssertFalse(model.isSyncingPack)
    }

    func testFlushOutboxUnauthorizedAfterForgetDoesNotSetNeedsReconnect() async throws {
        let origin = "https://base.test:8765"
        SuspendedHTTPRequests.shared.reset()
        let secrets = FakeSecretsStore(PairingSecrets(token: "token", caPEM: nil))
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer {
            SuspendedHTTPRequests.shared.reset()
            stores.cleanUp()
        }

        defaults.set(origin, forKey: "onsaemiro.baseURL")
        defaults.set("system", forKey: "onsaemiro.trustMode")
        try stores.outbox.addText("waiting capture", baseOrigin: origin)
        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox,
            sessionConfiguration: suspendedConfiguration()
        )
        XCTAssertEqual(model.outboxItems.count, 1)

        let flushTask = Task { await model.flushOutbox() }
        await waitForSuspendedRequest()
        model.forgetBase(deleteOutbox: false)
        XCTAssertTrue(
            SuspendedHTTPRequests.shared.resumeNext(
                status: 401,
                json: #"{"error":"unauthorized"}"#
            )
        )
        await flushTask.value

        XCTAssertFalse(model.needsReconnect)
        XCTAssertFalse(model.isPaired)
        XCTAssertEqual(model.outboxItems.map(\.baseOrigin), [origin])
        XCTAssertEqual(try stores.outbox.load().map(\.baseOrigin), [origin])
    }

    func testCaptureRequiresPairedBase() throws {
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer { stores.cleanUp() }

        let model = AppModel(
            secrets: FakeSecretsStore(),
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox
        )

        XCTAssertThrowsError(try model.addTextCapture("hello"))
        XCTAssertThrowsError(try model.addVoiceCapture(data: Data([1, 2, 3]), durationSeconds: 1))
        XCTAssertTrue(model.outboxItems.isEmpty)
        XCTAssertTrue(try stores.outbox.load().isEmpty)
    }

    private func stubConfiguration() -> URLSessionConfiguration {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubURLProtocol.self]
        return configuration
    }

    func testBaseClientIsCachedPerSessionAndInvalidatedOnForget() throws {
        let origin = "https://base.test:8765"
        let secrets = FakeSecretsStore(PairingSecrets(token: "token", caPEM: nil))
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer { stores.cleanUp() }
        defaults.set(origin, forKey: AppModel.baseURLKey)
        defaults.set(TrustMode.system.rawValue, forKey: AppModel.trustModeKey)

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox
        )
        XCTAssertFalse(model.hasCachedBaseClient)

        let first = try XCTUnwrap(model.baseClient)
        let second = try XCTUnwrap(model.baseClient)
        XCTAssertTrue(first === second)
        XCTAssertFalse(first.isInvalidated)

        model.forgetBase(deleteOutbox: false)
        XCTAssertTrue(first.isInvalidated)
        XCTAssertNil(model.baseClient)
        XCTAssertFalse(model.hasCachedBaseClient)
    }

    func testFlushOutboxDoesNotCreateClientWithoutPendingCapturesForOrigin() async throws {
        let origin = "https://base.test:8765"
        let secrets = FakeSecretsStore(PairingSecrets(token: "token", caPEM: nil))
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer {
            StubURLProtocol.handler = nil
            stores.cleanUp()
        }
        defaults.set(origin, forKey: AppModel.baseURLKey)
        defaults.set(TrustMode.system.rawValue, forKey: AppModel.trustModeKey)
        try stores.outbox.addText("for another base", baseOrigin: "https://other.test:8765")
        StubURLProtocol.handler = { _ in throw URLError(.badURL) }

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox,
            sessionConfiguration: stubConfiguration()
        )
        XCTAssertTrue(model.isPaired)
        XCTAssertEqual(model.outboxItems.count, 1)
        XCTAssertFalse(model.hasCachedBaseClient)

        await model.flushOutbox()

        XCTAssertFalse(model.hasCachedBaseClient)
        XCTAssertEqual(model.outboxItems.map(\.baseOrigin), ["https://other.test:8765"])
    }

    func testFailedPinnedRepairRestoresExistingSecrets() async throws {
        let origin = "https://192.168.1.20:8765"
        let existing = PairingSecrets(token: "old-token", caPEM: TestCertificates.otherCAPEM)
        let secrets = FakeSecretsStore(existing)
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer {
            StubURLProtocol.handler = nil
            stores.cleanUp()
        }
        defaults.set(origin, forKey: AppModel.baseURLKey)
        defaults.set(TrustMode.pinnedCA.rawValue, forKey: AppModel.trustModeKey)
        defaults.set("iPhone", forKey: AppModel.deviceNameKey)
        StubURLProtocol.handler = { request in
            try testJSONResponse(
                for: request,
                status: 400,
                json: #"{"error":"pairing code is invalid or expired"}"#
            )
        }

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox,
            sessionConfiguration: stubConfiguration(),
            caFetcher: { _ in TestCertificates.caPEM }
        )
        XCTAssertTrue(model.isPaired)
        let originalClient = try XCTUnwrap(model.baseClient)

        let paired = await model.pair(baseRaw: origin, codeRaw: "ABCD2345")

        XCTAssertFalse(paired)
        XCTAssertEqual(model.pairingError, "pairing code is invalid or expired")
        XCTAssertFalse(model.pairingBusy)
        XCTAssertEqual(secrets.stored, existing)
        XCTAssertTrue(model.isPaired)
        XCTAssertEqual(model.baseClient?.token, "old-token")
        XCTAssertTrue(model.baseClient === originalClient)
        XCTAssertFalse(originalClient.isInvalidated)
    }

    func testFailedNewPinnedPairingClearsPreClaimPin() async throws {
        let secrets = FakeSecretsStore()
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer {
            StubURLProtocol.handler = nil
            stores.cleanUp()
        }
        StubURLProtocol.handler = { request in
            try testJSONResponse(
                for: request,
                status: 400,
                json: #"{"error":"pairing code is invalid or expired"}"#
            )
        }

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox,
            sessionConfiguration: stubConfiguration(),
            caFetcher: { _ in TestCertificates.caPEM }
        )

        let paired = await model.pairFromLink("https://192.168.1.20:8765/app/#pair=ABCD-2345")

        XCTAssertFalse(paired)
        XCTAssertNotNil(model.pairingError)
        XCTAssertNil(secrets.stored)
        XCTAssertFalse(model.isPaired)
    }

    func testSuccessfulPairingRotatesCachedClientAndSecrets() async throws {
        let origin = "https://base.test:8765"
        let packJSON = try encodedPackJSON()
        let secrets = FakeSecretsStore(PairingSecrets(token: "old-token", caPEM: nil))
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer {
            StubURLProtocol.handler = nil
            stores.cleanUp()
        }
        defaults.set(origin, forKey: AppModel.baseURLKey)
        defaults.set(TrustMode.system.rawValue, forKey: AppModel.trustModeKey)
        defaults.set("Old iPhone", forKey: AppModel.deviceNameKey)
        StubURLProtocol.handler = { request in
            switch request.url?.path {
            case "/api/pair/claim":
                return try testJSONResponse(
                    for: request,
                    status: 200,
                    json: #"{"token":"new-token","device":{"id":"dev-2","name":"New iPhone","platform":"iOS","installed":true}}"#
                )
            case "/api/client/hello":
                return try testJSONResponse(
                    for: request,
                    status: 200,
                    json: #"{"ok":true,"device":{"id":"dev-2","name":"New iPhone","platform":"iOS","installed":true}}"#
                )
            case "/api/pack":
                return try testJSONResponse(for: request, status: 200, json: packJSON)
            default:
                return try testJSONResponse(
                    for: request,
                    status: 404,
                    json: #"{"error":"not found"}"#
                )
            }
        }

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox,
            sessionConfiguration: stubConfiguration()
        )
        let oldClient = try XCTUnwrap(model.baseClient)
        XCTAssertTrue(model.baseClient === oldClient)

        let paired = await model.pair(baseRaw: origin, codeRaw: "ABCD2345")

        XCTAssertTrue(paired)
        XCTAssertNil(model.pairingError)
        XCTAssertEqual(secrets.stored, PairingSecrets(token: "new-token", caPEM: nil))
        XCTAssertTrue(oldClient.isInvalidated)
        let newClient = try XCTUnwrap(model.baseClient)
        XCTAssertFalse(newClient === oldClient)
        XCTAssertFalse(newClient.isInvalidated)
        XCTAssertEqual(newClient.token, "new-token")
        XCTAssertTrue(model.baseClient === newClient)
        XCTAssertEqual(model.deviceName, "New iPhone")
        XCTAssertEqual(model.pack, TestFixtures.pack())
    }

    func testPairFromLinkReachesClaimForPastedLink() async throws {
        let secrets = FakeSecretsStore()
        let defaults = try makeDefaults()
        let stores = makeTempStores()
        defer {
            StubURLProtocol.handler = nil
            stores.cleanUp()
        }
        StubURLProtocol.handler = { request in
            if request.url?.path == "/api/pair/claim" {
                return try testJSONResponse(
                    for: request,
                    status: 400,
                    json: #"{"error":"pairing code is invalid or expired"}"#
                )
            }
            return try testJSONResponse(for: request, status: 404, json: #"{"error":"not found"}"#)
        }

        let model = AppModel(
            secrets: secrets,
            defaults: defaults,
            packStore: stores.pack,
            outboxStore: stores.outbox,
            sessionConfiguration: stubConfiguration()
        )

        let paired = await model.pairFromLink("https://base.test:8765/app/#pair=abcd-2345")

        XCTAssertFalse(paired)
        XCTAssertEqual(model.pairingError, "pairing code is invalid or expired")
        XCTAssertFalse(model.isPaired)
        XCTAssertNil(secrets.stored)
    }
}
