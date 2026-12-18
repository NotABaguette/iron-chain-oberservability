import XCTest
@testable import IronChain

/// Records what the journal asks the server for, answering from the captured demo data.
final class RecordingFeed: MarketFeed {
    let inner: DemoDataSource
    private(set) var endpoints: [Endpoint] = []

    init(_ inner: DemoDataSource) { self.inner = inner }

    func prices(products: [String], source: String, unit: String, grain: String, from: String?, to: String?) async throws -> Loaded<PriceSeriesResponse> {
        endpoints.append(.prices(products: products, source: source, unit: unit, grain: grain, from: from, to: to))
        return try await inner.prices(products: products, source: source, unit: unit, grain: grain, from: from, to: to)
    }

    func fx(grain: String, from: String?, to: String?) async throws -> Loaded<FxResponse> {
        endpoints.append(.fx(grain: grain, from: from, to: to))
        return try await inner.fx(grain: grain, from: from, to: to)
    }
}

/// The trade journal: deals on the phone, compared with the market locally.
final class JournalTests: XCTestCase {
    let now = TestFiles.demoNow // 1405/09/16

    /// Real values from the captured data: IME rebar 1405/09/11, IME rebar 1405/09 (month),
    /// Codal billet 1405/08, the free dollar; a global billet price as the files would give it.
    private func market() -> JournalMarket {
        var m = JournalMarket()
        m.daily["ime"] = ["rebar": ["1405/09/11": 1_172_328_239]]
        m.monthly["ime"] = ["rebar": ["1405/09": 1_128_191_700]]
        m.monthly["codal"] = ["billet": ["1405/08": 821_402_507]]
        m.monthly["global"] = ["billet": ["1405/08": 520]]
        m.fxDaily = ["1405/09/10": 2_950_210, "1405/09/12": 2_940_500]
        m.fxMonthly = ["1405/08": 2_681_412]
        return m
    }

    private func deal(_ side: DealSide, _ product: String, _ tons: Double, _ price: Double, _ cur: DealCurrency, _ date: String,
                      id: String) -> Deal {
        Deal(id: id, side: side, product: product, tons: tons, pricePerTon: price, currency: cur, date: date, counterparty: nil,
             location: nil, note: nil, createdAt: "2026-12-07T09:00:00Z", updatedAt: "2026-12-07T09:00:00Z")
    }

    func testScoresAndLookups() throws {
        let m = market()
        // Buy rebar on 1405/09/13 (no trades that day or the day before): the previous trading
        // day, 1405/09/11, within the week. Buy score = (market − price) ÷ market.
        let a = deal(.buy, "rebar", 100, 1_100_000_000, .irr, "1405/09/13", id: "a")
        let ca = try XCTUnwrap(m.primaryComparison(a))
        XCTAssertEqual(ca.source, "ime")
        XCTAssertEqual(ca.grain, "day")
        XCTAssertEqual(ca.period, "1405/09/11")
        XCTAssertNil(ca.fxRate)
        XCTAssertEqual(ca.score, (1_172_328_239 - 1_100_000_000) / 1_172_328_239, accuracy: 1e-12)
        XCTAssertEqual(ca.scorePct, 6.1696, accuracy: 1e-3)
        XCTAssertEqual(m.compare(a).count, 1, "no Codal or global rebar price")

        // More than a week from any trade: the month.
        let b = deal(.buy, "rebar", 50, 1_200_000_000, .irr, "1405/09/04", id: "b")
        let cb = try XCTUnwrap(m.primaryComparison(b))
        XCTAssertEqual(cb.grain, "month")
        XCTAssertEqual(cb.period, "1405/09")
        XCTAssertEqual(cb.score, (1_128_191_700 - 1_200_000_000) / 1_128_191_700, accuracy: 1e-12)
        XCTAssertLessThan(cb.score, 0, "paid more than the market")

        // A sale in dollars against Codal's rial rate: converted with the free dollar of the month
        // (no daily rate that week). Sell score = (price − market) ÷ market.
        let c = deal(.sell, "billet", 30, 330, .usd, "1405/08/10", id: "c")
        let cc = m.compare(c)
        XCTAssertEqual(cc.map(\.source), ["codal", "global"])
        let codal = cc[0]
        XCTAssertEqual(codal.nativeCurrency, .irr)
        XCTAssertEqual(codal.fxRate, 2_681_412)
        XCTAssertEqual(codal.fxPeriod, "1405/08")
        XCTAssertEqual(codal.marketValue, 821_402_507 / 2_681_412, accuracy: 1e-9)
        XCTAssertEqual(codal.score, (330 - 821_402_507 / 2_681_412) / (821_402_507 / 2_681_412), accuracy: 1e-12)
        let global = cc[1]
        XCTAssertNil(global.fxRate, "the same currency needs no conversion")
        XCTAssertEqual(global.score, (330.0 - 520) / 520, accuracy: 1e-12)

        // A rial purchase against the global dollar price.
        let d = deal(.buy, "billet", 10, 1_500_000_000, .irr, "1405/08/10", id: "d")
        let gd = try XCTUnwrap(m.compare(d).first { $0.source == "global" })
        XCTAssertEqual(gd.marketValue, 520 * 2_681_412, accuracy: 1e-6)
        XCTAssertEqual(gd.score, (520.0 * 2_681_412 - 1_500_000_000) / (520 * 2_681_412), accuracy: 1e-12)

        // The daily free dollar is used when there is one (the previous day within a week).
        XCTAssertEqual(m.freeDollar(day: "1405/09/13")?.period, "1405/09/12")
        XCTAssertEqual(m.freeDollar(day: "1405/09/11")?.value, 2_950_210)
        XCTAssertNil(m.freeDollar(day: "1405/07/01"))
        // No price anywhere → no comparison.
        XCTAssertTrue(m.compare(deal(.buy, "pipe", 1, 1, .irr, "1405/09/10", id: "e")).isEmpty)
        XCTAssertEqual(JournalMarket.score(side: .sell, price: 110, market: 100), 0.1, accuracy: 1e-12)
        XCTAssertEqual(JournalMarket.score(side: .buy, price: 110, market: 100), -0.1, accuracy: 1e-12)
        XCTAssertEqual(JournalMarket.score(side: .buy, price: 110, market: 0), 0)
    }

