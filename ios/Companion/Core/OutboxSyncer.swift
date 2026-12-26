// SPDX-License-Identifier: Apache-2.0
import Foundation

protocol CaptureUploading: Sendable {
    func uploadCapture(item: OutboxItem, audioData: Data?, audioFilename: String?) async throws
}

struct OutboxSyncSummary: Equatable, Sendable {
    let sent: Int
    let rejected: Int
    let stoppedByAuth: Bool
    let stoppedByNetwork: Bool
}

actor OutboxSyncer {
    let store: OutboxStore
    let origin: String
    let uploader: CaptureUploading

    init(store: OutboxStore, origin: String, uploader: CaptureUploading) {
        self.store = store
        self.origin = origin
        self.uploader = uploader
    }

    func flush() async -> OutboxSyncSummary {
        let items: [OutboxItem]
        do {
            items = try store.pending(for: origin)
        } catch {
            return OutboxSyncSummary(
                sent: 0,
                rejected: 0,
                stoppedByAuth: false,
                stoppedByNetwork: true
            )
        }

        var sent = 0
        var rejected = 0
        var stoppedByAuth = false
        var stoppedByNetwork = false

        for item in items {
            let audioData: Data?
            if item.kind == .voice {
                guard let data = store.audioData(for: item) else {
                    do {
                        try store.markRejected(id: item.id, message: "Audio file is missing")
                    } catch {
                        stoppedByNetwork = true
                        break
                    }
                    rejected += 1
                    continue
                }
                audioData = data
            } else {
                audioData = nil
            }

            do {
                try await uploader.uploadCapture(
                    item: item,
                    audioData: audioData,
                    audioFilename: item.audioFilename ?? "capture.m4a"
                )
            } catch let error as BaseClientError {
                if error == .unauthorized {
                    stoppedByAuth = true
                    break
                }
                if case .http(let status, let message) = error, status == 400 || status == 422 {
                    do {
                        try store.markRejected(id: item.id, message: message)
                    } catch {
                        stoppedByNetwork = true
                        break
                    }
                    rejected += 1
                    continue
                }
                stoppedByNetwork = true
                break
            } catch {
                stoppedByNetwork = true
                break
            }

            do {
                try store.remove(id: item.id)
            } catch {
                stoppedByNetwork = true
                break
            }
            sent += 1
        }

        return OutboxSyncSummary(
            sent: sent,
            rejected: rejected,
            stoppedByAuth: stoppedByAuth,
            stoppedByNetwork: stoppedByNetwork
        )
    }
}
