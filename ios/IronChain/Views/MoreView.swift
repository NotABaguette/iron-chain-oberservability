import SwiftUI

struct MoreView: View {
    @Environment(AppSession.self) private var session
    let zoom: Namespace.ID

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: DS.Space.l) {
                AccountCard()
                AdaptiveGrid {
                    tile(.fx, "دلار", "آزاد و نیما، شکاف نرخ", "dollarsign.circle.fill", DS.Palette.up)
                    tile(.codal, "کدال", "شمش فخوز، شرکت‌ها، گزارش‌ها", "doc.text.magnifyingglass", DS.Palette.series(3))
                    tile(.margins, "حاشیه سود", "حلقه‌های زنجیره و کالیبراسیون", "chart.bar.xaxis", DS.Palette.series(2))
                    tile(.balance, "تولید و مصرف", "آمار ملی و شرکت‌های بورسی", "chart.bar.fill", DS.Palette.ember)
                    if session.isEditor {
                        tile(.admin, "مدیریت داده", "فقط خواندنی در آیفون", "slider.horizontal.3", DS.Palette.series(4))
                    }
                    tile(.settings, "تنظیمات", "حساب، سرور، حافظه آفلاین", "gearshape.fill", Color.gray)
                }
                SectionTitle(title: "وضعیت داده‌ها", subtitle: "آخرین تاریخ هر منبع")
                FreshnessCard()
            }
            .padding(.horizontal, DS.Space.l)
            .padding(.bottom, DS.Space.xxxl)
        }
        .canvasBackground()
        .navigationTitle("بیشتر")
        .refreshable { await session.loadMeta() }
    }

    private func tile(_ route: MoreRoute, _ title: String, _ subtitle: String, _ symbol: String, _ color: Color) -> some View {
        NavigationLink(value: route) {
            VStack(alignment: .leading, spacing: DS.Space.m) {
                HStack {
                    SymbolBadge(symbol: symbol, color: color, size: 42)
                    Spacer()
                    Image(systemName: "chevron.left").font(.system(size: 13, weight: .semibold)).foregroundStyle(.tertiary)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.fa(.headline, weight: .bold)).foregroundStyle(.primary)
                    Text(subtitle).font(.fa(.caption)).foregroundStyle(.secondary).lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .card(padding: DS.Space.l, radius: DS.Radius.tile)
            .contentShape(RoundedRectangle(cornerRadius: DS.Radius.tile))
        }
        .buttonStyle(PressableStyle())
        .matchedTransitionSource(id: route, in: zoom)
    }
}

/// Subtle press-down scale for card buttons.
struct PressableStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed && !DS.Motion.reduce ? 0.97 : 1)
            .animation(DS.Motion.snappy, value: configuration.isPressed)
    }
}

private struct AccountCard: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        let name = session.me?.username ?? "—"
        HStack(spacing: DS.Space.m) {
            ZStack {
                Circle().fill(MeshBackdrop.gradient)
                Text(String(name.prefix(1)).uppercased())
                    .font(.system(size: 22, weight: .bold, design: .rounded))
                    .foregroundStyle(.white)
            }
            .frame(width: 54, height: 54)
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(name).font(.fa(.title3, weight: .bold))
                HStack(spacing: 6) {
                    Tag(text: Fmt.label(Fmt.roleLabel, session.me?.role.rawValue), color: DS.Palette.accent)
                    if session.isDemo {
                        Tag(text: "داده نمونه", color: DS.Palette.ember)
                    } else if let host = session.serverURL?.host {
                        Text(Fmt.isolate(host)).font(.fa(.caption)).foregroundStyle(.secondary).lineLimit(1)
                    }
                }
            }
            Spacer()
        }
        .card()
        .accessibilityElement(children: .combine)
    }
}

private struct FreshnessCard: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        VStack(spacing: 0) {
            let items = session.meta?.freshness ?? []
            if items.isEmpty {
                Text("هنوز اطلاعاتی دریافت نشده است").foregroundStyle(.secondary).padding(.vertical, DS.Space.s)
            }
            ForEach(Array(items.enumerated()), id: \.offset) { i, f in
                HStack(spacing: DS.Space.s) {
                    StatusDot(status: f.status)
                    Text(f.nameFa).font(.fa(.subheadline, weight: .medium))
                    Spacer()
                    Text(f.lastDate.map { Fmt.jDate($0) } ?? "بدون داده").font(.fa(.subheadline)).foregroundStyle(.secondary)
                }
                .padding(.vertical, 10)
                .accessibilityElement(children: .combine)
                if i < items.count - 1 { Divider() }
            }
        }
        .card(padding: DS.Space.l)
    }
}

struct SettingsView: View {
    @Environment(AppSession.self) private var session
    @State private var confirmLogout = false
    @State private var cacheCleared = false

    var body: some View {
        List {
            Section {
                AccountCard()
                    .listRowInsets(EdgeInsets())
                    .listRowBackground(Color.clear)
            }
            Section {
                Button(role: .destructive) { confirmLogout = true } label: {
                    Label("خروج از حساب", systemImage: "rectangle.portrait.and.arrow.forward")
                }
            }
            Section {
                if session.isDemo {
                    ValueRow(title: "حالت", value: "داده نمونه (بدون سرور)")
                } else {
                    ValueRow(title: "سرور", value: Fmt.isolate(session.serverURL?.absoluteString ?? Fmt.dash))
                }
                Button {
                    Task { await session.resetServer() }
                } label: {
                    Label(session.isDemo ? "اتصال به سرور واقعی" : "تغییر سرور", systemImage: "server.rack")
                }
                if !session.isDemo {
                    Button { Task { await session.startDemo() } } label: {
                        Label("امتحان داده نمونه", systemImage: "sparkles")
                    }
                }
            } header: {
                Text("سرور")
            } footer: {
                Text("نشست ورود (کوکی orechain_session) فقط در Keychain همین آیفون نگه داشته می‌شود.")
            }
            Section {
                Button {
                    session.clearCache()
                    DS.Motion.animate { cacheCleared = true }
                } label: {
                    Label(cacheCleared ? "پاک شد" : "پاک کردن داده‌های آفلاین", systemImage: cacheCleared ? "checkmark.circle.fill" : "trash")
                }
                .sensoryFeedback(.success, trigger: cacheCleared)
            } header: {
                Text("حافظه آفلاین")
            } footer: {
                Text("آخرین پاسخ هر صفحه ذخیره می‌شود تا بدون اینترنت هم دیده شود.")
            }
            Section("درباره") {
                ValueRow(title: "نسخه", value: Fmt.faDigits(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.0"))
                Text("قلم وزیرمتن، با مجوز SIL Open Font License 1.1 (Vazirmatn Project Authors).")
                    .font(.fa(.footnote)).foregroundStyle(.secondary)
            }
        }
        .scrollContentBackground(.hidden)
        .canvasBackground()
        .navigationTitle("تنظیمات")
        .confirmationDialog("از حساب خارج می‌شوید؟", isPresented: $confirmLogout, titleVisibility: .visible) {
            Button("خروج", role: .destructive) { Task { await session.logout() } }
        }
    }
}
