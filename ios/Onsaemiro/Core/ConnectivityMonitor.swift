// SPDX-License-Identifier: Apache-2.0
import Foundation
import Network

final class ConnectivityMonitor: @unchecked Sendable {
    private let queue = DispatchQueue(label: "com.onsaemiro.ios.connectivity")
    private let lock = NSLock()
    private var monitor: NWPathMonitor?
    private var handler: (@Sendable () -> Void)?
    private var lastSatisfied = false

    func start(onAvailable: @escaping @Sendable () -> Void) {
        lock.lock()
        handler = onAvailable
        if monitor != nil {
            lock.unlock()
            return
        }
        let pathMonitor = NWPathMonitor()
        monitor = pathMonitor
        lastSatisfied = false
        lock.unlock()

        pathMonitor.pathUpdateHandler = { [weak self] path in
            guard let self else { return }
            let satisfied = path.status == .satisfied
            self.lock.lock()
            let shouldNotify = satisfied && !self.lastSatisfied
            self.lastSatisfied = satisfied
            let handler = self.handler
            self.lock.unlock()
            if shouldNotify {
                handler?()
            }
        }
        pathMonitor.start(queue: queue)
    }

    func stop() {
        lock.lock()
        let pathMonitor = monitor
        monitor = nil
        handler = nil
        lastSatisfied = false
        lock.unlock()
        pathMonitor?.cancel()
    }

    deinit {
        stop()
    }
}
