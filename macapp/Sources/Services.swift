import Foundation
import Security
import Darwin

struct CompanionConfig {
    let prototypeDir: String
    let token: String
    let libraryDir: String
    let model: String
    let apiURL: String
    let port: Int
    let caCertPath: String
    let omlxCLI: String
    let tlsCert: String
    let tlsKey: String
    let listenRaw: String
    let llmAPI: String

    var tlsEnabled: Bool { !tlsCert.isEmpty && !tlsKey.isEmpty }
    var baseURL: String { "https://127.0.0.1:\(port)" }
    /// True only when the configured server is the local oMLX app this app
    /// starts and stops. Ollama and external OpenAI-compatible servers are left alone.
    var managesOMLX: Bool {
        llmAPI == "openai" && (apiURL.contains("127.0.0.1:8080") || apiURL.contains("localhost:8080"))
    }
    var lanBaseURL: String? {
        guard tlsEnabled, let ip = currentLANIP() else { return nil }
        guard listenRaw.contains("auto") || listenRaw.contains(ip) else { return nil }
        return "https://\(ip):\(port)/app/"
    }
    var startURL: URL { URL(string: "\(baseURL)/review")! }
    var healthURL: URL { URL(string: "\(baseURL)/api/health")! }

    static func load(prototypeDir: String) -> CompanionConfig {
        let configPath = prototypeDir + "/companion.yaml"
        let text = (try? String(contentsOfFile: configPath, encoding: .utf8)) ?? ""
        var values: [String: String] = [:]
        for raw in text.split(separator: "\n", omittingEmptySubsequences: false) {
            let line = raw.trimmingCharacters(in: .whitespaces)
            if line.isEmpty || line.hasPrefix("#") { continue }
            guard let colon = line.firstIndex(of: ":") else { continue }
            let key = String(line[..<colon]).trimmingCharacters(in: .whitespaces)
            var value = String(line[line.index(after: colon)...]).trimmingCharacters(in: .whitespaces)
            if value.count >= 2, value.hasPrefix("\""), value.hasSuffix("\"") {
                value = String(value.dropFirst().dropLast())
            }
            values[key] = value
        }
        let home = NSHomeDirectory()
        let token = values["token"] ?? ""
        let libraryDir = values["library_dir"] ?? "\(home)/Documents/Companion Library"
        let modelValue = (values["model"] ?? "").trimmingCharacters(in: .whitespaces)
        let model = modelValue.isEmpty ? "Qwen3.5-9B-4bit" : modelValue
        let llmAPI = (values["llm_api"] ?? "ollama").trimmingCharacters(in: .whitespaces)
        var apiURL: String
        if llmAPI == "ollama" {
            var ollamaURL = (values["ollama_url"] ?? "http://127.0.0.1:11434").trimmingCharacters(in: .whitespaces)
            while ollamaURL.hasSuffix("/") { ollamaURL.removeLast() }
            apiURL = ollamaURL + "/v1"
        } else {
            let apiValue = (values["api_url"] ?? "").trimmingCharacters(in: .whitespaces)
            apiURL = apiValue.isEmpty ? "http://127.0.0.1:8080/v1" : apiValue
            while apiURL.hasSuffix("/") { apiURL.removeLast() }
        }
        let port = Int(values["port"] ?? "8765") ?? 8765
        return CompanionConfig(
            prototypeDir: prototypeDir,
            token: token,
            libraryDir: libraryDir,
            model: model,
            apiURL: apiURL,
            port: port,
            caCertPath: "\(prototypeDir)/certs/companion-ca.pem",
            omlxCLI: "\(home)/.omlx/bin/omlx",
            tlsCert: values["tls_cert"] ?? "",
            tlsKey: values["tls_key"] ?? "",
            listenRaw: values["listen"] ?? "",
            llmAPI: llmAPI
        )
    }
}

/// The Mac's current Wi-Fi/Ethernet IPv4 address, if any.
func currentLANIP() -> String? {
    var result: String?
    var ifaddr: UnsafeMutablePointer<ifaddrs>?
    guard getifaddrs(&ifaddr) == 0, let first = ifaddr else { return nil }
    defer { freeifaddrs(ifaddr) }
    var ptr = first
    while true {
        let interface = ptr.pointee
        if let addr = interface.ifa_addr, addr.pointee.sa_family == UInt8(AF_INET) {
            let name = String(cString: interface.ifa_name)
            if name.hasPrefix("en") {
                var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                if getnameinfo(addr, socklen_t(addr.pointee.sa_len), &host,
                               socklen_t(host.count), nil, socklen_t(0), NI_NUMERICHOST) == 0 {
                    let ip = String(cString: host)
                    if !ip.hasPrefix("127.") && !ip.hasPrefix("169.254.") {
                        result = ip
                        break
                    }
                }
            }
        }
        guard let next = interface.ifa_next else { break }
        ptr = next
    }
    return result
}

