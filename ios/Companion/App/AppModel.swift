// SPDX-License-Identifier: Apache-2.0
import Foundation
import SwiftUI

@MainActor
final class AppModel: ObservableObject {
    static let baseURLKey = "companion.baseURL"
    static let trustModeKey = "companion.trustMode"
    static let deviceNameKey = "companion.deviceName"
    static let engineKey = "companion.quickChatEngine"

    @Published var isPaired = false
    @Published var needsReconnect = false
    @Published var pairingBusy = false
    @Published var pairingError: String?
    @Published var pack: Pack?
    @Published var packFetchedAt: Date?
    @Published var packError: String?
    @Published var isSyncingPack = false
    @Published var outboxItems: [OutboxItem] = []
    @Published var selectedEngineID: ChatEngineID {
        didSet {
            guard selectedEngineID != oldValue else { return }
            defaults.set(selectedEngineID.rawValue, forKey: Self.engineKey)
        }
    }
    @Published var baseOrigin: String?
    @Published var deviceName: String?

    private let secrets: SecretsStoring
    private let defaults: UserDefaults
    private let packStore: PackStore
    private let outboxStore: OutboxStore
    private let sessionConfiguration: URLSessionConfiguration
    private let caFetcher: (BaseEndpoint) async throws -> String
    private let monitor = ConnectivityMonitor()

    private var storedEndpoint: BaseEndpoint?
    private var storedTrustMode: TrustMode = .system
    private var storedToken: String?
    private var storedCAPEM: String?
    private var sessionID = UUID()
    private var isFlushingOutbox = false
    private var cachedClient: BaseClient?
    private var cachedClientSessionID: UUID?

    init(
        secrets: SecretsStoring = KeychainStore(),
        defaults: UserDefaults = .standard,
        packStore: PackStore = AppModel.defaultPackStore(),
        outboxStore: OutboxStore = AppModel.defaultOutboxStore(),
        sessionConfiguration: URLSessionConfiguration = .ephemeral,
        caFetcher: @escaping (BaseEndpoint) async throws -> String = {
            try await BaseClient.fetchCAPEM(endpoint: $0)
        }
    ) {
        self.secrets = secrets
        self.defaults = defaults
        self.packStore = packStore
        self.outboxStore = outboxStore
        self.sessionConfiguration = sessionConfiguration
        self.caFetcher = caFetcher
        self.selectedEngineID = defaults
            .string(forKey: Self.engineKey)
            .flatMap(ChatEngineID.init(rawValue:)) ?? .apple

        let storedSecrets = try? secrets.read()
        if let token = storedSecrets?.token, !token.isEmpty,
           let rawURL = defaults.string(forKey: Self.baseURLKey),
           let endpoint = BaseEndpoint(raw: rawURL) {
            storedToken = token
            storedCAPEM = storedSecrets?.caPEM
            storedEndpoint = endpoint
            storedTrustMode = defaults
                .string(forKey: Self.trustModeKey)
                .flatMap(TrustMode.init(rawValue:)) ?? TrustPolicy.mode(for: endpoint)
            baseOrigin = endpoint.origin
            deviceName = defaults.string(forKey: Self.deviceNameKey)
            isPaired = true
            if let stored = packStore.load() {
                pack = stored.pack
                packFetchedAt = stored.fetchedAt
            }
        }

        reloadOutbox()
    }

    static func live() -> AppModel {
        AppModel()
    }

    nonisolated static func defaultPackStore() -> PackStore {
        let directory = applicationSupportDirectory().appendingPathComponent("Pack", isDirectory: true)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        return PackStore(directory: directory)
    }

    nonisolated static func defaultOutboxStore() -> OutboxStore {
        let directory = applicationSupportDirectory().appendingPathComponent("Outbox", isDirectory: true)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        return OutboxStore(directory: directory)
    }

