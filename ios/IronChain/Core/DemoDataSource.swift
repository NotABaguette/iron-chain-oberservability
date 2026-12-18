import Foundation

/// Demo mode: serves responses captured from the real backend on a copy of the data
/// (ios/tools/capture-backend.py → Resources/DemoData/demo.json for the charts, game.json for the
/// game, opportunities, quality and provenance). demo.json holds whole ranges for every global
/// control; ranges, product lists and filters are applied here as the backend does. The ratio
/// matrix and pair are computed from the monthly rial prices (a ÷ b, 4 decimals).
final class DemoDataSource: DataSource {
    private let raw: [String: Any]
    /// game.json: responses keyed by Endpoint.cacheKey, plus `_provenance`, `_player` and `_now`.
    private let gameRaw: [String: Any]
    private var dataCache: [String: Data] = [:]
    private let lock = NSLock()
    var isDemo: Bool { true }

    convenience init(bundle: Bundle = Bundle(for: DemoDataSource.self)) {
        self.init(demoURL: bundle.url(forResource: "demo", withExtension: "json"),
                  gameURL: bundle.url(forResource: "game", withExtension: "json"))
    }

    init(demoURL: URL?, gameURL: URL?) {
        func load(_ u: URL?) -> [String: Any] {
            let data = u.flatMap { try? Data(contentsOf: $0) } ?? Data("{}".utf8)
            return ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any]) ?? [:]
        }
        raw = load(demoURL)
        gameRaw = load(gameURL)
    }

    /// The moment the game data was captured; the demo clock starts there so the demo always
    /// plays the captured week.
    var demoNow: Date? { ISOTime.parse(gameRaw["_now"] as? String) }

    /// A clock that starts at `demoNow` and runs from the moment it is made.
    func makeClock(start: Date = Date()) -> () -> Date {
        guard let anchor = demoNow else { return { Date() } }
        return { anchor.addingTimeInterval(max(0, Date().timeIntervalSince(start))) }
    }

    /// A player mid-way through a week (level, streak, calls waiting for results), so every part
    /// of the game has something to show. Demo progress lives in memory only.
    var demoPlayer: GameState? {
        guard let obj = gameRaw["_player"], JSONSerialization.isValidJSONObject(obj),
              let d = try? JSONSerialization.data(withJSONObject: obj) else { return nil }
        return try? JSONDecoder().decode(GameState.self, from: d)
    }

    var hasGame: Bool { gameRaw.keys.contains { $0.hasPrefix("/game/content") } }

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

    // MARK: game & mobile (captured responses in game.json)

    private func gameData(_ key: String) -> Data? {
        guard let v = gameRaw[key], JSONSerialization.isValidJSONObject(v) else { return nil }
        return try? JSONSerialization.data(withJSONObject: v)
    }

    private func gameObject(_ key: String) -> [String: Any]? { gameRaw[key] as? [String: Any] }

    private func pause() async { try? await Task.sleep(nanoseconds: 150_000_000) }

    func gameContent(day: String?, since: String?) async throws -> Data {
        await pause()
        let key = Endpoint.gameContent(day: day, since: nil).cacheKey
        guard var obj = gameObject(key) else {
            throw APIError.http(422, "محتوای بازی این روز در داده نمونه نیست.")
        }
        if let since = ISOTime.parse(since), let list = obj["notifications"] as? [[String: Any]] {
            obj["notifications"] = list.filter { (ISOTime.parse($0["at"] as? String) ?? .distantPast) > since }
        }
        return try JSONSerialization.data(withJSONObject: obj)
    }

    func gameOutcomes(from: String?) async throws -> Data {
        await pause()
        if let d = gameData(Endpoint.gameOutcomes(from: from).cacheKey) { return d }
        guard var obj = gameObject(Endpoint.gameOutcomes(from: nil).cacheKey) else {
            throw APIError.http(404, "نتیجه‌ها در داده نمونه نیست.")
        }
        if let from, let targets = obj["targets"] as? [[String: Any]] {
            obj["from"] = from
            obj["targets"] = targets.map { t -> [String: Any] in
                var t = t
                t["values"] = ((t["values"] as? [[String: Any]]) ?? []).filter { ($0["period"] as? String ?? "") >= from }
                return t
            }
        }
        return try JSONSerialization.data(withJSONObject: obj)
    }

    func opportunities(family: String?, limit: Int) async throws -> Loaded<OpportunitiesResponse> {
        guard let d = gameData(Endpoint("/opportunities").cacheKey) else { throw APIError.http(404, "فرصتی در داده نمونه نیست.") }
        var r = try API.decode(OpportunitiesResponse.self, from: d)
        if let family, !family.isEmpty { r.items = r.items.filter { $0.family == family } }
        r.items = Array(r.items.prefix(min(100, max(1, limit))))
        return await wrap(r)
    }

    func quality() async throws -> Loaded<QualityResponse> {
        guard let d = gameData(Endpoint("/quality").cacheKey) else { throw APIError.http(404, "گزارش کیفیت داده در داده نمونه نیست.") }
        return await wrap(try API.decode(QualityResponse.self, from: d))
    }

    func provenance(_ ref: ProvRef) async throws -> Loaded<Provenance> {
        if let map = gameRaw["_provenance"] as? [String: Any], let v = map[ref.queryString],
           JSONSerialization.isValidJSONObject(v), let d = try? JSONSerialization.data(withJSONObject: v),
           let p = try? API.decode(Provenance.self, from: d) {
            return await wrap(p)
        }
        return await wrap(try syntheticProvenance(ref))
    }

    /// Provenance for a demo number without a stored sample: the value is looked up in demo.json
    /// and the method described; there is no evidence behind demo numbers.
    func syntheticProvenance(_ r: ProvRef) throws -> Provenance {
        let meta: Meta? = try? decoded("meta")
        func pname(_ c: String?) -> String { c.map { meta?.productName($0) ?? $0 } ?? Fmt.dash }
        func sname(_ c: String?) -> String { Fmt.codeText(Fmt.sourceLabel, c) }
        func at(_ s: Series?, _ x: [String], _ key: String?) -> Double? {
            guard let s, let key, let i = x.firstIndex(of: key), i < s.data.count else { return nil }
            return s.data[i]
        }
        let ym = r["ym"] ?? r["day"].map { YM.of($0) }
        let period = ProvPeriod(ym: ym, from: nil, to: nil, day: r["day"])
        let note = " (داده نمونه؛ شواهد این عدد در نمونه ذخیره نشده است)"
        switch r.kind {
        case "price":
            let src = r["source"] ?? "ime"
            let p: PriceSeriesResponse? = try? decoded("prices_" + src + "_rial_month")
            let v = at(p?.series.first { $0.key == r["product"] }, p?.x ?? [], ym)
            return Provenance(kind: "price", titleFa: "قیمت " + pname(r["product"]) + "، " + sname(src) + "، " + Fmt.jDate(ym),
                              value: v, unit: "rial_per_ton", methodFa: "میانگین وزنی معاملات ماه (ارزش ÷ تناژ)" + note,
                              source: ProvSource(code: src, nameFa: sname(src), url: nil), period: period, updatedAt: nil,
                              evidence: nil, components: [], links: [])
        case "fx":
            let f: FxResponse? = try? decoded(r["day"] != nil ? "fx_day" : "fx_month")
            let v = at(f?.series.first { $0.key == (r["fx"] ?? "free") }, f?.x ?? [], r["day"] ?? ym)
            let name = r["fx"] == "nima" ? "دلار نیما" : "دلار آزاد"
            return Provenance(kind: "fx", titleFa: name + "، " + Fmt.jDate(r["day"] ?? ym), value: v, unit: "rial",
                              methodFa: (r["day"] != nil ? "نرخ پایانی روز" : "میانگین نرخ‌های روزانه ماه") + note,
                              source: ProvSource(code: "fx", nameFa: "TGJU", url: "https://www.tgju.org/"), period: period,
                              updatedAt: nil, evidence: nil, components: [], links: [])
        case "ratio":
            let src = r["source"] ?? "ime", ref = r["ref"] ?? "codal_domestic"
            let rr: RatiosRefResponse? = try? decoded("ratios_ref_" + src + "_" + ref)
            let v = at(rr?.series.first { $0.key == r["product"] }, rr?.x ?? [], ym)
            return Provenance(kind: "ratio", titleFa: "نسبت " + pname(r["product"]) + " به " + Fmt.label(Fmt.refLabel, ref) + "، " + Fmt.jDate(ym),
                              value: v, unit: "ratio", methodFa: "قیمت محصول ÷ نرخ شمش مرجع در همان ماه" + note,
                              source: ProvSource(code: src, nameFa: sname(src), url: nil), period: period, updatedAt: nil,
                              evidence: Evidence(type: "computed", rows: []),
                              components: [ProvComponent(labelFa: "قیمت " + pname(r["product"]), value: nil, unit: "rial_per_ton",
                                                         ref: .price(product: r["product"] ?? "", source: src, ym: ym))],
                              links: [])
        case "margin":
            let src = r["source"] ?? "ime", method = r["method"] ?? "norm"
            let m: MarginsResponse? = try? decoded("margins_" + src + "_" + method + "_rial")
            let l = m?.links.first { $0.code == r["link"] }
            let i = ym.flatMap { m?.x.firstIndex(of: $0) }
            func pick(_ a: [Double?]?) -> Double? { guard let a, let i, i < a.count else { return nil }; return a[i] }
            return Provenance(kind: "margin", titleFa: "حاشیه " + (l?.nameFa ?? r["link"] ?? "") + "، " + Fmt.jDate(ym),
                              value: pick(l?.margin), unit: "rial_per_ton",
                              methodFa: "اختلاف قیمت (خروجی − Σ ضریب × ورودی) − هزینه انرژی (گاز × تعرفه + برق × تعرفه)" + note,
                              source: ProvSource(code: src, nameFa: sname(src), url: nil), period: period, updatedAt: nil,
                              evidence: Evidence(type: "computed", rows: []),
                              components: [ProvComponent(labelFa: "اختلاف قیمت", value: pick(l?.spread), unit: "rial_per_ton", ref: nil),
                                           ProvComponent(labelFa: "هزینه انرژی", value: pick(l?.energy), unit: "rial_per_ton", ref: nil)],
                              links: [])
        case "codal":
            let c: CodalBilletResponse? = try? decoded("codal_billet")
            let row = c?.rows.first { $0.ym == ym }
            let name = meta?.companies.first { $0.ticker == r["ticker"] }?.nameFa ?? r["ticker"] ?? ""
            return Provenance(kind: "codal", titleFa: "نرخ فروش " + name + "، " + Fmt.jDate(ym),
                              value: r["ticker"] == "فخوز" ? row?.domesticRate : nil, unit: "rial_per_ton",
                              methodFa: "مبلغ فروش ÷ مقدار فروش در گزارش فعالیت ماهانه" + note,
                              source: ProvSource(code: "codal", nameFa: "کدال", url: "https://www.codal.ir/"), period: period,
                              updatedAt: nil, evidence: nil, components: [],
                              links: (row?.url).map { [ProvLink(labelFa: "نامه در کدال", url: $0)] } ?? [])
        default:
            throw APIError.http(404, "برای این عدد منبعی ثبت نشده است.")
        }
    }
}
