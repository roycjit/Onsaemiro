// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Onsaemiro

private enum FakeEngineError: Error, Equatable {
    case boom
}

private final class FakePromptEngine: ChatEngine, @unchecked Sendable {
    let id = ChatEngineID.apple
    let usesPackPrompt = true

    private let lock = NSLock()
    private var storedCalls = 0
    private var storedRequests: [ChatEngineRequest] = []
    private let reply: ChatEngineReply
    private let error: Error?

    init(
        reply: ChatEngineReply = ChatEngineReply(text: "", citedIDs: [], sources: []),
        error: Error? = nil
    ) {
        self.reply = reply
        self.error = error
    }

    var calls: Int {
        lock.lock()
        defer { lock.unlock() }
        return storedCalls
    }

    var lastRequest: ChatEngineRequest? {
        lock.lock()
        defer { lock.unlock() }
        return storedRequests.last
    }

    private func record(_ request: ChatEngineRequest) {
        lock.lock()
        storedCalls += 1
        storedRequests.append(request)
        lock.unlock()
    }

    func availability() async -> ChatEngineAvailability { .available }

    func answer(_ request: ChatEngineRequest) async throws -> ChatEngineReply {
        record(request)
        if let error { throw error }
        return reply
    }
}

private final class FakePlainEngine: ChatEngine, @unchecked Sendable {
    let id = ChatEngineID.base
    let usesPackPrompt = false

    private let lock = NSLock()
    private var storedCalls = 0
    private var storedRequests: [ChatEngineRequest] = []
    private let reply: ChatEngineReply
    private let error: Error?

    init(
        reply: ChatEngineReply = ChatEngineReply(text: "", citedIDs: [], sources: []),
        error: Error? = nil
    ) {
        self.reply = reply
        self.error = error
    }

    var calls: Int {
        lock.lock()
        defer { lock.unlock() }
        return storedCalls
    }

    var lastRequest: ChatEngineRequest? {
        lock.lock()
        defer { lock.unlock() }
        return storedRequests.last
    }

    private func record(_ request: ChatEngineRequest) {
        lock.lock()
        storedCalls += 1
        storedRequests.append(request)
        lock.unlock()
    }

    func availability() async -> ChatEngineAvailability { .available }

    func answer(_ request: ChatEngineRequest) async throws -> ChatEngineReply {
        record(request)
        if let error { throw error }
        return reply
    }
}

private final class RecordedBodies: @unchecked Sendable {
    private let lock = NSLock()
    private var storage: [Data] = []

    func append(_ data: Data) {
        lock.lock()
        storage.append(data)
        lock.unlock()
    }

    var all: [Data] {
        lock.lock()
        defer { lock.unlock() }
        return storage
    }
}

private func requestBody(_ request: URLRequest) -> Data? {
    if let httpBody = request.httpBody {
        return httpBody
    }
    guard let stream = request.httpBodyStream else {
        return nil
    }
    stream.open()
    defer { stream.close() }
    var data = Data()
    let bufferSize = 4096
    let buffer = UnsafeMutablePointer<UInt8>.allocate(capacity: bufferSize)
    defer { buffer.deallocate() }
    while stream.hasBytesAvailable {
        let read = stream.read(buffer, maxLength: bufferSize)
        if read <= 0 {
            break
        }
        data.append(buffer, count: read)
    }
    return data
}

private func baseResponse(
    for request: URLRequest,
    status: Int = 200,
    json: String = "{}"
) -> (HTTPURLResponse, Data) {
    let url = request.url ?? URL(string: "https://base.test:8765")!
    let response = HTTPURLResponse(
        url: url,
        statusCode: status,
        httpVersion: "HTTP/1.1",
        headerFields: ["Content-Type": "application/json"]
    )!
    return (response, Data(json.utf8))
}

