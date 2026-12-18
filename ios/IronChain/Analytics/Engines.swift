import Foundation

enum Regime: String { case rising, falling, ranging
    var titleFa: String {
        switch self {
        case .rising: return "روند صعودی"
        case .falling: return "روند نزولی"
        case .ranging: return "بدون روند"
        }
    }
}

/// Per-product market signals computed from one monthly price series.
struct ProductSignal: Identifiable {
    let code: String
    let name: String
    let n: Int
    let lastIndex: Int?
    let last: Double?
    let mom: Double?
    let yoy: Double?
    let mom3: Double?
    let mom6: Double?
    let mom12: Double?
    /// Log-trend over the last 12 months: slope per month in %, t, p, R².
    let trend: Stats.OLS?
    let volAnnual: Double?
    let percentile: Double?
    let z: Double?
    let drawdown: Double?
    let maxDrawdown: Double?
    let peakIndex: Int?
    let regime: Regime
    var id: String { code }

    /// Fitted trend change per month, in percent.
    var trendMonthlyPct: Double? { trend.map { (exp($0.slope) - 1) * 100 } }
    var trendSignificant: Bool { (trend?.pValue ?? 1) < 0.05 }
}

enum SignalEngine {
    static func compute(code: String, name: String, series: [Double?]) -> ProductSignal {
        let vals = Stats.clean(series)
        let li = series.lastIndex { $0 != nil }
        let last = li.flatMap { series[$0] }
        let trend = Stats.logTrend(series, window: 12)
        let dd = Stats.drawdown(series)
        var pct: Double?, z: Double?
        if let last {
            pct = Stats.percentileRank(vals, last)
            z = Stats.zscore(last, in: vals)
        }
        return ProductSignal(
            code: code, name: name, n: vals.count, lastIndex: li, last: last,
            mom: Stats.change(series, lag: 1), yoy: Stats.change(series, lag: 12),
            mom3: Stats.change(series, lag: 3), mom6: Stats.change(series, lag: 6), mom12: Stats.change(series, lag: 12),
            trend: trend, volAnnual: Stats.annualizedVol(series, window: 24),
            percentile: pct, z: z, drawdown: dd?.current, maxDrawdown: dd?.max, peakIndex: dd?.peakIndex,
            regime: regime(trend: trend, momentum6: Stats.change(series, lag: 6)))
    }

    /// Rising / falling when the 12-month log-trend slope is significant at 5% (and agrees in sign
    /// with the 6-month momentum); otherwise ranging.
    static func regime(trend: Stats.OLS?, momentum6: Double?) -> Regime {
        guard let t = trend, t.n >= 6, t.pValue < 0.05 else { return .ranging }
        if t.slope > 0 && (momentum6 ?? 0) >= 0 { return .rising }
        if t.slope < 0 && (momentum6 ?? 0) <= 0 { return .falling }
        return .ranging
    }
}

// MARK: - Chain economics

struct LinkEconomics: Identifiable {
    let code: String
    let name: String
    let output: String
    let n: Int
    let lastIndex: Int?
    let margin: Double?
    let marginPct: Double?
    let spread: Double?
    let energy: Double?
    /// Margin % 12 months earlier.
    let marginPctYearAgo: Double?
    /// Percentile of the current margin % within its own history.
    let percentile: Double?
    /// Historical band of the spread (10th / 50th / 90th percentile).
    let spreadP10: Double?
    let spreadP50: Double?
    let spreadP90: Double?
    let marginPctP20: Double?
    let squeezed: Bool
    let squeezeReason: String?
    let spreadAboveBand: Bool?
    let spreadBelowBand: Bool?
    var id: String { code }
}

