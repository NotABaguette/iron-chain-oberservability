import SwiftUI

struct MarginsView: View {
    @Environment(AppSession.self) private var session
    @State private var filters = false
    @AppStorage("margins.link") private var selectedLink = ""
    private let show: Set<FilterKind> = [.unit, .source, .range, .method]

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["mg", p.method, p.unit, p.source, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        DataScreen(id: id,
                   emptyTitle: "حاشیه‌ای قابل محاسبه نیست",
                   emptyHint: "قیمت محصولات یا تعرفه انرژی در این بازه ثبت نشده است.",
                   emptySymbol: "chart.bar.xaxis",
                   isEmpty: { r in r.links.allSatisfy { $0.margin.allSatisfy { $0 == nil } && $0.spread.allSatisfy { $0 == nil } } },
                   header: AnyView(VStack(alignment: .leading, spacing: DS.Space.s) {
                       RangePicker()
                       FilterSummary(show: [.unit, .source, .method], presented: $filters)
                   }),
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

    private var fmt: (Double) -> String { r.unit == "usd" ? { Fmt.usd($0) } : { Fmt.num($0, digits: 1) } }

    var body: some View {
        linkCarousel
        if let l = selected {
            detail(l)
        }
        if !r.calibration.isEmpty {
            SectionTitle(title: "ضریب کالیبراسیون", subtitle: "شرکت‌های یکپارچه")
            VStack(spacing: 0) {
                ForEach(Array(r.calibration.enumerated()), id: \.element.id) { k, c in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(c.nameFa).font(.fa(.subheadline, weight: .semibold))
                            Text(Fmt.jDate(c.ym)).font(.fa(.caption2)).foregroundStyle(.secondary)
                        }
                        Spacer()
                        if c.flag {
                            Tag(text: "نیاز به بررسی")
                        }
                        Text(Fmt.ratioNum(c.k)).font(.fa(.headline, weight: .bold)).monospacedDigit()
                    }
                    .padding(.vertical, 10)
                    .accessibilityElement(children: .combine)
                    if k < r.calibration.count - 1 { Divider() }
                }
            }
            .card(padding: DS.Space.l)
        }
        if !r.caveats.isEmpty {
            DisclosureGroup {
                VStack(alignment: .leading, spacing: DS.Space.s) {
                    ForEach(r.caveats, id: \.self) { c in
                        Label(c, systemImage: "info.circle").font(.fa(.footnote)).foregroundStyle(.secondary)
                    }
                }
                .padding(.top, DS.Space.s)
            } label: {
                Text("یادداشت‌های روش").font(.fa(.subheadline, weight: .semibold))
            }
            .card(padding: DS.Space.l)
        }
    }

    private var linkCarousel: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(spacing: DS.Space.m) {
                ForEach(r.links) { l in
                    linkCard(l)
                }
            }
            .scrollTargetLayout()
        }
        .scrollTargetBehavior(.viewAligned)
        .scrollClipDisabled()
        .contentMargins(.horizontal, DS.Space.l, for: .scrollContent)
        .padding(.horizontal, -DS.Space.l)
        .sensoryFeedback(.selection, trigger: selectedLink)
    }

    private func linkCard(_ l: MarginLinkSeries) -> some View {
        let li = lastIndex(l.marginPct)
        let pct = li.flatMap { l.marginPct[$0] }
        let on = l.code == selected?.code
        return Button {
            DS.Motion.animate(DS.Motion.spring) { selectedLink = l.code }
        } label: {
            VStack(alignment: .leading, spacing: DS.Space.s) {
                Text(l.nameFa).font(.fa(.subheadline, weight: .semibold)).foregroundStyle(on ? .white : .primary).lineLimit(1)
                Text(Fmt.pct(pct)).font(.num(26, weight: .heavy))
                    .foregroundStyle(on ? .white : Theme.changeColor(pct))
                Sparkline(values: l.marginPct, color: on ? .white : nil, height: 30)
            }
            .padding(DS.Space.l)
            .frame(width: 170, alignment: .leading)
            .background {
                RoundedRectangle(cornerRadius: DS.Radius.tile, style: .continuous)
                    .fill(on ? AnyShapeStyle(DS.Palette.accent.gradient) : AnyShapeStyle(DS.Palette.surface))
            }
            .overlay(RoundedRectangle(cornerRadius: DS.Radius.tile, style: .continuous).strokeBorder(DS.Palette.stroke, lineWidth: on ? 0 : 0.6))
        }
        .buttonStyle(PressableStyle())
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityLabel(l.nameFa + "، حاشیه " + Fmt.pct(pct))
    }

    @ViewBuilder
    private func detail(_ l: MarginLinkSeries) -> some View {
        let li = lastIndex(l.margin)
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(l.nameFa).font(.fa(.headline, weight: .bold))
                    Text(Fmt.moneyUnit(r.unit) + " · انرژی: " + Fmt.label(Fmt.methodLabel, r.method))
                        .font(.fa(.caption)).foregroundStyle(.secondary)
                }
                Spacer()
                VStack(alignment: .trailing, spacing: 0) {
                    Text(Fmt.money(li.flatMap { l.margin[$0] }, unit: r.unit)).font(.num(24, weight: .heavy)).monospacedDigit()
                    Text("حاشیه " + (li.map { Fmt.jDate(r.x[$0]) } ?? "")).font(.fa(.caption2)).foregroundStyle(.secondary)
                }
            }
            ScrubChart(x: r.x, series: [
                ChartSeries(id: "spread", name: "اختلاف قیمت", values: l.spread.map { Fmt.toPlot($0, unit: r.unit) }, color: DS.Palette.series(6)),
                ChartSeries(id: "energy", name: "هزینه انرژی", values: l.energy.map { Fmt.toPlot($0, unit: r.unit) }, color: DS.Palette.ember),
                ChartSeries(id: "margin", name: "حاشیه", values: l.margin.map { Fmt.toPlot($0, unit: r.unit) }, color: DS.Palette.accent),
            ], format: fmt, height: 240)
        }
        .card()
        .id(l.code)
        .transition(.opacity)
        VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("حاشیه به درصد قیمت محصول").font(.fa(.headline, weight: .bold))
            ScrubChart(x: r.x, series: [ChartSeries(id: "pct", name: "حاشیه ٪", values: l.marginPct, color: DS.Palette.up)],
                       format: { Fmt.pct($0) }, height: 170)
        }
        .card()
    }
}

