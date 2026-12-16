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
        }
    }
}

struct RootView: View {
    @Environment(AppSession.self) private var session

    var body: some View {
        Group {
            switch session.phase {
            case .launching:
                VStack(spacing: 16) {
                    AppMark(size: 72)
                    ProgressView()
                }
                .task { await session.bootstrap() }
            case .onboarding:
                OnboardingView()
            case .login:
                LoginView()
            case .ready:
                MainTabView()
            }
        }
        .animation(.easeInOut(duration: 0.2), value: session.phase)
    }
}

/// The brand mark from the web sidebar (a factory outline on the accent colour).
struct AppMark: View {
    var size: CGFloat = 56
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: size * 0.22).fill(Color.accentColor)
            Image(systemName: "building.2.fill")
                .resizable().scaledToFit()
                .foregroundStyle(.white)
                .padding(size * 0.22)
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

struct MainTabView: View {
    @Environment(AppSession.self) private var session
    @State private var tab = ScreenshotMode.tab
    @State private var overviewPath: [String] = ScreenshotMode.screen == "overview-detail" ? ["billet"] : []
    @State private var morePath: [MoreRoute] = ScreenshotMode.morePath

    var body: some View {
        TabView(selection: $tab) {
            NavigationStack(path: $overviewPath) {
                OverviewView()
                    .navigationDestination(for: String.self) { code in
                        ProductPriceView(code: code, name: session.meta?.productName(code) ?? code)
                    }
            }
                .tabItem { Label("زنجیره", systemImage: "link") }
                .tag(0)
            NavigationStack { PricesView() }
                .tabItem { Label("قیمت‌ها", systemImage: "chart.xyaxis.line") }
                .tag(1)
            NavigationStack { RatiosView() }
                .tabItem { Label("نسبت‌ها", systemImage: "percent") }
                .tag(2)
            NavigationStack { MarginsView() }
                .tabItem { Label("حاشیه سود", systemImage: "chart.bar.xaxis") }
                .tag(3)
            NavigationStack(path: $morePath) {
                MoreView()
                    .navigationDestination(for: MoreRoute.self) { route in
                        switch route {
                        case .fx: FxView()
                        case .codal: CodalView()
                        case .balance: BalanceView()
                        case .settings: SettingsView()
                        case .admin: AdminView()
                        case .adminRuns: CollectorRunsPage()
                        }
                    }
            }
                .tabItem { Label("بیشتر", systemImage: "ellipsis.circle") }
                .tag(4)
        }
        .overlay(alignment: .top) {
            if let note = session.offlineNote, !session.isDemo {
                OfflineBanner(text: note)
            }
        }
    }
}

struct OfflineBanner: View {
    @Environment(AppSession.self) private var session
    let text: String
    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "icloud.slash")
            Text(text).lineLimit(2)
            Spacer(minLength: 4)
            Button("تلاش") { Task { await session.loadMeta() } }
                .font(.fa(.caption, weight: .bold))
        }
        .font(.fa(.caption))
        .padding(.horizontal, 12).padding(.vertical, 6)
        .background(.orange.opacity(0.9), in: Capsule())
        .foregroundStyle(.white)
        .padding(.horizontal, 12)
        .padding(.top, 2)
        .accessibilityElement(children: .combine)
    }
}

/// The «بیشتر» tab: the remaining web pages, data management for editors, and settings.
struct MoreView: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        List {
            Section("داده‌ها") {
                NavigationLink { FxView() } label: { Label("دلار", systemImage: "dollarsign.circle") }
                NavigationLink { CodalView() } label: { Label("کدال", systemImage: "doc.text.magnifyingglass") }
                NavigationLink { BalanceView() } label: { Label("تولید و مصرف", systemImage: "chart.bar.doc.horizontal") }
            }
            if session.isEditor {
                Section {
                    NavigationLink { AdminView() } label: { Label("مدیریت داده", systemImage: "tray.full") }
                } header: {
                    Text("ویرایشگر")
                } footer: {
                    Text("در برنامه آیفون فقط خواندنی است؛ ویرایش از نسخه وب.")
                }
            }
            Section {
                NavigationLink { SettingsView() } label: { Label("تنظیمات", systemImage: "gearshape") }
            }
        }
        .navigationTitle("بیشتر")
    }
}
