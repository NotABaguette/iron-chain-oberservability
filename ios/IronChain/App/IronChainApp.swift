import SwiftUI

@main
struct IronChainApp: App {
    @State private var session = AppSession()

    init() {
        ScreenshotMode.registerDefaults()
        Theme.configureAppearance()
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(session)
                .environment(\.layoutDirection, .rightToLeft)
                .environment(\.locale, Locale(identifier: "fa_IR"))
                .environment(\.calendar, Jalali.calendar)
                .font(.fa(.body))
                .tint(DS.Palette.accent)
        }
    }
}

struct RootView: View {
    @Environment(AppSession.self) private var session

    var body: some View {
        Group {
            switch session.phase {
            case .launching:
                LaunchView()
                    .task { await session.bootstrap() }
            case .onboarding:
                OnboardingView()
                    .transition(.opacity)
            case .login:
                LoginView()
                    .transition(.opacity)
            case .ready:
                MainTabView()
                    .transition(.opacity.combined(with: .scale(scale: 0.98)))
            }
        }
        .animation(DS.Motion.reduce ? nil : DS.Motion.smooth, value: session.phase)
        .preferredColorScheme(ScreenshotMode.appearance)
        .modifier(ScreenshotTypeSize())
    }
}

private struct ScreenshotTypeSize: ViewModifier {
    func body(content: Content) -> some View {
        if ScreenshotMode.largeType {
            content.dynamicTypeSize(.xxxLarge)
        } else {
            content
        }
    }
}

private struct LaunchView: View {
    var body: some View {
        ZStack {
            MeshBackdrop(animated: false).ignoresSafeArea()
            VStack(spacing: DS.Space.l) {
                AppMark(size: 84)
                ProgressView().tint(.white)
            }
        }
    }
}

struct MainTabView: View {
    @Environment(AppSession.self) private var session
    @State private var tab = ScreenshotMode.tab
    @State private var overviewPath: [String] = ScreenshotMode.screen == "overview-detail" ? ["billet"] : []
    @State private var morePath: [MoreRoute] = ScreenshotMode.morePath
    @State private var insightsPath: [InsightRoute] = ScreenshotMode.insightsPath
    @Namespace private var zoom

    var body: some View {
        TabView(selection: $tab) {
            Tab("تحلیل", systemImage: "sparkles.rectangle.stack", value: 0) {
                NavigationStack(path: $insightsPath) {
                    InsightsView()
                }
            }
            Tab("زنجیره", systemImage: "link", value: 1) {
                NavigationStack(path: $overviewPath) {
                    OverviewView(zoom: zoom)
                        .navigationDestination(for: String.self) { code in
                            ProductPriceView(code: code)
                                .navigationTransition(.zoom(sourceID: code, in: zoom))
                        }
                }
            }
            Tab("قیمت‌ها", systemImage: "chart.xyaxis.line", value: 2) {
                NavigationStack { PricesView() }
            }
            Tab("نسبت‌ها", systemImage: "divide.circle", value: 3) {
                NavigationStack { RatiosView() }
            }
            Tab("بیشتر", systemImage: "square.grid.2x2", value: 4) {
                NavigationStack(path: $morePath) {
                    MoreView(zoom: zoom)
                        .navigationDestination(for: MoreRoute.self) { route in
                            destination(route)
                        }
                }
            }
        }
        .minimizingTabBar()
        .overlay(alignment: .top) {
            if let note = session.offlineNote, !session.isDemo {
                OfflineBanner(text: note)
                    .transition(.move(edge: .top).combined(with: .opacity))
            }
        }
    }

    @ViewBuilder
    private func destination(_ route: MoreRoute) -> some View {
        switch route {
        case .fx: FxView().navigationTransition(.zoom(sourceID: route, in: zoom))
        case .codal: CodalView().navigationTransition(.zoom(sourceID: route, in: zoom))
        case .balance: BalanceView().navigationTransition(.zoom(sourceID: route, in: zoom))
        case .settings: SettingsView().navigationTransition(.zoom(sourceID: route, in: zoom))
        case .admin: AdminView().navigationTransition(.zoom(sourceID: route, in: zoom))
        case .adminRuns: CollectorRunsPage()
        case .margins: MarginsView().navigationTransition(.zoom(sourceID: route, in: zoom))
        }
    }
}

struct OfflineBanner: View {
    @Environment(AppSession.self) private var session
    let text: String
    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "icloud.slash").foregroundStyle(DS.Palette.warn)
            Text(text).lineLimit(1)
            Button("تلاش دوباره") { Task { await session.loadMeta() } }
                .font(.fa(.caption, weight: .bold))
        }
        .font(.fa(.caption))
        .padding(.horizontal, 14).padding(.vertical, 8)
        .glassCapsule()
        .padding(.horizontal, DS.Space.l)
        .padding(.top, 2)
        .accessibilityElement(children: .combine)
    }
}
