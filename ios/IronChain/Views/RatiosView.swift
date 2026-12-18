import SwiftUI

/// Sub-sections you can swipe between (page TabView, mirrored for RTL) with a glass segmented control on top.
struct PagedSections<Content: View>: View {
    let items: [SegmentItem<String>]
    @Binding var selection: String
    @ViewBuilder var content: (String) -> Content

    var body: some View {
        TabView(selection: $selection) {
            ForEach(items) { item in
                content(item.value).tag(item.value)
            }
        }
        .tabViewStyle(.page(indexDisplayMode: .never))
        .safeAreaInset(edge: .top, spacing: 0) {
            SegmentedPills(items: items, selection: $selection)
                .padding(.horizontal, DS.Space.l)
                .padding(.vertical, DS.Space.s)
        }
        .canvasBackground()
    }
}

struct RatiosView: View {
    @AppStorage("ratios.tab") private var tab = "ref"
    @State private var filters = false

    private static let items = [
        SegmentItem(value: "ref", title: "نسبت به شمش"),
        SegmentItem(value: "matrix", title: "ماتریس"),
        SegmentItem(value: "pair", title: "دو محصول"),
    ]

    private var show: Set<FilterKind> {
        switch tab {
        case "matrix": return [.source]
        case "pair": return [.range]
        default: return [.source, .ref, .range]
        }
    }

    var body: some View {
        PagedSections(items: Self.items, selection: $tab) { t in
            switch t {
            case "matrix": RatioMatrixPage(filters: $filters)
            case "pair": RatioPairPage()
            default: RatioRefPage(filters: $filters)
            }
        }
        .navigationTitle("نسبت‌ها")
        .navigationBarTitleDisplayMode(.inline)
        .filters(show, presented: $filters)
    }
}

// MARK: Ref

private struct RatioRefPage: View {
    @Environment(AppSession.self) private var session
    @Binding var filters: Bool
    @AppStorage("ratios.product") private var product = "pellet"

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["rr", p.source, p.ref, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        DataScreen(id: id,
                   emptyTitle: "نسبتی قابل محاسبه نیست",
                   emptyHint: "نرخ شمش مرجع (کدال) یا قیمت محصولات در این منبع هنوز ثبت نشده است.",
                   emptySymbol: "divide.circle",
                   isEmpty: { r in r.series.allSatisfy { $0.data.allSatisfy { $0 == nil } } },
                   header: AnyView(VStack(alignment: .leading, spacing: DS.Space.s) {
                       RangePicker()
                       FilterSummary(show: [.source, .ref], presented: $filters)
                   }),
                   load: { try await session.source.ratiosRef(source: p.source, ref: p.ref, from: from, to: to) }) { r in
            RatioRefContent(r: r, product: $product)
        }
    }
}

private struct RatioRefContent: View {
    let r: RatiosRefResponse
    @Binding var product: String

    private var current: Series? {
        r.series.first { $0.key == product } ?? r.series.first { $0.data.contains { $0 != nil } }
    }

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

    var body: some View {
        ChipPicker(items: r.series.map { SegmentItem(value: $0.key, title: $0.nameFa) },
                   selection: Binding(get: { current?.key ?? product }, set: { product = $0 }))
        if let s = current {
            chartCard(s)
        }
        SectionTitle(title: "آخرین نسبت هر محصول", subtitle: "روی هر کارت بزنید تا نمودارش باز شود")
        AdaptiveGrid {
            ForEach(r.series) { s in tile(s) }
        }
    }

