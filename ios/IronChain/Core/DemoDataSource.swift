import Foundation

/// Demo mode: serves the web app's mock data (frontend/src/api/mock.ts, exported to
/// Resources/DemoData/demo.json by ios/tools/gen-demo-data.mjs). Responses were generated for every
/// combination of the global controls; ranges, product lists and filters are applied here the
/// same way the mock does. The ratio matrix and pair are computed from the monthly rial prices
/// with the mock's own formula (a ÷ b, 4 decimals).
final class DemoDataSource: DataSource {
    private let raw: [String: Any]
    private var dataCache: [String: Data] = [:]
    private let lock = NSLock()
    var isDemo: Bool { true }

    init(bundle: Bundle = Bundle(for: DemoDataSource.self)) {
        let url = bundle.url(forResource: "demo", withExtension: "json")
        let data = url.flatMap { try? Data(contentsOf: $0) } ?? Data("{}".utf8)
        raw = ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any]) ?? [:]
    }

    var keys: [String] { Array(raw.keys) }

    func data(_ key: String) throws -> Data {
        lock.lock(); defer { lock.unlock() }
        if let d = dataCache[key] { return d }
        guard let obj = raw[key] else { throw APIError.http(404, "داده نمونه برای این بخش نیست (" + key + ")") }
        let d = try JSONSerialization.data(withJSONObject: obj)
        dataCache[key] = d
        return d
    }

    func decoded<T: Decodable>(_ key: String, as type: T.Type = T.self) throws -> T {
        try API.decode(T.self, from: try data(key))
    }

    private func wrap<T>(_ v: T) async -> Loaded<T> {
        try? await Task.sleep(nanoseconds: 150_000_000) // feel like a network call, as the web mock does
        return Loaded(value: v, fetchedAt: Date(), fromCache: false)
    }

    /// Demo login mirrors mock.ts: any non-empty name and password; names starting with «viewer» are viewers.
    static func login(username: String, password: String) throws -> Me {
        let u = username.trimmingCharacters(in: .whitespaces)
        guard !u.isEmpty, !password.isEmpty else { throw APIError.http(401, "نام کاربری یا رمز عبور نادرست است") }
        return Me(username: u, role: u.lowercased().hasPrefix("viewer") ? .viewer : .editor)
    }

    // MARK: range helpers

    static func indices(_ x: [String], from: String?, to: String?) -> [Int] {
        x.indices.filter { YM.inRange(x[$0], from: from, to: to) }
    }

    static func pick(_ a: [Double?], _ idx: [Int]) -> [Double?] {
        idx.map { $0 < a.count ? a[$0] : nil }
    }

    static func slice(_ s: Series, _ idx: [Int]) -> Series {
        var o = s
        o.data = pick(s.data, idx)
        if let v = s.volume { o.volume = pick(v, idx) }
        return o
    }

    // MARK: DataSource

    func meta() async throws -> Loaded<Meta> { try await wrap(decoded("meta")) }

    func overview(source: String, ref: String, method: String, unit: String) async throws -> Loaded<Overview> {
        try await wrap(decoded("overview_" + [source, ref, method, unit].joined(separator: "_")))
    }

    func prices(products: [String], source: String, unit: String, grain: String, from: String?, to: String?) async throws -> Loaded<PriceSeriesResponse> {
        var r: PriceSeriesResponse = try decoded("prices_" + [source, unit, grain].joined(separator: "_"))
        let idx = Self.indices(r.x, from: from, to: to)
        r.x = idx.map { r.x[$0] }
        let wanted = Set(products)
        r.series = r.series.filter { wanted.contains($0.key) }.map { Self.slice($0, idx) }
        return await wrap(r)
    }

    func fx(grain: String, from: String?, to: String?) async throws -> Loaded<FxResponse> {
        var r: FxResponse = try decoded("fx_" + grain)
        let idx = Self.indices(r.x, from: from, to: to)
        r.x = idx.map { r.x[$0] }
        r.series = r.series.map { Self.slice($0, idx) }
        return await wrap(r)
    }

    func ratiosRef(source: String, ref: String, from: String?, to: String?) async throws -> Loaded<RatiosRefResponse> {
        var r: RatiosRefResponse = try decoded("ratios_ref_" + source + "_" + ref)
        let idx = Self.indices(r.x, from: from, to: to)
        r.x = idx.map { r.x[$0] }
        r.series = r.series.map { Self.slice($0, idx) }
        return await wrap(r)
    }

    private func monthlyRial(_ source: String) throws -> PriceSeriesResponse {
        try decoded("prices_" + source + "_rial_month")
    }

    static func round4(_ v: Double) -> Double { (v * 10000).rounded() / 10000 }

    func ratioMatrix(ym: String, source: String) async throws -> Loaded<RatioMatrixResponse> {
        let p = try monthlyRial(source)
        let meta: Meta = try decoded("meta")
        let i = p.x.firstIndex(of: ym)
        var order: [String: Int] = [:]
        for prod in meta.products { order[prod.code] = prod.sortOrder }
        let sorted = p.series.sorted { (order[$0.key] ?? 0) < (order[$1.key] ?? 0) }
        let values: [Double?] = sorted.map { s in i.flatMap { $0 < s.data.count ? s.data[$0] : nil } }
        let matrix = values.map { a in values.map { b -> Double? in
            guard let a, let b, b != 0 else { return nil }
            return Self.round4(a / b)
        } }
        let r = RatioMatrixResponse(ym: ym, products: sorted.map { NamedCode(code: $0.key, nameFa: $0.nameFa) }, matrix: matrix)
        return await wrap(r)
    }

    func ratioPair(a: String, b: String, sourceA: String, sourceB: String, from: String?, to: String?) async throws -> Loaded<RatioPairResponse> {
        let pa = try monthlyRial(sourceA), pb = try monthlyRial(sourceB)
        let meta: Meta = try decoded("meta")
        let sa = pa.series.first { $0.key == a }, sb = pb.series.first { $0.key == b }
        let x = pa.x.filter { YM.inRange($0, from: from, to: to) && pb.x.contains($0) }
        let data: [Double?] = x.map { ym in
            guard let ia = pa.x.firstIndex(of: ym), let ib = pb.x.firstIndex(of: ym),
                  let va = sa.flatMap({ ia < $0.data.count ? $0.data[ia] : nil }),
                  let vb = sb.flatMap({ ib < $0.data.count ? $0.data[ib] : nil }), vb != 0 else { return nil }
            return Self.round4(va / vb)
        }
        let name = meta.productName(a) + " ÷ " + meta.productName(b)
        return await wrap(RatioPairResponse(x: x, series: [Series(key: "ratio", nameFa: name, data: data, volume: nil)]))
    }

    func margins(method: String, unit: String, source: String, from: String?, to: String?) async throws -> Loaded<MarginsResponse> {
        var r: MarginsResponse = try decoded("margins_" + [source, method, unit].joined(separator: "_"))
        let idx = Self.indices(r.x, from: from, to: to)
        r.x = idx.map { r.x[$0] }
        r.links = r.links.map { l in
            var o = l
            o.spread = Self.pick(l.spread, idx); o.energy = Self.pick(l.energy, idx)
            o.margin = Self.pick(l.margin, idx); o.marginPct = Self.pick(l.marginPct, idx)
            return o
        }
        r.calibration = r.calibration.filter { YM.inRange($0.ym, from: from, to: to) }
        return await wrap(r)
    }

    func balance(product: String) async throws -> Loaded<BalanceResponse> {
        try await wrap(decoded("balance_" + product))
    }

    func codalBillet(from: String?, to: String?) async throws -> Loaded<CodalBilletResponse> {
        var r: CodalBilletResponse = try decoded("codal_billet")
        r.x = r.x.filter { YM.inRange($0, from: from, to: to) }
        r.rows = r.rows.filter { YM.inRange($0.ym, from: from, to: to) }
        return await wrap(r)
    }

    func codalCompany(ticker: String) async throws -> Loaded<CodalCompanyResponse> {
        let meta: Meta = try decoded("meta")
        guard let i = meta.companies.firstIndex(where: { $0.ticker == ticker }) else {
            throw APIError.http(404, "شرکتی با نماد «" + ticker + "» ثبت نشده است.")
        }
        return try await wrap(decoded("codal_company_" + String(i)))
    }

    func codalLetters(ticker: String?, status: String?) async throws -> Loaded<[CodalLetter]> {
        var r: [CodalLetter] = try decoded("codal_letters")
        if let ticker, !ticker.isEmpty { r = r.filter { $0.ticker == ticker } }
        if let status, !status.isEmpty { r = r.filter { $0.parseStatus == status } }
        return await wrap(r)
    }

    func adminLinks() async throws -> Loaded<[AdminLink]> { try await wrap(decoded("admin_links")) }
    func adminTariffs() async throws -> Loaded<[Tariff]> { try await wrap(decoded("admin_tariffs")) }
    func adminOfficialRatios() async throws -> Loaded<[OfficialRatioRow]> { try await wrap(decoded("admin_official_ratios")) }
    func adminUnmapped(source: String) async throws -> Loaded<[UnmappedName]> { try await wrap(decoded("admin_unmapped_" + source)) }
    func adminRules(source: String?) async throws -> Loaded<[MappingRule]> {
        var r: [MappingRule] = try decoded("admin_rules")
        if let source, !source.isEmpty { r = r.filter { $0.source == source } }
        return await wrap(r)
    }
    func adminNationalStats(product: String?, year: Int?) async throws -> Loaded<[NationalStat]> {
        var r: [NationalStat] = try decoded("admin_national_stats")
        if let product, !product.isEmpty { r = r.filter { $0.product == product } }
        if let year { r = r.filter { $0.year == year } }
        return await wrap(r)
    }
    func adminPrices(source: String, product: String?) async throws -> Loaded<[ManualPrice]> {
        var r: [ManualPrice] = try decoded("admin_prices_" + source)
        if let product, !product.isEmpty { r = r.filter { $0.product == product } }
        return await wrap(r)
    }
    func adminCollectorRuns(limit: Int) async throws -> Loaded<[CollectorRun]> {
        let r: [CollectorRun] = try decoded("admin_collector_runs")
        return await wrap(Array(r.prefix(limit)))
    }
    func adminUsers() async throws -> Loaded<[AdminUser]> { try await wrap(decoded("admin_users")) }
}
