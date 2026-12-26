// SPDX-License-Identifier: Apache-2.0
import XCTest
import Security
@testable import Companion

private final class StubProtectionSpace: URLProtectionSpace, @unchecked Sendable {
    private let overriddenTrust: SecTrust

    init(trust: SecTrust) {
        self.overriddenTrust = trust
        super.init(
            host: "base.test",
            port: 443,
            protocol: "https",
            realm: nil,
            authenticationMethod: NSURLAuthenticationMethodServerTrust
        )
    }

    required init?(coder: NSCoder) {
        nil
    }

    override var serverTrust: SecTrust? {
        overriddenTrust
    }
}

private final class TestChallengeSender: NSObject, URLAuthenticationChallengeSender, @unchecked Sendable {
    func use(_ credential: URLCredential, for challenge: URLAuthenticationChallenge) {}
    func continueWithoutCredential(for challenge: URLAuthenticationChallenge) {}
    func cancel(_ challenge: URLAuthenticationChallenge) {}
}

private final class ChallengeResultBox: @unchecked Sendable {
    private let lock = NSLock()
    private var _disposition: URLSession.AuthChallengeDisposition?
    private var _credential: URLCredential?

    func record(_ disposition: URLSession.AuthChallengeDisposition, _ credential: URLCredential?) {
        lock.lock()
        _disposition = disposition
        _credential = credential
        lock.unlock()
    }

    var disposition: URLSession.AuthChallengeDisposition? {
        lock.lock()
        defer { lock.unlock() }
        return _disposition
    }

    var credential: URLCredential? {
        lock.lock()
        defer { lock.unlock() }
        return _credential
    }
}

final class PinnedTrustTests: XCTestCase {
    private struct TrustBox: @unchecked Sendable {
        let trust: SecTrust
    }

    func testFetchedCAValidatesMatchingServerChain() async throws {
        let trust = try Self.trust(forHost: "base.test", leafPEM: TestCertificates.leafPEM)
        let valid = await Self.validate(trust, caPEM: TestCertificates.caPEM)
        XCTAssertTrue(valid)
        let ipTrust = try Self.trust(forHost: "127.0.0.1", leafPEM: TestCertificates.leafPEM)
        let validIP = await Self.validate(ipTrust, caPEM: TestCertificates.caPEM)
        XCTAssertTrue(validIP)
    }

    func testWrongOrGarbageCAFails() async throws {
        let trust = try Self.trust(forHost: "base.test", leafPEM: TestCertificates.leafPEM)
        let wrongCA = await Self.validate(trust, caPEM: TestCertificates.otherCAPEM)
        XCTAssertFalse(wrongCA)
        let garbageCA = await Self.validate(trust, caPEM: "not a cert")
        XCTAssertFalse(garbageCA)
        XCTAssertNil(CAPin.certificate(fromPEM: "not a cert"))
    }

    func testMismatchedHostFailsCertificateValidation() async throws {
        let trust = try Self.trust(forHost: "other.test", leafPEM: TestCertificates.leafPEM)
        let valid = await Self.validate(trust, caPEM: TestCertificates.caPEM)
        XCTAssertFalse(valid)
    }

    private static func validate(_ trust: SecTrust, caPEM: String) async -> Bool {
        let box = TrustBox(trust: trust)
        return await Task.detached {
            CAPin.validate(presentedTrust: box.trust, caPEM: caPEM)
        }.value
    }

    func testBootstrapTrustStartsNil() {
        let trust = PinnedTrust(mode: .bootstrap)
        XCTAssertNil(trust.bootstrapTrust)
    }

