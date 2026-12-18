import Foundation

/// Everything the analytics screens need, fetched once from the existing API endpoints.
struct AnalyticsBundle {
    var meta: Meta?
    var source: String
    var method: String
    var x: [String] = []
    var rial: [String: Series] = [:]
    var usd: [String: Series] = [:]
    var names: [String: String] = [:]
    var fxX: [String] = []
    var fxFree: [Double?] = []
    var fxNima: [Double?] = []
    var margins: MarginsResponse?
    var ratios: RatiosRefResponse?
    var codal: [CodalCompanyResponse] = []
    var fromCache = false
    var fetchedAt = Date()
    var liveError: String?

    var products: [Product] { (meta?.products ?? []).sorted { $0.sortOrder < $1.sortOrder } }
    var codes: [String] { products.map(\.code).filter { (rial[$0]?.data.contains { $0 != nil }) ?? false } }
    func name(_ code: String) -> String { names[code] ?? meta?.productName(code) ?? code }
    func rialSeries(_ code: String) -> [Double?] { rial[code]?.data ?? [] }
    func usdSeries(_ code: String) -> [Double?] { usd[code]?.data ?? [] }

    /// Free-dollar series aligned to the price axis x.
    var fxAligned: [Double?] {
        var map: [String: Double?] = [:]
        for (i, k) in fxX.enumerated() where i < fxFree.count { map[YM.of(k)] = fxFree[i] }
        return x.map { map[YM.of($0)] ?? nil }
    }
    var nimaAligned: [Double?] {
        var map: [String: Double?] = [:]
        for (i, k) in fxX.enumerated() where i < fxNima.count { map[YM.of(k)] = fxNima[i] }
        return x.map { map[YM.of($0)] ?? nil }
    }

    var signals: [ProductSignal] {
        codes.map { SignalEngine.compute(code: $0, name: name($0), series: rialSeries($0)) }
    }
}

enum AnalyticsLoader {
    static func load(session source: DataSource, meta: Meta?, priceSource: String, ref: String, method: String) async throws -> Loaded<AnalyticsBundle> {
        let codes = (meta?.products ?? []).map(\.code)
        async let rialL = source.prices(products: codes, source: priceSource, unit: "rial", grain: "month", from: nil, to: nil)
        async let usdL = source.prices(products: codes, source: priceSource, unit: "usd", grain: "month", from: nil, to: nil)
        async let fxL = source.fx(grain: "month", from: nil, to: nil)
        async let mgL = source.margins(method: method, unit: "rial", source: priceSource, from: nil, to: nil)
        async let rrL = source.ratiosRef(source: priceSource, ref: ref, from: nil, to: nil)
        let rial = try await rialL
        var b = AnalyticsBundle(meta: meta, source: priceSource, method: method)
        b.x = rial.value.x
        for s in rial.value.series { b.rial[s.key] = s; b.names[s.key] = s.nameFa }
        b.fromCache = rial.fromCache
        b.fetchedAt = rial.fetchedAt
        b.liveError = rial.liveError
        if let usd = try? await usdL { for s in usd.value.series { b.usd[s.key] = s } }
        if let fx = try? await fxL {
            b.fxX = fx.value.x
            b.fxFree = fx.value.series.first { $0.key == "free" }?.data ?? []
            b.fxNima = fx.value.series.first { $0.key == "nima" }?.data ?? []
        }
        b.margins = (try? await mgL)?.value
        b.ratios = (try? await rrL)?.value
        if let meta {
            for c in meta.companies {
                if let r = try? await source.codalCompany(ticker: c.ticker) { b.codal.append(r.value) }
            }
        }
        return Loaded(value: b, fetchedAt: b.fetchedAt, fromCache: b.fromCache, liveError: b.liveError)
    }
}

// MARK: - Insights

enum InsightSeverity: Int, Comparable {
    case info = 0, watch = 1, alert = 2
    static func < (a: InsightSeverity, b: InsightSeverity) -> Bool { a.rawValue < b.rawValue }
    var titleFa: String {
        switch self {
        case .info: return "اطلاع"
        case .watch: return "قابل توجه"
        case .alert: return "هشدار"
        }
    }
}

enum InsightTarget: Hashable {
    case product(String)
    case chain
    case ratios
    case relations
    case quality
    case scenario
    case companies
}

struct Insight: Identifiable {
    let id: String
    let severity: InsightSeverity
    let category: String
    let title: String
    let detail: String
    let metric: String
    let method: String
    let target: InsightTarget
    /// Ranking score inside a severity class.
    let score: Double
}

enum InsightEngine {
    static func fa(_ v: Double?, digits: Int = 1) -> String { Fmt.num(v, digits: digits) }
    static func pct(_ v: Double?) -> String { Fmt.pct(v, signed: true) }

