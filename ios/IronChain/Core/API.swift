import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

/// A GET request against /api. Query values that are nil or empty are dropped, like qs() in
/// frontend/src/api/client.ts; lists are joined with commas.
struct Endpoint: Hashable, Sendable {
    var path: String
    var query: [String: String] = [:]

    init(_ path: String, _ query: [String: String?] = [:]) {
        self.path = path
        var q: [String: String] = [:]
        for (k, v) in query { if let v, !v.isEmpty { q[k] = v } }
        self.query = q
    }

    /// Stable key used for the offline cache.
    var cacheKey: String {
        let qs = query.keys.sorted().map { "\($0)=\(query[$0] ?? "")" }.joined(separator: "&")
        return qs.isEmpty ? path : path + "?" + qs
    }

    func url(base: URL) -> URL? {
        var comps = URLComponents(url: base.appendingPathComponent("api" + path), resolvingAgainstBaseURL: false)
        if !query.isEmpty {
            comps?.queryItems = query.keys.sorted().map { URLQueryItem(name: $0, value: query[$0]) }
        }
        return comps?.url
    }
}

enum APIError: LocalizedError, Equatable {
    case http(Int, String)
    case offline(String)
    case decoding(String)
    case badServer

    var status: Int? {
        if case let .http(s, _) = self { return s }
        return nil
    }

    var errorDescription: String? {
        switch self {
        case let .http(_, d): return d
        case let .offline(d): return d
        case let .decoding(d): return "پاسخ سرور قابل خواندن نبود (" + d + ")"
        case .badServer: return "آدرس سرور تنظیم نشده یا نادرست است."
        }
    }

    /// Maps URLSession errors to Persian messages, with hints for ATS and certificates.
    static func from(_ error: Error) -> APIError {
        if let e = error as? APIError { return e }
        guard let u = error as? URLError else { return .offline("ارتباط با سرور برقرار نشد") }
        switch u.code {
        case .appTransportSecurityRequiresSecureConnection:
            return .offline("اتصال بدون HTTPS را iOS مسدود کرد. از آدرس https استفاده کنید یا نسخه «allow-http» برنامه را نصب کنید (راهنما: ios/README.md).")
        case .serverCertificateUntrusted, .serverCertificateHasBadDate, .serverCertificateNotYetValid,
             .serverCertificateHasUnknownRoot, .secureConnectionFailed, .clientCertificateRejected:
            return .offline("گواهی HTTPS سرور معتبر نیست. یک گواهی معتبر (مثلاً Let's Encrypt یا tailscale serve) لازم است.")
        case .cannotFindHost, .dnsLookupFailed:
            return .offline("نام سرور پیدا نشد. آدرس را بررسی کنید.")
        case .cannotConnectToHost:
            return .offline("سرور در دسترس نیست (اتصال رد شد).")
        case .timedOut:
            return .offline("پاسخ سرور دیر رسید.")
        case .notConnectedToInternet, .networkConnectionLost, .dataNotAllowed:
            return .offline("اینترنت در دسترس نیست.")
        default:
            return .offline("ارتباط با سرور برقرار نشد")
        }
    }
}

/// A response with where it came from and when.
struct Loaded<T> {
    var value: T
    var fetchedAt: Date
    var fromCache: Bool
    /// Set when a cached copy is shown because the live request failed.
    var liveError: String? = nil
}

enum API {
    static var decoder: JSONDecoder {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }

    static func decode<T: Decodable>(_ type: T.Type, from data: Data) throws -> T {
        do {
            return try decoder.decode(T.self, from: data)
        } catch let DecodingError.keyNotFound(key, ctx) {
            throw APIError.decoding("کلید " + key.stringValue + " در " + ctx.codingPath.map(\.stringValue).joined(separator: "."))
        } catch let DecodingError.typeMismatch(_, ctx) {
            throw APIError.decoding("نوع " + ctx.codingPath.map(\.stringValue).joined(separator: "."))
        } catch let DecodingError.valueNotFound(_, ctx) {
            throw APIError.decoding("مقدار " + ctx.codingPath.map(\.stringValue).joined(separator: "."))
        } catch {
            throw APIError.decoding(String(describing: error).prefix(120).description)
        }
    }

