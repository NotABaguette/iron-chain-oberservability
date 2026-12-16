import SwiftUI

/// نسبت‌ها: ratio of each product to the reference billet, the price ratio matrix, and any pair.
struct RatiosView: View {
    @AppStorage("ratios.tab") private var tab = "ref"

    var body: some View {
        Group {
            switch tab {
            case "matrix": RatioMatrixPage(tab: $tab)
            case "pair": RatioPairPage(tab: $tab)
            default: RatioRefPage(tab: $tab)
            }
        }
        .navigationTitle("نسبت‌ها")
    }
}

private struct RatioTabPicker: View {
    @Binding var tab: String
    var body: some View {
        Section {
            Picker("نما", selection: $tab) {
                Text("نسبت به شمش").tag("ref")
                Text("ماتریس").tag("matrix")
                Text("دو محصول").tag("pair")
            }
            .pickerStyle(.segmented)
        }
    }
}

// MARK: (a) ratio to the reference billet

private struct RatioRefPage: View {
    @Environment(AppSession.self) private var session
    @Binding var tab: String
    @State private var filters = false
    @AppStorage("ratios.product") private var product = "pellet"
    private let show: Set<FilterKind> = [.source, .ref, .range]

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["rr", p.source, p.ref, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        Loader(id: id,
               emptyTitle: "نسبتی قابل محاسبه نیست",
               emptyHint: "نرخ شمش مرجع (کدال) یا قیمت محصولات در این منبع هنوز ثبت نشده است.",
               isEmpty: { r in r.series.allSatisfy { $0.data.allSatisfy { $0 == nil } } },
               header: AnyView(Group {
                   RatioTabPicker(tab: $tab)
                   PageHeader(show: show, filtersPresented: $filters)
               }),
               load: { try await session.source.ratiosRef(source: p.source, ref: p.ref, from: from, to: to) }) { r in
            RatioRefContent(r: r, product: $product)
        }
        .filters(show, presented: $filters)
    }
}

private struct RatioRefContent: View {
    let r: RatiosRefResponse
    @Binding var product: String

    private var current: Series? { r.series.first { $0.key == product } ?? r.series.first { $0.data.contains { $0 != nil } } }

    /// The band (against billet) valid in a month, latest first, as in the web page.
    private func band(for key: String, ym: String) -> RatioBand? {
        r.bands.filter { $0.product == key && $0.refProduct == "billet" && $0.from <= ym && ($0.to == nil || ym <= $0.to!) }
            .sorted { $0.from > $1.from }.first
    }

    private func isOutside(_ key: String, _ i: Int, _ v: Double?) -> Bool {
        guard let v, i < r.x.count, let b = band(for: key, ym: r.x[i]) else { return false }
        let pct = v * 100
        if let mx = b.maxPct, pct > mx { return true }
        if let mn = b.minPct, pct < mn { return true }
        return false
    }

    static func rules(_ b: RatioBand?) -> [(String, Double)] {
        var out: [(String, Double)] = []
        if let mn = b?.minPct { out.append(("حداقل رسمی", mn)) }
        if let mx = b?.maxPct { out.append(("حداکثر رسمی", mx)) }
        return out
    }

