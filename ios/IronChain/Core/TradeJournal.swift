import Foundation

// The player's own trade and deal journal, kept only on the phone (docs/api-contract.md, "Trade
// journal"). A deal is compared with the market locally, from the price series the app downloads
// anyway: whole ranges of every product from /api/series/prices and /api/fx. The requests are fixed
// (they depend only on today's date and the product list from /api/meta), so nothing about a deal —
// its product, date, price, quantity or counterparty — can reach the server or its logs.

enum DealSide: String, Codable, Sendable, CaseIterable {
    case buy, sell

    var labelFa: String { self == .buy ? "خرید" : "فروش" }
}

enum DealCurrency: String, Codable, Sendable, CaseIterable {
    case irr = "IRR", usd = "USD"

    var labelFa: String { self == .irr ? "ریال" : "دلار" }
}

struct Deal: Codable, Equatable, Hashable, Sendable, Identifiable {
    var id: String
    var side: DealSide
    /// Product code from /api/meta ("rebar").
    var product: String
    var tons: Double
    var pricePerTon: Double
    var currency: DealCurrency
    /// Jalali day ("1405/09/12").
    var date: String
    var counterparty: String?
    var location: String?
    var note: String?
    var createdAt: String
    var updatedAt: String

    var value: Double { tons * pricePerTon }
    var ym: String { YM.of(date) }
}

/// What the deal form edits.
struct DealDraft: Equatable, Sendable {
    var side: DealSide = .buy
    var product = ""
    var tons: Double = 0
    var pricePerTon: Double = 0
    var currency: DealCurrency = .irr
    var date = ""
    var counterparty: String?
    var location: String?
    var note: String?

    init(side: DealSide = .buy, product: String = "", tons: Double = 0, pricePerTon: Double = 0,
         currency: DealCurrency = .irr, date: String = "", counterparty: String? = nil, location: String? = nil,
         note: String? = nil) {
        self.side = side
        self.product = product
        self.tons = tons
        self.pricePerTon = pricePerTon
        self.currency = currency
        self.date = date
        self.counterparty = counterparty
        self.location = location
        self.note = note
    }

    init(_ d: Deal) {
        self.init(side: d.side, product: d.product, tons: d.tons, pricePerTon: d.pricePerTon, currency: d.currency,
                  date: d.date, counterparty: d.counterparty, location: d.location, note: d.note)
    }
}

enum DealError: LocalizedError, Equatable {
    case noProduct, badTons, badPrice, badDate, futureDate, tooLong(String), notFound

    var errorDescription: String? {
        switch self {
        case .noProduct: return "محصول را انتخاب کنید."
        case .badTons: return "مقدار باید بیشتر از صفر تن باشد."
        case .badPrice: return "قیمت هر تن باید بیشتر از صفر باشد."
        case .badDate: return "تاریخ معامله نامعتبر است."
        case .futureDate: return "تاریخ معامله نمی‌تواند بعد از امروز باشد."
        case let .tooLong(f): return "متن «" + f + "» بلندتر از حد مجاز است."
        case .notFound: return "این معامله پیدا نشد."
        }
    }
}

/// The journal as stored: deals by id, and ids deleted (with the time) so an older backup does
/// not bring a deleted deal back.
struct JournalState: Codable, Equatable, Sendable {
    var deals: [String: Deal] = [:]
    var deleted: [String: String] = [:]

    init(deals: [String: Deal] = [:], deleted: [String: String] = [:]) {
        self.deals = deals
        self.deleted = deleted
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        deals = (try? c.decodeIfPresent([String: Deal].self, forKey: .deals)) ?? [:]
        deleted = (try? c.decodeIfPresent([String: String].self, forKey: .deleted)) ?? [:]
    }
}