    private func chartCard(_ s: Series) -> some View {
        let pct = s.data.map { $0.map { $0 * 100 } }
        let li = lastIndex(s.data)
        let b = li.flatMap { band(for: s.key, ym: r.x[$0]) }
        var rules: [(String, Double)] = []
        if let mn = b?.minPct { rules.append(("حداقل", mn)) }
        if let mx = b?.maxPct { rules.append(("حداکثر", mx)) }
        let bandRange: (Double, Double)? = (b?.minPct != nil && b?.maxPct != nil) ? (b!.minPct!, b!.maxPct!) : nil
        let outside = s.data.indices.filter { isOutside(s.key, $0, s.data[$0]) }.count
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(s.nameFa + " ÷ " + r.ref.nameFa).font(.fa(.subheadline, weight: .semibold)).foregroundStyle(.secondary)
                    Text(Fmt.pctFrac(li.flatMap { s.data[$0] }))
                        .font(.num(36, weight: .black, relativeTo: .largeTitle))
                        .contentTransition(.numericText())
                }
                Spacer()
                if let b {
                    VStack(alignment: .trailing, spacing: 2) {
                        Text("نسبت رسمی").font(.fa(.caption2)).foregroundStyle(.secondary)
                        Text(Fmt.pct(b.minPct) + " تا " + Fmt.pct(b.maxPct)).font(.fa(.caption, weight: .bold)).foregroundStyle(DS.Palette.up)
                    }
                }
            }
            ScrubChart(x: r.x, series: [ChartSeries(id: s.key, name: s.nameFa, values: pct)],
                       format: { Fmt.num($0, digits: 1) + "٪" }, height: 230, rules: rules, band: bandRange)
            if outside > 0 {
                Label(Fmt.faDigits(outside) + " ماه از " + Fmt.faDigits(s.data.compactMap { $0 }.count) + " ماه بیرون از نسبت رسمی",
                      systemImage: "exclamationmark.triangle.fill")
                    .font(.fa(.caption, weight: .medium))
                    .foregroundStyle(DS.Palette.warn)
            }
        }
        .card()
        .animation(DS.Motion.reduce ? nil : DS.Motion.smooth, value: s.key)
    }

    private func tile(_ s: Series) -> some View {
        let li = lastIndex(s.data)
        let v = li.flatMap { s.data[$0] }
        let out = li.map { isOutside(s.key, $0, v) } ?? false
        let on = s.key == current?.key
        return Button {
            DS.Motion.animate { product = s.key }
        } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text(s.nameFa).font(.fa(.subheadline, weight: .semibold)).foregroundStyle(.primary).lineLimit(1)
                    Spacer(minLength: 0)
                    if out {
                        Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(DS.Palette.warn).imageScale(.small)
                            .accessibilityLabel("بیرون از نسبت رسمی")
                    }
                }
                Text(Fmt.pctFrac(v)).font(.num(22, weight: .bold)).foregroundStyle(out ? DS.Palette.warn : .primary)
                Sparkline(values: s.data, color: on ? DS.Palette.accent : .secondary, height: 28)
            }
            .card(padding: DS.Space.m + 2, radius: DS.Radius.tile)
            .overlay {
                RoundedRectangle(cornerRadius: DS.Radius.tile, style: .continuous)
                    .strokeBorder(on ? DS.Palette.accent : .clear, lineWidth: 2)
            }
        }
        .buttonStyle(PressableStyle())
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

// MARK: Matrix

private struct RatioMatrixPage: View {
    @Environment(AppSession.self) private var session
    @Binding var filters: Bool
    @State private var ym: String?