    func testMonthlySummary() {
        var j = TradeJournal()
        for d in [deal(.buy, "rebar", 100, 1_100_000_000, .irr, "1405/09/13", id: "a"),
                  deal(.buy, "rebar", 50, 1_200_000_000, .irr, "1405/09/04", id: "b"),
                  deal(.sell, "billet", 30, 330, .usd, "1405/08/10", id: "c"),
                  deal(.sell, "pipe", 5, 900_000_000, .irr, "1405/08/11", id: "f")] {
            j.state.deals[d.id] = d
        }
        let m = market()
        let s = j.monthlySummary(market: m)
        XCTAssertEqual(s.map(\.ym), ["1405/09", "1405/08"])
        let sep = s[0]
        XCTAssertEqual(sep.count, 2)
        XCTAssertEqual(sep.buys, 2)
        XCTAssertEqual(sep.buyTons, 150)
        XCTAssertEqual(sep.buyValue[.irr], 100 * 1_100_000_000 + 50 * 1_200_000_000)
        XCTAssertEqual(sep.compared, 2)
        let sa = (1_172_328_239.0 - 1_100_000_000) / 1_172_328_239, sb = (1_128_191_700.0 - 1_200_000_000) / 1_128_191_700
        XCTAssertEqual(sep.averageScore ?? 0, (sa * 100 + sb * 50) / 150, accuracy: 1e-12)
        let aug = s[1]
        XCTAssertEqual(aug.sells, 2)
        XCTAssertEqual(aug.sellTons, 35)
        XCTAssertEqual(aug.sellValue[.usd], 9_900)
        XCTAssertEqual(aug.sellValue[.irr], 4_500_000_000)
        XCTAssertEqual(aug.compared, 1, "pipe has no market price")
        XCTAssertNil(j.monthlySummary().first?.averageScore, "no market loaded")
        XCTAssertEqual(j.deals.map(\.id), ["a", "b", "f", "c"], "newest first")
        XCTAssertEqual(j.deals(inMonth: "1405/08").count, 2)
    }

