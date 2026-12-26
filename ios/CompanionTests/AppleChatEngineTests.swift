// SPDX-License-Identifier: Apache-2.0
import XCTest
import FoundationModels
@testable import Companion

final class AppleChatEngineTests: XCTestCase {
    func testAvailabilityMappingForEveryReason() {
        XCTAssertEqual(AppleChatEngine.mapAvailability(.available), .available)
        let notEligible = AppleChatEngine.mapAvailability(.unavailable(.deviceNotEligible))
        let intelligenceOff = AppleChatEngine.mapAvailability(.unavailable(.appleIntelligenceNotEnabled))
        let notReady = AppleChatEngine.mapAvailability(.unavailable(.modelNotReady))
        for case .unavailable(let a) in [notEligible] { XCTAssertTrue(a.contains("does not support")) }
        for case .unavailable(let b) in [intelligenceOff] { XCTAssertTrue(b.contains("Apple Intelligence")) }
        for case .unavailable(let c) in [notReady] { XCTAssertTrue(c.contains("still getting ready") || c.contains("not available")) }
        XCTAssertNotEqual(notEligible, intelligenceOff)
        XCTAssertFalse(ChatEngineAvailability.unavailable(reason: "x").isAvailable)
        XCTAssertTrue(ChatEngineAvailability.available.isAvailable)
    }

    func testEngineMetadataAndAvailabilityUsesDefaultModel() async {
        let engine = AppleChatEngine()
        XCTAssertEqual(engine.id, .apple)
        XCTAssertTrue(engine.usesPackPrompt)
        let availability = await engine.availability()
        XCTAssertEqual(availability, AppleChatEngine.mapAvailability(SystemLanguageModel.default.availability))
        XCTAssertEqual(ChatEngineID.apple.displayName, "This iPhone")
        XCTAssertEqual(ChatEngineID.base.displayName, "Base")
    }
}
