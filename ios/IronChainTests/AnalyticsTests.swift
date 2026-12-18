import XCTest
@testable import IronChain

final class AnalyticsTests: XCTestCase {
    func testMeanStdevQuantile() {
        XCTAssertEqual(Stats.mean([1, 2, 3, 4])!, 2.5, accuracy: 1e-12)
        XCTAssertEqual(Stats.stdev([2, 4, 4, 4, 5, 5, 7, 9])!, 2.13809, accuracy: 1e-4)
        XCTAssertEqual(Stats.quantile([1, 2, 3, 4], 0.5)!, 2.5, accuracy: 1e-12)
        XCTAssertEqual(Stats.quantile([1, 3, 5, 7, 9], 0.25)!, 3, accuracy: 1e-12)
        XCTAssertEqual(Stats.median([5, 1, 3])!, 3, accuracy: 1e-12)
    }

    func testPercentileAndZ() {
        XCTAssertEqual(Stats.percentileRank([1, 2, 3, 4, 5], 3)!, 50, accuracy: 1e-12)
        XCTAssertEqual(Stats.percentileRank([1, 2, 3, 4, 5], 5)!, 90, accuracy: 1e-12)
        XCTAssertEqual(Stats.zscore(5, in: [1, 2, 3, 4, 5])!, 1.264911, accuracy: 1e-5)
    }

    func testReturnsAndChange() {
        let s: [Double?] = [100, 110, nil, 121, 121]
        XCTAssertEqual(Stats.logReturns(s).count, 2)
        XCTAssertEqual(Stats.change([100, 110, 121], lag: 1)!, 10, accuracy: 1e-9)
        XCTAssertEqual(Stats.change([100, 110, 121], lag: 2)!, 21, accuracy: 1e-9)
        XCTAssertNil(Stats.change([100], lag: 1))
    }

    func testDrawdown() {
        let d = Stats.drawdown([100, 120, 90, 108])!
        XCTAssertEqual(d.current, -10, accuracy: 1e-9)
        XCTAssertEqual(d.max, -25, accuracy: 1e-9)
        XCTAssertEqual(d.peakIndex, 1)
    }

    func testOLS() {
        let f = Stats.ols(x: [1, 2, 3, 4, 5], y: [2, 4, 5, 4, 5])!
        XCTAssertEqual(f.slope, 0.6, accuracy: 1e-12)
        XCTAssertEqual(f.intercept, 2.2, accuracy: 1e-12)
        XCTAssertEqual(f.r2, 0.6, accuracy: 1e-12)
        XCTAssertEqual(f.slopeSE, 0.282843, accuracy: 1e-5)
        XCTAssertEqual(f.tStat, 2.12132, accuracy: 1e-4)
        // two-sided p for t = 2.121 with df 3 ≈ 0.124
        XCTAssertEqual(f.pValue, 0.1240, accuracy: 2e-3)
    }

    func testTDistribution() {
        // Critical values: t(0.975, 10) = 2.228, t(0.975, 30) = 2.042
        XCTAssertEqual(Stats.tTwoSidedP(2.228, df: 10), 0.05, accuracy: 1e-3)
        XCTAssertEqual(Stats.tTwoSidedP(2.042, df: 30), 0.05, accuracy: 1e-3)
        XCTAssertEqual(Stats.normalCDF(1.96), 0.975, accuracy: 1e-3)
    }

    func testTrendDetectsRising() {
        let s: [Double?] = (0..<12).map { 100 * pow(1.02, Double($0)) }
        let t = Stats.logTrend(s, window: 12)!
        XCTAssertEqual((exp(t.slope) - 1) * 100, 2, accuracy: 1e-6)
        XCTAssertEqual(SignalEngine.regime(trend: t, momentum6: 10), .rising)
        let flat: [Double?] = [100, 101, 99, 100, 101, 100, 99, 100, 101, 100, 99, 100]
        XCTAssertEqual(SignalEngine.regime(trend: Stats.logTrend(flat, window: 12), momentum6: 0), .ranging)
    }

    func testPearson() {
        let a: [Double?] = [1, 2, 3, 4, 5]
        let b: [Double?] = [2, 4, 6, 8, 10]
        XCTAssertEqual(Stats.pearson(a, b)!.r, 1, accuracy: 1e-12)
        let c: [Double?] = [5, 4, 3, 2, 1]
        XCTAssertEqual(Stats.pearson(a, c)!.r, -1, accuracy: 1e-12)
        let d: [Double?] = [1, nil, 3, 4, 5]
        XCTAssertEqual(Stats.pearson(d, b)!.n, 4)
    }