    var body: some View {
        if let s = current {
            let pctValues = s.data.map { $0.map { $0 * 100 } }
            let lastI = lastIndex(s.data)
            let b = lastI.flatMap { band(for: s.key, ym: r.x[$0]) }
            let rules = Self.rules(b)
            let outsideCount = s.data.indices.filter { isOutside(s.key, $0, s.data[$0]) }.count
            Section {
                LineSeriesChart(x: r.x, series: [ChartSeries(id: s.key, name: s.nameFa, values: pctValues)],
                                format: { Fmt.num($0, digits: 1) + "٪" }, rules: rules)
                if outsideCount > 0 {
                    Label(Fmt.faDigits(outsideCount) + " ماه از " + Fmt.faDigits(s.data.compactMap { $0 }.count) + " ماه بیرون از نسبت رسمی",
                          systemImage: "exclamationmark.triangle.fill")
                        .foregroundStyle(.orange)
                        .font(.fa(.caption))
                }
            } header: {
                Text(s.nameFa + " ÷ " + r.ref.nameFa)
            } footer: {
                Text("درصد · خط‌چین سبز: نسبت رسمی نسبت به شمش در دوره اعتبار آن")
            }
        }
        Section {
            ForEach(r.series) { s in
                let li = lastIndex(s.data)
                let v = li.flatMap { s.data[$0] }
                let out = li.map { isOutside(s.key, $0, v) } ?? false
                Button { product = s.key } label: {
                    HStack {
                        Text(s.nameFa)
                        if out {
                            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                                .accessibilityLabel("بیرون از نسبت رسمی")
                        }
                        Spacer()
                        Text(Fmt.pctFrac(v)).monospacedDigit().foregroundStyle(out ? .orange : .primary)
                        if s.key == current?.key { Image(systemName: "chart.xyaxis.line").foregroundStyle(Color.accentColor) }
                    }
                }
                .tint(.primary)
            }
        } header: {
            Text("آخرین نسبت هر محصول")
        } footer: {
            Text("روی یک محصول بزنید تا نمودارش نمایش داده شود.")
        }
    }
}

// MARK: (b) matrix

private struct RatioMatrixPage: View {
    @Environment(AppSession.self) private var session
    @Binding var tab: String
    @State private var filters = false
    @State private var ym: String?
    private let show: Set<FilterKind> = [.source]

    var body: some View {
        let p = session.params
        let months = session.months
        let defaultYm = session.meta.map { YM.add($0.months.max, -1) } ?? ""
        let month = ym ?? defaultYm
        let id = ["rm", month, p.source, String(session.isDemo)].joined(separator: "|")
        Loader(id: id,
               emptyTitle: "برای " + Fmt.jDate(month) + " در این منبع قیمتی ثبت نشده است",
               emptyHint: "ماه یا منبع دیگری انتخاب کنید.",
               isEmpty: { r in r.matrix.allSatisfy { $0.allSatisfy { $0 == nil } } },
               header: AnyView(Group {
                   RatioTabPicker(tab: $tab)
                   PageHeader(show: show, filtersPresented: $filters)
                   Section {
                       Picker("ماه", selection: Binding(get: { month }, set: { ym = $0 })) {
                           ForEach(months.reversed(), id: \.self) { m in Text(Fmt.jDate(m)).tag(m) }
                       }
                   }
               }),
               load: { try await session.source.ratioMatrix(ym: month, source: p.source) }) { r in
            Section {
                MatrixGrid(r: r)
                    .listRowInsets(EdgeInsets(top: 8, leading: 0, bottom: 8, trailing: 0))
            } header: {
                Text("ماتریس نسبت قیمت — " + Fmt.jDate(r.ym))
            } footer: {
                Text("هر خانه: قیمت محصول ردیف ÷ قیمت محصول ستون. به چپ و راست بکشید.")
            }
        }
        .filters(show, presented: $filters)
    }
}

private struct MatrixGrid: View {
    let r: RatioMatrixResponse

    private func value(_ i: Int, _ j: Int) -> Double? {
        guard i < r.matrix.count, j < r.matrix[i].count else { return nil }
        return r.matrix[i][j]
    }

