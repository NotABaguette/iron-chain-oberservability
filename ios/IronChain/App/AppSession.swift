import Foundation
import Observation
import SwiftUI

/// App-wide state: server address, demo mode, the signed-in user, metadata and global controls.
@MainActor
@Observable
final class AppSession {
    enum Phase: Equatable {
        case launching
        case onboarding
        case login
        case ready(Me)
    }

    private enum Keys {
        static let server = "serverURL"
        static let demo = "demoMode"
        static let lastMe = "lastMe"
    }

    var phase: Phase = .launching
    var serverURL: URL?
    var isDemo = false
    var meta: Meta?
    var metaLoadedAt: Date?
    var metaFromCache = false
    var params = GlobalParams()
    /// The user's last offline message (shown as a banner when the server is unreachable).
    var offlineNote: String?

    let cache = ResponseCache()
    private(set) var source: DataSource = DemoDataSource()
    private var live: LiveClient?

    /// Server prefilled on first launch from the build setting IRONCHAIN_DEFAULT_SERVER (Info.plist).
    static var defaultServer: String {
        (Bundle.main.object(forInfoDictionaryKey: "IronChainDefaultServer") as? String)?
            .trimmingCharacters(in: .whitespaces) ?? ""
    }

    var me: Me? {
        if case let .ready(m) = phase { return m }
        return nil
    }

    var isEditor: Bool { me?.role == .editor }

    init() {
        let d = UserDefaults.standard
        isDemo = d.bool(forKey: Keys.demo)
        if let s = d.string(forKey: Keys.server) { serverURL = URL(string: s) }
    }

    // MARK: launch

    func bootstrap() async {
        if ScreenshotMode.active {
            if ScreenshotMode.screen == "onboarding" { phase = .onboarding; return }
            isDemo = true
            source = DemoDataSource()
            if ScreenshotMode.screen == "login" { phase = .login; return }
            phase = .ready(Me(username: "demo", role: .editor))
            await loadMeta()
            return
        }
        if isDemo {
            source = DemoDataSource()
            phase = .ready(Me(username: "demo", role: .editor))
            await loadMeta()
            return
        }
        guard let url = serverURL else { phase = .onboarding; return }
        let client = makeLive(url)
        guard client.hasSession else { phase = .login; return }
        do {
            let me = try await client.me()
            remember(me.value)
            phase = .ready(me.value)
            if me.fromCache { offlineNote = me.liveError }
        } catch let e as APIError {
            if e.status == 401 { phase = .login }
            else if let cached = lastMe { phase = .ready(cached); offlineNote = e.errorDescription }
            else { phase = .login }
        } catch {
            phase = .login
        }
        if case .ready = phase { await loadMeta() }
    }

    private func makeLive(_ url: URL) -> LiveClient {
        let c = LiveClient(base: url, cache: cache)
        c.onUnauthorized = { [weak self] in
            Task { @MainActor in self?.sessionExpired() }
        }
        live = c
        source = LiveDataSource(client: c)
        return c
    }

    private var lastMe: Me? {
        guard let d = UserDefaults.standard.data(forKey: Keys.lastMe) else { return nil }
        return try? JSONDecoder().decode(Me.self, from: d)
    }

    private func remember(_ me: Me?) {
        if let me, let d = try? JSONEncoder().encode(me) { UserDefaults.standard.set(d, forKey: Keys.lastMe) }
        else { UserDefaults.standard.removeObject(forKey: Keys.lastMe) }
    }

    // MARK: onboarding & login

    /// Saves a checked server. With open access (dev mode) the user is signed in directly.
    func useServer(_ url: URL, check: LiveClient.ServerCheck) async {
        UserDefaults.standard.set(url.absoluteString, forKey: Keys.server)
        UserDefaults.standard.set(false, forKey: Keys.demo)
        isDemo = false
        serverURL = url
        meta = nil
        _ = makeLive(url)
        switch check {
        case .needsLogin:
            phase = .login
        case let .openAccess(me):
            remember(me)
            phase = .ready(me)
            await loadMeta()
        }
    }

