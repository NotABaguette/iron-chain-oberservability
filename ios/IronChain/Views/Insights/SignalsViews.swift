import SwiftUI
import Charts

extension Regime {
    var color: Color {
        switch self {
        case .rising: return DS.Palette.up
        case .falling: return DS.Palette.down
        case .ranging: return DS.Palette.series(6)
        }
    }
    var symbol: String {
        switch self {
        case .rising: return "arrow.up.right"
        case .falling: return "arrow.down.right"
        case .ranging: return "arrow.right"
        }
    }
}

struct RegimeBadge: View {
    let regime: Regime
    var body: some View {
        HStack(spacing: 3) {
            Image(systemName: regime.symbol).font(.system(size: 9, weight: .bold))
            Text(regime.titleFa).font(.fa(.caption2, weight: .bold))
        }
        .padding(.horizontal, 7).padding(.vertical, 3)
        .foregroundStyle(regime.color)
        .background(regime.color.opacity(0.13), in: Capsule())
    }
}

/// Horizontal 0–100 percentile meter with cheap / expensive zones.
struct PercentileMeter: View {
    let percentile: Double?
    var body: some View {
        GeometryReader { g in
            ZStack(alignment: .leading) {
                Capsule().fill(LinearGradient(colors: [DS.Palette.up.opacity(0.5), DS.Palette.warn.opacity(0.5), DS.Palette.down.opacity(0.6)],
                                              startPoint: .trailing, endPoint: .leading))
                    .frame(height: 6)
                if let p = percentile {
                    Circle().fill(Color.primary)
                        .frame(width: 12, height: 12)
                        .overlay(Circle().strokeBorder(DS.Palette.surface, lineWidth: 2))
                        .offset(x: (g.size.width - 12) * CGFloat(min(max(p, 0), 100) / 100))
                }
            }
            .frame(height: 12)
        }
        .frame(height: 12)
        .accessibilityLabel("صدک " + Fmt.num(percentile, digits: 0))
    }
}

// MARK: - Signals list

struct SignalsListView: View {
    @Environment(AppSession.self) private var session
    @State private var sort = "chain"

    var body: some View {
        DataScreen(id: analyticsID(session, "sig"),
                   isEmpty: { b in b.codes.isEmpty },
                   header: AnyView(SegmentedPills(items: [
                       SegmentItem(value: "chain", title: "ترتیب زنجیره"),
                       SegmentItem(value: "mom", title: "تغییر ماهانه"),
                       SegmentItem(value: "pct", title: "صدک"),
                       SegmentItem(value: "vol", title: "نوسان"),
                   ], selection: $sort)),
                   load: { try await loadAnalytics(session) }) { b in
            SignalsTable(b: b, sort: sort)
        }
        .navigationTitle("سیگنال محصولات")
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct SignalsTable: View {
    let b: AnalyticsBundle
    let sort: String

    private var rows: [ProductSignal] {
        let s = b.signals
        switch sort {
        case "mom": return s.sorted { ($0.mom ?? -.infinity) > ($1.mom ?? -.infinity) }
        case "pct": return s.sorted { ($0.percentile ?? -1) > ($1.percentile ?? -1) }
        case "vol": return s.sorted { ($0.volAnnual ?? -1) > ($1.volAnnual ?? -1) }
        default: return s
        }
    }

    var body: some View {
        let regimeCounts = Dictionary(grouping: b.signals, by: \.regime).mapValues(\.count)
        HStack(spacing: 8) {
            ForEach([Regime.rising, .ranging, .falling], id: \.self) { r in
                VStack(spacing: 2) {
                    Text(Fmt.faDigits(regimeCounts[r] ?? 0)).font(.num(22, weight: .heavy)).foregroundStyle(r.color)
                    Text(r.titleFa).font(.fa(.caption2)).foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 10)
                .background(r.color.opacity(0.08), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            }
        }
        .card(padding: DS.Space.m)
        ForEach(rows) { s in
            NavigationLink(value: InsightRoute.product(s.code)) { SignalRow(s: s, spark: Array(b.rialSeries(s.code).suffix(24))) }
                .buttonStyle(PressableStyle())
        }
        MethodNote(text: "رژیم: شیب رگرسیون ln(قیمت) بر زمان در ۱۲ ماه اخیر اگر در سطح ۵٪ معنادار باشد و با مومنتوم ۶ ماهه هم‌جهت باشد. صدک: جایگاه قیمت جاری در کل تاریخچه ماهانه. برای جزئیات روی هر محصول بزنید.")
    }
}

private struct SignalRow: View {
    let s: ProductSignal
    let spark: [Double?]

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                SymbolBadge(symbol: Theme.symbol(forProduct: s.code), size: 30)
                Text(s.name).font(.fa(.subheadline, weight: .bold)).foregroundStyle(.primary).lineLimit(1)
                RegimeBadge(regime: s.regime)
                Spacer(minLength: 4)
                Text(Fmt.millionRial(s.last)).font(.num(16, weight: .bold, relativeTo: .headline)).monospacedDigit().foregroundStyle(.primary)
            }
            HStack(spacing: 10) {
                Sparkline(values: spark, height: 30).frame(width: 70)
                mini("۱ ماه", pctSigned(s.mom), Theme.changeColor(s.mom))
                mini("۱ سال", pctSigned(s.yoy), Theme.changeColor(s.yoy))
                mini("نوسان", Fmt.pct(s.volAnnual), .primary)
                mini("صدک", Fmt.num(s.percentile, digits: 0), .primary)
            }
            PercentileMeter(percentile: s.percentile)
        }
        .card(padding: DS.Space.m + 2, radius: DS.Radius.tile)
        .accessibilityElement(children: .combine)
    }