    /// The server's Persian «detail» for an error response. FastAPI validation errors carry a list
    /// (`[{"msg": ...}]`); anything unreadable falls back to a Persian message for the status.
    static func errorDetail(_ data: Data, status: Int) -> String {
        if let b = try? JSONDecoder().decode(APIErrorBody.self, from: data), !b.detail.isEmpty { return b.detail }
        if let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            if let list = obj["detail"] as? [[String: Any]], let msg = list.first?["msg"] as? String, !msg.isEmpty {
                return "ورودی نامعتبر است (" + msg + ")"
            }
            if let msg = obj["message"] as? String, !msg.isEmpty { return msg }
        }
        switch status {
        case 401: return "ابتدا وارد شوید."
        case 403: return "دسترسی به این بخش را ندارید."
        case 404: return "پیدا نشد."
        case 409: return "این کار قبلاً انجام شده یا مهلتش تمام شده است."
        case 422: return "ورودی نامعتبر است."
        case 500...: return "خطای سرور (" + Fmt.faDigits(status) + ")"
        default: return "خطا (" + Fmt.faDigits(status) + ")"
        }
    }

    /// Normalises what the user typed: adds https:// when no scheme, drops trailing "/" and "/api".
    static func normalizeServer(_ raw: String) -> URL? {
        var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty else { return nil }
        if s.contains("://") && !s.lowercased().hasPrefix("http://") && !s.lowercased().hasPrefix("https://") { return nil }
        if !s.lowercased().hasPrefix("http://") && !s.lowercased().hasPrefix("https://") { s = "https://" + s }
        while s.hasSuffix("/") { s.removeLast() }
        if s.lowercased().hasSuffix("/api") { s.removeLast(4) }
        while s.hasSuffix("/") { s.removeLast() }
        guard let url = URL(string: s), let host = url.host, !host.isEmpty,
              let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https" else { return nil }
        return url
    }
}

/// Last good response per endpoint, on disk (Caches/api-cache), keyed by server + endpoint.
final class ResponseCache: @unchecked Sendable {
    private let dir: URL
    private let queue = DispatchQueue(label: "ironchain.cache")