enum ChainEngine {
    static func links(_ r: MarginsResponse) -> [LinkEconomics] {
        r.links.map { l in
            let li = l.margin.lastIndex { $0 != nil } ?? l.marginPct.lastIndex { $0 != nil }
            func at(_ a: [Double?], _ i: Int?) -> Double? { guard let i, i < a.count else { return nil }; return a[i] }
            let mp = at(l.marginPct, li)
            let m = at(l.margin, li)
            let sp = at(l.spread, li)
            let hist = Stats.clean(l.marginPct)
            let sph = Stats.clean(l.spread)
            let p20 = Stats.quantile(hist, 0.2)
            let yearAgo: Double? = li.flatMap { i in i >= 12 && i - 12 < l.marginPct.count ? l.marginPct[i - 12] : nil }
            var squeezed = false
            var reason: String?
            if let m, m < 0 {
                squeezed = true; reason = "حاشیه منفی"
            } else if let mp, let p20, mp <= p20, hist.count >= 12 {
                squeezed = true; reason = "حاشیه در ۲۰٪ پایین تاریخچه"
            } else if let mp, let ya = yearAgo, ya - mp >= 5 {
                squeezed = true; reason = "افت بیش از ۵ واحد درصد نسبت به سال قبل"
            }
            let p10 = Stats.quantile(sph, 0.1), p90 = Stats.quantile(sph, 0.9)
            return LinkEconomics(
                code: l.code, name: l.nameFa, output: l.output, n: hist.count, lastIndex: li,
                margin: m, marginPct: mp, spread: sp, energy: at(l.energy, li), marginPctYearAgo: yearAgo,
                percentile: mp.flatMap { Stats.percentileRank(hist, $0) },
                spreadP10: p10, spreadP50: Stats.quantile(sph, 0.5), spreadP90: p90, marginPctP20: p20,
                squeezed: squeezed, squeezeReason: reason,
                spreadAboveBand: (sp != nil && p90 != nil) ? sp! > p90! : nil,
                spreadBelowBand: (sp != nil && p10 != nil) ? sp! < p10! : nil)
        }
    }

    /// Share of each link in the sum of positive margins of the given links (%), latest month.
    static func profitShares(_ links: [LinkEconomics]) -> [String: Double] {
        let total = links.compactMap { $0.margin }.filter { $0 > 0 }.reduce(0, +)
        var out: [String: Double] = [:]
        for l in links { if let m = l.margin, m > 0, total > 0 { out[l.code] = m / total * 100 } }
        return out
    }

    /// Main long-route chain used for the waterfall.
    static let route = ["ore_to_concentrate", "concentrate_to_pellet", "pellet_to_dri", "dri_to_billet", "billet_to_rebar"]
}

// MARK: - Ratios vs official bands

struct RatioStats: Identifiable {
    let code: String
    let name: String
    let n: Int
    let lastIndex: Int?
    /// Latest ratio in percent.
    let last: Double?
    let band: RatioBand?
    /// Distance to the cap in percentage points (cap − ratio); negative = above the cap.
    let toCap: Double?
    /// Distance to the floor (ratio − floor); negative = below the floor.
    let toFloor: Double?
    let breached: Bool
    let monthsAboveCap: Int
    let monthsBelowFloor: Int
    let monthsWithBand: Int
    let consecutiveBreach: Int
    let reversion: Stats.MeanReversion?
    var id: String { code }

    var timeAboveCapPct: Double? { monthsWithBand > 0 ? Double(monthsAboveCap) / Double(monthsWithBand) * 100 : nil }
}

enum RatioEngine {
    static func band(_ bands: [RatioBand], product: String, ym: String) -> RatioBand? {
        bands.filter { $0.product == product && $0.refProduct == "billet" && $0.from <= ym && ($0.to == nil || ym <= $0.to!) }
            .sorted { $0.from > $1.from }.first
    }

    static func compute(_ r: RatiosRefResponse) -> [RatioStats] {
        r.series.map { s in
            let pct: [Double?] = s.data.map { $0.map { $0 * 100 } }
            let li = pct.lastIndex { $0 != nil }
            let last = li.flatMap { pct[$0] }
            let b = li.flatMap { band(r.bands, product: s.key, ym: r.x[$0]) }
            var above = 0, below = 0, withBand = 0
            var run = 0, curRun = 0
            for i in pct.indices where i < r.x.count {
                guard let v = pct[i], let bb = band(r.bands, product: s.key, ym: r.x[i]) else { curRun = 0; continue }
                withBand += 1
                var breach = false
                if let mx = bb.maxPct, v > mx { above += 1; breach = true }
                if let mn = bb.minPct, v < mn { below += 1; breach = true }
                curRun = breach ? curRun + 1 : 0
                run = curRun
            }
            let breached: Bool = {
                guard let v = last, let b else { return false }
                if let mx = b.maxPct, v > mx { return true }
                if let mn = b.minPct, v < mn { return true }
                return false
            }()
            return RatioStats(
                code: s.key, name: s.nameFa, n: Stats.clean(pct).count, lastIndex: li, last: last, band: b,
                toCap: (last != nil && b?.maxPct != nil) ? b!.maxPct! - last! : nil,
                toFloor: (last != nil && b?.minPct != nil) ? last! - b!.minPct! : nil,
                breached: breached, monthsAboveCap: above, monthsBelowFloor: below, monthsWithBand: withBand,
                consecutiveBreach: run, reversion: Stats.meanReversion(pct))
        }
    }
}

// MARK: - Anomalies / data quality

