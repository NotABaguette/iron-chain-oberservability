import SwiftUI
import UIKit

struct OverviewBundle {
    let ov: Overview
    let spark: PriceSeriesResponse?

    func sparkValues(_ code: String) -> [Double?] {
        spark?.series.first { $0.key == code }?.data ?? []
    }
}

struct OverviewView: View {
    @Environment(AppSession.self) private var session
    let zoom: Namespace.ID
    @State private var filters = false
    private let show: Set<FilterKind> = [.unit, .source, .ref, .method]

    var body: some View {
        let p = session.params
        let id = ["ov", p.source, p.ref, p.method, p.unit, session.meta?.months.max ?? "", String(session.isDemo)].joined(separator: "|")
        DataScreen(id: id,
                   emptyTitle: "هنوز قیمتی ثبت نشده است",
                   emptyHint: "جمع‌آورها را اجرا کنید یا قیمت دستی وارد کنید.",
                   isEmpty: { b in b.ov.nodes.allSatisfy { $0.price == nil } },
                   header: AnyView(FilterSummary(show: show, presented: $filters)),
                   load: { try await load(p) }) { b in
            OverviewContent(b: b, zoom: zoom)
        }
        .navigationTitle("زنجیره فولاد")
        .filters(show, presented: $filters)
    }

    private func load(_ p: GlobalParams) async throws -> Loaded<OverviewBundle> {
        let src = session.source
        let codes = (session.meta?.products ?? []).map(\.code)
        let to = session.meta?.months.max
        let from = to.map { YM.add($0, -11) }
        let source = p.source, ref = p.ref, method = p.method, unit = p.unit
        async let o = src.overview(source: source, ref: ref, method: method, unit: unit)
        async let s: Loaded<PriceSeriesResponse>? = codes.isEmpty ? nil
            : (try? await src.prices(products: codes, source: source, unit: unit, grain: "month", from: from, to: to))
        let ov = try await o
        let sp = await s
        return Loaded(value: OverviewBundle(ov: ov.value, spark: sp?.value), fetchedAt: ov.fetchedAt, fromCache: ov.fromCache, liveError: ov.liveError)
    }
}

private struct OverviewContent: View {
    let b: OverviewBundle
    let zoom: Namespace.ID

    var body: some View {
        let ov = b.ov
        HeroCard(ov: ov, spark: b.sparkValues("billet"))
        let outside = ov.nodes.filter(\.outsideOfficial)
        if !outside.isEmpty { AlertCard(nodes: outside) }
        SectionTitle(title: "زنجیره ارزش", subtitle: "از معدن تا محصول نهایی — بکشید و روی هر مرحله بزنید")
        ChainCarousel(b: b, zoom: zoom)
        if !ov.links.isEmpty {
            SectionTitle(title: "حلقه‌های زنجیره", subtitle: "حاشیه سود " + Fmt.jDate(ov.links.compactMap(\.ym).max() ?? ov.ym))
            ForEach(ov.links) { l in LinkCard(l: l, unit: ov.unit) }
        }
        SectionTitle(title: "تازگی داده‌ها")
        FreshnessStrip()
    }
}

// MARK: Hero

private struct HeroCard: View {
    let ov: Overview
    let spark: [Double?]

