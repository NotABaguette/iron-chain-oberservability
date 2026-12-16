import SwiftUI
import Charts

private struct WFBar: Identifiable {
    let id: String
    let label: String
    let start: Double
    let end: Double
    let value: Double
    let kind: Int // 0 base (cost), 1 margin, 2 total
}

struct ChainEconomicsView: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        DataScreen(id: analyticsID(session, "chain"),
                   emptyTitle: "حاشیه حلقه‌ها قابل محاسبه نیست",
                   isEmpty: { b in b.margins == nil },
                   load: { try await loadAnalytics(session) }) { b in
            if let mg = b.margins { ChainContent(b: b, mg: mg) }
        }
        .navigationTitle("اقتصاد زنجیره")
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct ChainContent: View {
    let b: AnalyticsBundle
    let mg: MarginsResponse
    @State private var selected: String?

    private var route: [LinkEconomics] {
        let all = ChainEngine.links(mg)
        return ChainEngine.route.compactMap { c in all.first { $0.code == c } }
    }

    var body: some View {
        let links = route
        waterfallCard(links)
        profitCapture(links)
        SectionTitle(title: "همه حلقه‌ها", subtitle: "حاشیه، جایگاه تاریخی و وضعیت فشار")
        ForEach(ChainEngine.links(mg)) { l in
            LinkEconCard(l: l, series: mg.links.first { $0.code == l.code }, x: mg.x)
        }
        MethodNote(text: "حاشیه هر حلقه = قیمت محصول − Σ (ضریب مصرف × قیمت نهاده) − هزینه انرژی (همان تعریف سرور). باند تاریخی = صدک ۱۰ تا ۹۰ اختلاف قیمت همان حلقه.")
    }

    /// Waterfall: ore cost, then each link's margin along ore → rebar, ending at the rebar price.
    private func bars(_ links: [LinkEconomics]) -> [WFBar] {
        var out: [WFBar] = []
        guard let first = links.first, let li = first.lastIndex else { return out }
        let ore = b.rial["ore"]?.data ?? []
        var cum = (li < ore.count ? ore[li] : nil).map { $0 / 1e6 * 1.6 } ?? 0
        out.append(WFBar(id: "ore", label: "سنگ آهن", start: 0, end: cum, value: cum, kind: 0))
        for l in links {
            guard let m = l.margin else { continue }
            let mm = m / 1e6
            let next = cum + mm
            out.append(WFBar(id: l.code, label: l.name, start: min(cum, next), end: max(cum, next), value: mm, kind: 1))
            cum = next
        }
        out.append(WFBar(id: "rebar", label: "میلگرد", start: 0, end: cum, value: cum, kind: 2))
        return out
    }

    private func waterfallCard(_ links: [LinkEconomics]) -> some View {
        let data = bars(links)
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("آبشار هزینه و حاشیه: سنگ آهن تا میلگرد").font(.fa(.headline, weight: .bold))
            Text("میلیون ریال به ازای هر تن میلگرد · " + (links.first?.lastIndex.flatMap { $0 < mg.x.count ? Fmt.jDate(mg.x[$0]) : nil } ?? ""))
                .font(.fa(.caption)).foregroundStyle(.secondary)
            LTR {
                Chart(data) { bar in
                    BarMark(x: .value("مرحله", bar.label), yStart: .value("از", bar.start), yEnd: .value("تا", bar.end), width: .ratio(0.62))
                        .foregroundStyle(bar.kind == 0 ? DS.Palette.series(6).gradient : (bar.kind == 2 ? DS.Palette.accent.gradient : (bar.value >= 0 ? DS.Palette.up.gradient : DS.Palette.down.gradient)))
                        .cornerRadius(4)
                        .annotation(position: .top) {
                            Text(Fmt.num(bar.kind == 1 ? bar.value : bar.end, digits: 1))
                                .font(.fa(.caption2, weight: .bold)).foregroundStyle(.secondary)
                        }
                        .accessibilityLabel(bar.label)
                        .accessibilityValue(Fmt.num(bar.value, digits: 1))
                }
                .chartXAxis {
                    AxisMarks(values: data.map(\.label)) { v in
                        AxisValueLabel {
                            if let s = v.as(String.self) { Text(s).font(.fa(.caption2)) }
                        }
                    }
                }
                .chartYAxis {
                    AxisMarks(position: .trailing, values: .automatic(desiredCount: 4)) { v in
                        AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [3, 3])).foregroundStyle(DS.Palette.stroke)
                        AxisValueLabel { if let d = v.as(Double.self) { Text(Fmt.num(d, digits: 0)).font(.fa(.caption2)) } }
                    }
                }
                .frame(height: 260)
            }
            HStack(spacing: 12) {
                legend(DS.Palette.series(6), "هزینه سنگ آهن (۱٫۶ تن)")
                legend(DS.Palette.up, "حاشیه حلقه")
                legend(DS.Palette.accent, "قیمت میلگرد")
            }
            MethodNote(text: "هر پله، حاشیه یک حلقه را (با احتساب ضرایب مصرف و انرژی) به هزینه انباشته اضافه می‌کند تا به قیمت میلگرد برسد. اگر جمع دقیقاً برابر قیمت میلگرد نباشد، اختلاف از ضرایب یا تفاوت منبع داده است.")
        }
        .card()
    }

    private func legend(_ c: Color, _ t: String) -> some View {
        HStack(spacing: 4) {
            RoundedRectangle(cornerRadius: 2).fill(c).frame(width: 10, height: 10)
            Text(t).font(.fa(.caption2)).foregroundStyle(.secondary)
        }
    }

    /// Stacked margin share over time for the route.
    private func profitCapture(_ links: [LinkEconomics]) -> some View {
        let shares = ChainEngine.profitShares(links)
        var pts: [(String, String, Double)] = []
        let seriesList = ChainEngine.route.compactMap { c in mg.links.first { $0.code == c } }
        for (t, ym) in mg.x.enumerated() {
            let vals = seriesList.map { l -> Double in
                guard t < l.margin.count, let m = l.margin[t], m > 0 else { return 0 }
                return m
            }
            let total = vals.reduce(0, +)
            guard total > 0 else { continue }
            for (k, l) in seriesList.enumerated() {
                pts.append((ym, l.nameFa, vals[k] / total * 100))
            }
        }
        let names = seriesList.map(\.nameFa)
        let colors = seriesList.indices.map { DS.Palette.series($0) }
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("سهم هر حلقه از حاشیه مسیر در طول زمان").font(.fa(.headline, weight: .bold))
            LTR {
                Chart {
                    ForEach(Array(pts.enumerated()), id: \.offset) { _, p in
                        AreaMark(x: .value("ماه", p.0), y: .value("سهم", p.2))
                            .foregroundStyle(by: .value("حلقه", p.1))
                    }
                }
                .chartForegroundStyleScale(domain: names, range: colors)
                .chartXScale(domain: mg.x)
                .chartYScale(domain: 0...100)
                .chartLegend(position: .top, alignment: .trailing, spacing: 6)
                .chartXAxis {
                    AxisMarks(values: axisTicks(mg.x)) { v in
                        AxisValueLabel { if let s = v.as(String.self) { Text(Fmt.axis(s)).font(.fa(.caption2)) } }
                    }
                }
                .chartYAxis {
                    AxisMarks(position: .trailing, values: [0, 25, 50, 75, 100]) { v in
                        AxisGridLine().foregroundStyle(DS.Palette.stroke)
                        AxisValueLabel { if let d = v.as(Double.self) { Text(Fmt.faDigits(Int(d))).font(.fa(.caption2)) } }
                    }
                }
                .frame(height: 230)
            }
            VStack(spacing: 6) {
                ForEach(links) { l in
                    HStack {
                        Text(l.name).font(.fa(.caption))
                        Spacer()
                        Text(Fmt.pct(shares[l.code])).font(.fa(.caption, weight: .bold)).monospacedDigit()
                    }
                }
            }
            MethodNote(text: "سهم = حاشیه مثبت حلقه ÷ جمع حاشیه‌های مثبت حلقه‌های مسیر، در هر ماه. فقط حاشیه‌های مثبت شمرده می‌شوند.")
        }
        .card()
    }
}

