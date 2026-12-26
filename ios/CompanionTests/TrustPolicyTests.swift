// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Companion

final class TrustPolicyTests: XCTestCase {
    func testPinnedHosts() {
        for host in ["localhost", "127.0.0.1", "127.5.5.5", "10.0.0.1", "172.16.5.4", "172.31.0.1", "192.168.1.20",
                     "Base.LOCAL.", "base.lan", "base.home", "base.internal", "companion", "::1", "fd00::1"] {
            XCTAssertEqual(TrustPolicy.mode(for: host), .pinnedCA, host)
        }
    }

    func testSystemHosts() {
        for host in ["companion-base.tail123.ts.net", "example.com", "172.15.0.1", "172.32.0.1", "192.169.1.1",
                     "100.64.0.1", "8.8.8.8"] {
            XCTAssertEqual(TrustPolicy.mode(for: host), .system, host)
        }
    }

    func testLinkLocalAndOtherIPv6Hosts() {
        for host in ["fe80::1", "febf::abcd", "[fd00::1]", "LOCALHOST"] {
            XCTAssertEqual(TrustPolicy.mode(for: host), .pinnedCA, host)
        }
        for host in ["2001:db8::1", "fe00::1"] {
            XCTAssertEqual(TrustPolicy.mode(for: host), .system, host)
        }
    }

    func testEndpointUsesItsHost() throws {
        let pinned = try XCTUnwrap(BaseEndpoint(raw: "https://192.168.1.20:8765/app/"))
        let system = try XCTUnwrap(BaseEndpoint(raw: "https://base.tail123.ts.net:443"))
        XCTAssertEqual(TrustPolicy.mode(for: pinned), .pinnedCA)
        XCTAssertEqual(TrustPolicy.mode(for: system), .system)
    }
}
