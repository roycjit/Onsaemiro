// SPDX-License-Identifier: Apache-2.0
import Foundation
import Security

enum CAPin {
    static func certificate(fromPEM pem: String) -> SecCertificate? {
        let base64: String
        if let begin = pem.range(of: "-----BEGIN CERTIFICATE-----"),
           let end = pem.range(of: "-----END CERTIFICATE-----", range: begin.upperBound..<pem.endIndex) {
            base64 = pem[begin.upperBound..<end.lowerBound].filter { !$0.isWhitespace }
        } else {
            base64 = pem
                .replacingOccurrences(of: "-----BEGIN CERTIFICATE-----", with: "")
                .replacingOccurrences(of: "-----END CERTIFICATE-----", with: "")
                .filter { !$0.isWhitespace }
        }
        guard let der = Data(base64Encoded: base64), !der.isEmpty else { return nil }
        return SecCertificateCreateWithData(nil, der as CFData)
    }

    static func validate(presentedTrust trust: SecTrust, caPEM: String) -> Bool {
        guard let ca = certificate(fromPEM: caPEM) else { return false }
        SecTrustSetAnchorCertificates(trust, [ca] as CFArray)
        SecTrustSetAnchorCertificatesOnly(trust, true)
        SecTrustSetNetworkFetchAllowed(trust, false)
        return SecTrustEvaluateWithError(trust, nil)
    }
}

final class PinnedTrust: NSObject, URLSessionDelegate, @unchecked Sendable {
    enum Mode: Sendable {
        case pinned(caPEM: String)
        case system
        case bootstrap
    }

    let mode: Mode

    private let lock = NSLock()
    private var _bootstrapTrust: SecTrust?
    private var _rejectedCertificate = false

    init(mode: Mode) {
        self.mode = mode
        super.init()
    }

    var bootstrapTrust: SecTrust? {
        lock.lock()
        defer { lock.unlock() }
        return _bootstrapTrust
    }

    /// True after a pinned certificate failed validation on this session.
    var rejectedCertificate: Bool {
        lock.lock()
        defer { lock.unlock() }
        return _rejectedCertificate
    }

    func urlSession(
        _ session: URLSession,
        didReceive challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }

        let disposition = evaluate(serverTrust: trust)
        switch disposition {
        case .useCredential:
            completionHandler(.useCredential, URLCredential(trust: trust))
        default:
            completionHandler(disposition, nil)
        }
    }

    func evaluate(serverTrust trust: SecTrust) -> URLSession.AuthChallengeDisposition {
        switch mode {
        case .pinned(let caPEM):
            if CAPin.validate(presentedTrust: trust, caPEM: caPEM) {
                return .useCredential
            }
            lock.lock()
            _rejectedCertificate = true
            lock.unlock()
            return .cancelAuthenticationChallenge
        case .system:
            return .performDefaultHandling
        case .bootstrap:
            lock.lock()
            _bootstrapTrust = trust
            lock.unlock()
            return .useCredential
        }
    }
}