    func testPinnedDelegateRejectsMismatchedCertificateAndFlagsCancelledMapping() async throws {
        let serverTrust = try Self.trust(forHost: "base.test", leafPEM: TestCertificates.leafPEM)
        let pinned = PinnedTrust(mode: .pinned(caPEM: TestCertificates.otherCAPEM))
        let challenge = URLAuthenticationChallenge(
            protectionSpace: StubProtectionSpace(trust: serverTrust),
            proposedCredential: nil,
            previousFailureCount: 0,
            failureResponse: nil,
            error: nil,
            sender: TestChallengeSender()
        )
        let result = ChallengeResultBox()

        await Task.detached {
            pinned.urlSession(URLSession.shared, didReceive: challenge) { disposition, credential in
                result.record(disposition, credential)
            }
        }.value

        XCTAssertEqual(result.disposition, .cancelAuthenticationChallenge)
        XCTAssertNil(result.credential)
        XCTAssertTrue(pinned.rejectedCertificate)
        XCTAssertEqual(
            BaseClientError.mapTransport(
                URLError(.cancelled),
                rejectedCertificate: pinned.rejectedCertificate
            ),
            .certificateChanged
        )

        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubURLProtocol.self]
        StubURLProtocol.handler = { _ in throw URLError(.cancelled) }
        defer { StubURLProtocol.handler = nil }

        let endpoint = try XCTUnwrap(BaseEndpoint(raw: "https://base.test:8765"))
        let flaggedClient = BaseClient(
            endpoint: endpoint,
            token: "tok",
            trustMode: .pinnedCA,
            caPEM: TestCertificates.caPEM,
            configuration: configuration
        )
        // A mismatched host fails CAPin.validate even against the correct CA.
        let mismatchedHostTrust = try Self.trust(forHost: "other.test", leafPEM: TestCertificates.leafPEM)
        let mismatchedHostBox = TrustBox(trust: mismatchedHostTrust)
        let evaluatedDisposition = await Task.detached {
            flaggedClient.trust.evaluate(serverTrust: mismatchedHostBox.trust)
        }.value
        XCTAssertEqual(evaluatedDisposition, .cancelAuthenticationChallenge)
        XCTAssertTrue(flaggedClient.trust.rejectedCertificate)
        do {
            _ = try await flaggedClient.fetchPack()
            XCTFail("Expected certificateChanged")
        } catch let error as BaseClientError {
            XCTAssertEqual(error, .certificateChanged)
        }

        let unflaggedClient = BaseClient(
            endpoint: endpoint,
            token: "tok",
            trustMode: .pinnedCA,
            caPEM: TestCertificates.caPEM,
            configuration: configuration
        )
        XCTAssertFalse(unflaggedClient.trust.rejectedCertificate)
        do {
            _ = try await unflaggedClient.fetchPack()
            XCTFail("Expected transport error")
        } catch let error as BaseClientError {
            guard case .transport(let message) = error else {
                XCTFail("Expected transport error, got \(error)")
                return
            }
            XCTAssertFalse(message.isEmpty)
        }
    }

    func testPinnedDelegateAcceptsMatchingCertificateWithoutFlag() async throws {
        let serverTrust = try Self.trust(forHost: "base.test", leafPEM: TestCertificates.leafPEM)
        let trustBox = TrustBox(trust: serverTrust)
        let pinned = PinnedTrust(mode: .pinned(caPEM: TestCertificates.caPEM))
        let disposition = await Task.detached {
            pinned.evaluate(serverTrust: trustBox.trust)
        }.value
        XCTAssertEqual(disposition, .useCredential)
        XCTAssertFalse(pinned.rejectedCertificate)
    }

    private static let verifyDate: Date = {
        var components = DateComponents()
        components.calendar = Calendar(identifier: .gregorian)
        components.timeZone = TimeZone(secondsFromGMT: 0)
        components.year = 2026
        components.month = 6
        components.day = 15
        return components.date!
    }()

    private static func trust(forHost host: String, leafPEM: String) throws -> SecTrust {
        let certificate = try XCTUnwrap(CAPin.certificate(fromPEM: leafPEM))
        let policy = SecPolicyCreateSSL(true, host as CFString)
        var trust: SecTrust?
        let status = SecTrustCreateWithCertificates([certificate] as CFArray, policy, &trust)
        XCTAssertEqual(status, errSecSuccess)
        let createdTrust = try XCTUnwrap(trust)
        XCTAssertEqual(SecTrustSetVerifyDate(createdTrust, verifyDate as CFDate), errSecSuccess)
        return createdTrust
    }
}
