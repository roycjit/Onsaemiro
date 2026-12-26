// SPDX-License-Identifier: Apache-2.0
import Foundation

struct BaseEndpoint: Equatable, Hashable, Sendable {
    let url: URL

    var host: String {
        let raw = url.host() ?? ""
        if raw.hasPrefix("[") && raw.hasSuffix("]") {
            return String(raw.dropFirst().dropLast()).lowercased()
        }
        return raw.lowercased()
    }

    var origin: String {
        let value = url.absoluteString
        return value.hasSuffix("/") ? String(value.dropLast()) : value
    }

    init?(raw: String) {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard var components = URLComponents(string: trimmed),
              components.scheme?.lowercased() == "https",
              let host = components.host,
              !host.isEmpty else {
            return nil
        }
        components.scheme = "https"
        components.host = host.lowercased()
        components.user = nil
        components.password = nil
        if components.port == 443 {
            components.port = nil
        }
        components.path = ""
        components.query = nil
        components.fragment = nil
        guard let url = components.url else { return nil }
        self.url = url
    }
}

struct PairingDetails: Equatable, Sendable {
    let base: BaseEndpoint
    let code: String
}

enum PairingLink {
    static func normalizeCode(_ raw: String) -> String? {
        let code = raw.uppercased().filter { $0.isASCII && ($0.isLetter || $0.isNumber) }
        return code.count == 8 ? code : nil
    }

    static func parse(_ raw: String) -> PairingDetails? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let components = URLComponents(string: trimmed),
              let fragment = components.fragment,
              let base = BaseEndpoint(raw: trimmed) else {
            return nil
        }
        for item in fragment.split(separator: "&") {
            let pair = item.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false)
            guard pair.count == 2, pair[0] == "pair" else { continue }
            guard let code = normalizeCode(String(pair[1])) else { return nil }
            return PairingDetails(base: base, code: code)
        }
        return nil
    }
}