    func testLeadLag() {
        // y is x delayed by 2 periods → x leads y by 2.
        var x: [Double?] = []
        var seed = 7.0
        for _ in 0..<40 {
            seed = (seed * 9301 + 49297).truncatingRemainder(dividingBy: 233280)
            x.append(seed / 233280 - 0.5)
        }
        var y: [Double?] = [nil, nil]
        y += x.dropLast(2)
        let ll = Stats.leadLag(x, y, maxLag: 4)
        let best = ll.max { $0.r < $1.r }!
        XCTAssertEqual(best.lag, 2)
        XCTAssertEqual(best.r, 1, accuracy: 1e-9)
    }

    func testMeanReversion() {
        // AR(1) with phi = 0.5 exactly alternating deviations: half-life 1.
        var v: [Double?] = [10]
        for i in 1..<30 { v.append(5 + 0.5 * (v[i - 1]! - 5) + (i % 2 == 0 ? 0.01 : -0.01)) }
        let mr = Stats.meanReversion(v)!
        XCTAssertEqual(mr.phi, 0.5, accuracy: 0.02)
        XCTAssertEqual(mr.halfLife!, 1, accuracy: 0.06)
    }

    func testRobustZFlagsSpike() {
        var r = [0.01, -0.01, 0.02, -0.02, 0.0, 0.01, -0.01, 0.015, -0.005, 0.0, 0.01]
        r.append(0.5)
        let z = Stats.robustZ(r)!
        XCTAssertGreaterThan(abs(z.last!), 3.5)
        XCTAssertLessThan(abs(z[0]), 3.5)
        // prices from returns
        var p: [Double?] = [100]
        for x in r { if let last = p[p.count - 1] { p.append(last * exp(x)) } }
        let x = (0..<p.count).map { "140" + String(format: "%01d", $0 % 10) + "/01" }
        let a = AnomalyEngine.anomalies(key: "k", name: "n", x: x, data: p)
        XCTAssertEqual(a.count, 1)
        XCTAssertEqual(a.first?.index, p.count - 1)
    }

    func testSeasonality() {
        // Price rises 10% every Farvardin, flat otherwise, for 3 years.
        var x: [String] = [], p: [Double?] = []
        var v = 100.0
        for y in 1401...1403 {
            for m in 1...12 {
                if m == 1 && !(y == 1401) { v *= 1.1 }
                x.append(YM.format(y, m)); p.append(v)
            }
        }
        let s = SeasonalityEngine.compute(x: x, series: [p])
        XCTAssertEqual(s.values[0][0]!, log(1.1) * 100, accuracy: 1e-9)
        XCTAssertEqual(s.values[1][0]!, 0, accuracy: 1e-9)
    }

    func testDecompositionIdentity() {
        // rial = usd * fx
        let usd: [Double?] = (0..<13).map { 100 * pow(1.01, Double($0)) }
        let fx: [Double?] = (0..<13).map { 500_000 * pow(1.03, Double($0)) }
        let rial: [Double?] = (0..<13).map { usd[$0]! * fx[$0]! }
        let d = DecompositionEngine.decompose(rial: rial, usd: usd, fx: fx, months: 12)!
        XCTAssertEqual(d.rialPct, d.usdPct + d.fxPct, accuracy: 1e-9)
        XCTAssertEqual(d.fxPct, 12 * log(1.03) * 100, accuracy: 1e-9)
    }

    func testScenarioPassThrough() {
        // Product moves exactly with FX → beta 1 → +10% FX gives +10%.
        let fx: [Double?] = (0..<24).map { 1000 * pow(1.0 + Double($0 % 3) * 0.01, 1) * pow(1.02, Double($0)) }
        let prod: [Double?] = fx.map { $0.map { $0 * 5 } }
        let b = ScenarioEngine.fxBeta(product: prod, fx: fx)!
        XCTAssertEqual(b.beta, 1, accuracy: 1e-9)
        var input = ScenarioInput()
        input.fxShockPct = 10
        let res = ScenarioEngine.run(input: input, products: [("ore", "سنگ", prod)], fx: fx, links: [], margins: nil)
        XCTAssertEqual(res.products[0].changePct, 10, accuracy: 1e-6)
    }

    func testQuality() {
        let q = AnomalyEngine.quality(key: "a", name: "a", data: [nil, 1, nil, 2, 3, nil, nil], anomalies: 0)
        XCTAssertEqual(q.missing, 1)
        XCTAssertEqual(q.staleMonths, 2)
        XCTAssertEqual(q.n, 3)
    }
}