    var body: some View {
        ScrollView(.horizontal) {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    Text("÷").font(.fa(.caption, weight: .bold)).frame(width: 96)
                    ForEach(r.products) { c in
                        Text(c.nameFa).font(.fa(.caption2, weight: .bold)).lineLimit(2).frame(width: 64)
                    }
                }
                ForEach(Array(r.products.enumerated()), id: \.offset) { i, row in
                    HStack(spacing: 6) {
                        Text(row.nameFa).font(.fa(.caption2, weight: .bold)).lineLimit(2)
                            .frame(width: 96, alignment: .leading)
                        ForEach(Array(r.products.enumerated()), id: \.offset) { j, col in
                            MatrixCell(text: Fmt.ratioNum(value(i, j)),
                                       label: row.nameFa + " ÷ " + col.nameFa + ": " + Fmt.ratioNum(value(i, j)),
                                       color: cellColor(value(i, j), diagonal: i == j))
                        }
                    }
                }
            }
            .padding(.horizontal, 12)
        }
    }

    private func cellColor(_ v: Double?, diagonal: Bool) -> Color {
        guard let v, !diagonal, v > 0 else { return Color.secondary.opacity(0.08) }
        if v >= 1 { return Color.accentColor.opacity(min(0.45, 0.08 + log10(v) * 0.25)) }
        return Color.orange.opacity(min(0.45, 0.08 + log10(1 / v) * 0.25))
    }
}

private struct MatrixCell: View {
    let text: String
    let label: String
    let color: Color
    var body: some View {
        Text(text)
            .font(.fa(.caption2)).monospacedDigit()
            .frame(width: 64, height: 30)
            .background(color, in: RoundedRectangle(cornerRadius: 6))
            .accessibilityLabel(label)
    }
}

// MARK: (c) any pair

private struct RatioPairPage: View {
    @Environment(AppSession.self) private var session
    @Binding var tab: String
    @State private var filters = false
    @AppStorage("ratios.a") private var a = "rebar"
    @AppStorage("ratios.b") private var b = "billet"
    @AppStorage("ratios.sa") private var sa = ""
    @AppStorage("ratios.sb") private var sb = ""
    private let show: Set<FilterKind> = [.range]

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let srcA = sa.isEmpty ? p.source : sa, srcB = sb.isEmpty ? p.source : sb
        let id = ["rp", a, b, srcA, srcB, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        let products = (session.meta?.products ?? []).sorted { $0.sortOrder < $1.sortOrder }
        let sources = session.meta?.sources ?? []
        Loader(id: id,
               emptyTitle: "برای این دو محصول در منابع انتخاب‌شده ماه مشترکی با قیمت وجود ندارد",
               emptyHint: "منبع یا محصول دیگری انتخاب کنید.",
               isEmpty: { r in r.series.allSatisfy { $0.data.allSatisfy { $0 == nil } } },
               header: AnyView(Group {
                   RatioTabPicker(tab: $tab)
                   PageHeader(show: show, filtersPresented: $filters)
                   Section("صورت") {
                       Picker("محصول", selection: $a) { ForEach(products) { Text($0.nameFa).tag($0.code) } }
                       Picker("منبع", selection: Binding(get: { srcA }, set: { sa = $0 })) {
                           ForEach(sources) { Text($0.nameFa).tag($0.code) }
                       }
                   }
                   Section("مخرج") {
                       Picker("محصول", selection: $b) { ForEach(products) { Text($0.nameFa).tag($0.code) } }
                       Picker("منبع", selection: Binding(get: { srcB }, set: { sb = $0 })) {
                           ForEach(sources) { Text($0.nameFa).tag($0.code) }
                       }
                   }
               }),
               load: { try await session.source.ratioPair(a: a, b: b, sourceA: srcA, sourceB: srcB, from: from, to: to) }) { r in
            ForEach(r.series) { s in
                Section(s.nameFa) {
                    LineSeriesChart(x: r.x, series: [ChartSeries(id: s.key, name: s.nameFa, values: s.data)],
                                    format: { Fmt.ratioNum($0) })
                    let li = lastIndex(s.data)
                    ValueRow(title: "آخرین" + (li.map { " (" + Fmt.jDate(r.x[$0]) + ")" } ?? ""),
                             value: Fmt.ratioNum(li.flatMap { s.data[$0] }))
                }
            }
        }
        .filters(show, presented: $filters)
    }
}