    func login(username: String, password: String) async throws {
        if isDemo {
            let me = try DemoDataSource.login(username: username, password: password)
            phase = .ready(me)
            await loadMeta()
            return
        }
        guard let url = serverURL else { phase = .onboarding; return }
        let client = live ?? makeLive(url)
        let me = try await client.login(username: username, password: password)
        remember(me)
        offlineNote = nil
        phase = .ready(me)
        await loadMeta()
    }

    func startDemo() async {
        UserDefaults.standard.set(true, forKey: Keys.demo)
        isDemo = true
        source = DemoDataSource()
        meta = nil
        params = GlobalParams()
        phase = .ready(Me(username: "demo", role: .editor))
        await loadMeta()
    }

    func logout() async {
        if !isDemo { await live?.logout() }
        remember(nil)
        meta = nil
        phase = isDemo ? .login : .login
    }

    /// Leaves demo mode or changes server: back to onboarding.
    func resetServer() async {
        if !isDemo { await live?.logout() }
        UserDefaults.standard.set(false, forKey: Keys.demo)
        isDemo = false
        remember(nil)
        meta = nil
        params = GlobalParams()
        phase = .onboarding
    }

    func sessionExpired() {
        guard !isDemo else { return }
        remember(nil)
        phase = .login
    }

    func clearCache() { cache.clear() }

    // MARK: meta

    func loadMeta() async {
        do {
            let m = try await source.meta()
            meta = m.value
            metaLoadedAt = m.fetchedAt
            metaFromCache = m.fromCache
            offlineNote = m.fromCache ? (m.liveError ?? "سرور در دسترس نیست") : nil
        } catch {
            offlineNote = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
    }

    var months: [String] {
        guard let m = meta else { return [] }
        return YM.range(m.months.min, m.months.max)
    }
}

/// The web app's global controls (unit, source, from, to, ref, method), shared by all pages.
@Observable
final class GlobalParams {
    static let defaultRangeMonths = 36

    var unit = "rial"
    var source = "ime"
    /// nil = default (last 36 months up to the latest month), like the web app.
    var from: String?
    var to: String?
    var ref = "codal_domestic"
    var method = "norm"

    func effectiveFrom(_ meta: Meta?) -> String? {
        if let from { return from }
        guard let meta else { return nil }
        return max(YM.add(meta.months.max, -(Self.defaultRangeMonths - 1)), meta.months.min)
    }

    func effectiveTo(_ meta: Meta?) -> String? { to ?? meta?.months.max }

    /// Quick ranges ending at the latest month: 12 months, 3 years, 5 years, all (0).
    func applyPreset(_ n: Int, meta: Meta?) {
        guard let meta else { return }
        to = nil
        if n == Self.defaultRangeMonths { from = nil; return }
        from = n == 0 ? meta.months.min : max(YM.add(meta.months.max, -(n - 1)), meta.months.min)
    }

    func activePreset(_ meta: Meta?) -> Int? {
        guard let meta, effectiveTo(meta) == meta.months.max else { return nil }
        for n in [3, 6, 12, Self.defaultRangeMonths, 60, 0] {
            let f = n == 0 ? meta.months.min : max(YM.add(meta.months.max, -(n - 1)), meta.months.min)
            if effectiveFrom(meta) == f { return n }
        }
        return nil
    }

    /// A short summary like «بورس کالا · ریال · آبان ۱۴۰۲ تا آذر ۱۴۰۵».
    func summary(_ meta: Meta?, show: Set<FilterKind>) -> String {
        var parts: [String] = []
        if show.contains(.source) {
            parts.append(meta?.sources.first { $0.code == source }?.nameFa ?? source)
        }
        if show.contains(.unit) { parts.append(Fmt.label(Fmt.unitLabel, unit)) }
        if show.contains(.method) { parts.append(Fmt.label(Fmt.methodLabel, method)) }
        if show.contains(.ref) { parts.append(Fmt.label(Fmt.refLabel, ref)) }
        if show.contains(.range) {
            parts.append(Fmt.jDate(effectiveFrom(meta)) + " تا " + Fmt.jDate(effectiveTo(meta)))
        }
        return parts.joined(separator: " · ")
    }
}

enum FilterKind: Hashable {
    case unit, source, range, ref, method
}
