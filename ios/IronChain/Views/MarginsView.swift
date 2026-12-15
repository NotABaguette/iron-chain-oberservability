import SwiftUI

/// حاشیه سود: spread, energy cost and margin per chain link; calibration of integrated companies.
struct MarginsView: View {
    @Environment(AppSession.self) private var session
    @State private var filters = false
    @AppStorage("margins.link") private var selectedLink = ""
    private let show: Set<FilterKind> = [.unit, .source, .range, .method]

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["mg", p.method, p.unit, p.source, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        Loader(id: id,
               emptyTitle: "حاشیه‌ای قابل محاسبه نیست",
               emptyHint: "قیمت محصولات یا تعرفه انرژی در این بازه ثبت نشده است.",
               isEmpty: { r in r.links.allSatisfy { $0.margin.allSatisfy { $0 == nil } && $0.spread.allSatisfy { $0 == nil } } },
               header: AnyView(PageHeader(show: show, filtersPresented: $filters)),
               load: { try await session.source.margins(method: p.method, unit: p.unit, source: p.source, from: from, to: to) }) { r in
            MarginsContent(r: r, selectedLink: $selectedLink)
        }
        .navigationTitle("حاشیه سود")
        .filters(show, presented: $filters)
    }
}

private struct MarginsContent: View {
    let r: MarginsResponse
    @Binding var selectedLink: String

    private var selected: MarginLinkSeries? {
        r.links.first { $0.code == selectedLink } ?? r.links.first { $0.margin.contains { $0 != nil } } ?? r.links.first
    }

    var body: some View {
        if let l = selected {
            Section {
                LineSeriesChart(x: r.x, series: [
                    ChartSeries(id: "spread", name: "اختلاف قیمت", values: l.spread.map { Fmt.toPlot($0, unit: r.unit) }),
                    ChartSeries(id: "energy", name: "هزینه انرژی", values: l.energy.map { Fmt.toPlot($0, unit: r.unit) }),
                    ChartSeries(id: "margin", name: "حاشیه", values: l.margin.map { Fmt.toPlot($0, unit: r.unit) }),
                ], format: { r.unit == "usd" ? Fmt.usd($0) : Fmt.num($0, digits: 1) })
                LineSeriesChart(x: r.x, series: [ChartSeries(id: "pct", name: "حاشیه (٪ قیمت محصول)", values: l.marginPct)],
                                format: { Fmt.pct($0) }, height: 160)
            } header: {
                Text(l.nameFa)
            } footer: {
                Text(Fmt.moneyUnit(r.unit) + " · روش انرژی: " + Fmt.label(Fmt.methodLabel, r.method))
            }
        }
        Section {
            ForEach(r.links) { l in
                let li = lastIndex(l.margin)
                Button { selectedLink = l.code } label: {
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(l.nameFa)
                            if let li { Text(Fmt.jDate(r.x[li])).font(.fa(.caption2)).foregroundStyle(.secondary) }
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(Fmt.money(li.flatMap { l.margin[$0] }, unit: r.unit)).monospacedDigit()
                            Text(Fmt.pct(li.flatMap { $0 < l.marginPct.count ? l.marginPct[$0] : nil }))
                                .font(.fa(.caption)).monospacedDigit()
                                .foregroundStyle(Theme.changeColor(li.flatMap { $0 < l.marginPct.count ? l.marginPct[$0] : nil }))
                        }
                        if l.code == selected?.code { Image(systemName: "chart.xyaxis.line").foregroundStyle(Color.accentColor) }
                    }
                }
                .tint(.primary)
            }
        } header: {
            Text("همه حلقه‌ها")
        } footer: {
            Text("آخرین حاشیه هر حلقه (" + Fmt.moneyUnit(r.unit) + "). برای نمودار روی حلقه بزنید.")
        }
        if !r.calibration.isEmpty {
            Section("ضریب کالیبراسیون شرکت‌های یکپارچه") {
                ForEach(r.calibration) { c in
                    HStack {
                        Text(c.nameFa)
                        Text(Fmt.jDate(c.ym)).font(.fa(.caption)).foregroundStyle(.secondary)
                        Spacer()
                        Text(Fmt.ratioNum(c.k)).monospacedDigit()
                        if c.flag {
                            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                                .accessibilityLabel("نیاز به بررسی")
                        }
                    }
                }
            }
        }
        if !r.caveats.isEmpty {
            Section("یادداشت‌ها") {
                ForEach(r.caveats, id: \.self) { Text($0).font(.fa(.footnote)).foregroundStyle(.secondary) }
            }
        }
    }
}

