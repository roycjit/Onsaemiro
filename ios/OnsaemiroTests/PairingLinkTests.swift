// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

final class PairingLinkTests: XCTestCase {
    func testEndpointNormalizesHttpsHostAndDropsPathAndDefaultPort() {
        XCTAssertEqual(BaseEndpoint(raw: "https://Base.Test:443/app/#pair=ABCD2345")?.origin, "https://base.test")
        XCTAssertEqual(BaseEndpoint(raw: "https://127.0.0.1:8765")?.origin, "https://127.0.0.1:8765")
        XCTAssertNil(BaseEndpoint(raw: "http://127.0.0.1:8765"))
        XCTAssertNil(BaseEndpoint(raw: "127.0.0.1:8765"))
        XCTAssertNil(BaseEndpoint(raw: "https://"))
    }

    func testEndpointKeepsNonDefaultPortAndExposesNormalizedHost() {
        let endpoint = BaseEndpoint(raw: "https://192.168.1.20:8765/pair?x=1#frag")
        XCTAssertEqual(endpoint?.url.absoluteString, "https://192.168.1.20:8765")
        XCTAssertEqual(endpoint?.origin, "https://192.168.1.20:8765")
        XCTAssertEqual(endpoint?.host, "192.168.1.20")
        XCTAssertNotNil(endpoint)
        XCTAssertEqual(endpoint, BaseEndpoint(raw: "https://192.168.1.20:8765/"))
    }

    func testParsePairingLink() {
        let p = PairingLink.parse("https://192.168.1.20:8765/app/#pair=abcd-2345")
        XCTAssertEqual(p?.base.origin, "https://192.168.1.20:8765")
        XCTAssertEqual(p?.code, "ABCD2345")
        XCTAssertNil(PairingLink.parse("https://192.168.1.20:8765/app/"))
        XCTAssertNil(PairingLink.parse("http://192.168.1.20:8765/app/#pair=ABCD2345"))
        XCTAssertEqual(PairingLink.parse("https://host/app/#foo=1&pair=ABCD2345")?.code, "ABCD2345")
        XCTAssertNil(PairingLink.parse("not a link"))
    }

    func testNormalizeCode() {
        XCTAssertEqual(PairingLink.normalizeCode(" abcd-2345 "), "ABCD2345")
        XCTAssertNil(PairingLink.normalizeCode("ABCD234"))
        XCTAssertNil(PairingLink.normalizeCode("ABCD23456"))
        XCTAssertNil(PairingLink.normalizeCode(""))
    }
}
