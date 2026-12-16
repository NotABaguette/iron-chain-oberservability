import Foundation

/// Pure statistics used by the analytics screens. No UI, no I/O — every function is unit-tested
/// on known inputs in IronChainTests/AnalyticsTests.swift.
enum Stats {
    static func clean(_ a: [Double?]) -> [Double] { a.compactMap { $0 }.filter { $0.isFinite } }

    static func mean(_ a: [Double]) -> Double? {
        a.isEmpty ? nil : a.reduce(0, +) / Double(a.count)
    }

    /// Sample standard deviation (n − 1).
    static func stdev(_ a: [Double]) -> Double? {
        guard a.count >= 2, let m = mean(a) else { return nil }
        let ss = a.reduce(0) { $0 + ($1 - m) * ($1 - m) }
        return (ss / Double(a.count - 1)).squareRoot()
    }

    static func median(_ a: [Double]) -> Double? { quantile(a, 0.5) }

    /// Linear-interpolated quantile (R type 7 / numpy default).
    static func quantile(_ a: [Double], _ q: Double) -> Double? {
        guard !a.isEmpty else { return nil }
        let s = a.sorted()
        if s.count == 1 { return s[0] }
        let pos = min(max(q, 0), 1) * Double(s.count - 1)
        let lo = Int(pos.rounded(.down)), hi = min(lo + 1, s.count - 1)
        let f = pos - Double(lo)
        return s[lo] + (s[hi] - s[lo]) * f
    }

    /// Percentile rank of v in a (0…100): share of observations below v plus half of the ties.
    static func percentileRank(_ a: [Double], _ v: Double) -> Double? {
        guard !a.isEmpty else { return nil }
        let below = a.filter { $0 < v }.count
        let ties = a.filter { $0 == v }.count
        return (Double(below) + 0.5 * Double(ties)) / Double(a.count) * 100
    }

    static func zscore(_ v: Double, in a: [Double]) -> Double? {
        guard let m = mean(a), let s = stdev(a), s > 0 else { return nil }
        return (v - m) / s
    }

    /// Log returns ln(p_t / p_{t-1}); a gap (nil) breaks the chain.
    static func logReturns(_ a: [Double?]) -> [Double] {
        var out: [Double] = []
        var prev: Double?
        for v in a {
            guard let v, v > 0 else { prev = nil; continue }
            if let p = prev { out.append(log(v / p)) }
            prev = v
        }
        return out
    }

    /// Log return per index, aligned with the input (nil where undefined) — for paired analysis.
    static func alignedLogReturns(_ a: [Double?]) -> [Double?] {
        a.indices.map { i -> Double? in
            guard i > 0, let v = a[i], let p = a[i - 1], v > 0, p > 0 else { return nil }
            return log(v / p)
        }
    }

    /// Change in percent between the last observation and the observation lag indices earlier.
    static func change(_ a: [Double?], lag: Int) -> Double? {
        guard let last = a.lastIndex(where: { $0 != nil }) else { return nil }
        let j = last - lag
        guard j >= 0, let v = a[last], let p = a[j], p != 0 else { return nil }
        return (v / p - 1) * 100
    }

    /// Annualised volatility of monthly log returns, in percent.
    static func annualizedVol(_ a: [Double?], window: Int? = nil) -> Double? {
        var r = logReturns(a)
        if let w = window, r.count > w { r = Array(r.suffix(w)) }
        guard let s = stdev(r) else { return nil }
        return s * 12.0.squareRoot() * 100
    }

    /// Current drawdown from the running peak (≤ 0, percent), the maximum drawdown, and the peak index.
    static func drawdown(_ a: [Double?]) -> (current: Double, max: Double, peakIndex: Int)? {
        var peak = -Double.infinity
        var peakIdx = -1
        var maxDD = 0.0
        var cur = 0.0
        var any = false
        for (i, v) in a.enumerated() {
            guard let v, v > 0 else { continue }
            any = true
            if v > peak { peak = v; peakIdx = i }
            let dd = (v / peak - 1) * 100
            cur = dd
            maxDD = min(maxDD, dd)
        }
        return any ? (cur, maxDD, peakIdx) : nil
    }