    init(folder: String = "api-cache") {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
        dir = base.appendingPathComponent(folder, isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }

    private func file(_ key: String) -> URL {
        // A filesystem-safe name: hex of the UTF-8 bytes would be long, so use a stable FNV-1a hash.
        var h: UInt64 = 0xcbf29ce484222325
        for b in key.utf8 { h = (h ^ UInt64(b)) &* 0x100000001b3 }
        return dir.appendingPathComponent(String(h, radix: 16) + ".json")
    }

    func store(_ data: Data, for key: String) {
        queue.sync { try? data.write(to: file(key), options: .atomic) }
    }

    func load(_ key: String) -> (Data, Date)? {
        queue.sync {
            let f = file(key)
            guard let d = try? Data(contentsOf: f) else { return nil }
            let date = (try? f.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? Date.distantPast
            return (d, date)
        }
    }

    func clear() {
        queue.sync {
            try? FileManager.default.removeItem(at: dir)
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        }
    }
}

/// HTTP client for the real backend. Authentication is the Starlette session cookie
/// «orechain_session» set by POST /api/login (HTTP-only, SameSite=Lax, 7 days). The app keeps the
/// cookie in the Keychain and sends it explicitly, so it survives restarts and is not shared
/// with other URLSession users.
final class LiveClient: @unchecked Sendable {
    static let cookieName = "orechain_session"

    let base: URL
    let cache: ResponseCache
    private let session: URLSession
    private let keychainAccount: String
    /// Called on 401 for a request that carried a session (the session expired or was revoked).
    var onUnauthorized: (@Sendable () -> Void)?

    init(base: URL, cache: ResponseCache) {
        self.base = base
        self.cache = cache
        let cfg = URLSessionConfiguration.default
        cfg.httpShouldSetCookies = false
        cfg.httpCookieAcceptPolicy = .never
        cfg.httpCookieStorage = nil
        cfg.urlCache = nil
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        cfg.timeoutIntervalForRequest = 25
        #if !os(Linux)
        cfg.waitsForConnectivity = false
        #endif
        session = URLSession(configuration: cfg)
        keychainAccount = "session:" + base.absoluteString
    }

    var sessionCookie: String? {
        get { Keychain.read(account: keychainAccount) }
        set {
            if let newValue, !newValue.isEmpty { Keychain.save(newValue, account: keychainAccount) }
            else { Keychain.delete(account: keychainAccount) }
        }
    }

    var hasSession: Bool { sessionCookie != nil }

    private func request(_ url: URL, method: String, body: Data? = nil) -> URLRequest {
        var r = URLRequest(url: url)
        r.httpMethod = method
        r.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            r.httpBody = body
            r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        if let c = sessionCookie { r.setValue(LiveClient.cookieName + "=" + c, forHTTPHeaderField: "Cookie") }
        return r
    }

    /// Reads Set-Cookie and updates or removes the stored session.
    private func absorbCookies(_ resp: HTTPURLResponse, url: URL) {
        var fields: [String: String] = [:]
        for (k, v) in resp.allHeaderFields {
            if let k = k as? String, let v = v as? String { fields[k] = v }
        }
        let cookies = HTTPCookie.cookies(withResponseHeaderFields: fields, for: url)
        guard let c = cookies.first(where: { $0.name == LiveClient.cookieName }) else { return }
        if let exp = c.expiresDate, exp < Date() { sessionCookie = nil; return }
        if c.value.isEmpty || c.value == "null" { sessionCookie = nil } else { sessionCookie = c.value }
    }

    /// Raw call: returns body data or throws APIError with the server's Persian «detail».
    func send(_ method: String, path: String, query: [String: String?] = [:], body: Data? = nil) async throws -> Data {
        let ep = Endpoint(path, query)
        guard let url = ep.url(base: base) else { throw APIError.badServer }
        let hadSession = hasSession
        let result: (Data, URLResponse)
        do {
            result = try await session.data(for: request(url, method: method, body: body))
        } catch {
            throw APIError.from(error)
        }
        let (data, resp) = result
        guard let http = resp as? HTTPURLResponse else { throw APIError.offline("پاسخ نامعتبر از سرور") }
        absorbCookies(http, url: url)
        guard (200..<300).contains(http.statusCode) else {
            let detail = API.errorDetail(data, status: http.statusCode)
            if http.statusCode == 401 && hadSession && path != "/login" {
                sessionCookie = nil
                onUnauthorized?()
            }
            throw APIError.http(http.statusCode, detail)
        }
        return data
    }

    /// GET with the offline cache: a fresh response is stored; when the network or server fails
    /// (not 4xx), the last stored copy is returned with fromCache = true.
    func get<T: Decodable>(_ ep: Endpoint, as type: T.Type = T.self) async throws -> Loaded<T> {
        let key = base.absoluteString + "|" + ep.cacheKey
        do {
            let data = try await send("GET", path: ep.path, query: ep.query.mapValues { Optional($0) })
            let value = try API.decode(T.self, from: data)
            cache.store(data, for: key)
            return Loaded(value: value, fetchedAt: Date(), fromCache: false)
        } catch let err as APIError {
            let serverSide: Bool = {
                if case .offline = err { return true }
                if let s = err.status, s >= 500 { return true }
                return false
            }()
            if serverSide, let cached = cache.load(key), let value = try? API.decode(T.self, from: cached.0) {
                return Loaded(value: value, fetchedAt: cached.1, fromCache: true, liveError: err.errorDescription)
            }
            throw err
        }
    }

    /// POST with a JSON body, decoding the JSON answer. Never cached; 401 signs out (see send),
    /// 404 / 409 / 422 throw APIError.http with the server's Persian «detail».
    func post<T: Decodable, B: Encodable>(_ path: String, body: B, as type: T.Type = T.self) async throws -> T {
        let data = try JSONEncoder().encode(body)
        let out = try await send("POST", path: path, body: data)
        return try API.decode(T.self, from: out)
    }

    // MARK: session

    func login(username: String, password: String) async throws -> Me {
        struct Body: Encodable { let username: String; let password: String }
        let body = try JSONEncoder().encode(Body(username: username, password: password))
        let data = try await send("POST", path: "/login", body: body)
        return try API.decode(Me.self, from: data)
    }

    func logout() async {
        _ = try? await send("POST", path: "/logout")
        sessionCookie = nil
    }

    func me() async throws -> Loaded<Me> { try await get(Endpoint("/me")) }

    enum ServerCheck: Equatable {
        case needsLogin      // 401 with the API's JSON «detail»
        case openAccess(Me)  // ORECHAIN_DEV_NO_AUTH on a loopback server
    }

    /// Validity check for a server address: GET /api/me must answer like the orechain API.
    static func check(_ base: URL) async throws -> ServerCheck {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.httpShouldSetCookies = false
        cfg.timeoutIntervalForRequest = 15
        let s = URLSession(configuration: cfg)
        guard let url = Endpoint("/me").url(base: base) else { throw APIError.badServer }
        var r = URLRequest(url: url)
        r.setValue("application/json", forHTTPHeaderField: "Accept")
        let result: (Data, URLResponse)
        do { result = try await s.data(for: r) } catch { throw APIError.from(error) }
        let (data, resp) = result
        guard let http = resp as? HTTPURLResponse else { throw APIError.badServer }
        if http.statusCode == 401, (try? JSONDecoder().decode(APIErrorBody.self, from: data)) != nil {
            return .needsLogin
        }
        if http.statusCode == 200, let me = try? API.decode(Me.self, from: data) {
            return .openAccess(me)
        }
        throw APIError.http(http.statusCode, "این آدرس، سرور «پایش زنجیره فولاد» نیست (پاسخ " + Fmt.faDigits(http.statusCode) + "). آدرس پایه سرور را بدون /api وارد کنید.")
    }
}