private struct LinkEconCard: View {
    let l: LinkEconomics
    let series: MarginLinkSeries?
    let x: [String]
    @State private var expanded = false

    var body: some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            Button {
                DS.Motion.animate { expanded.toggle() }
            } label: {
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(l.name).font(.fa(.headline, weight: .bold)).foregroundStyle(.primary)
                        Text("حاشیه " + Fmt.pct(l.marginPct) + " · صدک " + Fmt.num(l.percentile, digits: 0))
                            .font(.fa(.caption)).foregroundStyle(.secondary)
                    }
                    Spacer()
                    if l.squeezed { Tag(text: "فشار حاشیه", color: DS.Palette.down) }
                    if l.spreadAboveBand ?? false { Tag(text: "بالای باند", color: DS.Palette.warn) }
                    if l.spreadBelowBand ?? false { Tag(text: "زیر باند", color: DS.Palette.accent) }
                    Image(systemName: "chevron.down").rotationEffect(.degrees(expanded ? 180 : 0)).foregroundStyle(.tertiary)
                }
            }
            .buttonStyle(.plain)
            StatGrid {
                StatCell(label: "حاشیه", value: Fmt.millionRial(l.margin), hint: "میلیون ریال")
                StatCell(label: "سال قبل", value: Fmt.pct(l.marginPctYearAgo))
                StatCell(label: "اختلاف قیمت", value: Fmt.millionRial(l.spread))
            }
            if expanded, let s = series {
                ScrubChart(x: x, series: [
                    ChartSeries(id: "m", name: "حاشیه ٪", values: s.marginPct, color: DS.Palette.accent),
                ], format: { Fmt.pct($0) }, height: 170,
                   rules: l.marginPctP20.map { [("صدک ۲۰", $0)] } ?? [])
                ScrubChart(x: x, series: [
                    ChartSeries(id: "s", name: "اختلاف قیمت", values: s.spread.map { Fmt.toPlot($0, unit: "rial") }, color: DS.Palette.ember),
                ], format: { Fmt.num($0, digits: 1) }, height: 160,
                   band: (l.spreadP10 != nil && l.spreadP90 != nil) ? ((l.spreadP10! / 1e6), (l.spreadP90! / 1e6)) : nil)
                if let r = l.squeezeReason { MethodNote(text: "دلیل فشار: " + r) }
            }
        }
        .card(padding: DS.Space.l, radius: DS.Radius.tile)
    }
}