    struct OLS {
        let slope: Double
        let intercept: Double
        let slopeSE: Double
        let tStat: Double
        let r2: Double
        let n: Int
        let df: Int
        /// Two-sided p-value from Student's t.
        var pValue: Double { Stats.tTwoSidedP(tStat, df: df) }
    }

    /// Ordinary least squares y = a + b·x.
    static func ols(x: [Double], y: [Double]) -> OLS? {
        let n = min(x.count, y.count)
        guard n >= 3 else { return nil }
        guard let mx = mean(Array(x.prefix(n))), let my = mean(Array(y.prefix(n))) else { return nil }
        var sxx = 0.0, sxy = 0.0, syy = 0.0
        for i in 0..<n {
            let dx = x[i] - mx, dy = y[i] - my
            sxx += dx * dx; sxy += dx * dy; syy += dy * dy
        }
        guard sxx > 0 else { return nil }
        let b = sxy / sxx
        let a = my - b * mx
        var sse = 0.0
        for i in 0..<n {
            let e = y[i] - a - b * x[i]
            sse += e * e
        }
        let df = n - 2
        let se = df > 0 ? (sse / Double(df) / sxx).squareRoot() : 0
        let t: Double = se > 0 ? b / se : (b == 0 ? 0 : (b > 0 ? .infinity : -.infinity))
        let r2 = syy > 0 ? 1 - sse / syy : 0
        return OLS(slope: b, intercept: a, slopeSE: se, tStat: t, r2: r2, n: n, df: df)
    }

    /// Trend over the last window observations: OLS of ln(price) on the month index.
    static func logTrend(_ a: [Double?], window: Int) -> OLS? {
        let tail = Array(a.suffix(window))
        var x: [Double] = [], y: [Double] = []
        for (i, v) in tail.enumerated() {
            if let v, v > 0 { x.append(Double(i)); y.append(log(v)) }
        }
        return ols(x: x, y: y)
    }

    // MARK: Distributions

    /// Regularised incomplete beta I_x(a, b).
    static func betaIncomplete(_ x: Double, _ a: Double, _ b: Double) -> Double {
        if x <= 0 { return 0 }
        if x >= 1 { return 1 }
        let lbeta = lgamma(a) + lgamma(b) - lgamma(a + b)
        let front = exp(log(x) * a + log(1 - x) * b - lbeta)
        if x < (a + 1) / (a + b + 2) {
            return front * betaCF(x, a, b) / a
        }
        return 1 - exp(log(1 - x) * b + log(x) * a - lbeta) * betaCF(1 - x, b, a) / b
    }

    private static func betaCF(_ x: Double, _ a: Double, _ b: Double) -> Double {
        let maxIter = 300, eps = 1e-14
        let qab = a + b, qap = a + 1, qam = a - 1
        var c = 1.0
        var d = 1 - qab * x / qap
        if abs(d) < 1e-300 { d = 1e-300 }
        d = 1 / d
        var h = d
        for m in 1...maxIter {
            let m2 = Double(2 * m)
            var aa = Double(m) * (b - Double(m)) * x / ((qam + m2) * (a + m2))
            d = 1 + aa * d; if abs(d) < 1e-300 { d = 1e-300 }
            c = 1 + aa / c; if abs(c) < 1e-300 { c = 1e-300 }
            d = 1 / d
            h *= d * c
            aa = -(a + Double(m)) * (qab + Double(m)) * x / ((a + m2) * (qap + m2))
            d = 1 + aa * d; if abs(d) < 1e-300 { d = 1e-300 }
            c = 1 + aa / c; if abs(c) < 1e-300 { c = 1e-300 }
            d = 1 / d
            let del = d * c
            h *= del
            if abs(del - 1) < eps { break }
        }
        return h
    }

    /// Two-sided p-value P(|T| ≥ |t|) for Student's t with df degrees of freedom.
    static func tTwoSidedP(_ t: Double, df: Int) -> Double {
        guard df > 0 else { return .nan }
        if t.isInfinite { return 0 }
        let x = Double(df) / (Double(df) + t * t)
        return betaIncomplete(x, Double(df) / 2, 0.5)
    }

    /// Standard normal CDF.
    static func normalCDF(_ z: Double) -> Double {
        0.5 * erfc(-z / 2.0.squareRoot())
    }

