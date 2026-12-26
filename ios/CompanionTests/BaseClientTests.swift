// SPDX-License-Identifier: Apache-2.0
import XCTest
@testable import Companion

final class StubURLProtocol: URLProtocol {
    nonisolated(unsafe) static var handler: ((URLRequest) throws -> (HTTPURLResponse, Data))?

    override class func canInit(with request: URLRequest) -> Bool { true }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        guard let handler = Self.handler else {
            client?.urlProtocol(self, didFailWithError: URLError(.unknown))
            return
        }
        do {
            let (response, data) = try handler(request)
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        } catch {
            client?.urlProtocol(self, didFailWithError: error)
        }
    }

    override func stopLoading() {}
}

private struct RecordedRequest {
    let request: URLRequest
    let body: Data?
}

private final class RequestRecorder: @unchecked Sendable {
    private let lock = NSLock()
    private var storage: [RecordedRequest] = []

    func record(_ request: URLRequest) {
        let recorded = RecordedRequest(request: request, body: request.bodyData)
        lock.lock()
        storage.append(recorded)
        lock.unlock()
    }

    var requests: [RecordedRequest] {
        lock.lock()
        defer { lock.unlock() }
        return storage
    }
}

private extension URLRequest {
    var bodyData: Data? {
        if let httpBody {
            return httpBody
        }
        guard let stream = httpBodyStream else {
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
}

private func httpResponse(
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

final class BaseClientTests: XCTestCase {
    private static let endpoint = BaseEndpoint(raw: "https://base.test:8765")!

    override func tearDown() {
        StubURLProtocol.handler = nil
        super.tearDown()
    }

    private func makeClient(
        token: String? = "tok",
        handler: @escaping (URLRequest) throws -> (HTTPURLResponse, Data)
    ) -> BaseClient {
        StubURLProtocol.handler = handler
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubURLProtocol.self]
        return BaseClient(
            endpoint: Self.endpoint,
            token: token,
            trustMode: .system,
            configuration: configuration
        )
    }

    func testFetchPackSendsTokenAndDecodesPack() async throws {
        let recorder = RequestRecorder()
        let client = makeClient(handler: { request in
            recorder.record(request)
            return httpResponse(for: request, json: """
            {
              "version": 1,
              "generated_at": "2026-12-19T10:00:00+00:00",
              "truncated": false,
              "spaces": [
                {
                  "id": "work",
                  "name": "Work",
                  "kind": "Project",
                  "description": "Work space",
                  "brief": {
                    "updated": "2026-12-19T10:00:00+00:00",
                    "counts": {},
                    "sections": {}
                  },
                  "memories": [],
                  "todos": []
                }
              ]
            }
            """)
        })

        let pack = try await client.fetchPack()
        XCTAssertEqual(pack.spaces[0].name, "Work")

        let recorded = try XCTUnwrap(recorder.requests.first)
        XCTAssertEqual(recorded.request.httpMethod, "GET")
        XCTAssertEqual(recorded.request.url?.path, "/api/pack")
        XCTAssertEqual(recorded.request.value(forHTTPHeaderField: "X-Companion-Token"), "tok")
    }

    func testUnauthorizedAndServerErrorMapping() async throws {
        let unauthorizedClient = makeClient(handler: { request in
            httpResponse(for: request, status: 401, json: #"{"error":"missing or wrong token"}"#)
        })
        do {
            _ = try await unauthorizedClient.fetchPack()
            XCTFail("Expected unauthorized error")
        } catch let error as BaseClientError {
            XCTAssertEqual(error, .unauthorized)
        }

        let rejectedClient = makeClient(handler: { request in
            httpResponse(for: request, status: 422, json: #"{"error":"bad capture"}"#)
        })
        do {
            try await rejectedClient.uploadCapture(
                id: "cap-1",
                kind: "text",
                capturedAt: "2026-12-19T10:00:00+00:00",
                text: "hello",
                audioData: nil,
                audioFilename: nil
            )
            XCTFail("Expected http error")
        } catch let error as BaseClientError {
            XCTAssertEqual(error, .http(status: 422, message: "bad capture"))
        }
    }

    func testClaimPostsJsonAndMapsPairingErrors() async throws {
        let recorder = RequestRecorder()
        let client = makeClient(handler: { request in
            recorder.record(request)
            return httpResponse(for: request, json: """
            {
              "token": "cpd_tok",
              "device": {
                "id": "dev-1",
                "name": "iPhone",
                "platform": "iOS",
                "installed": true,
                "created": "2026-12-19T10:00:00+00:00"
              }
            }
            """)
        })

        let result = try await client.claim(code: "ABCD2345")
        XCTAssertEqual(result.token, "cpd_tok")
        XCTAssertEqual(
            result.device,
            DeviceInfo(id: "dev-1", name: "iPhone", platform: "iOS", installed: true)
        )

        let recorded = try XCTUnwrap(recorder.requests.first)
        XCTAssertEqual(recorded.request.httpMethod, "POST")
        XCTAssertEqual(recorded.request.url?.path, "/api/pair/claim")
        XCTAssertNil(recorded.request.value(forHTTPHeaderField: "X-Companion-Token"))
        XCTAssertEqual(recorded.request.value(forHTTPHeaderField: "Content-Type"), "application/json")
        let body = try XCTUnwrap(recorded.body)
        let json = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? [String: Any])
        XCTAssertEqual(json["code"] as? String, "ABCD2345")
        XCTAssertEqual(json["name"] as? String, "iPhone")
        XCTAssertEqual(json["platform"] as? String, "iOS")
        XCTAssertEqual(json["standalone"] as? Bool, true)

        let invalidClient = makeClient(handler: { request in
            httpResponse(
                for: request,
                status: 400,
                json: #"{"error":"pairing code is invalid or expired"}"#
            )
        })
        do {
            _ = try await invalidClient.claim(code: "ABCD2345")
            XCTFail("Expected pairing error")
        } catch let error as BaseClientError {
            XCTAssertEqual(error, .pairing("pairing code is invalid or expired"))
        }

        let rateLimitedClient = makeClient(handler: { request in
            httpResponse(
                for: request,
                status: 429,
                json: #"{"error":"too many attempts; show a new code on the Mac"}"#
            )
        })
        do {
            _ = try await rateLimitedClient.claim(code: "ABCD2345")
            XCTFail("Expected pairing error")
        } catch let error as BaseClientError {
            XCTAssertEqual(error, .pairing("too many attempts; show a new code on the Mac"))
        }
    }

    func testHelloAndPreloadPostJson() async throws {
        let recorder = RequestRecorder()
        let client = makeClient(handler: { request in
            recorder.record(request)
            if request.url?.path == "/api/client/hello" {
                return httpResponse(
                    for: request,
                    json: #"{"ok":true,"device":{"id":"dev-9","name":"iPhone","platform":"iOS","installed":true}}"#
                )
            }
            if request.url?.path == "/api/ask/preload" {
                return httpResponse(for: request, json: #"{"ok":true}"#)
            }
            return httpResponse(for: request, status: 404, json: #"{"error":"not found"}"#)
        })

        let device = try await client.hello()
        XCTAssertEqual(device?.id, "dev-9")
        try await client.preload(spaceID: "all", conversationID: "c-1")

        let requests = recorder.requests
        XCTAssertEqual(requests.count, 2)

        let hello = requests[0]
        XCTAssertEqual(hello.request.httpMethod, "POST")
        XCTAssertEqual(hello.request.url?.path, "/api/client/hello")
        XCTAssertEqual(hello.request.value(forHTTPHeaderField: "X-Companion-Token"), "tok")
        let helloJSON = try XCTUnwrap(
            JSONSerialization.jsonObject(with: try XCTUnwrap(hello.body)) as? [String: Any]
        )
        XCTAssertEqual(helloJSON["standalone"] as? Bool, true)
        XCTAssertEqual(helloJSON["platform"] as? String, "iOS")

        let preload = requests[1]
        XCTAssertEqual(preload.request.httpMethod, "POST")
        XCTAssertEqual(preload.request.url?.path, "/api/ask/preload")
        XCTAssertEqual(preload.request.value(forHTTPHeaderField: "X-Companion-Token"), "tok")
        let preloadJSON = try XCTUnwrap(
            JSONSerialization.jsonObject(with: try XCTUnwrap(preload.body)) as? [String: Any]
        )
        XCTAssertEqual(preloadJSON["space_id"] as? String, "all")
        XCTAssertEqual(preloadJSON["conversation_id"] as? String, "c-1")
    }

    func testAskMultipartNeverSendsUseCloud() async throws {
        let recorder = RequestRecorder()
        let client = makeClient(handler: { request in
            recorder.record(request)
            return httpResponse(for: request, json: """
            {
              "ask_id": "a1",
              "answer": "Sleep early [m-1].",
              "language": "en",
              "memory_ids": ["m-1"],
              "memories_used": [
                {"id": "m-1", "text": "Sleep early", "created": "2026-12-01"}
              ],
              "truncated": false
            }
            """)
        })

        let result = try await client.ask(
            spaceID: "all",
            conversationID: "conv-1",
            question: "When should I sleep?"
        )
        XCTAssertEqual(result.askID, "a1")
        XCTAssertEqual(result.answer, "Sleep early [m-1].")
        XCTAssertEqual(result.memoryIDs, ["m-1"])
        XCTAssertEqual(result.memoriesUsed.first?.text, "Sleep early")
        XCTAssertFalse(result.truncated)

        let recorded = try XCTUnwrap(recorder.requests.first)
        XCTAssertEqual(recorded.request.httpMethod, "POST")
        XCTAssertEqual(recorded.request.url?.path, "/api/ask")
        XCTAssertEqual(recorded.request.value(forHTTPHeaderField: "X-Companion-Token"), "tok")
        let contentType = try XCTUnwrap(recorded.request.value(forHTTPHeaderField: "Content-Type"))
        XCTAssertTrue(contentType.hasPrefix("multipart/form-data; boundary="))
        let bodyText = String(decoding: try XCTUnwrap(recorded.body), as: UTF8.self)
        XCTAssertTrue(bodyText.contains("name=\"space_id\"\r\n\r\nall\r\n"))
        XCTAssertTrue(bodyText.contains("name=\"conversation_id\"\r\n\r\nconv-1\r\n"))
        XCTAssertTrue(bodyText.contains("name=\"channel\"\r\n\r\nphone\r\n"))
        XCTAssertTrue(bodyText.contains("name=\"mode\"\r\n\r\ntyped\r\n"))
        XCTAssertTrue(bodyText.contains("name=\"question\"\r\n\r\nWhen should I sleep?\r\n"))
        XCTAssertFalse(bodyText.contains("use_cloud"))

        StubURLProtocol.handler = { request in
            recorder.record(request)
            return httpResponse(
                for: request,
                json: #"{"ask_id":"a2","answer":"No.","memory_ids":[],"memories_used":[]}"#
            )
        }
        let second = try await client.ask(
            spaceID: "all",
            conversationID: "conv-1",
            question: "Anything else?"
        )
        XCTAssertFalse(second.truncated)
    }

    func testMultipartBodyAndCaptureUpload() async throws {
        let boundary = "TestBoundary"
        let fileBytes = Data([0x00, 0x01, 0xFF, 0x42])
        let multipart = BaseClient.multipartBody(
            boundary: boundary,
            fields: [
                (name: "capture_id", value: "cap-1"),
                (name: "kind", value: "voice"),
            ],
            file: (name: "audio", filename: "capture.m4a", mimeType: "audio/mp4", data: fileBytes)
        )
        let multipartText = String(decoding: multipart, as: UTF8.self)
        XCTAssertTrue(multipartText.hasPrefix("--TestBoundary\r\n"))
        XCTAssertTrue(multipartText.hasSuffix("--TestBoundary--\r\n"))
        XCTAssertTrue(multipartText.contains("Content-Disposition: form-data; name=\"capture_id\"\r\n\r\ncap-1\r\n"))
        XCTAssertTrue(multipartText.contains("Content-Disposition: form-data; name=\"kind\"\r\n\r\nvoice\r\n"))
        XCTAssertTrue(
            multipartText.contains(
                "Content-Disposition: form-data; name=\"audio\"; filename=\"capture.m4a\"\r\nContent-Type: audio/mp4\r\n\r\n"
            )
        )
        XCTAssertNotNil(multipart.range(of: fileBytes))

        let recorder = RequestRecorder()
        let client = makeClient(handler: { request in
            recorder.record(request)
            return httpResponse(for: request, json: #"{"ok":true}"#)
        })

        try await client.uploadCapture(
            id: "cap-voice-1",
            kind: "voice",
            capturedAt: "2026-12-19T10:00:00+00:00",
            text: nil,
            audioData: Data("AUDIO-BYTES".utf8),
            audioFilename: nil
        )
        try await client.uploadCapture(
            id: "cap-text-1",
            kind: "text",
            capturedAt: "2026-12-19T10:01:00+00:00",
            text: "Remember the milk",
            audioData: nil,
            audioFilename: nil
        )

        let requests = recorder.requests
        XCTAssertEqual(requests.count, 2)

        let voice = requests[0]
        XCTAssertEqual(voice.request.httpMethod, "POST")
        XCTAssertEqual(voice.request.url?.path, "/api/captures")
        XCTAssertEqual(voice.request.value(forHTTPHeaderField: "X-Companion-Token"), "tok")
        let voiceType = try XCTUnwrap(voice.request.value(forHTTPHeaderField: "Content-Type"))
        XCTAssertTrue(voiceType.hasPrefix("multipart/form-data; boundary="))
        let voiceText = String(decoding: try XCTUnwrap(voice.body), as: UTF8.self)
        XCTAssertTrue(voiceText.contains("name=\"capture_id\"\r\n\r\ncap-voice-1\r\n"))
        XCTAssertTrue(voiceText.contains("name=\"kind\"\r\n\r\nvoice\r\n"))
        XCTAssertTrue(voiceText.contains("name=\"captured_at\"\r\n\r\n2026-12-19T10:00:00+00:00\r\n"))
        XCTAssertTrue(
            voiceText.contains(
                "Content-Disposition: form-data; name=\"audio\"; filename=\"capture.m4a\"\r\nContent-Type: audio/mp4\r\n\r\nAUDIO-BYTES\r\n"
            )
        )
        XCTAssertFalse(voiceText.contains("name=\"text\""))

        let textRecord = requests[1]
        XCTAssertEqual(textRecord.request.url?.path, "/api/captures")
        XCTAssertEqual(textRecord.request.value(forHTTPHeaderField: "X-Companion-Token"), "tok")
        let textBody = String(decoding: try XCTUnwrap(textRecord.body), as: UTF8.self)
        XCTAssertTrue(textBody.contains("name=\"text\"\r\n\r\nRemember the milk\r\n"))
        XCTAssertFalse(textBody.contains("name=\"audio\""))
        XCTAssertFalse(textBody.contains("filename="))
    }

    func testTransportErrorsMapToCertificateChangedOrTransport() async throws {
        let certificateCodes: [URLError.Code] = [
            .serverCertificateHasBadDate,
            .serverCertificateUntrusted,
            .serverCertificateHasUnknownRoot,
            .serverCertificateNotYetValid,
            .clientCertificateRejected,
            .clientCertificateRequired,
        ]
        for code in certificateCodes {
            XCTAssertEqual(BaseClientError.mapTransport(URLError(code)), .certificateChanged)
        }
        let offlineMapping = BaseClientError.mapTransport(URLError(.notConnectedToInternet))
        guard case .transport(let offlineMessage) = offlineMapping else {
            XCTFail("Expected transport error")
            return
        }
        XCTAssertFalse(offlineMessage.isEmpty)

        let certificateClient = makeClient(handler: { _ in
            throw URLError(.serverCertificateUntrusted)
        })
        do {
            _ = try await certificateClient.fetchPack()
            XCTFail("Expected certificateChanged")
        } catch let error as BaseClientError {
            XCTAssertEqual(error, .certificateChanged)
        }

        let offlineClient = makeClient(handler: { _ in
            throw URLError(.notConnectedToInternet)
        })
        do {
            _ = try await offlineClient.health()
            XCTFail("Expected transport error")
        } catch let error as BaseClientError {
            guard case .transport(let message) = error else {
                XCTFail("Expected transport error")
                return
            }
            XCTAssertFalse(message.isEmpty)
        }

        let description = try XCTUnwrap(BaseClientError.certificateChanged.errorDescription)
        XCTAssertTrue(description.contains("Forget the Base"))
    }

    func testCancelledErrorStaysTransportWithoutCertificateRejectionFlag() {
        let mapped = BaseClientError.mapTransport(URLError(.cancelled))
        guard case .transport(let message) = mapped else {
            XCTFail("Expected transport error")
            return
        }
        XCTAssertFalse(message.isEmpty)
        XCTAssertEqual(
            BaseClientError.mapTransport(URLError(.cancelled), rejectedCertificate: true),
            .certificateChanged
        )
    }

    func testHealthSendsNoTokenAndDecodesStatus() async throws {
        let recorder = RequestRecorder()
        let client = makeClient(handler: { request in
            recorder.record(request)
            return httpResponse(
                for: request,
                json: #"{"status":"ok","version":"1.2.0","model_loaded":true,"captures_waiting":3}"#
            )
        })

        let health = try await client.health()
        XCTAssertEqual(health, HealthStatus(status: "ok", modelLoaded: true))

        let recorded = try XCTUnwrap(recorder.requests.first)
        XCTAssertEqual(recorded.request.httpMethod, "GET")
        XCTAssertEqual(recorded.request.url?.path, "/api/health")
        XCTAssertNil(recorded.request.value(forHTTPHeaderField: "X-Companion-Token"))
    }
}
