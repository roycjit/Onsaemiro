// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

private final class QuickChatRequestCounter: @unchecked Sendable {
    private let lock = NSLock()
    private var count = 0

    func increment() {
        lock.lock()
        count += 1
        lock.unlock()
    }

    var value: Int {
        lock.lock()
        defer { lock.unlock() }
        return count
    }
}

private final class QuickChatURLProtocol: URLProtocol {
    static let counter = QuickChatRequestCounter()

    override class func canInit(with request: URLRequest) -> Bool { true }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        Self.counter.increment()
        client?.urlProtocol(self, didFailWithError: URLError(.badURL))
    }

    override func stopLoading() {}
}

private final class QuickChatSecretsStore: SecretsStoring {
    var stored: PairingSecrets?

    init(_ stored: PairingSecrets? = nil) {
        self.stored = stored
    }

    func read() throws -> PairingSecrets? { stored }
    func write(_ secrets: PairingSecrets) throws { stored = secrets }
    func clear() throws { stored = nil }
}

@MainActor
final class QuickChatModelTests: XCTestCase {
    func testBaseUnavailableAndUnsendableWhenReconnectNeeded() async throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("quick-chat-tests-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }

        let suiteName = "QuickChatModelTests-\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suiteName))
        defer { defaults.removePersistentDomain(forName: suiteName) }

        let origin = "https://base.test:8765"
        defaults.set(origin, forKey: AppModel.baseURLKey)
        defaults.set(TrustMode.system.rawValue, forKey: AppModel.trustModeKey)
        defaults.set("iPhone", forKey: AppModel.deviceNameKey)

        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [QuickChatURLProtocol.self]
        let model = AppModel(
            secrets: QuickChatSecretsStore(PairingSecrets(token: "token", caPEM: nil)),
            defaults: defaults,
            packStore: PackStore(directory: root.appendingPathComponent("Pack", isDirectory: true)),
            outboxStore: OutboxStore(directory: root.appendingPathComponent("Outbox", isDirectory: true)),
            sessionConfiguration: configuration
        )
        XCTAssertTrue(model.isPaired)
        model.selectedEngineID = .base
        model.needsReconnect = true

        let chat = QuickChatModel()
        await chat.refreshAvailability(engineID: .base, app: model)
        XCTAssertEqual(chat.availability, .unavailable(reason: "Reconnect to your Base."))

        chat.question = "What is in my Pack?"
        await chat.ask(app: model, spaceID: nil)

        XCTAssertEqual(chat.turns.count, 1)
        XCTAssertEqual(chat.turns.first?.error, "Reconnect to your Base.")
        XCTAssertNil(chat.turns.first?.answer)
        XCTAssertEqual(chat.turns.first?.isPending, false)
        XCTAssertEqual(QuickChatURLProtocol.counter.value, 0)
    }
}
