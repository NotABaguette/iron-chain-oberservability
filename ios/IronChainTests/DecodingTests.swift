import XCTest
@testable import IronChain

/// Decodes real backend responses (captured from the FastAPI app with the backend test world,
/// tests/test_api_auth.py::app_db) and every demo response (frontend/src/api/mock.ts).
final class DecodingTests: XCTestCase {
    private func fixture(_ name: String) throws -> Data {
        let bundle = Bundle(for: DecodingTests.self)
        let url = try XCTUnwrap(bundle.url(forResource: name, withExtension: "json"), "missing fixture " + name)
        return try Data(contentsOf: url)
    }

    private func decode<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
        try API.decode(T.self, from: fixture(name))
    }

    func testSessionShapes() throws {
        let me = try decode(Me.self, "me")
        XCTAssertEqual(me.role, .editor)
        XCTAssertEqual(try decode(Me.self, "login").username, me.username)
        let err = try decode(APIErrorBody.self, "error_401")
        XCTAssertFalse(err.detail.isEmpty)
        XCTAssertFalse(try decode(APIErrorBody.self, "error_422").detail.isEmpty)
    }

    func testMeta() throws {
        let m = try decode(Meta.self, "meta")
        XCTAssertFalse(m.products.isEmpty)
        XCTAssertFalse(m.links.isEmpty)
        XCTAssertFalse(m.sources.isEmpty)
        XCTAssertFalse(m.freshness.isEmpty)
        XCTAssertTrue(m.links.allSatisfy { !$0.inputs.isEmpty })
        XCTAssertEqual(m.months.min.count, 7)
        XCTAssertEqual(m.productName("billet"), m.products.first { $0.code == "billet" }?.nameFa)
    }

    func testOverview() throws {
        for name in ["overview", "overview_usd"] {
            let o = try decode(Overview.self, name)
            XCTAssertFalse(o.nodes.isEmpty)
            XCTAssertFalse(o.links.isEmpty)
            XCTAssertNotNil(o.ref.value)
        }
        XCTAssertEqual(try decode(Overview.self, "overview_usd").unit, "usd")
    }

    func testSeriesAreAligned() throws {
        for name in ["prices", "prices_day"] {
            let p = try decode(PriceSeriesResponse.self, name)
            XCTAssertFalse(p.series.isEmpty)
            for s in p.series {
                XCTAssertEqual(s.data.count, p.x.count, name + " " + s.key)
                if let v = s.volume { XCTAssertEqual(v.count, p.x.count) }
            }
        }
        for name in ["fx", "fx_day"] {
            let f = try decode(FxResponse.self, name)
            XCTAssertTrue(f.series.allSatisfy { $0.data.count == f.x.count })
        }
    }

    func testRatios() throws {
        let r = try decode(RatiosRefResponse.self, "ratios_ref")
        XCTAssertTrue(r.series.allSatisfy { $0.data.count == r.x.count })
        XCTAssertFalse(r.bands.isEmpty)
        let m = try decode(RatioMatrixResponse.self, "ratios_matrix")
        XCTAssertEqual(m.matrix.count, m.products.count)
        XCTAssertTrue(m.matrix.allSatisfy { $0.count == m.products.count })
        let p = try decode(RatioPairResponse.self, "ratios_pair")
        XCTAssertEqual(p.series.count, 1)
    }

    func testMargins() throws {
        for name in ["margins", "margins_actual"] {
            let m = try decode(MarginsResponse.self, name)
            XCTAssertFalse(m.links.isEmpty)
            for l in m.links {
                XCTAssertEqual(l.margin.count, m.x.count)
                XCTAssertEqual(l.marginPct.count, m.x.count)
            }
        }
        XCTAssertFalse(try decode(MarginsResponse.self, "margins_actual").calibration.isEmpty)
    }

    func testBalanceAndCodal() throws {
        let b = try decode(BalanceResponse.self, "balance")
        XCTAssertEqual(b.product, "billet")
        XCTAssertEqual(Set(b.monthly.keys), Set(["production", "import", "export", "consumption"]))
        XCTAssertTrue(b.codal.production.values.allSatisfy { $0.count == 12 })
        let c = try decode(CodalBilletResponse.self, "codal_billet")
        XCTAssertFalse(c.rows.isEmpty)
        let co = try decode(CodalCompanyResponse.self, "codal_company")
        XCTAssertTrue(co.products.allSatisfy { $0.rate.count == co.x.count })
        let letters = try decode([CodalLetter].self, "codal_letters")
        XCTAssertFalse(letters.isEmpty)
        XCTAssertNotNil(codalURL(letters[0].url))
    }

    func testAdminShapes() throws {
        XCTAssertFalse(try decode([AdminLink].self, "admin_links").isEmpty)
        XCTAssertFalse(try decode([Tariff].self, "admin_tariffs").isEmpty)
        XCTAssertFalse(try decode([OfficialRatioRow].self, "admin_official_ratios").isEmpty)
        XCTAssertFalse(try decode([MappingRule].self, "admin_rules").isEmpty)
        XCTAssertFalse(try decode([AdminUser].self, "admin_users").isEmpty)
        _ = try decode([UnmappedName].self, "admin_unmapped")
        _ = try decode([NationalStat].self, "admin_national_stats")
        _ = try decode([ManualPrice].self, "admin_prices")
        _ = try decode([CollectorRun].self, "admin_collector_runs")
    }

    func testEndpointQueryMatchesWebClient() throws {
        let base = try XCTUnwrap(URL(string: "https://example.com"))
        let ep = Endpoint("/series/prices", ["products": "billet,rebar", "source": "ime", "from": nil, "to": ""])
        XCTAssertEqual(ep.url(base: base)?.absoluteString, "https://example.com/api/series/prices?products=billet,rebar&source=ime")
        XCTAssertEqual(API.normalizeServer("orechain.example.com/api/")?.absoluteString, "https://orechain.example.com")
        XCTAssertEqual(API.normalizeServer(" http://100.64.0.5:8000/ ")?.absoluteString, "http://100.64.0.5:8000")
        XCTAssertNil(API.normalizeServer("ftp://x"))
        XCTAssertNil(API.normalizeServer(""))
    }
}