    var body: some View {
        let p = session.params
        let months = session.months
        let defaultYm = session.meta.map { YM.add($0.months.max, -1) } ?? ""
        let month = ym ?? defaultYm
        let id = ["rm", month, p.source, String(session.isDemo)].joined(separator: "|")
        DataScreen(id: id,
                   emptyTitle: "برای " + Fmt.jDate(month) + " در این منبع قیمتی ثبت نشده است",
                   emptyHint: "ماه یا منبع دیگری انتخاب کنید.",
                   emptySymbol: "square.grid.3x3",
                   isEmpty: { r in r.matrix.allSatisfy { $0.allSatisfy { $0 == nil } } },
                   header: AnyView(HStack {
                       MenuPill(title: "ماه", items: months.reversed().map { SegmentItem(value: $0, title: Fmt.jDate($0)) },
                                selection: Binding(get: { month }, set: { ym = $0 }))
                       Spacer()
                       FilterSummary(show: [.source], presented: $filters)
                   }),
                   load: { try await session.source.ratioMatrix(ym: month, source: p.source) }) { r in
            VStack(alignment: .leading, spacing: DS.Space.m) {
                Text("ماتریس نسبت قیمت — " + Fmt.jDate(r.ym)).font(.fa(.headline, weight: .bold))
                Text("هر خانه: قیمت محصول ردیف ÷ قیمت محصول ستون").font(.fa(.caption)).foregroundStyle(.secondary)
                MatrixGrid(r: r)
                HStack(spacing: DS.Space.l) {
                    legend(DS.Palette.accent, "بزرگ‌تر از ۱")
                    legend(DS.Palette.ember, "کوچک‌تر از ۱")
                }
            }
            .card()
        }
    }

    private func legend(_ c: Color, _ t: String) -> some View {
        HStack(spacing: 5) {
            RoundedRectangle(cornerRadius: 3).fill(c.opacity(0.4)).frame(width: 14, height: 10)
            Text(t).font(.fa(.caption2)).foregroundStyle(.secondary)
        }
    }
}

struct MatrixGrid: View {
    let r: RatioMatrixResponse

    private func value(_ i: Int, _ j: Int) -> Double? {
        guard i < r.matrix.count, j < r.matrix[i].count else { return nil }
        return r.matrix[i][j]
    }

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 4) {
                    Text("÷").font(.fa(.caption, weight: .bold)).frame(width: 84)
                    ForEach(r.products) { c in
                        Text(c.nameFa).font(.fa(.caption2, weight: .bold)).lineLimit(2)
                            .multilineTextAlignment(.center).frame(width: 60)
                    }
                }
                ForEach(Array(r.products.enumerated()), id: \.offset) { i, row in
                    MatrixRow(r: r, i: i, row: row, value: value)
                }
            }
        }
    }
}

private struct MatrixRow: View {
    let r: RatioMatrixResponse
    let i: Int
    let row: NamedCode
    let value: (Int, Int) -> Double?

    var body: some View {
        HStack(spacing: 4) {
            Text(row.nameFa).font(.fa(.caption2, weight: .bold)).lineLimit(2)
                .frame(width: 84, alignment: .leading)
            ForEach(Array(r.products.enumerated()), id: \.offset) { j, col in
                MatrixCell(text: Fmt.ratioNum(value(i, j)),
                           label: row.nameFa + " ÷ " + col.nameFa + ": " + Fmt.ratioNum(value(i, j)),
                           color: cellColor(value(i, j), diagonal: i == j))
            }
        }
    }

    private func cellColor(_ v: Double?, diagonal: Bool) -> Color {
        guard let v, !diagonal, v > 0 else { return DS.Palette.fill }
        if v >= 1 { return DS.Palette.accent.opacity(min(0.55, 0.10 + log10(v) * 0.28)) }
        return DS.Palette.ember.opacity(min(0.55, 0.10 + log10(1 / v) * 0.28))
    }
}

