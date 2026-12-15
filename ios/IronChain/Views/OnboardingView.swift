import SwiftUI

/// First launch: server address with a validity check (GET /api/me must answer like the
/// orechain API), or demo mode with the web app's sample data.
struct OnboardingView: View {
    @Environment(AppSession.self) private var session
    @State private var address = ""
    @State private var checking = false
    @State private var error: String?
    @State private var ok: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 10) {
                        AppMark(size: 60)
                        Text("پایش زنجیره فولاد").font(.fa(.title2, weight: .bold))
                        Text("سنگ آهن تا محصول نهایی — قیمت‌ها، نسبت‌ها، حاشیه سود، دلار و کدال روی آیفون.")
                            .foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 6)
                }
                .listRowBackground(Color.clear)

                Section {
                    TextField("https://orechain.example.com", text: $address)
                        .keyboardType(.URL)
                        .textContentType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .environment(\.layoutDirection, .leftToRight)
                        .multilineTextAlignment(.leading)
                        .onSubmit { Task { await check() } }
                    Button {
                        Task { await check() }
                    } label: {
                        HStack {
                            if checking { ProgressView() }
                            Text(checking ? "در حال بررسی…" : "بررسی و ادامه")
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(checking || address.trimmingCharacters(in: .whitespaces).isEmpty)
                    if let error {
                        Label(error, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red)
                    }
                    if let ok {
                        Label(ok, systemImage: "checkmark.seal.fill").foregroundStyle(.green)
                    }
                } header: {
                    Text("آدرس سرور")
                } footer: {
                    Text("همان آدرسی که داشبورد وب را در مرورگر باز می‌کند (بدون /api). از آیفون باید با HTTPS در دسترس باشد؛ برای آدرس‌های شبکه محلی یا Tailscale راهنمای ios/README.md را ببینید.")
                }

                Section {
                    Button {
                        Task { await session.startDemo() }
                    } label: {
                        Label("امتحان با داده نمونه (بدون سرور)", systemImage: "sparkles")
                    }
                } footer: {
                    Text("همان داده نمونه نسخه وب (mock). هر وقت خواستید از تنظیمات به سرور واقعی وصل شوید.")
                }
            }
            .navigationTitle("خوش آمدید")
            .onAppear {
                if address.isEmpty {
                    address = session.serverURL?.absoluteString ?? AppSession.defaultServer
                }
            }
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
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 8) {
                        AppMark(size: 52)
                        Text("ورود").font(.fa(.title2, weight: .bold))
                        if session.isDemo {
                            Text("حالت نمایشی: هر نام و گذرواژه‌ای پذیرفته می‌شود؛ نام‌هایی که با viewer شروع شوند نقش بیننده می‌گیرند.")
                                .foregroundStyle(.secondary)
                        } else if let host = session.serverURL?.host {
                            Text("سرور: " + host).foregroundStyle(.secondary)
                        }
                    }
                }
                .listRowBackground(Color.clear)

                Section {
                    TextField("نام کاربری", text: $username)
                        .textContentType(.username)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .focused($focus, equals: .user)
                        .submitLabel(.next)
                        .onSubmit { focus = .pass }
                    SecureField("گذرواژه", text: $password)
                        .textContentType(.password)
                        .focused($focus, equals: .pass)
                        .submitLabel(.go)
                        .onSubmit { Task { await submit() } }
                }

                Section {
                    Button {
                        Task { await submit() }
                    } label: {
                        HStack {
                            if busy { ProgressView() }
                            Text("ورود").frame(maxWidth: .infinity)
                        }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(busy || username.isEmpty || password.isEmpty)
                    if let error {
                        Label(error, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red)
                    }
                }

                Section {
                    Button("تغییر سرور یا حالت نمایشی") { Task { await session.resetServer() } }
                }
            }
            .navigationTitle("پایش زنجیره فولاد")
            .navigationBarTitleDisplayMode(.inline)
            .onAppear { focus = .user }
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

struct SettingsView: View {
    @Environment(AppSession.self) private var session
    @State private var confirmLogout = false
    @State private var cacheCleared = false

    var body: some View {
        List {
            Section("حساب") {
                if let me = session.me {
                    ValueRow(title: "کاربر", value: me.username)
                    ValueRow(title: "نقش", value: Fmt.label(Fmt.roleLabel, me.role.rawValue))
                }
                Button("خروج از حساب", role: .destructive) { confirmLogout = true }
            }
            Section {
                if session.isDemo {
                    ValueRow(title: "حالت", value: "داده نمونه (بدون سرور)")
                } else {
                    ValueRow(title: "سرور", value: session.serverURL?.absoluteString ?? Fmt.dash)
                }
                Button(session.isDemo ? "اتصال به سرور واقعی" : "تغییر سرور") {
                    Task { await session.resetServer() }
                }
                if !session.isDemo {
                    Button("امتحان داده نمونه") { Task { await session.startDemo() } }
                }
            } header: {
                Text("سرور")
            } footer: {
                Text("نشست ورود (کوکی orechain_session) فقط در Keychain همین آیفون نگه داشته می‌شود.")
            }
            Section {
                Button("پاک کردن داده‌های ذخیره‌شده آفلاین") {
                    session.clearCache()
                    cacheCleared = true
                }
                if cacheCleared { Text("پاک شد.").foregroundStyle(.secondary) }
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
        .navigationTitle("تنظیمات")
        .confirmationDialog("از حساب خارج می‌شوید؟", isPresented: $confirmLogout, titleVisibility: .visible) {
            Button("خروج", role: .destructive) { Task { await session.logout() } }
        }
    }
}