    private func mini(_ t: String, _ v: String, _ c: Color) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(t).font(.fa(.caption2)).foregroundStyle(.secondary)
            Text(v).font(.fa(.caption, weight: .bold)).monospacedDigit().foregroundStyle(c).lineLimit(1).minimumScaleFactor(0.7)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

// MARK: - Product pager (swipe between products)

struct ProductSignalPager: View {
    @Environment(AppSession.self) private var session
    let initial: String
    var body: some View {
        ProductPagerHost(initial: initial)
            .navigationTitle("تحلیل محصول")
            .navigationBarTitleDisplayMode(.inline)
    }
}

/// Swipeable pages, one per product (RTL: swiping left goes to the next product in chain order).
private struct ProductPagerHost: View {
    @Environment(AppSession.self) private var session
    let initial: String
    @State private var bundle: AnalyticsBundle?
    @State private var selection = ""

    var body: some View {
        Group {
            if let b = bundle {
                let codes = b.codes.contains(initial) ? b.codes : [initial] + b.codes
                VStack(spacing: 0) {
                    ChipPicker(items: codes.map { SegmentItem(value: $0, title: b.name($0)) },
                               selection: Binding(get: { selection.isEmpty ? initial : selection }, set: { selection = $0 }))
                        .padding(.horizontal, DS.Space.l)
                        .padding(.vertical, DS.Space.s)
                    TabView(selection: Binding(get: { selection.isEmpty ? initial : selection }, set: { selection = $0 })) {
                        ForEach(codes, id: \.self) { c in
                            ScrollView {
                                ProductSignalDetail(b: b, code: c)
                                    .padding(.horizontal, DS.Space.l)
                                    .padding(.bottom, DS.Space.xxxl)
                            }
                            .tag(c)
                        }
                    }
                    .tabViewStyle(.page(indexDisplayMode: .never))
                }
            } else {
                ScrollView { SkeletonStack().padding(DS.Space.l) }
            }
        }
        .canvasBackground()
        .task(id: analyticsID(session, "sigp")) {
            if let l = try? await loadAnalytics(session) { bundle = l.value }
        }
    }
}

struct ProductSignalDetail: View {
    let b: AnalyticsBundle
    let code: String

    var body: some View {
        let s = SignalEngine.compute(code: code, name: b.name(code), series: b.rialSeries(code))
        let rial = b.rialSeries(code)
        VStack(alignment: .leading, spacing: DS.Space.l) {
            header(s)
            priceChart(rial, s)
            returnsBlock(s)
            trendBlock(s)
            valuationBlock(s, rial)
            fxBlock
            seasonBlock
            anomaliesBlock(rial)
        }
    }