struct MonthSummary: Equatable, Sendable, Identifiable {
    var ym: String
    var count = 0
    var buys = 0
    var sells = 0
    var buyTons = 0.0
    var sellTons = 0.0
    var buyValue: [DealCurrency: Double] = [:]
    var sellValue: [DealCurrency: Double] = [:]
    /// Tonnage-weighted average deal score (fraction) of the deals with a market price.
    var averageScore: Double?
    var compared = 0
    var id: String { ym }
}

struct TradeJournal: Sendable {
    var state: JournalState

    static let maxText = 500

    init(state: JournalState = JournalState()) { self.state = state }

    /// Newest first (by date, then creation).
    var deals: [Deal] {
        state.deals.values.sorted { ($0.date, $0.createdAt, $0.id) > ($1.date, $1.createdAt, $1.id) }
    }

    func deal(_ id: String) -> Deal? { state.deals[id] }

    func deals(inMonth ym: String) -> [Deal] { deals.filter { $0.ym == ym } }

    static func validate(_ d: DealDraft, now: Date) throws -> DealDraft {
        var out = d
        out.product = d.product.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !out.product.isEmpty else { throw DealError.noProduct }
        guard d.tons.isFinite, d.tons > 0 else { throw DealError.badTons }
        guard d.pricePerTon.isFinite, d.pricePerTon > 0 else { throw DealError.badPrice }
        let parts = Fmt.latinDigits(d.date.trimmingCharacters(in: .whitespaces)).split(separator: "/").compactMap { Int($0) }
        guard parts.count == 3 else { throw DealError.badDate }
        let day = String(format: "%04d/%02d/%02d", parts[0], parts[1], parts[2])
        guard let date = GameDay.date(day), Jalali.dateString(date) == day else { throw DealError.badDate }
        guard date <= now else { throw DealError.futureDate }
        out.date = day
        func clean(_ s: String?, _ field: String) throws -> String? {
            guard let t = s?.trimmingCharacters(in: .whitespacesAndNewlines), !t.isEmpty else { return nil }
            guard t.count <= maxText else { throw DealError.tooLong(field) }
            return t
        }
        out.counterparty = try clean(d.counterparty, "طرف معامله")
        out.location = try clean(d.location, "محل")
        out.note = try clean(d.note, "یادداشت")
        return out
    }

    @discardableResult
    mutating func add(_ draft: DealDraft, now: Date, id: String = UUID().uuidString) throws -> Deal {
        let d = try Self.validate(draft, now: now)
        let stamp = ISOTime.string(now)
        let deal = Deal(id: id, side: d.side, product: d.product, tons: d.tons, pricePerTon: d.pricePerTon,
                        currency: d.currency, date: d.date, counterparty: d.counterparty, location: d.location,
                        note: d.note, createdAt: stamp, updatedAt: stamp)
        state.deals[id] = deal
        state.deleted[id] = nil
        return deal
    }

    @discardableResult
    mutating func update(_ id: String, with draft: DealDraft, now: Date) throws -> Deal {
        guard var deal = state.deals[id] else { throw DealError.notFound }
        let d = try Self.validate(draft, now: now)
        deal.side = d.side
        deal.product = d.product
        deal.tons = d.tons
        deal.pricePerTon = d.pricePerTon
        deal.currency = d.currency
        deal.date = d.date
        deal.counterparty = d.counterparty
        deal.location = d.location
        deal.note = d.note
        deal.updatedAt = ISOTime.string(now)
        state.deals[id] = deal
        return deal
    }

    mutating func delete(_ id: String, now: Date) {
        guard state.deals.removeValue(forKey: id) != nil else { return }
        state.deleted[id] = ISOTime.string(now)
    }