// MARK: - Balance

struct BalanceView: View {
    @Environment(AppSession.self) private var session
    @AppStorage("balance.product") private var product = "billet"
    @AppStorage("balance.view") private var view = "monthly"
    @AppStorage("balance.measure") private var measure = "production"

    var body: some View {
        let id = ["bl", product, String(session.isDemo)].joined(separator: "|")
        let products = (session.meta?.products ?? []).sorted { $0.sortOrder < $1.sortOrder }
        DataScreen(id: id,
                   emptySymbol: "chart.bar",
                   header: AnyView(VStack(alignment: .leading, spacing: DS.Space.m) {
                       ChipPicker(items: products.map { SegmentItem(value: $0.code, title: $0.nameFa) }, selection: $product)
                       SegmentedPills(items: ["production", "consumption", "import", "export"].map { SegmentItem(value: $0, title: Fmt.measureLabel[$0] ?? $0) },
                                      selection: $measure)
                       SegmentedPills(items: [SegmentItem(value: "monthly", title: "ماهانه"), SegmentItem(value: "cumulative", title: "تجمعی")],
                                      selection: $view, stretch: false)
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

    private func bars(_ map: YearMap?, years: Int = 3) -> [BarPoint] {
        guard let map else { return [] }
        let ys = map.keys.sorted().suffix(years)
        var out: [BarPoint] = []
        for y in ys {
            for (i, v) in (map[y] ?? []).enumerated() where i < 12 {
                if let v { out.append(BarPoint(group: y, label: Fmt.monthsShortFa[i], index: i, value: v)) }
            }
        }
        return out
    }

    private func fullMonth(_ short: String) -> String {
        Fmt.monthsShortFa.firstIndex(of: short).map { Fmt.monthsFa[$0] } ?? short
    }

    var body: some View {
        let source = view == "cumulative" ? r.cumulative : r.monthly
        if r.hasNational {
            VStack(alignment: .leading, spacing: DS.Space.m) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(Fmt.label(Fmt.measureLabel, measure) + " «" + r.nameFa + "»").font(.fa(.headline, weight: .bold))
                    Text((view == "cumulative" ? "تجمعی" : "ماهانه") + " · تن · آمار ملی (انجمن تولیدکنندگان فولاد)")
                        .font(.fa(.caption)).foregroundStyle(.secondary)
                }
                GroupedBarChart(labels: Fmt.monthsShortFa, points: bars(source[measure]), format: { Fmt.tons($0) }, height: 240, fullLabel: fullMonth)
            }
            .card()
        } else {
            StateView(symbol: "tray", title: "آمار ملی «" + r.nameFa + "» هنوز وارد نشده است",
                      message: "ویرایشگر می‌تواند آمار ملی را از نسخه وب وارد کند.").card()
        }
        SectionTitle(title: "شرکت‌های بورسی", subtitle: "جمع گزارش‌های ماهانه کدال")
        if r.codal.production.isEmpty && r.codal.sales.isEmpty {
            StateView(symbol: "doc.text.magnifyingglass", title: "داده کدالی برای «" + r.nameFa + "» نیست").card()
        } else {
            chartCard("تولید", bars(r.codal.production), { Fmt.tons($0) })
            chartCard("فروش", bars(r.codal.sales), { Fmt.tons($0) })
            if !r.codal.sharePct.values.allSatisfy({ $0.allSatisfy { $0 == nil } }) {
                chartCard("سهم از تولید ملی (٪)", bars(r.codal.sharePct), { Fmt.pct($0) })
            }
            if !r.codal.companies.isEmpty {
                Text("شرکت‌ها: " + r.codal.companies.joined(separator: "، "))
                    .font(.fa(.caption)).foregroundStyle(.secondary)
                    .padding(.horizontal, DS.Space.xs)
            }
        }
    }

    private func chartCard(_ title: String, _ pts: [BarPoint], _ f: @escaping (Double) -> String) -> some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            Text(title).font(.fa(.headline, weight: .bold))
            GroupedBarChart(labels: Fmt.monthsShortFa, points: pts, format: f, height: 200, fullLabel: fullMonth)
        }
        .card()
    }
}