    private func header(_ s: ProductSignal) -> some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack {
                SymbolBadge(symbol: Theme.symbol(forProduct: code), size: 34)
                VStack(alignment: .leading, spacing: 2) {
                    Text(s.name).font(.fa(.headline, weight: .bold))
                    Text("میلیون ریال/تن · " + (s.lastIndex.flatMap { $0 < b.x.count ? Fmt.jDate(b.x[$0]) : nil } ?? "—"))
                        .font(.fa(.caption)).foregroundStyle(.secondary)
                }
                Spacer()
                RegimeBadge(regime: s.regime)
            }
            HStack(alignment: .firstTextBaseline) {
                Text(Fmt.millionRial(s.last)).font(.num(36, weight: .black, relativeTo: .largeTitle)).monospacedDigit()
                ChangeChip(value: s.mom)
                Spacer()
            }
            StatGrid {
                StatCell(label: "۳ ماهه", value: pctSigned(s.mom3), color: Theme.changeColor(s.mom3))
                StatCell(label: "۶ ماهه", value: pctSigned(s.mom6), color: Theme.changeColor(s.mom6))
                StatCell(label: "۱۲ ماهه", value: pctSigned(s.mom12), color: Theme.changeColor(s.mom12))
            }
        }
        .card()
    }

    private func priceChart(_ rial: [Double?], _ s: ProductSignal) -> some View {
        let vals = Stats.clean(rial)
        let mean = Stats.mean(vals)
        let sd = Stats.stdev(vals)
        let an = AnomalyEngine.anomalies(key: code, name: s.name, x: b.x, data: rial)
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("قیمت با باند میانگین ± ۱ انحراف معیار").font(.fa(.headline, weight: .bold))
            ScrubChart(x: b.x, series: [
                ChartSeries(id: code, name: s.name, values: rial.map { Fmt.toPlot($0, unit: "rial") }),
            ], format: { Fmt.num($0, digits: 1) }, height: 220,
               rules: mean.map { [("میانگین", Fmt.toPlot($0, unit: "rial") ?? $0)] } ?? [],
               band: (mean != nil && sd != nil) ? (Fmt.toPlot(mean! - sd!, unit: "rial") ?? 0, Fmt.toPlot(mean! + sd!, unit: "rial") ?? 0) : nil)
            if !an.isEmpty {
                FlowRow {
                    ForEach(an.suffix(6)) { a in
                        Tag(text: "پرت: " + Fmt.jDate(a.x), color: DS.Palette.warn)
                    }
                }
            }
            MethodNote(text: "باند سبز کم‌رنگ: میانگین ± ۱ انحراف معیار کل تاریخچه (n = " + Fmt.faDigits(vals.count) + "). نشان‌های «پرت»: |z اصلاح‌شده بازده ماهانه| > ۳٫۵.")
        }
        .card()
    }

    private func returnsBlock(_ s: ProductSignal) -> some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("بازده و ریسک").font(.fa(.headline, weight: .bold))
            StatGrid {
                StatCell(label: "تغییر ماهانه", value: pctSigned(s.mom), color: Theme.changeColor(s.mom))
                StatCell(label: "تغییر سالانه", value: pctSigned(s.yoy), color: Theme.changeColor(s.yoy))
                StatCell(label: "نوسان سالانه", value: Fmt.pct(s.volAnnual), hint: "۲۴ ماه اخیر")
                StatCell(label: "فاصله از سقف", value: pctSigned(s.drawdown), color: Theme.changeColor(s.drawdown))
                StatCell(label: "بیشترین افت", value: pctSigned(s.maxDrawdown), color: DS.Palette.down)
                StatCell(label: "نمونه", value: Fmt.faDigits(s.n) + " ماه")
            }
            MethodNote(text: "نوسان سالانه = انحراف معیار بازده لگاریتمی ماهانه × √۱۲. فاصله از سقف = قیمت جاری ÷ بیشترین قیمت تا امروز − ۱.")
        }
        .card()
    }

    private func trendBlock(_ s: ProductSignal) -> some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack {
                Text("روند").font(.fa(.headline, weight: .bold))
                Spacer()
                RegimeBadge(regime: s.regime)
            }
            StatGrid {
                StatCell(label: "شیب ماهانه", value: pctSigned(s.trendMonthlyPct), color: Theme.changeColor(s.trendMonthlyPct))
                StatCell(label: "آماره t", value: numFa(s.trend?.tStat))
                StatCell(label: "p-value", value: numFa(s.trend?.pValue, digits: 3), color: s.trendSignificant ? DS.Palette.up : .secondary)
                StatCell(label: "R²", value: numFa(s.trend?.r2))
                StatCell(label: "نمونه", value: Fmt.faDigits(s.trend?.n ?? 0))
                StatCell(label: "معنادار ۵٪", value: s.trendSignificant ? "بله" : "خیر")
            }
            MethodNote(text: "OLS روی ln(قیمت) در برابر شماره ماه، ۱۲ ماه اخیر. p از توزیع t با n−۲ درجه آزادی. رژیم «بدون روند» یعنی شیب معنادار نیست یا با مومنتوم ۶ ماهه هم‌جهت نیست.")
        }
        .card()
    }

    private func valuationBlock(_ s: ProductSignal, _ rial: [Double?]) -> some View {
        let vals = Stats.clean(rial)
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("گران یا ارزان نسبت به تاریخچه").font(.fa(.headline, weight: .bold))
            PercentileMeter(percentile: s.percentile)
            HStack {
                Text("ارزان").font(.fa(.caption2)).foregroundStyle(DS.Palette.up)
                Spacer()
                Text("میانه").font(.fa(.caption2)).foregroundStyle(.secondary)
                Spacer()
                Text("گران").font(.fa(.caption2)).foregroundStyle(DS.Palette.down)
            }
            StatGrid {
                StatCell(label: "صدک", value: Fmt.num(s.percentile, digits: 0))
                StatCell(label: "z-score", value: numFa(s.z))
                StatCell(label: "میانه", value: Fmt.millionRial(Stats.median(vals)))
                StatCell(label: "صدک ۱۰", value: Fmt.millionRial(Stats.quantile(vals, 0.1)))
                StatCell(label: "صدک ۹۰", value: Fmt.millionRial(Stats.quantile(vals, 0.9)))
                StatCell(label: "نمونه", value: Fmt.faDigits(vals.count))
            }
            MethodNote(text: "چون قیمت‌های ریالی با تورم بالا می‌روند، صدک و z روی قیمت اسمی ریالی معمولاً به سمت «گران» متمایل‌اند؛ بخش «دلار و قیمت واقعی» را هم ببینید.")
        }
        .card()
    }

    @ViewBuilder private var fxBlock: some View {
        let usd = b.usdSeries(code)
        if usd.contains(where: { $0 != nil }) {
            let d12 = DecompositionEngine.decompose(rial: b.rialSeries(code), usd: usd, fx: b.fxAligned, months: 12)
            let usdVals = Stats.clean(usd)
            let lastUsd = usd.last { $0 != nil } ?? nil
            VStack(alignment: .leading, spacing: DS.Space.m) {
                Text("دلار و قیمت واقعی").font(.fa(.headline, weight: .bold))
                ScrubChart(x: b.x, series: [ChartSeries(id: "usd", name: "قیمت دلاری", values: usd, color: DS.Palette.series(2))],
                           format: { Fmt.usd($0) }, height: 170,
                           rules: Stats.mean(usdVals).map { [("میانگین", $0)] } ?? [])
                StatGrid {
                    StatCell(label: "قیمت دلاری", value: Fmt.usd(lastUsd), hint: "دلار/تن")
                    StatCell(label: "صدک دلاری", value: Fmt.num(lastUsd.flatMap { Stats.percentileRank(usdVals, $0) }, digits: 0))
                    StatCell(label: "z دلاری", value: numFa(lastUsd.flatMap { Stats.zscore($0, in: usdVals) }))
                }
                if let d = d12 {
                    DecompositionBars(d: d)
                }
                MethodNote(text: "ln(قیمت ریالی) = ln(قیمت دلاری) + ln(دلار آزاد). تغییر ۱۲ ماهه به این دو جزء تجزیه می‌شود. قیمت دلاری = قیمت ریالی ÷ دلار آزاد همان ماه.")
            }
            .card()
        }
    }

    private var seasonBlock: some View {
        let s = SeasonalityEngine.compute(x: b.x, series: [b.rialSeries(code)])
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("فصلی بودن (میانگین بازده هر ماه شمسی)").font(.fa(.headline, weight: .bold))
            SeasonBars(values: s.values.map { $0.first ?? nil }, counts: s.counts.map { $0.first ?? 0 })
            MethodNote(text: "میانگین بازده لگاریتمی ماهانه به تفکیک ماه شمسی، روی کل تاریخچه.")
        }
        .card()
    }

    private func anomaliesBlock(_ rial: [Double?]) -> some View {
        let an = AnomalyEngine.anomalies(key: code, name: b.name(code), x: b.x, data: rial)
        return VStack(alignment: .leading, spacing: DS.Space.s) {
            Text("نقاط پرت").font(.fa(.headline, weight: .bold))
            if an.isEmpty {
                Text("نقطه پرتی با آستانه ۳٫۵ پیدا نشد.").font(.fa(.footnote)).foregroundStyle(.secondary)
            }
            ForEach(an) { a in
                HStack {
                    Text(Fmt.jDate(a.x)).font(.fa(.subheadline))
                    Spacer()
                    Text(pctSigned(a.returnPct)).font(.fa(.subheadline, weight: .bold)).foregroundStyle(Theme.changeColor(a.returnPct))
                    Text("z " + numFa(a.score, digits: 1)).font(.fa(.caption)).foregroundStyle(.secondary)
                }
            }
        }
        .card()
    }
}

