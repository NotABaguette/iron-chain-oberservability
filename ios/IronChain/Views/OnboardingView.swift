import SwiftUI

/// Hero illustration: the steel chain as glass-like stations on a flowing path.
struct ChainHero: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var appeared = ScreenshotMode.active
    private let stations: [(String, String)] = [
        ("mountain.2.fill", "سنگ آهن"), ("circle.hexagongrid.fill", "گندله"),
        ("flame.fill", "آهن اسفنجی"), ("rectangle.stack.fill", "شمش"), ("square.stack.3d.up.fill", "میلگرد"),
    ]

    var body: some View {
        VStack(spacing: DS.Space.l) {
            HStack(spacing: 0) {
                ForEach(Array(stations.enumerated()), id: \.offset) { i, s in
                    if i > 0 {
                        Capsule()
                            .fill(LinearGradient(colors: [.white.opacity(0.15), .white.opacity(0.55)], startPoint: .trailing, endPoint: .leading))
                            .frame(height: 2)
                            .frame(maxWidth: .infinity)
                    }
                    station(s.0, highlight: i == 3)
                        .scaleEffect(appeared ? 1 : 0.6)
                        .opacity(appeared ? 1 : 0)
                        .animation(reduceMotion ? nil : DS.Motion.spring.delay(Double(i) * 0.07), value: appeared)
                }
            }
            .padding(.horizontal, DS.Space.s)
            miniChart
                .opacity(appeared ? 1 : 0)
                .offset(y: appeared ? 0 : 12)
                .animation(reduceMotion ? nil : DS.Motion.smooth.delay(0.35), value: appeared)
        }
        .onAppear { appeared = true }
        .accessibilityHidden(true)
    }

    private func station(_ symbol: String, highlight: Bool) -> some View {
        Image(systemName: symbol)
            .font(.system(size: highlight ? 22 : 17, weight: .semibold))
            .foregroundStyle(.white)
            .frame(width: highlight ? 54 : 44, height: highlight ? 54 : 44)
            .background {
                Circle().fill(highlight ? AnyShapeStyle(DS.Palette.ember.gradient) : AnyShapeStyle(Color.white.opacity(0.14)))
            }
            .overlay(Circle().strokeBorder(.white.opacity(0.35), lineWidth: 0.8))
            .shadow(color: highlight ? DS.Palette.ember.opacity(0.6) : .clear, radius: 12)
    }

    private var miniChart: some View {
        let v: [Double?] = [40, 42, 41, 45, 47, 46, 52, 55, 53, 58, 63, 61, 66, 70]
        return HStack(spacing: DS.Space.m) {
            VStack(alignment: .leading, spacing: 2) {
                Text("شمش مرجع").font(.fa(.caption2)).foregroundStyle(.white.opacity(0.7))
                Text("۷۰٫۴").font(.num(22, weight: .black)).foregroundStyle(.white)
                Text("▲ ۴٫۶٪").font(.fa(.caption2, weight: .bold)).foregroundStyle(Color(red: 0.45, green: 0.95, blue: 0.7))
            }
            Sparkline(values: v, color: .white, height: 44, lineWidth: 2)
        }
        .padding(DS.Space.m)
        .background(.white.opacity(0.10), in: RoundedRectangle(cornerRadius: DS.Radius.tile, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: DS.Radius.tile, style: .continuous).strokeBorder(.white.opacity(0.18), lineWidth: 0.8))
        .frame(maxWidth: 300)
    }
}

/// Shared layout: mesh backdrop, hero on top, a sheet-like card at the bottom.
private struct WelcomeScaffold<Hero: View, Card: View>: View {
    @ViewBuilder var hero: Hero
    @ViewBuilder var card: Card

