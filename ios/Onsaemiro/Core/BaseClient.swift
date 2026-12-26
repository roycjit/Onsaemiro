// SPDX-License-Identifier: Apache-2.0
import Foundation

enum BaseClientError: Error, Equatable, LocalizedError {
    case unauthorized
    case http(status: Int, message: String)
    case transport(String)
    case certificateChanged
    case invalidResponse
    case pairing(String)

    static func mapTransport(_ error: URLError, rejectedCertificate: Bool = false) -> BaseClientError {
        if rejectedCertificate {
            return .certificateChanged
        }
        switch error.code {
        case .serverCertificateHasBadDate,
             .serverCertificateUntrusted,
             .serverCertificateHasUnknownRoot,
             .serverCertificateNotYetValid,
             .clientCertificateRejected,
             .clientCertificateRequired:
            return .certificateChanged
        default:
            return .transport(error.localizedDescription)
        }
    }

    var errorDescription: String? {
        switch self {
        case .unauthorized:
            return "The Base did not accept this pairing. Pair with the Base again."
        case .http(let status, let message):
            return message.isEmpty ? "The Base returned an error (HTTP \(status))." : message
        case .transport(let message):
            return message
        case .certificateChanged:
            return "The Base certificate changed or is not trusted. Forget the Base and pair again."
        case .invalidResponse:
            return "The Base returned an unexpected response."
        case .pairing(let message):
            return message
        }
    }
}

struct DeviceInfo: Codable, Equatable, Sendable {
    let id: String
    let name: String
    let platform: String?
    let installed: Bool?

    private enum CodingKeys: String, CodingKey {
        case id, name, platform, installed
    }
}

struct PairClaimResult: Equatable, Sendable {
    let token: String
    let device: DeviceInfo?
}

struct HealthStatus: Equatable, Sendable {
    let status: String
    let modelLoaded: Bool?
}

struct AskMemory: Codable, Equatable, Sendable {
    let id, text: String
    let created: String?
}

struct AskResult: Equatable, Sendable {
    let askID, answer: String
    let memoryIDs: [String]
    let memoriesUsed: [AskMemory]
    let truncated: Bool
}

extension AskResult: Decodable {
    private enum CodingKeys: String, CodingKey {
        case askID = "ask_id"
        case answer
        case memoryIDs = "memory_ids"
        case memoriesUsed = "memories_used"
        case truncated
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        askID = try container.decode(String.self, forKey: .askID)
        answer = try container.decode(String.self, forKey: .answer)
        memoryIDs = try container.decodeIfPresent([String].self, forKey: .memoryIDs) ?? []
        memoriesUsed = try container.decodeIfPresent([AskMemory].self, forKey: .memoriesUsed) ?? []
        truncated = try container.decodeIfPresent(Bool.self, forKey: .truncated) ?? false
    }
}

final class BaseClient: @unchecked Sendable {
    let endpoint: BaseEndpoint
    let token: String?
    let trust: PinnedTrust
    let session: URLSession

    private let stateLock = NSLock()
    private var _invalidated = false

    var isInvalidated: Bool {
        stateLock.lock()
        defer { stateLock.unlock() }
        return _invalidated
    }

    init(
        endpoint: BaseEndpoint,
        token: String?,
        trustMode: TrustMode,
        caPEM: String? = nil,
        configuration: URLSessionConfiguration = .ephemeral
    ) {
        self.endpoint = endpoint
        self.token = token

        let resolvedTrust: PinnedTrust
        switch trustMode {
        case .pinnedCA:
            guard let caPEM, !caPEM.isEmpty else {
                preconditionFailure("BaseClient requires caPEM for pinnedCA trust")
            }
            resolvedTrust = PinnedTrust(mode: .pinned(caPEM: caPEM))
        case .system:
            resolvedTrust = PinnedTrust(mode: .system)
        }
        self.trust = resolvedTrust

        let config = (configuration.copy() as? URLSessionConfiguration) ?? .ephemeral
        config.timeoutIntervalForRequest = 90
        self.session = URLSession(configuration: config, delegate: resolvedTrust, delegateQueue: nil)
    }

    func invalidate() {
        stateLock.lock()
        let shouldInvalidate = !_invalidated
        _invalidated = true
        stateLock.unlock()
        if shouldInvalidate {
            session.invalidateAndCancel()
        }
    }

