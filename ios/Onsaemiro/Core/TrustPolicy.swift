// SPDX-License-Identifier: Apache-2.0
import Foundation

enum TrustMode: String, Codable, Equatable, Sendable {
    case pinnedCA = "pinnedCA"
    case system = "system"
}

enum TrustPolicy {
    static func mode(for endpoint: BaseEndpoint) -> TrustMode {
        mode(for: endpoint.host)
    }

    static func mode(for host: String) -> TrustMode {
        var normalized = host.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        while normalized.hasSuffix(".") {
            normalized.removeLast()
        }
        if normalized.hasPrefix("[") && normalized.hasSuffix("]") {
            normalized = String(normalized.dropFirst().dropLast())
        }
        guard !normalized.isEmpty else { return .system }

        if normalized == "localhost" {
            return .pinnedCA
        }

        if let octets = ipv4Octets(normalized) {
            let first = octets[0]
            let second = octets[1]
            let isPrivate = first == 127
                || first == 10
                || (first == 172 && (16...31).contains(second))
                || (first == 192 && second == 168)
            return isPrivate ? .pinnedCA : .system
        }

        if normalized.contains(":") {
            if normalized == "::1" {
                return .pinnedCA
            }
            let firstHextet = normalized.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
                .first
                .map(String.init) ?? ""
            if firstHextet.hasPrefix("fc") || firstHextet.hasPrefix("fd") {
                return .pinnedCA
            }
            for prefix in ["fe8", "fe9", "fea", "feb"] where firstHextet.hasPrefix(prefix) {
                return .pinnedCA
            }
            return .system
        }

        let pinnedSuffixes = [".local", ".lan", ".home", ".internal"]
        if !normalized.contains(".") || pinnedSuffixes.contains(where: { normalized.hasSuffix($0) }) {
            return .pinnedCA
        }
        return .system
    }

    private static func ipv4Octets(_ host: String) -> [Int]? {
        let parts = host.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return nil }
        var octets: [Int] = []
        for part in parts {
            guard !part.isEmpty,
                  part.allSatisfy({ $0.isASCII && $0.isNumber }),
                  let value = Int(part),
                  (0...255).contains(value) else {
                return nil
            }
            octets.append(value)
        }
        return octets
    }
}
