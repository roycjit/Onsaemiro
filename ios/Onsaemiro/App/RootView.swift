// SPDX-License-Identifier: Apache-2.0
import SwiftUI

struct RootView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        Group {
            if model.isPaired {
                MainTabsView()
            } else {
                OnboardingView()
            }
        }
        .onAppear {
            model.startMonitoring()
        }
        .onChange(of: scenePhase) { _, newPhase in
            guard newPhase == .active else { return }
            Task { await model.onBecameActive() }
        }
        .task {
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(30))
                if Task.isCancelled { break }
                await model.periodicTick()
            }
        }
    }
}

struct MainTabsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var showingReconnect = false

    var body: some View {
        TabView {
            CaptureView()
                .tabItem { Label("Capture", systemImage: "mic.fill") }
            QuickChatView()
                .tabItem { Label("Ask", systemImage: "text.bubble") }
            PackView()
                .tabItem { Label("Offline", systemImage: "shippingbox") }
            SettingsView()
                .tabItem { Label("Settings", systemImage: "gearshape") }
        }
        .safeAreaInset(edge: .top, spacing: 0) {
            if model.needsReconnect {
                ReconnectBanner {
                    showingReconnect = true
                }
            }
        }
        .sheet(isPresented: $showingReconnect) {
            PairingView(title: "Reconnect your Mac", initialBase: model.baseOrigin ?? "")
        }
    }
}

private struct ReconnectBanner: View {
    let onReconnect: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label {
                Text("Mac connection lost. Reconnect to sync and send Captures.")
                    .font(.subheadline)
            } icon: {
                Image(systemName: "exclamationmark.triangle.fill")
                    .foregroundStyle(.orange)
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            Button(action: onReconnect) {
                Text("Reconnect")
                    .fontWeight(.semibold)
                    .frame(minWidth: 88, minHeight: 44)
            }
            .buttonStyle(.borderedProminent)
            .accessibilityHint("Opens pairing to reconnect your Mac")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.yellow.opacity(0.18))
        .overlay(alignment: .bottom) {
            Divider()
        }
    }
}