struct Anomaly: Identifiable {
    let series: String
    let name: String
    let index: Int
    let x: String
    let value: Double
    /// Modified z-score of the monthly log return.
    let score: Double
    let returnPct: Double
    var id: String { series + "|" + x }
}

struct SeriesQuality: Identifiable {
    let series: String
    let name: String
    let n: Int
    let missing: Int
    /// Trailing months without data at the end of the axis.
    let staleMonths: Int
    let anomalies: Int
    var id: String { series }
}

enum AnomalyEngine {
    /// Flags months whose log return has |modified z| > threshold (Iglewicz–Hoaglin suggest 3.5).
    static func anomalies(key: String, name: String, x: [String], data: [Double?], threshold: Double = 3.5) -> [Anomaly] {
        var idx: [Int] = [], rets: [Double] = []
        for i in data.indices where i > 0 && i < x.count {
            if let v = data[i], let p = data[i - 1], v > 0, p > 0 { idx.append(i); rets.append(log(v / p)) }
        }
        guard rets.count >= 8, let z = Stats.robustZ(rets) else { return [] }
        var out: [Anomaly] = []
        for k in z.indices where abs(z[k]) > threshold {
            let i = idx[k]
            out.append(Anomaly(series: key, name: name, index: i, x: x[i], value: data[i] ?? 0, score: z[k], returnPct: (exp(rets[k]) - 1) * 100))
        }
        return out
    }

    static func quality(key: String, name: String, data: [Double?], anomalies: Int) -> SeriesQuality {
        let n = Stats.clean(data).count
        let first = data.firstIndex { $0 != nil }
        let last = data.lastIndex { $0 != nil }
        let missing: Int = {
            guard let f = first, let l = last else { return 0 }
            return data[f...l].filter { $0 == nil }.count
        }()
        let stale = last.map { data.count - 1 - $0 } ?? data.count
        return SeriesQuality(series: key, name: name, n: n, missing: missing, staleMonths: n == 0 ? data.count : stale, anomalies: anomalies)
    }
}

// MARK: - Seasonality

struct Seasonality {
    /// months × series average log return in % (nil when fewer than 2 observations).
    let values: [[Double?]]
    let counts: [[Int]]
}

enum SeasonalityEngine {
    /// Average monthly log return by Jalali month (1 = Farvardin … 12 = Esfand).
    static func compute(x: [String], series: [[Double?]]) -> Seasonality {
        var values: [[Double?]] = [], counts: [[Int]] = []
        for m in 1...12 {
            var row: [Double?] = [], cnt: [Int] = []
            for s in series {
                var acc: [Double] = []
                for i in s.indices where i > 0 && i < x.count {
                    guard YM.parse(x[i]).1 == m, let v = s[i], let p = s[i - 1], v > 0, p > 0 else { continue }
                    acc.append(log(v / p) * 100)
                }
                row.append(acc.count >= 2 ? Stats.mean(acc) : nil)
                cnt.append(acc.count)
            }
            values.append(row); counts.append(cnt)
        }
        return Seasonality(values: values, counts: counts)
    }
}

// MARK: - FX decomposition

struct FXDecomposition {
    /// Log change of the rial price over the window, in %.
    let rialPct: Double
    /// Log change of the USD price over the window, in %.
    let usdPct: Double
    /// Log change of the free-market dollar, in %.
    let fxPct: Double
    let fromIndex: Int
    let toIndex: Int
}

enum DecompositionEngine {
    /// ln(P_rial) = ln(P_usd) + ln(FX). Over a window, the rial move splits into the real (USD) move and the FX move.
    static func decompose(rial: [Double?], usd: [Double?], fx: [Double?], months: Int) -> FXDecomposition? {
        let n = min(rial.count, usd.count, fx.count)
        guard n > months else { return nil }
        func ok(_ i: Int) -> Bool {
            guard i >= 0, i < n, let a = rial[i], let b = usd[i], let c = fx[i] else { return false }
            return a > 0 && b > 0 && c > 0
        }
        guard let to = (0..<n).reversed().first(where: { ok($0) }) else { return nil }
        let from = to - months
        guard ok(from) else { return nil }
        return FXDecomposition(rialPct: log(rial[to]! / rial[from]!) * 100,
                               usdPct: log(usd[to]! / usd[from]!) * 100,
                               fxPct: log(fx[to]! / fx[from]!) * 100,
                               fromIndex: from, toIndex: to)
    }
}

// MARK: - Scenario