    /// Per month, newest first. With a market, the deal scores are averaged (weighted by tons).
    func monthlySummary(market: JournalMarket? = nil) -> [MonthSummary] {
        var out: [String: MonthSummary] = [:]
        var weighted: [String: (sum: Double, tons: Double)] = [:]
        for d in state.deals.values {
            var m = out[d.ym] ?? MonthSummary(ym: d.ym)
            m.count += 1
            switch d.side {
            case .buy:
                m.buys += 1
                m.buyTons += d.tons
                m.buyValue[d.currency, default: 0] += d.value
            case .sell:
                m.sells += 1
                m.sellTons += d.tons
                m.sellValue[d.currency, default: 0] += d.value
            }
            if let c = market?.primaryComparison(d) {
                m.compared += 1
                weighted[d.ym, default: (0, 0)].sum += c.score * d.tons
                weighted[d.ym, default: (0, 0)].tons += d.tons
            }
            out[d.ym] = m
        }
        for (ym, w) in weighted where w.tons > 0 { out[ym]?.averageScore = w.sum / w.tons }
        return out.values.sorted { $0.ym > $1.ym }
    }
}

// MARK: - Market comparison

/// One series request of the journal. Only these endpoints are ever used for it.
struct MarketRequest: Hashable, Sendable {
    enum Kind: Hashable, Sendable {
        case prices(source: String, unit: String, grain: String)
        case fx(grain: String)
    }

    var kind: Kind
    var products: [String]
    var from: String?

    var endpoint: Endpoint {
        switch kind {
        case let .prices(source, unit, grain):
            return .prices(products: products, source: source, unit: unit, grain: grain, from: from, to: nil)
        case let .fx(grain):
            return .fx(grain: grain, from: from, to: nil)
        }
    }
}

/// The market price a deal is compared with.
struct DealComparison: Equatable, Sendable, Identifiable {
    var source: String
    /// "day" (the same or the previous trading day within a week) or "month".
    var grain: String
    var period: String
    /// The market price in the source's own currency, and in the deal's currency.
    var nativeValue: Double
    var nativeCurrency: DealCurrency
    var marketValue: Double
    /// The free dollar used when the currencies differ (rial per dollar), and its date.
    var fxRate: Double?
    var fxPeriod: String?
    /// buy: (market − price) ÷ market; sell: (price − market) ÷ market. Positive = better than the market.
    var score: Double
    var id: String { source }

    var scorePct: Double { score * 100 }
}

/// The downloaded series, by product, as lookups.
struct JournalMarket: Sendable {
    /// Comparison sources in order of preference, with their currency.
    static let sources: [(code: String, currency: DealCurrency, unit: String)] = [
        ("ime", .irr, "rial"), ("codal", .irr, "rial"), ("global", .usd, "usd"),
    ]
    /// How far back a same-day price may be taken (the previous trading day).
    static let dayLookback = 7

    /// source → product → period → value. Periods are days ("1405/09/12") or months ("1405/09").
    var daily: [String: [String: [String: Double]]] = [:]
    var monthly: [String: [String: [String: Double]]] = [:]
    var fxDaily: [String: Double] = [:]
    var fxMonthly: [String: Double] = [:]

    init() {}

    /// The fixed requests: every product, whole monthly ranges, daily series from two Jalali years
    /// back. They depend on nothing but today's date and the product list.
    static func requests(products: [String], today: String) -> [MarketRequest] {
        let all = products.sorted()
        let year = Int(today.prefix(4)) ?? 1405
        let dayFrom = String(year - 2) + "/01"
        return [
            MarketRequest(kind: .prices(source: "ime", unit: "rial", grain: "day"), products: all, from: dayFrom),
            MarketRequest(kind: .prices(source: "ime", unit: "rial", grain: "month"), products: all, from: nil),
            MarketRequest(kind: .prices(source: "codal", unit: "rial", grain: "month"), products: all, from: nil),
            MarketRequest(kind: .prices(source: "global", unit: "usd", grain: "month"), products: all, from: nil),
            MarketRequest(kind: .fx(grain: "day"), products: [], from: dayFrom),
            MarketRequest(kind: .fx(grain: "month"), products: [], from: nil),
        ]
    }