    static func fetchCAPEM(endpoint: BaseEndpoint) async throws -> String {
        let bootstrapTrust = PinnedTrust(mode: .bootstrap)
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 90
        let session = URLSession(configuration: configuration, delegate: bootstrapTrust, delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }

        var request = URLRequest(url: try url(endpoint: endpoint, path: "/pair/ca.pem"))
        request.httpMethod = "GET"
        let (data, response) = try await perform(session: session, request: request, trust: bootstrapTrust)
        guard let http = response as? HTTPURLResponse else {
            throw BaseClientError.invalidResponse
        }
        guard (200...299).contains(http.statusCode) else {
            throw Self.serverError(status: http.statusCode, data: data)
        }
        guard let caPEM = String(data: data, encoding: .utf8),
              !caPEM.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              let presentedTrust = bootstrapTrust.bootstrapTrust,
              CAPin.validate(presentedTrust: presentedTrust, caPEM: caPEM) else {
            throw BaseClientError.pairing("Could not verify the Base certificate. Forget the Base and pair again.")
        }
        return caPEM
    }

    func health() async throws -> HealthStatus {
        let request = try makeRequest(method: "GET", path: "/api/health", authenticated: false)
        let data = try await send(request)
        let response = try decode(HealthResponse.self, from: data)
        return HealthStatus(status: response.status, modelLoaded: response.modelLoaded)
    }

    func claim(
        code: String,
        name: String = "iPhone",
        platform: String = "iOS"
    ) async throws -> PairClaimResult {
        let payload = ClaimRequest(code: code, name: name, platform: platform, standalone: true)
        let request = try makeRequest(
            method: "POST",
            path: "/api/pair/claim",
            authenticated: false,
            body: try encodeJSON(payload),
            contentType: "application/json"
        )
        do {
            let data = try await send(request)
            let response = try decode(ClaimResponse.self, from: data)
            return PairClaimResult(token: response.token, device: response.device)
        } catch BaseClientError.http(let status, let message) where status == 400 || status == 429 {
            throw BaseClientError.pairing(message)
        }
    }

    func hello() async throws -> DeviceInfo? {
        let payload = HelloRequest(standalone: true, platform: "iOS")
        let request = try makeRequest(
            method: "POST",
            path: "/api/client/hello",
            authenticated: true,
            body: try encodeJSON(payload),
            contentType: "application/json"
        )
        let data = try await send(request)
        let response = try decode(HelloResponse.self, from: data)
        return response.device
    }

    func fetchPack() async throws -> Pack {
        let request = try makeRequest(method: "GET", path: "/api/pack", authenticated: true)
        let data = try await send(request)
        return try decode(Pack.self, from: data, snakeCase: true)
    }

    func uploadCapture(
        id: String,
        kind: String,
        capturedAt: String,
        text: String?,
        audioData: Data?,
        audioFilename: String?
    ) async throws {
        let boundary = "OnsaemiroBoundary-\(UUID().uuidString)"
        var fields: [(name: String, value: String)] = [
            (name: "capture_id", value: id),
            (name: "kind", value: kind),
            (name: "captured_at", value: capturedAt),
        ]
        if let text {
            fields.append((name: "text", value: text))
        }
        let file: (name: String, filename: String, mimeType: String, data: Data)?
        if let audioData {
            file = (
                name: "audio",
                filename: audioFilename ?? "capture.m4a",
                mimeType: "audio/mp4",
                data: audioData
            )
        } else {
            file = nil
        }
        let body = Self.multipartBody(boundary: boundary, fields: fields, file: file)
        let request = try makeRequest(
            method: "POST",
            path: "/api/captures",
            authenticated: true,
            body: body,
            contentType: "multipart/form-data; boundary=\(boundary)"
        )
        _ = try await send(request)
    }

    func ask(spaceID: String, conversationID: String, question: String) async throws -> AskResult {
        let boundary = "OnsaemiroBoundary-\(UUID().uuidString)"
        let fields: [(name: String, value: String)] = [
            (name: "space_id", value: spaceID),
            (name: "conversation_id", value: conversationID),
            (name: "channel", value: "phone"),
            (name: "mode", value: "typed"),
            (name: "question", value: question),
        ]
        let body = Self.multipartBody(boundary: boundary, fields: fields, file: nil)
        let request = try makeRequest(
            method: "POST",
            path: "/api/ask",
            authenticated: true,
            body: body,
            contentType: "multipart/form-data; boundary=\(boundary)"
        )
        let data = try await send(request)
        return try decode(AskResult.self, from: data)
    }

    func preload(spaceID: String, conversationID: String) async throws {
        let payload = PreloadRequest(spaceID: spaceID, conversationID: conversationID)
        let request = try makeRequest(
            method: "POST",
            path: "/api/ask/preload",
            authenticated: true,
            body: try encodeJSON(payload),
            contentType: "application/json"
        )
        _ = try await send(request)
    }