/// تولید و مصرف: national statistics and listed companies (Codal) per product.
struct BalanceView: View {
    @Environment(AppSession.self) private var session
    @AppStorage("balance.product") private var product = "billet"
    @AppStorage("balance.view") private var view = "monthly"
    @AppStorage("balance.measure") private var measure = "production"

    var body: some View {
        let id = ["bl", product, String(session.isDemo)].joined(separator: "|")
        let products = (session.meta?.products ?? []).sorted { $0.sortOrder < $1.sortOrder }
        Loader(id: id,
               header: AnyView(Group {
                   Section { FreshnessStrip() }
                   Section {
                       Picker("محصول", selection: $product) { ForEach(products) { Text($0.nameFa).tag($0.code) } }
                       Picker("نما", selection: $view) {
                           Text("ماهانه").tag("monthly")
                           Text("تجمعی").tag("cumulative")
                       }
                       .pickerStyle(.segmented)
                       Picker("شاخص", selection: $measure) {
                           ForEach(["production", "consumption", "import", "export"], id: \.self) { Text(Fmt.measureLabel[$0] ?? $0).tag($0) }
                       }
                   }
               }),
               load: { try await session.source.balance(product: product) }) { r in
            BalanceContent(r: r, view: view, measure: measure)
        }
        .navigationTitle("تولید و مصرف")
    }
}

private struct BalanceContent: View {
    let r: BalanceResponse
    let view: String
    let measure: String

    private var monthLabels: [String] { Fmt.monthsFa }

    private func bars(_ map: YearMap?, years: Int = 3) -> [BarPoint] {
        guard let map else { return [] }
        let ys = map.keys.sorted().suffix(years)
        var out: [BarPoint] = []
        for y in ys {
            for (i, v) in (map[y] ?? []).enumerated() where i < 12 {
                if let v { out.append(BarPoint(group: y, label: Fmt.monthsFa[i], index: i, value: v)) }
            }
        }
        return out
    }

    var body: some View {
        let source = view == "cumulative" ? r.cumulative : r.monthly
        if r.hasNational {
            Section {
                GroupedBarChart(labels: monthLabels, points: bars(source[measure]), format: { Fmt.tons($0) })
            } header: {
                Text(Fmt.label(Fmt.measureLabel, measure) + " «" + r.nameFa + "» — " + (view == "cumulative" ? "تجمعی" : "ماهانه"))
            } footer: {
                Text("تن · سه سال اخیر · آمار ملی (انجمن تولیدکنندگان فولاد)")
            }
        } else {
            Section {
                ContentUnavailableView("آمار ملی «" + r.nameFa + "» هنوز وارد نشده است", systemImage: "tray",
                                       description: Text("ویرایشگر می‌تواند آمار ملی را از نسخه وب وارد کند."))
            }
        }
        Section {
            if r.codal.production.isEmpty && r.codal.sales.isEmpty {
                Text("داده کدالی برای «" + r.nameFa + "» نیست").foregroundStyle(.secondary)
            } else {
                Text("تولید").font(.fa(.subheadline, weight: .bold))
                GroupedBarChart(labels: monthLabels, points: bars(r.codal.production), format: { Fmt.tons($0) }, height: 200)
                Text("فروش").font(.fa(.subheadline, weight: .bold))
                GroupedBarChart(labels: monthLabels, points: bars(r.codal.sales), format: { Fmt.tons($0) }, height: 200)
                if !r.codal.sharePct.values.allSatisfy({ $0.allSatisfy { $0 == nil } }) {
                    Text("سهم شرکت‌های بورسی از تولید ملی (٪)").font(.fa(.subheadline, weight: .bold))
                    GroupedBarChart(labels: monthLabels, points: bars(r.codal.sharePct), format: { Fmt.pct($0) }, height: 180)
                }
            }
        } header: {
            Text("جمع شرکت‌های بورسی (کدال)")
        } footer: {
            if !r.codal.companies.isEmpty { Text("شرکت‌ها: " + r.codal.companies.joined(separator: "، ")) }
        }
    }
}
