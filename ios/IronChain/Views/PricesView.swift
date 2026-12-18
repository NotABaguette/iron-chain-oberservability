import SwiftUI

struct PricesView: View {
    @Environment(AppSession.self) private var session
    @AppStorage("prices.products") private var productsCSV = "billet,rebar,hrc"
    @AppStorage("prices.grain") private var grain = "month"
    @State private var filters = false
    @State private var picking = ScreenshotMode.openProductPicker
    private let show: Set<FilterKind> = [.unit, .source, .range]

    private var selected: [String] { productsCSV.split(separator: ",").map(String.init).filter { !$0.isEmpty } }

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let products = selected
        let id = ["pr", productsCSV, grain, p.source, p.unit, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        let sourceName = session.meta?.sources.first { $0.code == p.source }?.nameFa ?? p.source
        Group {
            if products.isEmpty {
                ScrollView {
                    StateView(symbol: "chart.xyaxis.line", title: "محصولی انتخاب نشده است",
                              message: "یک یا چند محصول را برای مقایسه روند قیمت انتخاب کنید.",
                              actionTitle: "انتخاب محصول", action: { picking = true })
                        .card()
                        .padding(DS.Space.l)
                }
                .canvasBackground()
            } else {
                DataScreen(id: id,
                           emptyTitle: "برای این محصولات در «" + sourceName + "» داده‌ای در این بازه نیست",
                           emptyHint: (p.source == "bazaar" || p.source == "global")
                               ? "قیمت‌های بازار آزاد و جهانی از «مدیریت داده › قیمت‌های دستی» وارد می‌شوند."
                               : "بازه زمانی یا منبع را تغییر دهید، یا وضعیت جمع‌آورها را بررسی کنید.",
                           isEmpty: { r in r.series.allSatisfy { $0.data.allSatisfy { $0 == nil } } },
                           header: AnyView(header(products)),
                           load: { try await session.source.prices(products: products, source: p.source, unit: p.unit, grain: grain, from: from, to: to) }) { r in
                    PricesContent(r: r)
                }
            }
        }
        .navigationTitle("قیمت‌ها")
        .filters(show, presented: $filters)
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                Button { picking = true } label: { Label("محصولات", systemImage: "plus") }
            }
        }
        .sheet(isPresented: $picking) {
            ProductPicker(selected: Binding(
                get: { Set(selected) },
                set: { set in
                    let order = session.meta?.products.sorted { $0.sortOrder < $1.sortOrder }.map(\.code) ?? Array(set)
                    productsCSV = order.filter { set.contains($0) }.joined(separator: ",")
                }))
        }
    }

    private func header(_ products: [String]) -> some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: DS.Space.s) {
                    ForEach(Array(products.enumerated()), id: \.element) { i, code in
                        ProductChip(name: session.meta?.productName(code) ?? code, color: DS.Palette.series(i)) {
                            DS.Motion.animate { productsCSV = products.filter { $0 != code }.joined(separator: ",") }
                        }
                    }
                    Button { picking = true } label: {
                        Label("افزودن", systemImage: "plus")
                            .font(.fa(.subheadline, weight: .semibold))
                            .padding(.horizontal, 12).padding(.vertical, 7)
                            .foregroundStyle(DS.Palette.accent)
                            .background(DS.Palette.accentSoft, in: Capsule())
                    }
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, DS.Space.l)
            }
            .padding(.horizontal, -DS.Space.l)
            RangePicker()
            HStack {
                SegmentedPills(items: [SegmentItem(value: "month", title: "ماهانه"), SegmentItem(value: "day", title: "روزانه")],
                               selection: $grain, stretch: false)
                Spacer()
                FilterSummary(show: [.unit, .source], presented: $filters)
            }
        }
    }
}

private struct ProductChip: View {
    let name: String
    let color: Color
    let remove: () -> Void
    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(color).frame(width: 8, height: 8)
            Text(name).font(.fa(.subheadline, weight: .semibold))
            Button(action: remove) {
                Image(systemName: "xmark").font(.system(size: 10, weight: .bold)).foregroundStyle(.secondary)
                    .frame(width: 18, height: 18)
                    .background(DS.Palette.fill, in: Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("حذف " + name)
        }
        .padding(.leading, 12).padding(.trailing, 6).padding(.vertical, 6)
        .background(DS.Palette.surface, in: Capsule())
        .overlay(Capsule().strokeBorder(DS.Palette.stroke, lineWidth: 0.6))
    }
}

struct PricesContent: View {
    let r: PriceSeriesResponse
    @State private var log: Bool?
    @State private var search = ""

    private var autoLog: Bool { r.unit == "rial" && r.grain == "month" && r.x.count > 60 }
    private var fmt: (Double) -> String { r.unit == "usd" ? { Fmt.usd($0) } : { Fmt.num($0, digits: 1) } }