    var body: some View {
        let billet = ov.nodes.first { $0.product == "billet" }
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack {
                Label(ov.ref.nameFa, systemImage: "rectangle.stack.fill")
                    .font(.fa(.subheadline, weight: .semibold))
                    .foregroundStyle(.white.opacity(0.85))
                Spacer()
                Text(Fmt.jDate(ov.ref.ym ?? ov.ym))
                    .font(.fa(.caption, weight: .medium))
                    .padding(.horizontal, 10).padding(.vertical, 4)
                    .background(.white.opacity(0.14), in: Capsule())
                    .foregroundStyle(.white)
            }
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(Fmt.money(ov.ref.value, unit: ov.unit))
                    .font(.num(44, weight: .black, relativeTo: .largeTitle))
                    .monospacedDigit()
                    .minimumScaleFactor(0.5)
                    .lineLimit(1)
                    .contentTransition(.numericText())
                Text(Fmt.moneyUnit(ov.unit))
                    .font(.fa(.footnote, weight: .medium))
                    .foregroundStyle(.white.opacity(0.75))
            }
            .foregroundStyle(.white)
            HStack(spacing: DS.Space.s) {
                ChangeChip(value: billet?.changePct, onDark: true)
                Text("تغییر ماهانه شمش").font(.fa(.caption)).foregroundStyle(.white.opacity(0.7))
            }
            if spark.compactMap({ $0 }).count > 1 {
                Sparkline(values: spark, color: .white, height: 56, lineWidth: 2.2)
                    .padding(.top, DS.Space.xs)
            }
            Rectangle().fill(.white.opacity(0.15)).frame(height: 0.8)
            HStack(spacing: DS.Space.l) {
                fx("دلار آزاد", ov.fx.free)
                fx("دلار نیما", ov.fx.nima)
                if let f = ov.fx.free, let n = ov.fx.nima, n > 0 {
                    fxGap((f / n - 1) * 100)
                }
            }
        }
        .padding(DS.Space.xl)
        .background {
            MeshBackdrop(animated: false)
                .clipShape(RoundedRectangle(cornerRadius: DS.Radius.card + 4, style: .continuous))
                .shadow(color: DS.Palette.accent.opacity(0.28), radius: 20, y: 10)
        }
        .environment(\.colorScheme, .dark)
        .accessibilityElement(children: .combine)
    }

    private func fx(_ title: String, _ v: Double?) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title).font(.fa(.caption2)).foregroundStyle(.white.opacity(0.7))
            Text(Fmt.rial(v)).font(.num(17, weight: .bold, relativeTo: .headline)).monospacedDigit().foregroundStyle(.white)
                .lineLimit(1).minimumScaleFactor(0.6)
        }
    }

    private func fxGap(_ g: Double) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text("شکاف").font(.fa(.caption2)).foregroundStyle(.white.opacity(0.7))
            Text(Fmt.pct(g)).font(.num(17, weight: .bold, relativeTo: .headline)).foregroundStyle(.white)
        }
    }
}

private struct AlertCard: View {
    let nodes: [OverviewNode]
    var body: some View {
        HStack(alignment: .top, spacing: DS.Space.m) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 18, weight: .semibold))
                .foregroundStyle(DS.Palette.warn)
            VStack(alignment: .leading, spacing: 4) {
                Text("بیرون از نسبت رسمی").font(.fa(.subheadline, weight: .bold))
                Text(nodes.map { $0.nameFa + " (" + Fmt.pctFrac($0.ratioToRef) + ")" }.joined(separator: "، "))
                    .font(.fa(.footnote)).foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .card(padding: DS.Space.l, radius: DS.Radius.tile)
        .overlay(alignment: .leading) {
            RoundedRectangle(cornerRadius: 2).fill(DS.Palette.warn).frame(width: 4).padding(.vertical, DS.Space.l)
        }
        .accessibilityElement(children: .combine)
    }
}

// MARK: Chain carousel

private struct ChainCarousel: View {
    @Environment(AppSession.self) private var session
    @AppStorage("prices.products") private var productsCSV = "billet,rebar,hrc"
    let b: OverviewBundle
    let zoom: Namespace.ID

    var body: some View {
        let nodes = b.ov.nodes
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(spacing: DS.Space.m) {
                ForEach(Array(nodes.enumerated()), id: \.element.id) { i, n in
                    NavigationLink(value: n.product) {
                        ChainCard(n: n, step: i + 1, unit: b.ov.unit, spark: b.sparkValues(n.product))
                    }
                    .buttonStyle(PressableStyle())
                    .matchedTransitionSource(id: n.product, in: zoom)
                    .containerRelativeFrame(.horizontal) { len, _ in min(len * 0.66, 300) }
                    .contextMenu {
                        Button { pin(n.product) } label: { Label("افزودن به نمودار قیمت‌ها", systemImage: "plus.circle") }
                        Button { UIPasteboard.general.string = Fmt.moneyWithUnit(n.price, unit: b.ov.unit) } label: {
                            Label("کپی قیمت", systemImage: "doc.on.doc")
                        }
                    } preview: {
                        ChainCard(n: n, step: i + 1, unit: b.ov.unit, spark: b.sparkValues(n.product))
                            .frame(width: 300)
                            .environment(session)
                    }
                }
            }
            .scrollTargetLayout()
        }
        .scrollTargetBehavior(.viewAligned)
        .scrollClipDisabled()
        .contentMargins(.horizontal, DS.Space.l, for: .scrollContent)
        .padding(.horizontal, -DS.Space.l)
    }

    private func pin(_ code: String) {
        var set = productsCSV.split(separator: ",").map(String.init)
        if !set.contains(code) { set.append(code) }
        productsCSV = set.joined(separator: ",")
    }
}

private struct ChainCard: View {
    let n: OverviewNode
    let step: Int
    let unit: String
    let spark: [Double?]

