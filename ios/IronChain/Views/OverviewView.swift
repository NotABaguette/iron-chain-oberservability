import SwiftUI

/// نمای زنجیره: last complete month per product, the reference billet, the dollar and margins per link.
struct OverviewView: View {
    @Environment(AppSession.self) private var session
    @State private var filters = false
    private let show: Set<FilterKind> = [.unit, .source, .ref, .method]

    var body: some View {
        let p = session.params
        let id = ["ov", p.source, p.ref, p.method, p.unit, String(session.isDemo)].joined(separator: "|")
        Loader(id: id,
               emptyTitle: "برای این منبع در ۱۲ ماه اخیر قیمتی ثبت نشده است",
               emptyHint: "منبع دیگری انتخاب کنید یا وضعیت جمع‌آورها را بررسی کنید.",
               isEmpty: { ov in ov.nodes.allSatisfy { $0.price == nil } },
               header: AnyView(PageHeader(show: show, filtersPresented: $filters)),
               load: { try await session.source.overview(source: p.source, ref: p.ref, method: p.method, unit: p.unit) }) { ov in
            OverviewContent(ov: ov)
        }
        .navigationTitle("نمای زنجیره")
        .filters(show, presented: $filters)
    }
}

private struct OverviewContent: View {
    let ov: Overview

    var body: some View {
        Section {
            LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)], spacing: 10) {
                KPITile(title: ov.ref.nameFa, value: Fmt.money(ov.ref.value, unit: ov.unit), unit: Fmt.moneyUnit(ov.unit), foot: Fmt.jDate(ov.ref.ym))
                KPITile(title: "دلار آزاد", value: Fmt.rial(ov.fx.free), unit: "ریال", foot: Fmt.jDate(ov.fx.date))
                KPITile(title: "دلار نیما", value: Fmt.rial(ov.fx.nima), unit: "ریال", foot: Fmt.jDate(ov.fx.date))
                KPITile(title: "آخرین ماه کامل", value: Fmt.jDate(ov.ym), foot: Fmt.label(Fmt.unitLabel, ov.unit))
            }
            .listRowInsets(EdgeInsets(top: 8, leading: 8, bottom: 8, trailing: 8))
            .listRowBackground(Color.clear)
        }

        let outside = ov.nodes.filter(\.outsideOfficial)
        if !outside.isEmpty {
            Section {
                ForEach(outside) { n in
                    HStack {
                        Text(n.nameFa)
                        Spacer()
                        Text(Fmt.pctFrac(n.ratioToRef)).monospacedDigit()
                        if let o = n.official {
                            Text("(" + Fmt.pct(o.minPct) + " تا " + Fmt.pct(o.maxPct) + ")").foregroundStyle(.secondary)
                        }
                    }
                    .font(.fa(.subheadline))
                }
            } header: {
                Label("بیرون از نسبت رسمی قیمت‌گذاری", systemImage: "exclamationmark.triangle.fill")
                    .foregroundStyle(.orange)
            }
        }

        Section {
            ForEach(ov.nodes) { n in
                NavigationLink {
                    ProductPriceView(code: n.product, name: n.nameFa)
                } label: {
                    NodeRow(n: n, unit: ov.unit, refName: ov.ref.nameFa)
                }
            }
        } header: {
            Text("زنجیره")
        } footer: {
            Text("روی هر محصول بزنید تا روند قیمت آن باز شود.")
        }

        Section("حلقه‌های زنجیره") {
            ForEach(ov.links) { l in LinkRow(l: l, unit: ov.unit) }
        }
    }
}

private struct NodeRow: View {
    let n: OverviewNode
    let unit: String
    let refName: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                Text(n.nameFa).font(.fa(.headline, weight: .bold))
                if n.outsideOfficial {
                    Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                        .accessibilityLabel("بیرون از نسبت رسمی")
                }
                Spacer()
                Text(Fmt.money(n.price, unit: unit)).font(.fa(.headline, weight: .bold)).monospacedDigit()
            }
            HStack(spacing: 10) {
                Text(Fmt.pct(n.changePct, signed: true))
                    .foregroundStyle(Theme.changeColor(n.changePct))
                Text("نسبت به شمش: " + Fmt.pctFrac(n.ratioToRef))
                Spacer()
                Text(Fmt.moneyUnit(unit)).foregroundStyle(.secondary)
            }
            .font(.fa(.caption))
            .monospacedDigit()
            HStack(spacing: 10) {
                if let ym = n.priceYm { Text(Fmt.jDate(ym)) }
                if let o = n.official {
                    Text("نسبت رسمی: " + Fmt.pct(o.minPct) + "–" + Fmt.pct(o.maxPct))
                }
                if n.lastWeekPrice != nil {
                    Text("هفته اخیر: " + Fmt.money(n.lastWeekPrice, unit: unit))
                }
            }
            .font(.fa(.caption2))
            .foregroundStyle(.secondary)
        }
        .padding(.vertical, 2)
        .accessibilityElement(children: .combine)
    }
}

private struct LinkRow: View {
    let l: OverviewLink
    let unit: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(l.nameFa).font(.fa(.subheadline, weight: .bold))
                Spacer()
                Text(Fmt.pct(l.marginPct)).monospacedDigit()
                    .foregroundStyle(Theme.changeColor(l.marginPct))
            }
            HStack(spacing: 12) {
                Text("اختلاف: " + Fmt.money(l.spread, unit: unit))
                Text("انرژی: " + Fmt.money(l.energyCost, unit: unit))
                Text("حاشیه: " + Fmt.money(l.margin, unit: unit))
            }
            .font(.fa(.caption)).monospacedDigit()
            .foregroundStyle(.secondary)
            if let ym = l.ym { Text(Fmt.jDate(ym) + " · " + Fmt.moneyUnit(unit)).font(.fa(.caption2)).foregroundStyle(.tertiary) }
        }
        .accessibilityElement(children: .combine)
    }
}

/// One product's price trend (opened from the overview).
struct ProductPriceView: View {
    @Environment(AppSession.self) private var session
    let code: String
    let name: String
    @State private var filters = false
    private let show: Set<FilterKind> = [.unit, .source, .range]

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["pp", code, p.source, p.unit, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        Loader(id: id,
               emptyTitle: "برای «" + name + "» در این منبع و بازه قیمتی نیست",
               isEmpty: { r in r.series.allSatisfy { $0.data.allSatisfy { $0 == nil } } },
               header: AnyView(PageHeader(show: show, filtersPresented: $filters)),
               load: { try await session.source.prices(products: [code], source: p.source, unit: p.unit, grain: "month", from: from, to: to) }) { r in
            PricesContent(r: r)
        }
        .navigationTitle(name)
        .navigationBarTitleDisplayMode(.inline)
        .filters(show, presented: $filters)
    }
}