    // MARK: Correlation

    /// Pearson correlation of paired observations (pairs with nil are dropped).
    static func pearson(_ a: [Double?], _ b: [Double?]) -> (r: Double, n: Int)? {
        var xs: [Double] = [], ys: [Double] = []
        for i in 0..<min(a.count, b.count) {
            if let x = a[i], let y = b[i], x.isFinite, y.isFinite { xs.append(x); ys.append(y) }
        }
        let n = xs.count
        guard n >= 3, let mx = mean(xs), let my = mean(ys) else { return nil }
        var sxy = 0.0, sxx = 0.0, syy = 0.0
        for i in 0..<n {
            sxy += (xs[i] - mx) * (ys[i] - my)
            sxx += (xs[i] - mx) * (xs[i] - mx)
            syy += (ys[i] - my) * (ys[i] - my)
        }
        guard sxx > 0, syy > 0 else { return nil }
        return (sxy / (sxx * syy).squareRoot(), n)
    }

    /// Approximate two-sided p-value for a correlation (Fisher z, normal approximation).
    static func correlationP(_ r: Double, n: Int) -> Double? {
        guard n > 3 else { return nil }
        if abs(r) >= 1 { return 0 }
        let z = 0.5 * log((1 + r) / (1 - r)) * Double(n - 3).squareRoot()
        return 2 * (1 - normalCDF(abs(z)))
    }

    /// Cross-correlation: corr(x_t, y_(t+lag)). A positive lag at the peak means x leads y by that many periods.
    static func crossCorrelation(_ x: [Double?], _ y: [Double?], lag: Int) -> (r: Double, n: Int)? {
        let n = min(x.count, y.count)
        var xs: [Double?] = [], ys: [Double?] = []
        for t in 0..<n {
            let j = t + lag
            xs.append(x[t])
            ys.append(j >= 0 && j < n ? y[j] : nil)
        }
        return pearson(xs, ys)
    }

    static func leadLag(_ x: [Double?], _ y: [Double?], maxLag: Int = 6) -> [(lag: Int, r: Double, n: Int)] {
        (-maxLag...maxLag).compactMap { l in
            crossCorrelation(x, y, lag: l).map { (lag: l, r: $0.r, n: $0.n) }
        }
    }

    // MARK: Mean reversion

    struct MeanReversion {
        let phi: Double
        let halfLife: Double?
        let mean: Double
        let n: Int
        let adfT: Double?
        /// MacKinnon 5% critical value for the ADF test with a constant (large sample) ≈ −2.86.
        var stationary5pct: Bool? { adfT.map { $0 < -2.86 } }
    }

    /// AR(1): x_t = c + φ·x_(t−1) + e. Half-life = ln 0.5 / ln φ (when 0 < φ < 1).
    /// Also a Dickey–Fuller t-statistic (constant, no lags) for the unit-root null.
    static func meanReversion(_ series: [Double?]) -> MeanReversion? {
        let v = clean(series)
        guard v.count >= 8, let mu = mean(v) else { return nil }
        var x: [Double] = [], y: [Double] = []
        for i in 1..<v.count { x.append(v[i - 1]); y.append(v[i]) }
        guard let fit = ols(x: x, y: y) else { return nil }
        let phi = fit.slope
        let hl: Double? = (phi > 0 && phi < 1) ? log(0.5) / log(phi) : nil
        var dx: [Double] = [], xl: [Double] = []
        for i in 1..<v.count { dx.append(v[i] - v[i - 1]); xl.append(v[i - 1]) }
        let adf = ols(x: xl, y: dx)?.tStat
        return MeanReversion(phi: phi, halfLife: hl, mean: mu, n: v.count, adfT: adf)
    }

    // MARK: Robust outliers

    static func mad(_ a: [Double]) -> Double? {
        guard let m = median(a) else { return nil }
        return median(a.map { abs($0 - m) })
    }

    /// Modified z-scores 0.6745·(x − median)/MAD. Nil when MAD is 0.
    static func robustZ(_ a: [Double]) -> [Double]? {
        guard let m = median(a), let d = mad(a), d > 0 else { return nil }
        return a.map { 0.6745 * ($0 - m) / d }
    }
}