    var body: some View {
        let useLog = log ?? autoLog
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("روند قیمت").font(.fa(.headline, weight: .bold))
                    Text(Fmt.moneyUnit(r.unit) + (useLog ? " · مقیاس لگاریتمی" : "")).font(.fa(.caption)).foregroundStyle(.secondary)
                }
                Spacer()
                Button {
                    DS.Motion.animate { log = !useLog }
                } label: {
                    Label("لگاریتمی", systemImage: useLog ? "checkmark.circle.fill" : "circle")
                        .font(.fa(.caption, weight: .semibold))
                        .padding(.horizontal, 10).padding(.vertical, 6)
                        .glassCapsule()
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(useLog ? .isSelected : [])
            }
            ScrubChart(x: r.x,
                       series: r.series.map { s in ChartSeries(id: s.key, name: s.nameFa, values: s.data.map { Fmt.toPlot($0, unit: r.unit) }) },
                       format: fmt, height: 260, log: useLog)
        }
        .card()
        AdaptiveGrid {
            ForEach(Array(r.series.enumerated()), id: \.element.id) { i, s in
                let li = lastIndex(s.data)
                KPITile(title: s.nameFa,
                        value: Fmt.money(li.flatMap { s.data[$0] }, unit: r.unit),
                        foot: li.map { Fmt.jDate(r.x[$0]) },
                        change: lastChange(s.data),
                        symbol: "circle.fill", tint: DS.Palette.series(i))
            }
        }
        SectionTitle(title: "جدول", subtitle: Fmt.moneyUnit(r.unit))
        SearchFieldRow(prompt: "جستجوی ماه (مثلاً ۱۴۰۴ یا آبان)", text: $search)
        let q = normalize(search)
        let rows = r.x.indices.reversed().filter { i in q.isEmpty || r.x[i].contains(q) || Fmt.jDate(r.x[i]).contains(search) }
        if rows.isEmpty {
            StateView(symbol: "magnifyingglass", title: "موردی پیدا نشد").card()
        } else {
            VStack(spacing: 0) {
                ForEach(Array(rows.prefix(120).enumerated()), id: \.element) { k, i in
                    PriceRow(date: r.x[i], series: r.series, index: i, unit: r.unit)
                    if k < min(rows.count, 120) - 1 { Divider() }
                }
            }
            .card(padding: DS.Space.l)
        }
    }
}

private struct PriceRow: View {
    let date: String
    let series: [Series]
    let index: Int
    let unit: String
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(Fmt.jDate(date)).font(.fa(.subheadline, weight: .bold))
            FlowRow {
                ForEach(Array(series.enumerated()), id: \.element.id) { si, s in
                    HStack(spacing: 4) {
                        Circle().fill(DS.Palette.series(si)).frame(width: 6, height: 6)
                        Text(s.nameFa).foregroundStyle(.secondary)
                        Text(Fmt.money(index < s.data.count ? s.data[index] : nil, unit: unit)).fontWeight(.semibold).monospacedDigit()
                    }
                    .font(.fa(.caption))
                }
            }
        }
        .padding(.vertical, 10)
        .accessibilityElement(children: .combine)
    }
}

/// Simple wrapping layout for chips and value pairs.
struct FlowRow: Layout {
    var spacing: CGFloat = 12
    var lineSpacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let maxW = proposal.width ?? .infinity
        var x: CGFloat = 0, y: CGFloat = 0, lineH: CGFloat = 0, w: CGFloat = 0
        for v in subviews {
            let s = v.sizeThatFits(.unspecified)
            if x > 0 && x + s.width > maxW { y += lineH + lineSpacing; x = 0; lineH = 0 }
            x += s.width + spacing
            lineH = max(lineH, s.height)
            w = max(w, x - spacing)
        }
        return CGSize(width: min(w, maxW), height: y + lineH)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        // Layout is mirrored automatically in right-to-left environments.
        var x: CGFloat = bounds.minX, y: CGFloat = bounds.minY, lineH: CGFloat = 0
        for v in subviews {
            let s = v.sizeThatFits(.unspecified)
            if x > bounds.minX && x + s.width > bounds.maxX { y += lineH + lineSpacing; x = bounds.minX; lineH = 0 }
            v.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(s))
            x += s.width + spacing
            lineH = max(lineH, s.height)
        }
    }
}

struct ProductPicker: View {
    @Environment(AppSession.self) private var session
    @Environment(\.dismiss) private var dismiss
    @Binding var selected: Set<String>
    @State private var search = ""