private struct MatrixCell: View {
    let text: String
    let label: String
    let color: Color
    var body: some View {
        Text(text)
            .font(.fa(.caption2, weight: .semibold)).monospacedDigit()
            .frame(width: 60, height: 32)
            .background(color, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            .accessibilityLabel(label)
    }
}

// MARK: Pair

private struct RatioPairPage: View {
    @Environment(AppSession.self) private var session
    @AppStorage("ratios.a") private var a = "rebar"
    @AppStorage("ratios.b") private var b = "billet"
    @AppStorage("ratios.sa") private var sa = ""
    @AppStorage("ratios.sb") private var sb = ""
    @State private var swapped = false

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let srcA = sa.isEmpty ? p.source : sa, srcB = sb.isEmpty ? p.source : sb
        let id = ["rp", a, b, srcA, srcB, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        DataScreen(id: id,
                   emptyTitle: "برای این دو محصول در منابع انتخاب‌شده ماه مشترکی با قیمت وجود ندارد",
                   emptyHint: "منبع یا محصول دیگری انتخاب کنید.",
                   emptySymbol: "arrow.left.arrow.right.circle",
                   isEmpty: { r in r.series.allSatisfy { $0.data.allSatisfy { $0 == nil } } },
                   header: AnyView(VStack(spacing: DS.Space.m) {
                       pairCard(srcA: srcA, srcB: srcB)
                       RangePicker()
                   }),
                   load: { try await session.source.ratioPair(a: a, b: b, sourceA: srcA, sourceB: srcB, from: from, to: to) }) { r in
            ForEach(Array(r.series.enumerated()), id: \.element.id) { i, s in
                let li = lastIndex(s.data)
                VStack(alignment: .leading, spacing: DS.Space.m) {
                    HStack(alignment: .firstTextBaseline) {
                        Text(s.nameFa).font(.fa(.subheadline, weight: .semibold)).foregroundStyle(.secondary)
                        Spacer()
                        Text(Fmt.ratioNum(li.flatMap { s.data[$0] })).font(.num(30, weight: .black))
                    }
                    ScrubChart(x: r.x, series: [ChartSeries(id: s.key, name: s.nameFa, values: s.data, color: DS.Palette.series(i))],
                               format: { Fmt.ratioNum($0) }, height: 220)
                    if let li { Text("آخرین: " + Fmt.jDate(r.x[li])).font(.fa(.caption)).foregroundStyle(.secondary) }
                }
                .card()
            }
        }
    }

    private func pairCard(srcA: String, srcB: String) -> some View {
        let products = (session.meta?.products ?? []).sorted { $0.sortOrder < $1.sortOrder }.map { SegmentItem(value: $0.code, title: $0.nameFa) }
        let sources = (session.meta?.sources ?? []).map { SegmentItem(value: $0.code, title: $0.nameFa) }
        return VStack(spacing: DS.Space.s) {
            side("صورت", product: $a, source: Binding(get: { srcA }, set: { sa = $0 }), products: products, sources: sources)
            HStack {
                Rectangle().fill(DS.Palette.stroke).frame(height: 1)
                Button {
                    DS.Motion.animate(DS.Motion.spring) {
                        let t = a; a = b; b = t
                        let u = sa; sa = sb; sb = u
                        swapped.toggle()
                    }
                } label: {
                    Image(systemName: "arrow.up.arrow.down")
                        .font(.system(size: 15, weight: .bold))
                        .frame(width: 40, height: 40)
                        .rotationEffect(.degrees(swapped ? 180 : 0))
                }
                .buttonStyle(.plain)
                .glassCircle()
                .sensoryFeedback(.impact(weight: .light), trigger: swapped)
                .accessibilityLabel("جابه‌جایی صورت و مخرج")
                Rectangle().fill(DS.Palette.stroke).frame(height: 1)
            }
            side("مخرج", product: $b, source: Binding(get: { srcB }, set: { sb = $0 }), products: products, sources: sources)
        }
        .card(padding: DS.Space.l)
    }

    private func side(_ title: String, product: Binding<String>, source: Binding<String>,
                      products: [SegmentItem<String>], sources: [SegmentItem<String>]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.fa(.caption, weight: .bold)).foregroundStyle(.secondary)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: DS.Space.s) {
                    MenuPill(title: "محصول", items: products, selection: product, showTitle: false)
                    MenuPill(title: "منبع", items: sources, selection: source, showTitle: false)
                    Spacer(minLength: 0)
                }
                VStack(alignment: .leading, spacing: DS.Space.s) {
                    MenuPill(title: "محصول", items: products, selection: product, showTitle: false)
                    MenuPill(title: "منبع", items: sources, selection: source, showTitle: false)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