private func briefOnlyPack() -> Pack {
    let brief = PackBrief(
        updated: "2026-12-19T10:00:00+00:00",
        counts: ["facts": 1],
        sections: PackBriefSections(
            decisions: [],
            facts: [
                PackBriefItem(
                    id: "m-brief-1",
                    text: "The dentist is 14 Jan",
                    created: "2026-12-01"
                ),
            ],
            preferences: [],
            ideas: [],
            todos: []
        )
    )
    let space = PackSpace(
        id: "health",
        name: "Health",
        kind: "Area",
        description: "",
        brief: brief,
        memories: [
            PackMemory(
                id: "m-a",
                type: "fact",
                space: "health",
                text: "Unrelated gardening note.",
                people: [],
                things: [],
                links: [],
                importance: 1,
                language: "en",
                created: "2026-12-01",
                source: nil
            ),
        ],
        todos: []
    )
    return Pack(
        version: 1,
        generatedAt: "2026-12-19T10:00:00+00:00",
        truncated: false,
        spaces: [space]
    )
}

final class QuickChatServiceTests: XCTestCase {
    private static let endpoint = BaseEndpoint(raw: "https://base.test:8765")!

    override func tearDown() {
        StubURLProtocol.handler = nil
        super.tearDown()
    }

    private func makeBaseClient(
        handler: @escaping (URLRequest) throws -> (HTTPURLResponse, Data)
    ) -> BaseClient {
        StubURLProtocol.handler = handler
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubURLProtocol.self]
        return BaseClient(
            endpoint: Self.endpoint,
            token: "tok",
            trustMode: .system,
            configuration: configuration
        )
    }

    func testPromptEnginePathValidatesCitationsAndBuildsSources() async throws {
        let engine = FakePromptEngine(reply: ChatEngineReply(
            text: "The plan is 23 January [m-work-1] and [m-nope]. [m-work-1]",
            citedIDs: [],
            sources: []
        ))
        let answer = try await QuickChatService.answer(
            question: "pricing",
            spaceID: nil,
            pack: TestFixtures.pack(),
            engine: engine,
            conversationID: "conv-1"
        )

        XCTAssertEqual(answer.citedIDs, ["m-work-1"])
        XCTAssertEqual(answer.sources.map(\.id), ["m-work-1"])
        let source = try XCTUnwrap(answer.sources.first)
        XCTAssertTrue(source.text.contains("beta launch"))
        XCTAssertEqual(source.spaceName, "Work")
        XCTAssertEqual(source.kind, "decision")
        XCTAssertFalse(source.fromBrief)
        XCTAssertEqual(answer.engineID, .apple)
        XCTAssertFalse(answer.refusedWithoutModel)
        XCTAssertFalse(answer.trimmed)

        let request = try XCTUnwrap(engine.lastRequest)
        XCTAssertEqual(engine.calls, 1)
        XCTAssertEqual(request.question, "pricing")
        XCTAssertNil(request.spaceID)
        XCTAssertEqual(request.conversationID, "conv-1")
        XCTAssertEqual(request.instructions, PromptBuilder.instructions)
        XCTAssertTrue(request.prompt.contains("[m-work-1]"))
        XCTAssertTrue(request.allowedCitationIDs.contains("m-work-1"))
    }

    func testBriefOnlyCitationShowsBriefSource() async throws {
        let engine = FakePromptEngine(reply: ChatEngineReply(
            text: "The dentist is 14 Jan [m-brief-1].",
            citedIDs: [],
            sources: []
        ))
        let answer = try await QuickChatService.answer(
            question: "dentist",
            spaceID: "health",
            pack: briefOnlyPack(),
            engine: engine,
            conversationID: "conv-1"
        )

        XCTAssertEqual(answer.citedIDs, ["m-brief-1"])
        let source = try XCTUnwrap(answer.sources.first)
        XCTAssertEqual(source.id, "m-brief-1")
        XCTAssertEqual(source.text, "The dentist is 14 Jan")
        XCTAssertEqual(source.spaceName, "Health")
        XCTAssertEqual(source.kind, "fact")
        XCTAssertTrue(source.fromBrief)
        XCTAssertEqual(answer.engineID, .apple)
        XCTAssertFalse(answer.refusedWithoutModel)
    }

    func testRefusalSkipsEngineCall() async throws {
        let engine = FakePromptEngine(error: FakeEngineError.boom)
        let answer = try await QuickChatService.answer(
            question: "capital of France",
            spaceID: nil,
            pack: TestFixtures.pack(),
            engine: engine,
            conversationID: "conv-1"
        )

        XCTAssertEqual(answer.answer, PromptBuilder.refusalNotFound)
        XCTAssertTrue(answer.refusedWithoutModel)
        XCTAssertTrue(answer.citedIDs.isEmpty)
        XCTAssertTrue(answer.sources.isEmpty)
        XCTAssertEqual(answer.engineID, .apple)
        XCTAssertFalse(answer.trimmed)
        XCTAssertEqual(engine.calls, 0)
    }

    func testOverlongQuestionIsRefusedWithoutCallingEngine() async throws {
        let engine = FakePromptEngine(error: FakeEngineError.boom)
        let answer = try await QuickChatService.answer(
            question: String(repeating: "a", count: 2000),
            spaceID: "health",
            pack: TestFixtures.pack(),
            engine: engine,
            conversationID: "conv-1",
            tokenBudget: 500
        )

        XCTAssertEqual(answer.answer, PromptBuilder.refusalTooLong)
        XCTAssertTrue(answer.refusedWithoutModel)
        XCTAssertTrue(answer.citedIDs.isEmpty)
        XCTAssertTrue(answer.sources.isEmpty)
        XCTAssertEqual(answer.engineID, .apple)
        XCTAssertEqual(engine.calls, 0)
    }

    func testPromptEnginePropagatesTrimmedFlag() async throws {
        let memories = (0..<4).map { index in
            PackMemory(
                id: "m-\(index)",
                type: "fact",
                space: "s",
                text: String(repeating: "long memory text ", count: 40),
                people: [],
                things: [],
                links: [],
                importance: 2,
                language: "en",
                created: "2026-12-01",
                source: nil
            )
        }
        let brief = PackBrief(
            updated: "x",
            counts: [:],
            sections: PackBriefSections(
                decisions: [],
                facts: memories.map {
                    PackBriefItem(
                        id: $0.id,
                        text: String(repeating: "brief text ", count: 40),
                        created: nil
                    )
                },
                preferences: [],
                ideas: [],
                todos: []
            )
        )
        let space = PackSpace(
            id: "s",
            name: "S",
            kind: "Area",
            description: "",
            brief: brief,
            memories: memories,
            todos: []
        )
        let pack = Pack(version: 1, generatedAt: "x", truncated: false, spaces: [space])
        let engine = FakePromptEngine(reply: ChatEngineReply(
            text: "Trimmed answer [m-0].",
            citedIDs: [],
            sources: []
        ))
        let answer = try await QuickChatService.answer(
            question: "long memory text",
            spaceID: "s",
            pack: pack,
            engine: engine,
            conversationID: "conv-1",
            tokenBudget: 900
        )

        XCTAssertFalse(answer.refusedWithoutModel)
        XCTAssertTrue(answer.trimmed)
        XCTAssertEqual(answer.citedIDs, ["m-0"])
        XCTAssertEqual(answer.sources.map(\.id), ["m-0"])
        XCTAssertFalse(try XCTUnwrap(answer.sources.first).fromBrief)
        XCTAssertEqual(engine.calls, 1)
    }

    func testPlainBaseEngineSkipsPackPromptAndUsesReplySources() async throws {
        let source = ChatSource(
            id: "x",
            text: "from base",
            spaceName: "",
            kind: "memory",
            fromBrief: false
        )
        let engine = FakePlainEngine(reply: ChatEngineReply(
            text: "Base answer",
            citedIDs: ["x"],
            sources: [source]
        ))
        let emptyPack = Pack(version: 1, generatedAt: "", truncated: false, spaces: [])
        let answer = try await QuickChatService.answer(
            question: "  What about health?  ",
            spaceID: "health",
            pack: emptyPack,
            engine: engine,
            conversationID: "conv-base"
        )

        XCTAssertEqual(answer.answer, "Base answer")
        XCTAssertEqual(answer.citedIDs, ["x"])
        XCTAssertEqual(answer.sources, [source])
        XCTAssertEqual(answer.engineID, .base)
        XCTAssertFalse(answer.refusedWithoutModel)
        XCTAssertFalse(answer.trimmed)
        let request = try XCTUnwrap(engine.lastRequest)
        XCTAssertEqual(engine.calls, 1)
        XCTAssertEqual(request.question, "What about health?")
        XCTAssertEqual(request.spaceID, "health")
        XCTAssertEqual(request.conversationID, "conv-base")
        XCTAssertEqual(request.prompt, "")
        XCTAssertEqual(request.instructions, "")
        XCTAssertTrue(request.allowedCitationIDs.isEmpty)
    }

    func testPlainEngineDeduplicatesCitedIDsPreservingOrder() async throws {
        let sources = [
            ChatSource(id: "x", text: "from base x", spaceName: "", kind: "memory", fromBrief: false),
            ChatSource(id: "y", text: "from base y", spaceName: "", kind: "memory", fromBrief: false),
        ]
        let engine = FakePlainEngine(reply: ChatEngineReply(
            text: "answer",
            citedIDs: ["x", "x", "y", "x"],
            sources: sources
        ))
        let answer = try await QuickChatService.answer(
            question: "question",
            spaceID: nil,
            pack: Pack(version: 1, generatedAt: "", truncated: false, spaces: []),
            engine: engine,
            conversationID: "conv-1"
        )

        XCTAssertEqual(answer.citedIDs, ["x", "y"])
        XCTAssertEqual(answer.sources, sources)
    }

    func testBlankQuestionCallsNoEngine() async throws {
        let promptEngine = FakePromptEngine(error: FakeEngineError.boom)
        let plainEngine = FakePlainEngine(error: FakeEngineError.boom)
        let engines: [ChatEngine] = [promptEngine, plainEngine]
        for engine in engines {
            let answer = try await QuickChatService.answer(
                question: "   ",
                spaceID: "health",
                pack: TestFixtures.pack(),
                engine: engine,
                conversationID: "conv-1"
            )
            XCTAssertEqual(answer.answer, PromptBuilder.refusalEmptyQuestion)
            XCTAssertTrue(answer.refusedWithoutModel)
            XCTAssertTrue(answer.citedIDs.isEmpty)
            XCTAssertTrue(answer.sources.isEmpty)
            XCTAssertEqual(answer.engineID, engine.id)
            XCTAssertFalse(answer.trimmed)
        }
        XCTAssertEqual(promptEngine.calls, 0)
        XCTAssertEqual(plainEngine.calls, 0)
    }

    func testEngineErrorPropagates() async {
        let promptEngine = FakePromptEngine(error: FakeEngineError.boom)
        do {
            _ = try await QuickChatService.answer(
                question: "pricing",
                spaceID: nil,
                pack: TestFixtures.pack(),
                engine: promptEngine,
                conversationID: "conv-1"
            )
            XCTFail("Expected engine error to propagate")
        } catch let error as FakeEngineError {
            XCTAssertEqual(error, .boom)
        } catch {
            XCTFail("Unexpected error: \(error)")
        }
        XCTAssertEqual(promptEngine.calls, 1)

        let plainEngine = FakePlainEngine(error: FakeEngineError.boom)
        do {
            _ = try await QuickChatService.answer(
                question: "anything",
                spaceID: nil,
                pack: Pack(version: 1, generatedAt: "", truncated: false, spaces: []),
                engine: plainEngine,
                conversationID: "conv-1"
            )
            XCTFail("Expected engine error to propagate")
        } catch let error as FakeEngineError {
            XCTAssertEqual(error, .boom)
        } catch {
            XCTFail("Unexpected error: \(error)")
        }
        XCTAssertEqual(plainEngine.calls, 1)
    }

    func testCitationsRegexOrderAndFiltering() {
        let text = "First [b], then [a] and [b] again, unknown [nope], dotted [a.b_c-1], bad [-bad] and [has space] and []."
        let allowed: Set<String> = ["a", "b", "a.b_c-1"]
        XCTAssertEqual(QuickChatService.citations(in: text, allowed: allowed), ["b", "a", "a.b_c-1"])
        XCTAssertTrue(QuickChatService.citations(in: "", allowed: allowed).isEmpty)
        XCTAssertTrue(QuickChatService.citations(in: "No cites [nope]", allowed: allowed).isEmpty)
    }

    func testBaseEngineAvailabilityStates() async {
        let availableClient = makeBaseClient(handler: { request in
            baseResponse(for: request, json: #"{"status":"ok"}"#)
        })
        let available = await BaseChatEngine(client: availableClient).availability()
        XCTAssertEqual(available, .available)

        let unauthorizedClient = makeBaseClient(handler: { request in
            baseResponse(for: request, status: 401, json: #"{"error":"unauthorized"}"#)
        })
        let unauthorized = await BaseChatEngine(client: unauthorizedClient).availability()
        XCTAssertEqual(unauthorized, .unavailable(reason: "Reconnect to your Base."))

        let errorClient = makeBaseClient(handler: { request in
            baseResponse(for: request, status: 500, json: #"{"error":"boom"}"#)
        })
        let failed = await BaseChatEngine(client: errorClient).availability()
        XCTAssertEqual(failed, .unavailable(reason: "Base is not reachable."))

        let transportClient = makeBaseClient(handler: { _ in
            throw URLError(.cannotConnectToHost)
        })
        let unreachable = await BaseChatEngine(client: transportClient).availability()
        XCTAssertEqual(unreachable, .unavailable(reason: "Base is not reachable."))
    }

    func testBaseEngineAnswerMapsAskResultAndSendsIDs() async throws {
        let bodies = RecordedBodies()
        let json = """
        {
          "ask_id": "ask-1",
          "answer": "The beta launch is 23 January [m-work-1].",
          "memory_ids": ["m-work-1"],
          "memories_used": [
            {"id": "m-work-1", "text": "The beta launch is planned for 23 January.", "created": "2026-12-01"}
          ],
          "truncated": false
        }
        """
        let client = makeBaseClient(handler: { request in
            bodies.append(requestBody(request) ?? Data())
            return baseResponse(for: request, json: json)
        })
        let engine = BaseChatEngine(client: client)
        XCTAssertEqual(engine.id, .base)
        XCTAssertFalse(engine.usesPackPrompt)

        let reply = try await engine.answer(ChatEngineRequest(
            question: "What is the plan?",
            spaceID: nil,
            conversationID: "conv-9",
            instructions: "",
            prompt: "",
            allowedCitationIDs: []
        ))
        XCTAssertEqual(reply.text, "The beta launch is 23 January [m-work-1].")
        XCTAssertEqual(reply.citedIDs, ["m-work-1"])
        XCTAssertEqual(reply.sources, [
            ChatSource(
                id: "m-work-1",
                text: "The beta launch is planned for 23 January.",
                spaceName: "",
                kind: "memory",
                fromBrief: false
            ),
        ])

        _ = try await engine.answer(ChatEngineRequest(
            question: "Health?",
            spaceID: "health",
            conversationID: "conv-9",
            instructions: "",
            prompt: "",
            allowedCitationIDs: []
        ))

        let captured = bodies.all
        XCTAssertEqual(captured.count, 2)
        let first = String(decoding: captured[0], as: UTF8.self)
        XCTAssertTrue(first.contains("name=\"space_id\"\r\n\r\nall"))
        XCTAssertTrue(first.contains("name=\"conversation_id\"\r\n\r\nconv-9"))
        XCTAssertTrue(first.contains("name=\"question\"\r\n\r\nWhat is the plan?"))
        let second = String(decoding: captured[1], as: UTF8.self)
        XCTAssertTrue(second.contains("name=\"space_id\"\r\n\r\nhealth"))
    }
}
