// SPDX-License-Identifier: Apache-2.0
import AVFoundation
import Combine
import Foundation

enum AudioRecorderError: Error, Equatable, LocalizedError {
    case couldNotStart

    var errorDescription: String? {
        switch self {
        case .couldNotStart:
            return "Could not start recording. Try again."
        }
    }
}

@MainActor
final class AudioRecorder: NSObject, ObservableObject, AVAudioRecorderDelegate {
    @Published var isRecording = false
    @Published var elapsed: TimeInterval = 0
    @Published var errorMessage: String?

    private var recorder: AVAudioRecorder?
    private var recordingURL: URL?
    private var tickTask: Task<Void, Never>?

    func requestPermission() async -> Bool {
        await withCheckedContinuation { continuation in
            AVAudioApplication.requestRecordPermission { granted in
                continuation.resume(returning: granted)
            }
        }
    }

    func start() async throws {
        guard !isRecording else { return }
        errorMessage = nil
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("onsaemiro-recording-\(UUID().uuidString).m4a")
        let settings: [String: Any] = [
            AVFormatIDKey: Int(kAudioFormatMPEG4AAC),
            AVSampleRateKey: 44_100,
            AVNumberOfChannelsKey: 1,
            AVEncoderAudioQualityKey: AVAudioQuality.medium.rawValue,
        ]

        do {
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.record, mode: .default)
            try session.setActive(true)
            let recorder = try AVAudioRecorder(url: url, settings: settings)
            recorder.delegate = self
            guard recorder.record() else {
                recorder.delegate = nil
                throw AudioRecorderError.couldNotStart
            }
            self.recorder = recorder
            recordingURL = url
            elapsed = 0
            isRecording = true
            startTick()
        } catch {
            if let audioError = error as? AudioRecorderError {
                errorMessage = audioError.errorDescription
            } else {
                errorMessage = "Could not start recording. \(error.localizedDescription)"
            }
            if self.recorder == nil {
                deactivateSession()
                try? FileManager.default.removeItem(at: url)
            }
            throw error
        }
    }

    func stop() -> URL? {
        stopTick()
        isRecording = false
        if let recorder {
            elapsed = recorder.currentTime
            recorder.delegate = nil
            recorder.stop()
            self.recorder = nil
        }
        let url = recordingURL
        recordingURL = nil
        deactivateSession()
        return url
    }

    func cancel() {
        stopTick()
        isRecording = false
        if let recorder {
            recorder.delegate = nil
            recorder.stop()
            self.recorder = nil
        }
        if let url = recordingURL {
            try? FileManager.default.removeItem(at: url)
        }
        recordingURL = nil
        elapsed = 0
        deactivateSession()
    }

    private func startTick() {
        stopTick()
        tickTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(100))
                guard !Task.isCancelled, let self else { break }
                self.updateElapsed()
            }
        }
    }

    private func stopTick() {
        tickTask?.cancel()
        tickTask = nil
    }

    private func updateElapsed() {
        guard isRecording, let recorder else { return }
        elapsed = recorder.currentTime
    }

    private func deactivateSession() {
        _ = try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    nonisolated func audioRecorderDidFinishRecording(_ recorder: AVAudioRecorder, successfully flag: Bool) {
        let recorderID = ObjectIdentifier(recorder)
        Task { @MainActor [weak self] in
            guard let self,
                  self.isRecording,
                  let active = self.recorder,
                  ObjectIdentifier(active) == recorderID else {
                return
            }
            self.recorder = nil
            self.stopTick()
            self.deactivateSession()
            self.errorMessage = flag
                ? "Recording ended early. Tap Stop to save what was recorded."
                : "Recording stopped unexpectedly. Tap Stop to save what was recorded."
        }
    }

    nonisolated func audioRecorderEncodeErrorDidOccur(_ recorder: AVAudioRecorder, error: (any Error)?) {
        let recorderID = ObjectIdentifier(recorder)
        let detail = error?.localizedDescription
        Task { @MainActor [weak self] in
            guard let self,
                  self.isRecording,
                  let active = self.recorder,
                  ObjectIdentifier(active) == recorderID else {
                return
            }
            if let detail {
                self.errorMessage = "Recording error: \(detail)"
            } else {
                self.errorMessage = "Recording error. Try again."
            }
        }
    }
}
