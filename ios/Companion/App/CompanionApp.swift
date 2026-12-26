// SPDX-License-Identifier: Apache-2.0
import SwiftUI

@main
struct CompanionApp: App {
    @StateObject private var model = AppModel.live()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
        }
    }
}