    var body: some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack(spacing: DS.Space.s) {
                SymbolBadge(symbol: Theme.symbol(forProduct: n.product), color: DS.Palette.series(step - 1), size: 36)
                VStack(alignment: .leading, spacing: 0) {
                    Text("مرحله " + Fmt.faDigits(step)).font(.fa(.caption2)).foregroundStyle(.secondary)
                    Text(n.nameFa).font(.fa(.headline, weight: .bold)).foregroundStyle(.primary).lineLimit(1)
                }
                Spacer(minLength: 0)
                if n.outsideOfficial {
                    Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(DS.Palette.warn)
                        .accessibilityLabel("بیرون از نسبت رسمی")
                }
            }
            VStack(alignment: .leading, spacing: 0) {
                Text(Fmt.money(n.price, unit: unit))
                    .font(.num(28, weight: .heavy, relativeTo: .title))
                    .monospacedDigit()
                    .foregroundStyle(.primary)
                    .lineLimit(1).minimumScaleFactor(0.6)
                Text(Fmt.moneyUnit(unit)).font(.fa(.caption2)).foregroundStyle(.secondary)
            }
            HStack {
                ChangeChip(value: n.changePct)
                Spacer()
                Text(Fmt.jDate(n.priceYm)).font(.fa(.caption2)).foregroundStyle(.secondary)
            }
            Sparkline(values: spark, height: 40)
                .opacity(spark.compactMap { $0 }.count > 1 ? 1 : 0)
            Divider()
            HStack {
                Text("نسبت به شمش").font(.fa(.caption)).foregroundStyle(.secondary)
                Spacer()
                Text(Fmt.pctFrac(n.ratioToRef))
                    .font(.fa(.caption, weight: .bold))
                    .foregroundStyle(n.outsideOfficial ? DS.Palette.warn : .primary)
            }
        }
        .card(padding: DS.Space.l, radius: DS.Radius.card)
        .accessibilityElement(children: .combine)
        .accessibilityHint("نمایش روند قیمت")
    }
}

// MARK: Links

private struct LinkCard: View {
    @Environment(AppSession.self) private var session
    let l: OverviewLink
    let unit: String

    var body: some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(l.nameFa).font(.fa(.headline, weight: .bold))
                    Text(inputs).font(.fa(.caption)).foregroundStyle(.secondary).lineLimit(2)
                }
                Spacer()
                Text(Fmt.pct(l.marginPct))
                    .font(.num(24, weight: .heavy, relativeTo: .title2))
                    .foregroundStyle(Theme.changeColor(l.marginPct))
            }
            SpreadBar(spread: l.spread, energy: l.energyCost, margin: l.margin)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: DS.Space.l) { legendItems }
                VStack(alignment: .leading, spacing: 4) { legendItems }
            }
        }
        .card()
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder
    private var legendItems: some View {
        legend(DS.Palette.series(6), "اختلاف قیمت", l.spread)
        legend(DS.Palette.ember, "انرژی", l.energyCost)
        legend((l.margin ?? 0) >= 0 ? DS.Palette.up : DS.Palette.down, "حاشیه", l.margin)
    }

    private var inputs: String {
        l.inputs.map { Fmt.number($0.tonsPerTon, minFrac: 0, maxFrac: 2) + " تن " + (session.meta?.productName($0.product) ?? $0.product) }
            .joined(separator: " + ") + " ← " + (session.meta?.productName(l.output) ?? l.output)
    }

    private func legend(_ c: Color, _ t: String, _ v: Double?) -> some View {
        HStack(spacing: 5) {
            Circle().fill(c).frame(width: 7, height: 7)
            Text(t).font(.fa(.caption2)).foregroundStyle(.secondary)
            Text(Fmt.money(v, unit: unit)).font(.fa(.caption2, weight: .bold)).monospacedDigit()
        }
    }
}

/// Spread split into energy cost and margin.
private struct SpreadBar: View {
    let spread: Double?
    let energy: Double?
    let margin: Double?
    var body: some View {
        GeometryReader { g in
            let s = max(spread ?? 0, 0)
            let e = s > 0 ? min(max((energy ?? 0) / s, 0), 1) : 1
            HStack(spacing: 2) {
                Capsule().fill(DS.Palette.ember.gradient).frame(width: max(4, g.size.width * e))
                if e < 1 {
                    Capsule().fill(((margin ?? 0) >= 0 ? DS.Palette.up : DS.Palette.down).gradient)
                }
            }
        }
        .frame(height: 10)
        .environment(\.layoutDirection, .rightToLeft)
        .accessibilityHidden(true)
    }
}

// MARK: Product detail