    var body: some View {
        ZStack {
            MeshBackdrop().ignoresSafeArea()
            ScrollView {
                VStack(spacing: DS.Space.xxl) {
                    hero
                        .padding(.top, DS.Space.xxxl)
                        .padding(.horizontal, DS.Space.xl)
                        .environment(\.colorScheme, .dark)
                    card
                        .padding(DS.Space.xl)
                        .background {
                            RoundedRectangle(cornerRadius: DS.Radius.sheet, style: .continuous)
                                .fill(DS.Palette.surface)
                                .shadow(color: .black.opacity(0.25), radius: 30, y: 10)
                        }
                        .padding(.horizontal, DS.Space.m)
                        .padding(.bottom, DS.Space.m)
                }
                .frame(maxWidth: 560)
                .frame(maxWidth: .infinity)
            }
            .scrollBounceBehavior(.basedOnSize)
            .scrollDismissesKeyboard(.interactively)
        }
    }
}

private struct FieldShell<Content: View>: View {
    let symbol: String
    @ViewBuilder var content: Content
    var body: some View {
        HStack(spacing: DS.Space.m) {
            Image(systemName: symbol).foregroundStyle(DS.Palette.accent).frame(width: 22)
            content
        }
        .font(.fa(.body))
        .padding(.horizontal, DS.Space.l)
        .frame(minHeight: 52)
        .background(DS.Palette.fill, in: RoundedRectangle(cornerRadius: DS.Radius.control, style: .continuous))
    }
}

private struct Message: View {
    let text: String
    let ok: Bool
    var body: some View {
        Label(text, systemImage: ok ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
            .font(.fa(.footnote, weight: .medium))
            .foregroundStyle(ok ? DS.Palette.up : DS.Palette.down)
            .frame(maxWidth: .infinity, alignment: .leading)
            .transition(.opacity.combined(with: .move(edge: .top)))
    }
}

struct OnboardingView: View {
    @Environment(AppSession.self) private var session
    @State private var address = ""
    @State private var checking = false
    @State private var error: String?
    @State private var ok: String?

    var body: some View {
        WelcomeScaffold {
            VStack(spacing: DS.Space.xl) {
                ChainHero()
                VStack(spacing: DS.Space.s) {
                    Text("پایش زنجیره فولاد")
                        .font(.num(34, weight: .black, relativeTo: .largeTitle))
                        .foregroundStyle(.white)
                        .multilineTextAlignment(.center)
                    Text("از سنگ آهن تا میلگرد — قیمت، نسبت، حاشیه سود، دلار و کدال در یک نگاه.")
                        .font(.fa(.callout))
                        .foregroundStyle(.white.opacity(0.78))
                        .multilineTextAlignment(.center)
                }
            }
        } card: {
            VStack(alignment: .leading, spacing: DS.Space.m) {
                Text("اتصال به سرور").font(.fa(.headline, weight: .bold))
                FieldShell(symbol: "globe") {
                    TextField("https://orechain.example.com", text: $address)
                        .keyboardType(.URL)
                        .textContentType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.go)
                        .environment(\.layoutDirection, .leftToRight)
                        .multilineTextAlignment(.leading)
                        .onSubmit { Task { await check() } }
                        .accessibilityLabel("آدرس سرور")
                }
                if let error { Message(text: error, ok: false) }
                if let ok { Message(text: ok, ok: true) }
                Button { Task { await check() } } label: {
                    HStack(spacing: 8) {
                        if checking { ProgressView().tint(.white) }
                        Text(checking ? "در حال بررسی…" : "ادامه").font(.fa(.headline, weight: .bold))
                    }
                    .frame(maxWidth: .infinity)
                }
                .primaryButtonStyle()
                .disabled(checking || address.trimmingCharacters(in: .whitespaces).isEmpty)
                Button { Task { await session.startDemo() } } label: {
                    Label("امتحان با داده نمونه", systemImage: "sparkles")
                        .font(.fa(.subheadline, weight: .semibold))
                        .frame(maxWidth: .infinity)
                }
                .secondaryButtonStyle()
                Text("همان آدرس داشبورد وب (بدون ‎/api‎). از آیفون باید با HTTPS در دسترس باشد؛ برای شبکه محلی یا Tailscale راهنمای README را ببینید.")
                    .font(.fa(.caption))
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .animation(DS.Motion.reduce ? nil : DS.Motion.snappy, value: error)
            .animation(DS.Motion.reduce ? nil : DS.Motion.snappy, value: ok)
        }
        .sensoryFeedback(.error, trigger: error) { _, new in new != nil }
        .sensoryFeedback(.success, trigger: ok) { _, new in new != nil }
        .onAppear {
            if address.isEmpty { address = session.serverURL?.absoluteString ?? AppSession.defaultServer }
        }
    }