    private nonisolated static func applicationSupportDirectory() -> URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
        return base.appendingPathComponent("Companion", isDirectory: true)
    }

    var baseEndpoint: BaseEndpoint? {
        storedEndpoint
    }

    var baseClient: BaseClient? {
        guard isPaired,
              let endpoint = storedEndpoint,
              let token = storedToken,
              !token.isEmpty else {
            return nil
        }
        if let cachedClient,
           cachedClientSessionID == sessionID,
           cachedClient.endpoint == endpoint,
           cachedClient.token == token {
            return cachedClient
        }
        invalidateCachedClient()

        let client: BaseClient
        switch storedTrustMode {
        case .pinnedCA:
            guard let caPEM = storedCAPEM, !caPEM.isEmpty else { return nil }
            client = BaseClient(
                endpoint: endpoint,
                token: token,
                trustMode: .pinnedCA,
                caPEM: caPEM,
                configuration: sessionConfiguration
            )
        case .system:
            client = BaseClient(
                endpoint: endpoint,
                token: token,
                trustMode: .system,
                configuration: sessionConfiguration
            )
        }
        cachedClient = client
        cachedClientSessionID = sessionID
        return client
    }

    var hasCachedBaseClient: Bool {
        cachedClient != nil
    }

    private func invalidateCachedClient() {
        cachedClient?.invalidate()
        cachedClient = nil
        cachedClientSessionID = nil
    }

    var outboxWaitingCount: Int {
        outboxItems.filter { $0.error == nil }.count
    }

    // MARK: - Pairing

    func pair(baseRaw: String, codeRaw: String) async -> Bool {
        guard let endpoint = BaseEndpoint(raw: baseRaw) else {
            pairingError = "Enter your Mac's address that starts with https://."
            return false
        }
        guard let code = PairingLink.normalizeCode(codeRaw) else {
            pairingError = "Enter the 8-character pairing code from your Mac."
            return false
        }
        return await performPairing(endpoint: endpoint, code: code)
    }

    func pairFromLink(_ raw: String) async -> Bool {
        guard let details = PairingLink.parse(raw) else {
            pairingError = "That pairing link is not valid. Scan the QR code from Companion again."
            return false
        }
        return await performPairing(endpoint: details.base, code: details.code)
    }

    private func performPairing(endpoint: BaseEndpoint, code: String) async -> Bool {
        pairingError = nil
        pairingBusy = true
        defer { pairingBusy = false }

        var previousSecrets: PairingSecrets?
        var wrotePreClaimPin = false
        do {
            let trustMode = TrustPolicy.mode(for: endpoint)
            let caPEM: String?
            let claimClient: BaseClient
            switch trustMode {
            case .pinnedCA:
                let pem = try await caFetcher(endpoint)
                // Store the validated pin before claiming so a failed claim never leaves a usable
                // new token. Snapshot the previous secrets so a failed re-pair restores them.
                let snapshot = try secrets.read()
                try secrets.write(PairingSecrets(token: nil, caPEM: pem))
                previousSecrets = snapshot
                wrotePreClaimPin = true
                caPEM = pem
                claimClient = BaseClient(
                    endpoint: endpoint,
                    token: nil,
                    trustMode: .pinnedCA,
                    caPEM: pem,
                    configuration: sessionConfiguration
                )
            case .system:
                caPEM = nil
                claimClient = BaseClient(
                    endpoint: endpoint,
                    token: nil,
                    trustMode: .system,
                    configuration: sessionConfiguration
                )
            }

            let result = try await claimClient.claim(code: code, name: "iPhone", platform: "iOS")
            try secrets.write(PairingSecrets(token: result.token, caPEM: caPEM))
            wrotePreClaimPin = false

            let name = result.device?.name ?? "iPhone"
            defaults.set(endpoint.origin, forKey: Self.baseURLKey)
            defaults.set(trustMode.rawValue, forKey: Self.trustModeKey)
            defaults.set(name, forKey: Self.deviceNameKey)

            invalidateCachedClient()
            sessionID = UUID()
            isSyncingPack = false
            storedEndpoint = endpoint
            storedTrustMode = trustMode
            storedToken = result.token
            storedCAPEM = caPEM
            baseOrigin = endpoint.origin
            deviceName = name
            isPaired = true
            needsReconnect = false
            packError = nil
            if let stored = packStore.load() {
                pack = stored.pack
                packFetchedAt = stored.fetchedAt
            } else {
                pack = nil
                packFetchedAt = nil
            }
            startMonitoring()

            // Post-pairing sync is best-effort; failures do not undo a successful pairing.
            await sendHello()
            await refreshPack()
            await flushOutbox()
            return true
        } catch {
            if wrotePreClaimPin {
                if let previousSecrets {
                    try? secrets.write(previousSecrets)
                } else {
                    try? secrets.clear()
                }
            }
            pairingError = error.localizedDescription
            return false
        }
    }

    private func sendHello() async {
        guard let client = baseClient else { return }
        do {
            _ = try await client.hello()
        } catch BaseClientError.unauthorized {
            needsReconnect = true
        } catch {
            // Best-effort; the reconnect banner and Pack refresh surface connectivity issues.
        }
    }

    // MARK: - Pack

    private func isCurrentSession(_ session: UUID, endpoint: BaseEndpoint?) -> Bool {
        isPaired && sessionID == session && storedEndpoint == endpoint
    }

    func refreshPack() async {
        guard let client = baseClient, !isSyncingPack else { return }
        let capturedSession = sessionID
        let capturedEndpoint = storedEndpoint
        isSyncingPack = true
        defer {
            if sessionID == capturedSession && storedEndpoint == capturedEndpoint {
                isSyncingPack = false
            }
        }

        do {
            let fetched = try await client.fetchPack()
            guard isCurrentSession(capturedSession, endpoint: capturedEndpoint) else { return }
            let fetchedAt = Date()
            do {
                try packStore.save(pack: fetched, fetchedAt: fetchedAt)
                guard isCurrentSession(capturedSession, endpoint: capturedEndpoint) else { return }
                pack = fetched
                packFetchedAt = fetchedAt
                packError = nil
            } catch {
                guard isCurrentSession(capturedSession, endpoint: capturedEndpoint) else { return }
                packError = "Could not save the offline copy: \(error.localizedDescription)"
            }
        } catch BaseClientError.unauthorized {
            guard isCurrentSession(capturedSession, endpoint: capturedEndpoint) else { return }
            needsReconnect = true
            packError = BaseClientError.unauthorized.localizedDescription
        } catch {
            guard isCurrentSession(capturedSession, endpoint: capturedEndpoint) else { return }
            packError = error.localizedDescription
        }
    }

    // MARK: - Outbox

    private var currentOrigin: String? {
        storedEndpoint?.origin ?? baseOrigin
    }

    func addTextCapture(_ text: String) throws {
        guard let origin = currentOrigin, !origin.isEmpty else {
            throw OutboxError.storage("Pair with your Mac before saving a Capture.")
        }
        _ = try outboxStore.addText(text, baseOrigin: origin)
        reloadOutbox()
        scheduleFlush()
    }

    func addVoiceCapture(data: Data, durationSeconds: Double) throws {
        guard let origin = currentOrigin, !origin.isEmpty else {
            throw OutboxError.storage("Pair with your Mac before saving a Capture.")
        }
        _ = try outboxStore.addVoice(
            audioData: data,
            durationSeconds: durationSeconds,
            baseOrigin: origin
        )
        reloadOutbox()
        scheduleFlush()
    }

    func deleteOutboxItem(_ id: String) {
        do {
            try outboxStore.remove(id: id)
        } catch {
            // Reload from disk so the UI reflects what is actually stored.
        }
        reloadOutbox()
    }

    func reloadOutbox() {
        outboxItems = (try? outboxStore.load()) ?? []
    }

    func flushOutbox() async {
        guard isPaired,
              !isFlushingOutbox,
              let origin = currentOrigin else {
            return
        }
        guard let pending = try? outboxStore.pending(for: origin), !pending.isEmpty else {
            return
        }
        guard let client = baseClient else { return }

        let capturedSession = sessionID
        let capturedEndpoint = storedEndpoint
        isFlushingOutbox = true
        defer { isFlushingOutbox = false }

        let syncer = OutboxSyncer(store: outboxStore, origin: origin, uploader: client)
        let summary = await syncer.flush()
        if isCurrentSession(capturedSession, endpoint: capturedEndpoint), summary.stoppedByAuth {
            needsReconnect = true
        }
        reloadOutbox()
    }

    private func scheduleFlush() {
        Task { [weak self] in
            await self?.flushOutbox()
        }
    }

    // MARK: - Session lifecycle

    func onBecameActive() async {
        guard isPaired, baseClient != nil else { return }
        startMonitoring()
        await sendHello()
        await refreshPack()
        await flushOutbox()
    }

    func periodicTick() async {
        guard isPaired else { return }
        await flushOutbox()
    }

    func startMonitoring() {
        guard isPaired else { return }
        monitor.start { [weak self] in
            Task { @MainActor [weak self] in
                await self?.onNetworkAvailable()
            }
        }
    }

    func stopMonitoring() {
        monitor.stop()
    }

    private func onNetworkAvailable() async {
        guard isPaired else { return }
        await refreshPack()
        await flushOutbox()
    }

    func forgetBase(deleteOutbox: Bool) {
        stopMonitoring()
        invalidateCachedClient()
        sessionID = UUID()
        try? secrets.clear()
        defaults.removeObject(forKey: Self.baseURLKey)
        defaults.removeObject(forKey: Self.trustModeKey)
        defaults.removeObject(forKey: Self.deviceNameKey)
        packStore.clear()
        if deleteOutbox {
            try? outboxStore.clear()
        }

        storedEndpoint = nil
        storedToken = nil
        storedCAPEM = nil
        baseOrigin = nil
        deviceName = nil
        pack = nil
        packFetchedAt = nil
        packError = nil
        pairingError = nil
        isSyncingPack = false
        isPaired = false
        needsReconnect = false
        reloadOutbox()
    }

    // MARK: - Chat helpers

    func engineAvailability(for id: ChatEngineID) async -> ChatEngineAvailability {
        switch id {
        case .apple:
            return await AppleChatEngine().availability()
        case .base:
            if needsReconnect {
                return .unavailable(reason: "Reconnect to your Mac.")
            }
            guard let client = baseClient else {
                return .unavailable(reason: "Pair with your Mac first.")
            }
            return await BaseChatEngine(client: client).availability()
        }
    }

    func preloadBase(spaceID: String?, conversationID: String) async {
        guard !needsReconnect, let client = baseClient else { return }
        try? await client.preload(spaceID: spaceID ?? "all", conversationID: conversationID)
    }
}