    var body: some View {
        let all = (session.meta?.products ?? []).sorted { $0.sortOrder < $1.sortOrder }
        let items = all.filter { search.isEmpty || $0.nameFa.contains(search) || $0.code.contains(search.lowercased()) }
        NavigationStack {
            List {
                Section {
                    ForEach(items) { p in
                        let on = selected.contains(p.code)
                        Button {
                            DS.Motion.animate {
                                if on { selected.remove(p.code) } else { selected.insert(p.code) }
                            }
                        } label: {
                            HStack(spacing: DS.Space.m) {
                                SymbolBadge(symbol: Theme.symbol(forProduct: p.code), color: on ? DS.Palette.accent : .gray, size: 32)
                                Text(p.nameFa).font(.fa(.body, weight: on ? .semibold : .regular)).foregroundStyle(.primary)
                                Spacer()
                                Image(systemName: on ? "checkmark.circle.fill" : "circle")
                                    .font(.system(size: 20))
                                    .foregroundStyle(on ? DS.Palette.accent : Color.secondary.opacity(0.5))
                                    .contentTransition(.symbolEffect(.replace))
                            }
                        }
                        .accessibilityAddTraits(on ? .isSelected : [])
                    }
                } footer: {
                    Text(Fmt.faDigits(selected.count) + " محصول انتخاب شده")
                }
            }
            .searchable(text: $search, prompt: "جستجوی محصول")
            .sensoryFeedback(.selection, trigger: selected)
            .navigationTitle("محصولات")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("تمام") { dismiss() } }
                ToolbarItem(placement: .cancellationAction) {
                    Button("پاک کردن") { selected = [] }.disabled(selected.isEmpty)
                }
            }
        }
        .presentationDetents([.medium, .large])
        .presentationCornerRadius(DS.Radius.sheet)
    }
}

// MARK: - FX

struct FxView: View {
    @Environment(AppSession.self) private var session
    @AppStorage("fx.grain") private var grain = "month"
    @State private var filters = false
    private let show: Set<FilterKind> = [.range]

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["fx", grain, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        DataScreen(id: id,
                   emptyTitle: "نرخ دلاری در این بازه ثبت نشده است",
                   emptySymbol: "dollarsign.circle",
                   isEmpty: { r in r.series.allSatisfy { $0.data.allSatisfy { $0 == nil } } },
                   header: AnyView(VStack(alignment: .leading, spacing: DS.Space.m) {
                       RangePicker()
                       SegmentedPills(items: [SegmentItem(value: "month", title: "ماهانه"), SegmentItem(value: "day", title: "روزانه")],
                                      selection: $grain, stretch: false)
                   }),
                   load: { try await session.source.fx(grain: grain, from: from, to: to) }) { r in
            FxContent(r: r)
        }
        .navigationTitle("دلار")
        .filters(show, presented: $filters)
    }
}

private struct FxContent: View {
    let r: FxResponse
    private func s(_ k: String) -> [Double?] { r.series.first { $0.key == k }?.data ?? [] }

    var body: some View {
        let free = s("free"), nima = s("nima"), gap = s("gap_pct")
        AdaptiveGrid {
            KPITile(title: "دلار آزاد", value: Fmt.rial(lastIndex(free).flatMap { free[$0] }), unit: "ریال",
                    change: lastChange(free), symbol: "dollarsign.circle.fill", tint: DS.Palette.series(0))
            KPITile(title: "دلار نیما", value: Fmt.rial(lastIndex(nima).flatMap { nima[$0] }), unit: "ریال",
                    change: lastChange(nima), symbol: "building.columns.fill", tint: DS.Palette.series(1))
        }
        VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("نرخ آزاد و نیما").font(.fa(.headline, weight: .bold))
            ScrubChart(x: r.x, series: [
                ChartSeries(id: "free", name: "آزاد", values: free),
                ChartSeries(id: "nima", name: "نیما", values: nima),
            ], format: { Fmt.rial($0) }, height: 240)
        }
        .card()
        if gap.contains(where: { $0 != nil }) {
            VStack(alignment: .leading, spacing: DS.Space.m) {
                HStack {
                    Text("شکاف آزاد و نیما").font(.fa(.headline, weight: .bold))
                    Spacer()
                    Text(Fmt.pct(lastIndex(gap).flatMap { gap[$0] })).font(.num(20, weight: .heavy)).foregroundStyle(DS.Palette.warn)
                }
                SignedBarChart(x: r.x, values: gap, format: { Fmt.pct($0) })
            }
            .card()
        }
        SectionTitle(title: "جدول")
        let rows = Array(r.x.indices.reversed().prefix(60))
        VStack(spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.element) { k, i in
                HStack {
                    Text(Fmt.jDate(r.x[i])).font(.fa(.subheadline))
                    Spacer()
                    VStack(alignment: .trailing, spacing: 2) {
                        Text(Fmt.rial(i < free.count ? free[i] : nil)).font(.fa(.subheadline, weight: .semibold)).monospacedDigit()
                        Text("نیما " + Fmt.rial(i < nima.count ? nima[i] : nil) + " · شکاف " + Fmt.pct(i < gap.count ? gap[i] : nil))
                            .font(.fa(.caption2)).foregroundStyle(.secondary)
                    }
                }
                .padding(.vertical, 9)
                .accessibilityElement(children: .combine)
                if k < rows.count - 1 { Divider() }
            }
        }
        .card(padding: DS.Space.l)
    }
}