/// Load a certificate from a DER or PEM file (the home CA is a PEM file).
func certificateFromFile(_ path: String) -> SecCertificate? {
    guard let data = try? Data(contentsOf: URL(fileURLWithPath: path)) else { return nil }
    if let cert = SecCertificateCreateWithData(nil, data as CFData) {
        return cert
    }
    guard let text = String(data: data, encoding: .utf8) else { return nil }
    let base64 = text.components(separatedBy: .newlines)
        .filter { !$0.hasPrefix("-----") }
        .joined()
    guard let der = Data(base64Encoded: base64, options: .ignoreUnknownCharacters) else { return nil }
    return SecCertificateCreateWithData(nil, der as CFData)
}

/// Trusts the home CA (certs/companion-ca.pem) in addition to the system roots,
/// so the app can talk to the Base over HTTPS without a system-wide trust change.
final class HomeCATrustDelegate: NSObject, URLSessionDelegate {
    let caCertPath: String

    init(caCertPath: String) {
        self.caCertPath = caCertPath
    }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
           let trust = challenge.protectionSpace.serverTrust {
            var error: CFError?
            if SecTrustEvaluateWithError(trust, &error) {
                completionHandler(.performDefaultHandling, nil)
                return
            }
            if let cert = certificateFromFile(caCertPath) {
                SecTrustSetAnchorCertificates(trust, [cert] as CFArray)
                SecTrustSetAnchorCertificatesOnly(trust, true)
                var anchoredError: CFError?
                if SecTrustEvaluateWithError(trust, &anchoredError) {
                    completionHandler(.useCredential, URLCredential(trust: trust))
                    return
                }
            }
        }
        completionHandler(.performDefaultHandling, nil)
    }
}

final class CompanionHTTP {
    let config: CompanionConfig
    private let trustDelegate: HomeCATrustDelegate
    private let session: URLSession

    init(config: CompanionConfig) {
        self.config = config
        let delegate = HomeCATrustDelegate(caCertPath: config.caCertPath)
        self.trustDelegate = delegate
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 10
        cfg.timeoutIntervalForResource = 300
        self.session = URLSession(configuration: cfg, delegate: delegate, delegateQueue: nil)
    }

    private func request(_ url: URL, method: String = "GET", json: [String: Any]? = nil,
                         timeout: TimeInterval = 10) async -> (Int, Data)? {
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.timeoutInterval = timeout
        if let json = json {
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try? JSONSerialization.data(withJSONObject: json)
        }
        do {
            let (data, response) = try await session.data(for: req)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            return (status, data)
        } catch {
            return nil
        }
    }