/// Every bundled demo response decodes, and demo filtering behaves like mock.ts.
final class DemoDataTests: XCTestCase {
    let demo = DemoDataSource()

    func testAllDemoResponsesDecode() throws {
        XCTAssertGreaterThan(demo.keys.count, 100)
        for key in demo.keys {
            let d = try demo.data(key)
            switch true {
            case key == "meta": _ = try API.decode(Meta.self, from: d)
            case key == "me": _ = try API.decode(Me.self, from: d)
            case key.hasPrefix("overview_"): _ = try API.decode(Overview.self, from: d)
            case key.hasPrefix("prices_"): _ = try API.decode(PriceSeriesResponse.self, from: d)
            case key.hasPrefix("fx_"): _ = try API.decode(FxResponse.self, from: d)
            case key.hasPrefix("ratios_ref_"): _ = try API.decode(RatiosRefResponse.self, from: d)
            case key.hasPrefix("margins_"): _ = try API.decode(MarginsResponse.self, from: d)
            case key.hasPrefix("balance_"): _ = try API.decode(BalanceResponse.self, from: d)
            case key == "codal_billet": _ = try API.decode(CodalBilletResponse.self, from: d)
            case key.hasPrefix("codal_company_"): _ = try API.decode(CodalCompanyResponse.self, from: d)
            case key == "codal_letters": _ = try API.decode([CodalLetter].self, from: d)
            case key == "admin_links": _ = try API.decode([AdminLink].self, from: d)
            case key == "admin_tariffs": _ = try API.decode([Tariff].self, from: d)
            case key == "admin_official_ratios": _ = try API.decode([OfficialRatioRow].self, from: d)
            case key.hasPrefix("admin_unmapped_"): _ = try API.decode([UnmappedName].self, from: d)
            case key == "admin_rules": _ = try API.decode([MappingRule].self, from: d)
            case key == "admin_national_stats": _ = try API.decode([NationalStat].self, from: d)
            case key.hasPrefix("admin_prices_"): _ = try API.decode([ManualPrice].self, from: d)
            case key == "admin_collector_runs": _ = try API.decode([CollectorRun].self, from: d)
            case key == "admin_users": _ = try API.decode([AdminUser].self, from: d)
            default: XCTFail("unexpected demo key " + key)
            }
        }
    }

    func testDemoFilters() async throws {
        let meta = try await demo.meta().value
        let to = meta.months.max
        let from = YM.add(to, -11)
        let p = try await demo.prices(products: ["billet", "rebar"], source: "ime", unit: "rial", grain: "month", from: from, to: to).value
        XCTAssertEqual(Set(p.series.map(\.key)), Set(["billet", "rebar"]))
        XCTAssertTrue(p.x.allSatisfy { $0 >= from && $0 <= to })
        XCTAssertTrue(p.series.allSatisfy { $0.data.count == p.x.count })

        let mtx = try await demo.ratioMatrix(ym: YM.add(to, -1), source: "ime").value
        XCTAssertEqual(mtx.matrix.count, mtx.products.count)
        if let i = mtx.products.firstIndex(where: { $0.code == "billet" }) {
            XCTAssertEqual(mtx.matrix[i][i], 1)
        }
        let pair = try await demo.ratioPair(a: "rebar", b: "billet", sourceA: "ime", sourceB: "ime", from: from, to: to).value
        XCTAssertEqual(pair.series.first?.data.count, pair.x.count)

        let letters = try await demo.codalLetters(ticker: meta.companies[0].ticker, status: nil).value
        XCTAssertTrue(letters.allSatisfy { $0.ticker == meta.companies[0].ticker })
        XCTAssertEqual(try DemoDataSource.login(username: "viewer1", password: "x").role, .viewer)
        XCTAssertEqual(try DemoDataSource.login(username: "ali", password: "x").role, .editor)
        XCTAssertThrowsError(try DemoDataSource.login(username: "", password: "x"))
    }
}