    static func insights(_ b: AnalyticsBundle) -> [Insight] {
        var out: [Insight] = []
        let sig = b.signals
        // Product extremes
        for s in sig {
            if let p = s.percentile, s.n >= 24 {
                if p >= 90 {
                    out.append(Insight(id: "pct-hi-" + s.code, severity: p >= 97 ? .alert : .watch, category: "ارزش‌گذاری",
                                       title: s.name + " در محدوده گران تاریخی",
                                       detail: "قیمت فعلی در صدک " + fa(p, digits: 0) + " تاریخچه " + Fmt.faDigits(s.n) + " ماهه است (z = " + fa(s.z, digits: 2) + ").",
                                       metric: "صدک " + fa(p, digits: 0), method: "رتبه صدکی قیمت جاری نسبت به کل تاریخچه ماهانه همان محصول",
                                       target: .product(s.code), score: p))
                } else if p <= 10 {
                    out.append(Insight(id: "pct-lo-" + s.code, severity: p <= 3 ? .alert : .watch, category: "ارزش‌گذاری",
                                       title: s.name + " در محدوده ارزان تاریخی",
                                       detail: "قیمت فعلی در صدک " + fa(p, digits: 0) + " تاریخچه " + Fmt.faDigits(s.n) + " ماهه است (z = " + fa(s.z, digits: 2) + ").",
                                       metric: "صدک " + fa(p, digits: 0), method: "رتبه صدکی قیمت جاری نسبت به کل تاریخچه ماهانه همان محصول",
                                       target: .product(s.code), score: 100 - p))
                }
            }
            if let m = s.mom, let vol = s.volAnnual, vol > 0 {
                let monthlyVol = vol / 12.0.squareRoot()
                let k = abs(m) / monthlyVol
                if k >= 2 {
                    out.append(Insight(id: "move-" + s.code, severity: k >= 3 ? .alert : .watch, category: "حرکت قیمت",
                                       title: s.name + (m > 0 ? " جهش ماهانه بزرگ" : " افت ماهانه بزرگ"),
                                       detail: "تغییر ماهانه " + pct(m) + " حدود " + fa(k) + " برابر نوسان ماهانه معمول (" + fa(monthlyVol) + "٪) است.",
                                       metric: pct(m), method: "|بازده ماهانه| ÷ (نوسان سالانه ۲۴ ماهه ÷ √۱۲)",
                                       target: .product(s.code), score: k))
                }
            }
            if s.regime != .ranging, let t = s.trend {
                out.append(Insight(id: "trend-" + s.code, severity: .info, category: "روند",
                                   title: s.name + ": " + s.regime.titleFa,
                                   detail: "شیب روند ۱۲ ماهه حدود " + pct(s.trendMonthlyPct) + " در ماه (t = " + fa(t.tStat, digits: 2) + "، p = " + fa(t.pValue, digits: 3) + "، n = " + Fmt.faDigits(t.n) + ").",
                                   metric: pct(s.mom6) + " در ۶ ماه", method: "رگرسیون ln(قیمت) بر زمان در ۱۲ ماه اخیر؛ معناداری با آزمون t در سطح ۵٪",
                                   target: .product(s.code), score: abs(t.tStat)))
            }
            if let dd = s.drawdown, dd <= -15 {
                out.append(Insight(id: "dd-" + s.code, severity: dd <= -30 ? .alert : .watch, category: "فاصله از سقف",
                                   title: s.name + " " + Fmt.pct(abs(dd)) + " زیر سقف تاریخی",
                                   detail: "سقف در " + (s.peakIndex.flatMap { $0 < b.x.count ? Fmt.jDate(b.x[$0]) : nil } ?? "—") + " ثبت شده؛ بیشترین افت تاریخی " + Fmt.pct(s.maxDrawdown.map { abs($0) }) + ".",
                                   metric: pct(dd), method: "قیمت جاری ÷ بیشترین قیمت تا امروز − ۱",
                                   target: .product(s.code), score: abs(dd)))
            }
        }
        // Chain economics
        if let mg = b.margins {
            for l in ChainEngine.links(mg) where l.squeezed {
                out.append(Insight(id: "squeeze-" + l.code, severity: (l.margin ?? 0) < 0 ? .alert : .watch, category: "اقتصاد زنجیره",
                                   title: "فشار بر حاشیه «" + l.name + "»",
                                   detail: (l.squeezeReason ?? "") + ". حاشیه فعلی " + Fmt.pct(l.marginPct) + " از قیمت محصول" + (l.marginPctYearAgo.map { " (سال قبل " + Fmt.pct($0) + ")" } ?? "") + ".",
                                   metric: Fmt.pct(l.marginPct), method: "حاشیه منفی، یا حاشیه ٪ زیر صدک ۲۰ تاریخچه خودش، یا افت ≥ ۵ واحد درصد نسبت به ۱۲ ماه قبل",
                                   target: .chain, score: 100 - (l.percentile ?? 50)))
            }
            for l in ChainEngine.links(mg) where (l.spreadAboveBand ?? false) || (l.spreadBelowBand ?? false) {
                let above = l.spreadAboveBand ?? false
                out.append(Insight(id: "spread-" + l.code, severity: .info, category: "اقتصاد زنجیره",
                                   title: "اختلاف قیمت «" + l.name + "» " + (above ? "بالای" : "پایین") + " باند تاریخی",
                                   detail: "اختلاف قیمت فعلی " + (above ? "بالاتر از صدک ۹۰" : "پایین‌تر از صدک ۱۰") + " تاریخچه است (میانه " + Fmt.millionRial(l.spreadP50) + " میلیون ریال).",
                                   metric: Fmt.millionRial(l.spread), method: "مقایسه اختلاف قیمت جاری با صدک‌های ۱۰ و ۹۰ تاریخچه همان حلقه",
                                   target: .chain, score: 10))
            }
        }
        // Ratios vs official bands
        if let rr = b.ratios {
            for s in RatioEngine.compute(rr) where s.band != nil {
                if s.breached {
                    let side = (s.toCap ?? 0) < 0 ? "بالاتر از سقف" : "پایین‌تر از کف"
                    out.append(Insight(id: "breach-" + s.code, severity: .alert, category: "نسبت رسمی",
                                       title: "نسبت " + s.name + " به شمش " + side + " رسمی",
                                       detail: "نسبت فعلی " + Fmt.pct(s.last) + "؛ " + Fmt.faDigits(s.consecutiveBreach) + " ماه پیاپی بیرون از محدوده. در " + Fmt.faDigits(s.monthsAboveCap) + " ماه از " + Fmt.faDigits(s.monthsWithBand) + " ماه دارای دستورالعمل، بالای سقف بوده است.",
                                       metric: Fmt.pct(s.last), method: "مقایسه نسبت ماهانه با دستورالعمل معتبر همان ماه",
                                       target: .ratios, score: abs(s.toCap ?? s.toFloor ?? 0) + 50))
                } else if let d = s.toCap, d >= 0, d <= 1.5 {
                    out.append(Insight(id: "nearcap-" + s.code, severity: .watch, category: "نسبت رسمی",
                                       title: "نسبت " + s.name + " نزدیک سقف رسمی",
                                       detail: "فاصله تا سقف فقط " + fa(d) + " واحد درصد است (نسبت " + Fmt.pct(s.last) + "، سقف " + Fmt.pct(s.band?.maxPct) + ").",
                                       metric: fa(d) + " واحد", method: "سقف رسمی منهای نسبت جاری",
                                       target: .ratios, score: 10 - d))
                }
            }
        }
        // FX
        let fx = b.fxAligned
        if let m = Stats.change(fx, lag: 1), abs(m) >= 5 {
            out.append(Insight(id: "fx-move", severity: abs(m) >= 10 ? .alert : .watch, category: "دلار",
                               title: "دلار آزاد " + (m > 0 ? "افزایش" : "کاهش") + " " + Fmt.pct(abs(m)) + " در ماه اخیر",
                               detail: "تغییر ۱۲ ماهه دلار آزاد " + pct(Stats.change(fx, lag: 12)) + ". اثر آن بر قیمت ریالی هر محصول به ضریب انتقال دلار بستگی دارد (بخش روابط).",
                               metric: pct(m), method: "تغییر ماهانه میانگین ماهانه دلار آزاد",
                               target: .relations, score: abs(m)))
        }
        // Anomalies
        let anomalies = allAnomalies(b)
        if !anomalies.isEmpty {
            let recent = anomalies.filter { a in b.x.firstIndex(of: a.x).map { $0 >= b.x.count - 3 } ?? false }
            out.append(Insight(id: "anomalies", severity: recent.isEmpty ? .info : .watch, category: "کیفیت داده",
                               title: Fmt.faDigits(anomalies.count) + " نقطه پرت در سری‌های قیمت",
                               detail: (recent.isEmpty ? "هیچ‌کدام در ۳ ماه اخیر نیست." : Fmt.faDigits(recent.count) + " مورد در ۳ ماه اخیر.") + " نقاط پرت می‌توانند خطای داده یا شوک واقعی بازار باشند؛ پیش از تحلیل بررسی کنید.",
                               metric: Fmt.faDigits(anomalies.count), method: "z اصلاح‌شده بازده لگاریتمی ماهانه با میانه و MAD، آستانه ۳٫۵",
                               target: .quality, score: Double(anomalies.count)))
        }
        let stale = b.codes.filter { c in (b.rialSeries(c).lastIndex { $0 != nil }).map { $0 < b.x.count - 2 } ?? false }
        if !stale.isEmpty {
            out.append(Insight(id: "stale", severity: .watch, category: "کیفیت داده",
                               title: Fmt.faDigits(stale.count) + " سری قیمت به‌روز نیست",
                               detail: stale.map { b.name($0) }.joined(separator: "، ") + " بیش از ۲ ماه داده جدید ندارند.",
                               metric: Fmt.faDigits(stale.count), method: "فاصله آخرین مقدار موجود تا آخرین ماه محور",
                               target: .quality, score: Double(stale.count)))
        }
        return out.sorted { ($0.severity, $0.score) > ($1.severity, $1.score) }
    }