struct ProductPriceView: View {
    @Environment(AppSession.self) private var session
    let code: String
    @State private var selected: String?

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let name = session.meta?.productName(code) ?? code
        let id = ["pp", code, p.source, p.unit, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        DataScreen(id: id,
                   emptyTitle: "برای «" + name + "» در این بازه قیمتی نیست",
                   emptyHint: "بازه یا منبع قیمت را تغییر دهید.",
                   isEmpty: { r in r.series.allSatisfy { $0.data.allSatisfy { $0 == nil } } },
                   header: AnyView(RangePicker()),
                   load: { try await session.source.prices(products: [code], source: p.source, unit: p.unit, grain: "month", from: from, to: to) }) { r in
            ProductDetailContent(r: r, code: code, selected: $selected)
        }
        .navigationTitle(name)
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct ProductDetailContent: View {
    let r: PriceSeriesResponse
    let code: String
    @Binding var selected: String?

    var body: some View {
        let s = r.series.first
        let data = s?.data ?? []
        let plot = data.map { Fmt.toPlot($0, unit: r.unit) }
        let vals = data.compactMap { $0 }
        let idx = selected.flatMap { r.x.firstIndex(of: $0) } ?? lastIndex(data)
        let shown = idx.flatMap { data[$0] }
        let prev: Double? = idx.flatMap { i in data[..<i].last { $0 != nil } ?? nil }
        let change: Double? = (shown != nil && prev != nil && prev! != 0) ? (shown! / prev! - 1) * 100 : nil
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack(spacing: DS.Space.s) {
                SymbolBadge(symbol: Theme.symbol(forProduct: code), size: 30)
                Text(idx.map { Fmt.jDate(r.x[$0]) } ?? Fmt.dash).font(.fa(.subheadline, weight: .medium)).foregroundStyle(.secondary)
                    .contentTransition(.numericText())
            }
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(Fmt.money(shown, unit: r.unit))
                    .font(.num(40, weight: .black, relativeTo: .largeTitle))
                    .monospacedDigit()
                    .contentTransition(.numericText())
                    .lineLimit(1).minimumScaleFactor(0.5)
                Text(Fmt.moneyUnit(r.unit)).font(.fa(.footnote)).foregroundStyle(.secondary)
            }
            ChangeChip(value: change)
            ScrubChart(x: r.x,
                       series: [ChartSeries(id: code, name: s?.nameFa ?? code, values: plot)],
                       format: { r.unit == "usd" ? Fmt.usd($0) : Fmt.num($0, digits: 1) },
                       height: 260,
                       onSelect: { v in selected = v })
        }
        .card()
        .animation(DS.Motion.reduce ? nil : DS.Motion.snappy, value: selected)
        AdaptiveGrid {
            KPITile(title: "بیشترین", value: Fmt.money(vals.max(), unit: r.unit), unit: Fmt.moneyUnit(r.unit), symbol: "arrow.up.to.line", tint: DS.Palette.up)
            KPITile(title: "کمترین", value: Fmt.money(vals.min(), unit: r.unit), unit: Fmt.moneyUnit(r.unit), symbol: "arrow.down.to.line", tint: DS.Palette.down)
            KPITile(title: "تغییر در بازه", value: Fmt.pct(rangeChange(vals), signed: true), foot: Fmt.faDigits(vals.count) + " ماه", symbol: "arrow.left.arrow.right")
            KPITile(title: "میانگین", value: Fmt.money(vals.isEmpty ? nil : vals.reduce(0, +) / Double(vals.count), unit: r.unit), unit: Fmt.moneyUnit(r.unit), symbol: "equal.circle")
        }
        SectionTitle(title: "ماه به ماه")
        MonthTable(x: r.x, values: data, unit: r.unit)
    }

    private func rangeChange(_ v: [Double]) -> Double? {
        guard let f = v.first, let l = v.last, f != 0, v.count > 1 else { return nil }
        return (l / f - 1) * 100
    }
}

/// Reverse-chronological month list with month-on-month change.
struct MonthTable: View {
    let x: [String]
    let values: [Double?]
    let unit: String
    var limit = 24

    var body: some View {
        let rows = Array(x.indices.reversed().filter { $0 < values.count && values[$0] != nil }.prefix(limit))
        VStack(spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.element) { k, i in
                let prev: Double? = values[..<i].last { $0 != nil } ?? nil
                let v = values[i]
                HStack {
                    Text(Fmt.jDate(x[i])).font(.fa(.subheadline))
                    Spacer()
                    Text(Fmt.money(v, unit: unit)).font(.fa(.subheadline, weight: .semibold)).monospacedDigit()
                    ChangeChip(value: (v != nil && prev != nil && prev! != 0) ? (v! / prev! - 1) * 100 : nil, compact: true)
                        .frame(minWidth: 62, alignment: .trailing)
                }
                .padding(.vertical, 10)
                .accessibilityElement(children: .combine)
                if k < rows.count - 1 { Divider() }
            }
        }
        .card(padding: DS.Space.l)
    }
}