    func health() async -> [String: Any]? {
        guard let (status, data) = await request(config.healthURL, timeout: 4), status == 200,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return nil
        }
        return obj
    }

    func apiJSON(_ path: String, method: String = "GET", json: [String: Any]? = nil,
                 timeout: TimeInterval = 10) async -> (Int, [String: Any]?)? {
        guard let url = URL(string: "\(config.baseURL)\(path)") else { return nil }
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.timeoutInterval = timeout
        req.setValue(config.token, forHTTPHeaderField: "X-Companion-Token")
        if let json {
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try? JSONSerialization.data(withJSONObject: json)
        }
        do {
            let (data, response) = try await session.data(for: req)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
            return (status, obj)
        } catch {
            return nil
        }
    }

    func getData(_ path: String, timeout: TimeInterval = 15) async -> (Int, Data)? {
        guard let url = URL(string: "\(config.baseURL)\(path)") else { return nil }
        var req = URLRequest(url: url)
        req.timeoutInterval = timeout
        do {
            let (data, response) = try await session.data(for: req)
            return ((response as? HTTPURLResponse)?.statusCode ?? 0, data)
        } catch {
            return nil
        }
    }

    func omlxRunning() async -> Bool {
        guard let url = URL(string: "\(config.apiURL)/models"),
              let (status, _) = await request(url, timeout: 2) else {
            return false
        }
        return status == 200
    }

    /// Load the configured Companion model into oMLX with a 1-token request, so
    /// the model is genuinely ready (oMLX lazy-loads models on first request).
    func warmModel() async -> Bool {
        guard let url = URL(string: "\(config.apiURL)/chat/completions") else { return false }
        let body: [String: Any] = [
            "model": config.model,
            "messages": [["role": "user", "content": "ok"]],
            "max_tokens": 1,
            "temperature": 0,
        ]
        guard let (status, _) = await request(url, method: "POST", json: body, timeout: 240) else {
            return false
        }
        return status == 200
    }

    private func capturedStamp(_ capturedAt: Date) -> (id: String, stamp: String) {
        let stampFormatter = DateFormatter()
        stampFormatter.locale = Locale(identifier: "en_US_POSIX")
        stampFormatter.timeZone = TimeZone.current
        stampFormatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ssXXXXX"
        let stamp = stampFormatter.string(from: capturedAt)
        let rand = String(UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(6)).lowercased()
        return ("m-\(Int(capturedAt.timeIntervalSince1970 * 1000))-\(rand)", stamp)
    }

    private func multipart(boundary: String, fields: [(String, String)], file: (name: String, filename: String, mime: String, data: Data)?) -> Data {
        var body = Data()
        func add(_ string: String) { body.append(string.data(using: .utf8)!) }
        for (name, value) in fields {
            add("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"\r\n\r\n\(value)\r\n")
        }
        if let file = file {
            add("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(file.name)\"; filename=\"\(file.filename)\"\r\nContent-Type: \(file.mime)\r\n\r\n")
            body.append(file.data)
            add("\r\n")
        }
        add("--\(boundary)--\r\n")
        return body
    }

    private func postMultipart(body: Data, boundary: String) async -> Bool {
        guard let url = URL(string: "\(config.baseURL)/api/captures") else { return false }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 60
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        req.setValue(config.token, forHTTPHeaderField: "X-Companion-Token")
        req.httpBody = body
        do {
            let (_, response) = try await session.data(for: req)
            return (response as? HTTPURLResponse)?.statusCode == 200
        } catch {
            return false
        }
    }

    /// Send a text Capture from the Mac quick-capture path to the Base.
    func postTextCapture(text: String, capturedAt: Date = Date()) async -> Bool {
        let (captureID, stamp) = capturedStamp(capturedAt)
        let boundary = "Boundary-\(UUID().uuidString)"
        let body = multipart(boundary: boundary, fields: [
            ("capture_id", captureID), ("kind", "text"), ("captured_at", stamp), ("text", text),
        ], file: nil)
        return await postMultipart(body: body, boundary: boundary)
    }

    /// Send a raw voice Capture from the Mac quick-capture path to the Base.
    func postVoiceCapture(audioURL: URL, capturedAt: Date = Date()) async -> Bool {
        guard let audio = try? Data(contentsOf: audioURL), !audio.isEmpty else { return false }
        let (captureID, stamp) = capturedStamp(capturedAt)
        let boundary = "Boundary-\(UUID().uuidString)"
        let body = multipart(boundary: boundary, fields: [
            ("capture_id", captureID), ("kind", "voice"), ("captured_at", stamp),
        ], file: ("audio", "raw.m4a", "audio/mp4", audio))
        return await postMultipart(body: body, boundary: boundary)
    }
}

enum ProcessResult {
    case success(String)
    case failure(String)
}

func runProcess(_ path: String, _ arguments: [String], timeout: TimeInterval = 60) -> ProcessResult {
    let process = Process()
    process.executableURL = URL(fileURLWithPath: path)
    process.arguments = arguments
    let pipe = Pipe()
    process.standardOutput = pipe
    process.standardError = pipe
    do {
        try process.run()
    } catch {
        return .failure(error.localizedDescription)
    }
    let exited = DispatchSemaphore(value: 0)
    DispatchQueue.global(qos: .utility).async {
        process.waitUntilExit()
        exited.signal()
    }
    if exited.wait(timeout: .now() + timeout) == .timedOut {
        process.terminate()
        return .failure("timed out after \(Int(timeout))s")
    }
    let data = pipe.fileHandleForReading.readDataToEndOfFile()
    let output = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
    if process.terminationStatus == 0 {
        return .success(output)
    }
    return .failure(output.isEmpty ? "exit code \(process.terminationStatus)" : output)
}

func runProcessAsync(_ path: String, _ arguments: [String], timeout: TimeInterval = 60) async -> ProcessResult {
    await withCheckedContinuation { continuation in
        DispatchQueue.global(qos: .userInitiated).async {
            continuation.resume(returning: runProcess(path, arguments, timeout: timeout))
        }
    }
}

func jsonStringLiteral(_ value: String) -> String {
    if let data = try? JSONSerialization.data(withJSONObject: [value], options: []),
       let array = String(data: data, encoding: .utf8), array.count >= 2 {
        return String(array.dropFirst().dropLast())
    }
    return "\"\""
}