    private func check() async {
        error = nil
        ok = nil
        guard let url = API.normalizeServer(address) else {
            error = "آدرس معتبر نیست. نمونه: https://orechain.example.com"
            return
        }
        checking = true
        defer { checking = false }
        do {
            let result = try await LiveClient.check(url)
            ok = "سرور پیدا شد: " + (url.host ?? "")
            await session.useServer(url, check: result)
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
    }
}

struct LoginView: View {
    @Environment(AppSession.self) private var session
    @State private var username = ""
    @State private var password = ""
    @State private var busy = false
    @State private var error: String?
    @FocusState private var focus: Field?
    enum Field { case user, pass }

    var body: some View {
        WelcomeScaffold {
            VStack(spacing: DS.Space.l) {
                AppMark(size: 76)
                Text("خوش برگشتید")
                    .font(.num(32, weight: .black, relativeTo: .largeTitle))
                    .foregroundStyle(.white)
                Group {
                    if session.isDemo {
                        Text("حالت نمایشی — هر نام و گذرواژه‌ای پذیرفته می‌شود.")
                    } else if let host = session.serverURL?.host {
                        Text("سرور: " + Fmt.isolate(host))
                    }
                }
                .font(.fa(.callout))
                .foregroundStyle(.white.opacity(0.78))
                .multilineTextAlignment(.center)
            }
        } card: {
            VStack(alignment: .leading, spacing: DS.Space.m) {
                Text("ورود به حساب").font(.fa(.headline, weight: .bold))
                FieldShell(symbol: "person.fill") {
                    TextField("نام کاربری", text: $username)
                        .textContentType(.username)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .focused($focus, equals: .user)
                        .submitLabel(.next)
                        .onSubmit { focus = .pass }
                }
                FieldShell(symbol: "key.fill") {
                    SecureField("گذرواژه", text: $password)
                        .textContentType(.password)
                        .focused($focus, equals: .pass)
                        .submitLabel(.go)
                        .onSubmit { Task { await submit() } }
                }
                if let error { Message(text: error, ok: false) }
                Button { Task { await submit() } } label: {
                    HStack(spacing: 8) {
                        if busy { ProgressView().tint(.white) }
                        Text("ورود").font(.fa(.headline, weight: .bold))
                    }
                    .frame(maxWidth: .infinity)
                }
                .primaryButtonStyle()
                .disabled(busy || username.isEmpty || password.isEmpty)
                if session.isDemo {
                    Text("نام‌هایی که با viewer شروع شوند نقش «بیننده» می‌گیرند.")
                        .font(.fa(.caption)).foregroundStyle(.secondary)
                }
                Button("تغییر سرور یا حالت نمایشی") { Task { await session.resetServer() } }
                    .font(.fa(.subheadline, weight: .medium))
                    .frame(maxWidth: .infinity)
                    .padding(.top, DS.Space.xs)
            }
            .animation(DS.Motion.reduce ? nil : DS.Motion.snappy, value: error)
        }
        .sensoryFeedback(.error, trigger: error) { _, new in new != nil }
        .onAppear {
            // No auto-focus in screenshot mode, so the keyboard (and its tips) stay hidden.
            if !ScreenshotMode.active { focus = .user }
        }
    }

    private func submit() async {
        guard !busy else { return }
        busy = true
        error = nil
        defer { busy = false }
        do {
            try await session.login(username: username, password: password)
            password = ""
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
    }
}