struct DecompositionBars: View {
    let d: FXDecomposition
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            row("تغییر ریالی", d.rialPct, DS.Palette.accent)
            row("سهم دلار", d.fxPct, DS.Palette.ember)
            row("سهم واقعی (دلاری)", d.usdPct, DS.Palette.series(2))
        }
    }
    private func row(_ t: String, _ v: Double, _ c: Color) -> some View {
        let m = max(abs(d.rialPct), abs(d.fxPct), abs(d.usdPct), 1)
        return HStack(spacing: 8) {
            Text(t).font(.fa(.caption)).foregroundStyle(.secondary).frame(width: 110, alignment: .leading)
            GeometryReader { g in
                ZStack(alignment: .leading) {
                    Capsule().fill(DS.Palette.fill)
                    Capsule().fill(c).frame(width: max(3, g.size.width * CGFloat(abs(v) / m)))
                }
            }
            .frame(height: 8)
            Text(pctSigned(v)).font(.fa(.caption, weight: .bold)).monospacedDigit().frame(width: 64, alignment: .trailing)
        }
        .accessibilityElement(children: .combine)
    }
}

struct SeasonBars: View {
    let values: [Double?]
    let counts: [Int]
    var body: some View {
        LTR {
            Chart {
                ForEach(0..<min(12, values.count), id: \.self) { i in
                    if let v = values[i] {
                        BarMark(x: .value("ماه", Fmt.monthsShortFa[i]), y: .value("بازده", v))
                            .foregroundStyle(v >= 0 ? DS.Palette.up.gradient : DS.Palette.down.gradient)
                            .cornerRadius(3)
                            .accessibilityLabel(Fmt.monthsFa[i])
                            .accessibilityValue(Fmt.pct(v, signed: true) + "، " + Fmt.faDigits(counts[i]) + " سال")
                    }
                }
                RuleMark(y: .value("صفر", 0)).foregroundStyle(Color.secondary.opacity(0.5))
            }
            .chartXScale(domain: Fmt.monthsShortFa)
            .chartXAxis {
                AxisMarks(values: Fmt.monthsShortFa) { v in
                    AxisValueLabel { if let s = v.as(String.self) { Text(s).font(.fa(.caption2)) } }
                }
            }
            .chartYAxis {
                AxisMarks(position: .trailing, values: .automatic(desiredCount: 3)) { v in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [3, 3])).foregroundStyle(DS.Palette.stroke)
                    AxisValueLabel { if let d = v.as(Double.self) { Text(Fmt.pct(d)).font(.fa(.caption2)) } }
                }
            }
            .frame(height: 160)
        }
    }
}