    static func multipartBody(
        boundary: String,
        fields: [(name: String, value: String)],
        file: (name: String, filename: String, mimeType: String, data: Data)?
    ) -> Data {
        let lineBreak = "\r\n"
        var body = Data()
        for field in fields {
            body.append(Data("--\(boundary)\(lineBreak)".utf8))
            body.append(Data("Content-Disposition: form-data; name=\"\(field.name)\"\(lineBreak)\(lineBreak)".utf8))
            body.append(Data(field.value.utf8))
            body.append(Data(lineBreak.utf8))
        }
        if let file {
            body.append(Data("--\(boundary)\(lineBreak)".utf8))
            body.append(
                Data(
                    "Content-Disposition: form-data; name=\"\(file.name)\"; filename=\"\(file.filename)\"\(lineBreak)"
                        .utf8
                )
            )
            body.append(Data("Content-Type: \(file.mimeType)\(lineBreak)\(lineBreak)".utf8))
            body.append(file.data)
            body.append(Data(lineBreak.utf8))
        }
        body.append(Data("--\(boundary)--\(lineBreak)".utf8))
        return body
    }

    private func makeRequest(
        method: String,
        path: String,
        authenticated: Bool,
        body: Data? = nil,
        contentType: String? = nil
    ) throws -> URLRequest {
        var request = URLRequest(url: try Self.url(endpoint: endpoint, path: path))
        request.httpMethod = method
        request.httpBody = body
        if let contentType {
            request.setValue(contentType, forHTTPHeaderField: "Content-Type")
        }
        if authenticated, let token {
            request.setValue(token, forHTTPHeaderField: "X-Onsaemiro-Token")
        }
        return request
    }

    private func send(_ request: URLRequest) async throws -> Data {
        let (data, response) = try await Self.perform(session: session, request: request, trust: trust)
        guard let http = response as? HTTPURLResponse else {
            throw BaseClientError.invalidResponse
        }
        guard (200...299).contains(http.statusCode) else {
            throw Self.serverError(status: http.statusCode, data: data)
        }
        return data
    }

    private func decode<T: Decodable>(
        _ type: T.Type,
        from data: Data,
        snakeCase: Bool = false
    ) throws -> T {
        let decoder = JSONDecoder()
        if snakeCase {
            decoder.keyDecodingStrategy = .convertFromSnakeCase
        }
        do {
            return try decoder.decode(type, from: data)
        } catch {
            throw BaseClientError.invalidResponse
        }
    }

    private func encodeJSON<T: Encodable>(_ value: T) throws -> Data {
        do {
            return try JSONEncoder().encode(value)
        } catch {
            throw BaseClientError.invalidResponse
        }
    }

    private static func url(endpoint: BaseEndpoint, path: String) throws -> URL {
        guard let url = URL(string: endpoint.origin + path) else {
            throw BaseClientError.invalidResponse
        }
        return url
    }

    private static func perform(
        session: URLSession,
        request: URLRequest,
        trust: PinnedTrust? = nil
    ) async throws -> (Data, URLResponse) {
        do {
            return try await session.data(for: request)
        } catch let error as URLError {
            throw BaseClientError.mapTransport(
                error,
                rejectedCertificate: trust?.rejectedCertificate ?? false
            )
        } catch {
            if trust?.rejectedCertificate == true {
                throw BaseClientError.certificateChanged
            }
            throw BaseClientError.transport(error.localizedDescription)
        }
    }

    private static func serverError(status: Int, data: Data) -> BaseClientError {
        if status == 401 {
            return .unauthorized
        }
        let decoded = try? JSONDecoder().decode(ErrorBody.self, from: data)
        let message = decoded?.error?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return .http(status: status, message: message.isEmpty ? "HTTP \(status)" : message)
    }
}

extension BaseClient: CaptureUploading {
    func uploadCapture(item: OutboxItem, audioData: Data?, audioFilename: String?) async throws {
        try await uploadCapture(
            id: item.id,
            kind: item.kind.rawValue,
            capturedAt: item.capturedAt,
            text: item.text,
            audioData: audioData,
            audioFilename: audioFilename
        )
    }
}

private struct ErrorBody: Decodable {
    let error: String?
}

private struct HealthResponse: Decodable {
    let status: String
    let modelLoaded: Bool?

    private enum CodingKeys: String, CodingKey {
        case status
        case modelLoaded = "model_loaded"
    }
}

private struct ClaimRequest: Encodable {
    let code: String
    let name: String
    let platform: String
    let standalone: Bool
}

private struct ClaimResponse: Decodable {
    let token: String
    let device: DeviceInfo?
}

private struct HelloRequest: Encodable {
    let standalone: Bool
    let platform: String
}

private struct HelloResponse: Decodable {
    let ok: Bool?
    let device: DeviceInfo?
}

private struct PreloadRequest: Encodable {
    let spaceID: String
    let conversationID: String

    private enum CodingKeys: String, CodingKey {
        case spaceID = "space_id"
        case conversationID = "conversation_id"
    }
}