    func testValidationAndCRUD() throws {
        var j = TradeJournal()
        func draft(_ change: (inout DealDraft) -> Void) -> DealDraft {
            var d = DealDraft(side: .buy, product: "rebar", tons: 10, pricePerTon: 1_000_000_000, currency: .irr, date: "1405/09/10")
            change(&d)
            return d
        }
        XCTAssertThrowsError(try j.add(draft { $0.product = " " }, now: now)) { XCTAssertEqual($0 as? DealError, .noProduct) }
        XCTAssertThrowsError(try j.add(draft { $0.tons = 0 }, now: now)) { XCTAssertEqual($0 as? DealError, .badTons) }
        XCTAssertThrowsError(try j.add(draft { $0.tons = .nan }, now: now)) { XCTAssertEqual($0 as? DealError, .badTons) }
        XCTAssertThrowsError(try j.add(draft { $0.pricePerTon = -1 }, now: now)) { XCTAssertEqual($0 as? DealError, .badPrice) }
        XCTAssertThrowsError(try j.add(draft { $0.date = "1405/13/01" }, now: now)) { XCTAssertEqual($0 as? DealError, .badDate) }
        XCTAssertThrowsError(try j.add(draft { $0.date = "دیروز" }, now: now)) { XCTAssertEqual($0 as? DealError, .badDate) }
        XCTAssertThrowsError(try j.add(draft { $0.date = "1405/09/20" }, now: now)) { XCTAssertEqual($0 as? DealError, .futureDate) }
        XCTAssertThrowsError(try j.add(draft { $0.note = String(repeating: "x", count: 501) }, now: now)) {
            XCTAssertEqual($0 as? DealError, .tooLong("یادداشت"))
        }
        XCTAssertTrue(j.deals.isEmpty)

        // Persian digits and short dates are accepted; blank text becomes nil.
        let d = try j.add(draft { $0.date = "۱۴۰۵/۹/۱۰"; $0.counterparty = "  "; $0.note = " بار دوم " }, now: now, id: "x")
        XCTAssertEqual(d.date, "1405/09/10")
        XCTAssertNil(d.counterparty)
        XCTAssertEqual(d.note, "بار دوم")
        XCTAssertEqual(d.createdAt, "2026-12-07T09:00:00Z")
        XCTAssertEqual(d.value, 10_000_000_000)

        let later = now.addingTimeInterval(3_600)
        var change = DealDraft(d)
        change.pricePerTon = 950_000_000
        change.side = .sell
        let u = try j.update("x", with: change, now: later)
        XCTAssertEqual(u.pricePerTon, 950_000_000)
        XCTAssertEqual(u.side, .sell)
        XCTAssertEqual(u.createdAt, d.createdAt)
        XCTAssertEqual(u.updatedAt, "2026-12-07T10:00:00Z")
        XCTAssertThrowsError(try j.update("nope", with: change, now: later)) { XCTAssertEqual($0 as? DealError, .notFound) }

        j.delete("x", now: later)
        XCTAssertTrue(j.deals.isEmpty)
        XCTAssertEqual(j.state.deleted["x"], "2026-12-07T10:00:00Z")
        j.delete("x", now: later.addingTimeInterval(60))
        XCTAssertEqual(j.state.deleted["x"], "2026-12-07T10:00:00Z", "deleting twice keeps the first time")
    }

    /// The journal downloads fixed, whole series; nothing about a deal is in any request.
    func testRequestsCarryNoDealDetails() async throws {
        let demo = TestFiles.demoSource()
        let meta = try await demo.meta().value
        let products = meta.products.map(\.code)
        let requests = JournalMarket.requests(products: products, today: "1405/09/16")
        XCTAssertEqual(requests.map(\.endpoint.path), ["/series/prices", "/series/prices", "/series/prices", "/series/prices", "/fx", "/fx"])

        let feed = RecordingFeed(demo)
        let r = await JournalMarket.load(feed: feed, products: products, today: "1405/09/16")
        XCTAssertTrue(r.errors.isEmpty, r.errors.joined(separator: "; "))
        XCTAssertEqual(feed.endpoints, requests.map(\.endpoint), "exactly the fixed requests")
        XCTAssertEqual(r.market.daily["ime"]?["rebar"]?["1405/09/11"], 1_172_328_239)
        XCTAssertEqual(r.market.fxDaily["1405/09/10"], 2_950_210)
        XCTAssertEqual(r.market.monthly["codal"]?["billet"]?["1405/08"], 821_402_507)

        let allowedKeys: Set<String> = ["products", "source", "unit", "grain", "from", "to"]
        let everyProduct = products.sorted().joined(separator: ",")
        for e in feed.endpoints {
            XCTAssertTrue(Set(e.query.keys).isSubset(of: allowedKeys), e.cacheKey)
            if e.path == "/series/prices" { XCTAssertEqual(e.query["products"], everyProduct, "always every product") }
            XCTAssertTrue(e.query["from"] == nil || e.query["from"] == "1403/01", "a date window from today only")
            XCTAssertNil(e.query["to"])
        }

        // A journal full of distinctive deals changes nothing in what is sent.
        let store = GameStore.inMemory()
        let controller = await JournalController(feed: feed, store: store, now: { self.now })
        let secret = DealDraft(side: .sell, product: "pipe", tons: 777, pricePerTon: 1_234_567, currency: .usd, date: "1404/02/03",
                               counterparty: "XYZ-Counterparty", location: "Bandar-QQQ", note: "secret-note")
        _ = try await controller.add(secret)
        _ = try await controller.add(DealDraft(side: .buy, product: "rebar", tons: 31, pricePerTon: 987_654_321, currency: .irr,
                                               date: "1405/09/01"))
        let before = feed.endpoints.count
        await controller.loadMarket(products: products)
        let sent = Array(feed.endpoints.dropFirst(before))
        XCTAssertEqual(sent, requests.map(\.endpoint))
        let text = sent.map(\.cacheKey).joined(separator: " ")
        for leak in ["777", "1234567", "987654321", "XYZ", "QQQ", "secret", "1404/02/03", "1405/09/01", "USD", "sell"] {
            XCTAssertFalse(text.contains(leak), "a deal detail reached a request: " + leak)
        }
        let deals = await controller.deals
        XCTAssertEqual(deals.count, 2)
        XCTAssertEqual(store.journal.deals.count, 2, "saved on the phone")
        let summary = await controller.summary
        XCTAssertEqual(summary.first { $0.ym == "1405/09" }?.compared, 1, "the rebar deal is compared")
    }
}