struct ScenarioInput {
    var fxShockPct: Double = 0
    /// Extra shock on ore, in percent (on top of FX pass-through).
    var oreShockPct: Double = 0
    /// Extra shock on billet, in percent.
    var billetShockPct: Double = 0
    /// Shock on energy tariffs, in percent.
    var energyShockPct: Double = 0
}

struct ScenarioProduct: Identifiable {
    let code: String
    let name: String
    let base: Double
    let beta: Double
    let betaN: Int
    let shocked: Double
    var changePct: Double { base != 0 ? (shocked / base - 1) * 100 : 0 }
    var id: String { code }
}

struct ScenarioLink: Identifiable {
    let code: String
    let name: String
    let baseMargin: Double?
    let shockedMargin: Double?
    let baseMarginPct: Double?
    let shockedMarginPct: Double?
    var id: String { code }
}

struct ScenarioResult {
    let products: [ScenarioProduct]
    let links: [ScenarioLink]
    /// Ratio to the reference billet, before and after (%).
    let ratios: [(code: String, name: String, base: Double, shocked: Double)]
}

enum ScenarioEngine {
    /// FX pass-through beta: OLS slope of monthly log returns of the product on log returns of the free dollar.
    static func fxBeta(product: [Double?], fx: [Double?]) -> (beta: Double, n: Int)? {
        let a = Stats.alignedLogReturns(product), b = Stats.alignedLogReturns(fx)
        var x: [Double] = [], y: [Double] = []
        for i in 0..<min(a.count, b.count) {
            if let p = a[i], let f = b[i] { x.append(f); y.append(p) }
        }
        guard let fit = Stats.ols(x: x, y: y) else { return nil }
        return (fit.slope, fit.n)
    }

    /// Scenario model (stated in the UI):
    ///  P' = P · (1 + FX shock)^β_FX · (1 + own shock)
    ///  link margin' = P'_out − Σ tons_per_ton · P'_in − energy · (1 + energy shock)
    /// β_FX is estimated from history; products without an estimate use β = 1 only for the FX part if nothing else is known? No:
    /// products without an estimate are left with β = 0 and flagged by betaN = 0.
    static func run(input: ScenarioInput,
                    products: [(code: String, name: String, rial: [Double?])],
                    fx: [Double?],
                    links: [ChainLink],
                    margins: MarginsResponse?) -> ScenarioResult {
        var out: [ScenarioProduct] = []
        var price: [String: (base: Double, shocked: Double)] = [:]
        for p in products {
            guard let li = p.rial.lastIndex(where: { $0 != nil }), let base = p.rial[li], base > 0 else { continue }
            let b = fxBeta(product: p.rial, fx: fx)
            let beta = b?.beta ?? 0
            var shocked = base * pow(1 + input.fxShockPct / 100, beta)
            if p.code == "ore" { shocked *= 1 + input.oreShockPct / 100 }
            if p.code == "billet" { shocked *= 1 + input.billetShockPct / 100 }
            out.append(ScenarioProduct(code: p.code, name: p.name, base: base, beta: beta, betaN: b?.n ?? 0, shocked: shocked))
            price[p.code] = (base, shocked)
        }
        var linkOut: [ScenarioLink] = []
        for l in links {
            guard let o = price[l.output] else { continue }
            var baseIn = 0.0, shockedIn = 0.0, complete = true
            for inp in l.inputs {
                guard let p = price[inp.product] else { complete = false; break }
                baseIn += inp.tonsPerTon * p.base
                shockedIn += inp.tonsPerTon * p.shocked
            }
            guard complete else { continue }
            let ml = margins?.links.first { $0.code == l.code }
            let energy: Double? = ml.flatMap { m in m.energy.lastIndex { $0 != nil }.flatMap { $0 < m.energy.count ? m.energy[$0] : nil } }
            let e = energy ?? 0
            let bm = o.base - baseIn - e
            let sm = o.shocked - shockedIn - e * (1 + input.energyShockPct / 100)
            linkOut.append(ScenarioLink(code: l.code, name: l.nameFa, baseMargin: bm, shockedMargin: sm,
                                        baseMarginPct: o.base != 0 ? bm / o.base * 100 : nil,
                                        shockedMarginPct: o.shocked != 0 ? sm / o.shocked * 100 : nil))
        }
        var ratios: [(code: String, name: String, base: Double, shocked: Double)] = []
        if let billet = price["billet"], billet.base > 0 {
            for p in out where p.code != "billet" {
                ratios.append((p.code, p.name, p.base / billet.base * 100, billet.shocked != 0 ? p.shocked / billet.shocked * 100 : 0))
            }
        }
        return ScenarioResult(products: out, links: linkOut, ratios: ratios)
    }
}
