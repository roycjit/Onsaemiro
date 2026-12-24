import XCTest
@testable import Companion

final class AppConfigTests: XCTestCase {
    func testAppBundleIdentifier() {
        XCTAssertEqual(Bundle.main.bundleIdentifier, "com.companion.ios")
    }
}