    static func allAnomalies(_ b: AnalyticsBundle) -> [Anomaly] {
        var out: [Anomaly] = []
        for c in b.codes {
            out += AnomalyEngine.anomalies(key: c, name: b.name(c), x: b.x, data: b.rialSeries(c))
        }
        if !b.fxX.isEmpty {
            out += AnomalyEngine.anomalies(key: "fx_free", name: "دلار آزاد", x: b.fxX, data: b.fxFree)
        }
        return out.sorted { $0.x > $1.x }
    }

    /// Rule-based Persian brief: each sentence is produced only when its inputs exist.
    static func brief(_ b: AnalyticsBundle) -> [String] {
        var lines: [String] = []
        let sig = b.signals
        let lastYM = b.x.last.map { Fmt.jDate($0) } ?? ""
        let movers = sig.compactMap { s in s.mom.map { (s, $0) } }
        if let up = movers.max(by: { $0.1 < $1.1 }), let down = movers.min(by: { $0.1 < $1.1 }) {
            let ups = movers.filter { $0.1 > 0 }.count
            lines.append("در " + lastYM + "، " + Fmt.faDigits(ups) + " محصول از " + Fmt.faDigits(movers.count) + " محصول نسبت به ماه قبل گران‌تر شدند. بیشترین رشد: " + up.0.name + " (" + pct(up.1) + ")؛ ضعیف‌ترین: " + down.0.name + " (" + pct(down.1) + ").")
        }
        if let billet = sig.first(where: { $0.code == "billet" }) {
            var parts: [String] = []
            if let m = billet.mom { parts.append("ماهانه " + pct(m)) }
            if let y = billet.yoy { parts.append("سالانه " + pct(y)) }
            if let p = billet.percentile { parts.append("صدک " + fa(p, digits: 0) + " تاریخچه") }
            if !parts.isEmpty {
                lines.append("شمش، لنگر قیمت زنجیره، " + billet.regime.titleFa + " است: " + parts.joined(separator: "، ") + ".")
            }
        }
        let fxm = Stats.change(b.fxAligned, lag: 1)
        if let fxm,
           let d = DecompositionEngine.decompose(rial: b.rialSeries("billet"), usd: b.usdSeries("billet"), fx: b.fxAligned, months: 12) {
            lines.append("دلار آزاد در ماه اخیر " + pct(fxm) + " تغییر کرد. در ۱۲ ماه گذشته قیمت ریالی شمش " + pct(d.rialPct) + " (لگاریتمی) تغییر کرده که " + pct(d.fxPct) + " آن از دلار و " + pct(d.usdPct) + " از قیمت دلاری (واقعی) بوده است.")
        }
        if let mg = b.margins {
            let links = ChainEngine.links(mg).filter { ChainEngine.route.contains($0.code) }
            let shares = ChainEngine.profitShares(links)
            if let top = shares.max(by: { $0.value < $1.value }), let l = links.first(where: { $0.code == top.key }) {
                lines.append("در مسیر سنگ آهن تا میلگرد، بیشترین سهم از حاشیه مثبت حلقه‌ها به «" + l.name + "» می‌رسد (" + Fmt.pct(top.value) + ").")
            }
            let sq = ChainEngine.links(mg).filter(\.squeezed)
            if !sq.isEmpty {
                lines.append("فشار حاشیه در " + Fmt.faDigits(sq.count) + " حلقه دیده می‌شود: " + sq.map(\.name).joined(separator: "، ") + ".")
            }
        }
        if let rr = b.ratios {
            let rs = RatioEngine.compute(rr).filter { $0.band != nil }
            let br = rs.filter(\.breached)
            if !rs.isEmpty {
                lines.append(br.isEmpty
                    ? "همه " + Fmt.faDigits(rs.count) + " نسبت دارای دستورالعمل رسمی داخل محدوده مجازند."
                    : Fmt.faDigits(br.count) + " نسبت بیرون از محدوده رسمی است: " + br.map(\.name).joined(separator: "، ") + ".")
            }
        }
        return lines
    }
}
