import SwiftUI
import Charts

extension Fmt {
    /// Signed number (Persian minus sign), for differences in points.
    static func num(_ v: Double?, digits: Int, signed: Bool) -> String {
        let s = num(v, digits: digits)
        guard signed, let v, v > 0, s != dash else { return s }
        return "+" + s
    }
}

struct CompanyAnalyticsView: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        DataScreen(id: analyticsID(session, "co"),
                   emptyTitle: "گزارش کدال خوانده‌شده‌ای نیست",
                   isEmpty: { b in b.codal.isEmpty },
                   load: { try await loadAnalytics(session) }) { b in
            CompanyAnalyticsContent(b: b)
        }
        .navigationTitle("تحلیل شرکت‌های کدال")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// One company × product line aggregated from monthly Codal reports.
struct CompanyLine: Identifiable {
    let ticker: String
    let company: String
    let product: String
    let market: String
    let x: [String]
    let rate: [Double?]
    let sales: [Double?]
    let prod: [Double?]
    let amount: [Double?]
    var id: String { ticker + "|" + product + "|" + market }
}

func companyLines(_ b: AnalyticsBundle) -> [CompanyLine] {
    var out: [CompanyLine] = []
    for c in b.codal {
        for p in c.products {
            out.append(CompanyLine(ticker: c.ticker, company: c.nameFa, product: p.rawName, market: p.market,
                                   x: c.x, rate: p.rate, sales: p.salesQty, prod: p.prodQty, amount: p.amount))
        }
    }
    return out
}

/// Sum of the last k non-nil months.
func trailingSum(_ a: [Double?], _ k: Int) -> Double? {
    let v = a.suffix(k).compactMap { $0 }
    return v.isEmpty ? nil : v.reduce(0, +)
}

/// Growth over a window: the last k months vs the k months before (%), preferring k = 12,
/// falling back to 6 when the history is shorter. Returns nil when data is missing.
func windowGrowth(_ a: [Double?]) -> (pct: Double, k: Int)? {
    for k in [12, 6] {
        guard a.count >= 2 * k else { continue }
        let cur = Array(a.suffix(k)), prev = Array(a.dropLast(k).suffix(k))
        guard cur.allSatisfy({ $0 != nil }), prev.allSatisfy({ $0 != nil }) else { continue }
        let c = cur.compactMap { $0 }.reduce(0, +), p = prev.compactMap { $0 }.reduce(0, +)
        guard p != 0 else { continue }
        return ((c / p - 1) * 100, k)
    }
    return nil
}

private struct CompanyAnalyticsContent: View {
    let b: AnalyticsBundle
    @State private var product = ""

    var body: some View {
        let lines = companyLines(b)
        let products = Array(Set(lines.map { $0.product + "|" + $0.market })).sorted()
        let sel = products.contains(product) ? product : (products.first { $0.hasPrefix("بلوم") } ?? products.first ?? "")
        ChipPicker(items: products.map { p in
            let parts = p.split(separator: "|").map(String.init)
            return SegmentItem(value: p, title: (parts.first ?? p) + (parts.count > 1 && parts[1] == "export" ? " (صادراتی)" : ""))
        }, selection: Binding(get: { sel }, set: { product = $0 }))
        let peers = lines.filter { $0.product + "|" + $0.market == sel }
        peerCard(peers, title: sel)
        SectionTitle(title: "شرکت‌ها", subtitle: "رشد فروش و تولید، روند نرخ")
        ForEach(peers) { l in companyCard(l) }
        MethodNote(text: "رشد = جمع ۱۲ ماه اخیر ÷ جمع ۱۲ ماه قبل − ۱ (اگر تاریخچه کوتاه‌تر باشد، ۶ ماهه). روند نرخ: شیب رگرسیون ln(نرخ) روی ۱۲ ماه اخیر. مقایسه همتایان فقط بین خطوط محصول با نام یکسان در گزارش‌های کدال انجام می‌شود.")
    }

    private func peerCard(_ peers: [CompanyLine], title: String) -> some View {
        let series = peers.map { ChartSeries(id: $0.id, name: $0.company, values: $0.rate.map { Fmt.toPlot($0, unit: "rial") }) }
        let x = peers.first?.x ?? []
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("مقایسه نرخ فروش همتایان").font(.fa(.headline, weight: .bold))
            Text("میلیون ریال/تن · " + Fmt.faDigits(peers.count) + " شرکت").font(.fa(.caption)).foregroundStyle(.secondary)
            if peers.isEmpty {
                Text("داده‌ای نیست").foregroundStyle(.secondary)
            } else {
                ScrubChart(x: x, series: series, format: { Fmt.num($0, digits: 1) }, height: 220)
            }
        }
        .card()
    }

    private func companyCard(_ l: CompanyLine) -> some View {
        let lastRate = l.rate.last { $0 != nil } ?? nil
        let trend = Stats.logTrend(l.rate, window: 12)
        let peers = companyLines(b).filter { $0.product == l.product && $0.market == l.market }
        let peerRates = peers.compactMap { $0.rate.last { $0 != nil } ?? nil }
        let rel: Double? = (lastRate != nil && Stats.median(peerRates) != nil && Stats.median(peerRates)! != 0)
            ? (lastRate! / Stats.median(peerRates)! - 1) * 100 : nil
        let salesG = windowGrowth(l.sales)
        let prodG = windowGrowth(l.prod)
        let amountG = windowGrowth(l.amount)
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack {
                Text(l.company).font(.fa(.headline, weight: .bold))
                Tag(text: l.ticker, color: DS.Palette.accent)
                Spacer()
                Sparkline(values: Array(l.rate.suffix(20)), height: 28).frame(width: 80)
            }
            StatGrid {
                StatCell(label: "نرخ آخرین ماه", value: Fmt.millionRial(lastRate), hint: "میلیون ریال/تن")
                StatCell(label: "نسبت به میانه همتایان", value: pctSigned(rel), color: Theme.changeColor(rel), hint: Fmt.faDigits(peerRates.count) + " شرکت")
                StatCell(label: "روند نرخ ماهانه", value: pctSigned(trend.map { (exp($0.slope) - 1) * 100 }),
                         hint: (trend?.pValue ?? 1) < 0.05 ? "معنادار ۵٪" : "معنادار نیست")
                StatCell(label: "رشد فروش", value: pctSigned(salesG?.pct), color: Theme.changeColor(salesG?.pct), hint: salesG.map { Fmt.faDigits($0.k) + " ماهه، تنی" } ?? "تنی")
                StatCell(label: "رشد تولید", value: pctSigned(prodG?.pct), color: Theme.changeColor(prodG?.pct), hint: prodG.map { Fmt.faDigits($0.k) + " ماهه، تنی" } ?? "تنی")
                StatCell(label: "رشد مبلغ فروش", value: pctSigned(amountG?.pct), color: Theme.changeColor(amountG?.pct), hint: amountG.map { Fmt.faDigits($0.k) + " ماهه" })
            }
        }
        .card()
    }
}