    /// Downloads the fixed requests; a failed one leaves its source out (listed in the errors).
    static func load(feed: MarketFeed, products: [String], today: String) async -> (market: JournalMarket, errors: [String]) {
        var m = JournalMarket()
        var errors: [String] = []
        for r in requests(products: products, today: today) {
            do {
                switch r.kind {
                case let .prices(source, unit, grain):
                    let resp = try await feed.prices(products: r.products, source: source, unit: unit, grain: grain, from: r.from, to: nil)
                    m.add(resp.value, source: source, grain: grain)
                case let .fx(grain):
                    let resp = try await feed.fx(grain: grain, from: r.from, to: nil)
                    m.addFX(resp.value, grain: grain)
                }
            } catch {
                errors.append(APIError.from(error).errorDescription ?? "")
            }
        }
        return (m, errors)
    }

    mutating func add(_ r: PriceSeriesResponse, source: String, grain: String) {
        var table: [String: [String: Double]] = [:]
        for s in r.series {
            var col: [String: Double] = [:]
            for (i, x) in r.x.enumerated() where i < s.data.count {
                if let v = s.data[i], v > 0 { col[x] = v }
            }
            table[s.key] = col
        }
        if grain == "day" { daily[source] = table } else { monthly[source] = table }
    }

    mutating func addFX(_ r: FxResponse, grain: String) {
        guard let free = r.series.first(where: { $0.key == "free" }) else { return }
        var col: [String: Double] = [:]
        for (i, x) in r.x.enumerated() where i < free.data.count {
            if let v = free.data[i], v > 0 { col[x] = v }
        }
        if grain == "day" { fxDaily = col } else { fxMonthly = col }
    }

    /// The same day, else the latest earlier day within `dayLookback` days.
    static func dayValue(_ col: [String: Double]?, _ day: String) -> (period: String, value: Double)? {
        guard let col else { return nil }
        for back in 0...dayLookback {
            let d = GameDay.add(day, -back)
            if let v = col[d] { return (d, v) }
        }
        return nil
    }

    /// The market price of a product on a day: daily where the source has days, else the month.
    func price(source: String, product: String, day: String) -> (grain: String, period: String, value: Double)? {
        if let v = Self.dayValue(daily[source]?[product], day) { return ("day", v.period, v.value) }
        let ym = YM.of(day)
        if let v = monthly[source]?[product]?[ym] { return ("month", ym, v) }
        return nil
    }

    /// The free dollar for a day: that day (or the previous one within a week), else the month.
    func freeDollar(day: String) -> (period: String, value: Double)? {
        if let v = Self.dayValue(fxDaily, day) { return v }
        let ym = YM.of(day)
        return fxMonthly[ym].map { (ym, $0) }
    }

    static func score(side: DealSide, price: Double, market: Double) -> Double {
        guard market > 0 else { return 0 }
        return side == .buy ? (market - price) / market : (price - market) / market
    }

    /// The deal against each source that has a price for it.
    func compare(_ d: Deal) -> [DealComparison] {
        Self.sources.compactMap { src in
            guard let p = price(source: src.code, product: d.product, day: d.date) else { return nil }
            var market = p.value
            var rate: (period: String, value: Double)?
            if src.currency != d.currency {
                guard let fx = freeDollar(day: d.date) else { return nil }
                rate = fx
                market = d.currency == .usd ? p.value / fx.value : p.value * fx.value
            }
            return DealComparison(source: src.code, grain: p.grain, period: p.period, nativeValue: p.value,
                                  nativeCurrency: src.currency, marketValue: market, fxRate: rate?.value,
                                  fxPeriod: rate?.period, score: Self.score(side: d.side, price: d.pricePerTon, market: market))
        }
    }

    /// The comparison used for scores: the first source in preference order.
    func primaryComparison(_ d: Deal) -> DealComparison? { compare(d).first }
}
