import SwiftUI
import UIKit

struct CodalView: View {
    @AppStorage("codal.tab") private var tab = "billet"
    @State private var filters = false

    private static let items = [
        SegmentItem(value: "billet", title: "شمش فخوز"),
        SegmentItem(value: "company", title: "شرکت‌ها"),
        SegmentItem(value: "letters", title: "گزارش‌ها"),
    ]

    var body: some View {
        PagedSections(items: Self.items, selection: $tab) { t in
            switch t {
            case "company": CodalCompanyPage()
            case "letters": CodalLettersPage()
            default: CodalBilletPage(filters: $filters)
            }
        }
        .navigationTitle("کدال")
        .navigationBarTitleDisplayMode(.inline)
        .filters(tab == "billet" ? [.unit, .range] : [], presented: $filters)
    }
}

func codalURL(_ s: String?) -> URL? {
    guard let s, !s.isEmpty else { return nil }
    if s.hasPrefix("http://") || s.hasPrefix("https://") { return URL(string: s) }
    return URL(string: "https://www.codal.ir" + (s.hasPrefix("/") ? s : "/" + s))
}

// MARK: Billet

private struct CodalBilletPage: View {
    @Environment(AppSession.self) private var session
    @Binding var filters: Bool
    @State private var search = ""

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["cb", from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        let usd = p.unit == "usd"
        DataScreen(id: id,
                   emptyTitle: "برای این بازه گزارش ماهانه خوانده‌شده‌ای از فولاد خوزستان نیست",
                   emptySymbol: "doc.text.magnifyingglass",
                   isEmpty: { r in r.rows.isEmpty },
                   header: AnyView(VStack(alignment: .leading, spacing: DS.Space.s) {
                       RangePicker()
                       FilterSummary(show: [.unit], presented: $filters)
                   }),
                   load: { try await session.source.codalBillet(from: from, to: to) }) { r in
            BilletContent(r: r, usd: usd, search: $search)
        }
    }
}

private struct BilletContent: View {
    let r: CodalBilletResponse
    let usd: Bool
    @Binding var search: String

    var body: some View {
        let unit = usd ? "usd" : "rial"
        let x = r.rows.map(\.ym)
        let blend = r.rows.map { usd ? $0.blendRateUsd : $0.blendRate }
        let li = lastIndex(blend)
        VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("نرخ شمش فولاد خوزستان").font(.fa(.subheadline, weight: .semibold)).foregroundStyle(.secondary)
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(Fmt.money(li.flatMap { blend[$0] }, unit: unit)).font(.num(36, weight: .black, relativeTo: .largeTitle)).monospacedDigit()
                Text(Fmt.moneyUnit(unit)).font(.fa(.footnote)).foregroundStyle(.secondary)
            }
            HStack(spacing: DS.Space.s) {
                ChangeChip(value: lastChange(blend))
                Text("میانگین وزنی · " + (li.map { Fmt.jDate(x[$0]) } ?? "")).font(.fa(.caption)).foregroundStyle(.secondary)
            }
            ScrubChart(x: x, series: [
                ChartSeries(id: "domestic", name: "داخلی", values: r.rows.map { Fmt.toPlot(usd ? $0.domesticRateUsd : $0.domesticRate, unit: unit) }),
                ChartSeries(id: "export", name: "صادراتی", values: r.rows.map { Fmt.toPlot(usd ? $0.exportRateUsd : $0.exportRate, unit: unit) }),
                ChartSeries(id: "blend", name: "میانگین وزنی", values: r.rows.map { Fmt.toPlot(usd ? $0.blendRateUsd : $0.blendRate, unit: unit) }),
            ], format: { usd ? Fmt.usd($0) : Fmt.num($0, digits: 1) }, height: 240)
        }
        .card()
        SectionTitle(title: "گزارش‌های ماهانه", subtitle: Fmt.moneyUnit(unit))
        SearchFieldRow(prompt: "جستجوی ماه", text: $search)
        let rows = r.rows.reversed().filter { search.isEmpty || $0.ym.contains(normalize(search)) || Fmt.jDate($0.ym).contains(search) }
        ForEach(rows) { row in BilletRowCard(row: row, usd: usd) }
    }
}

private struct BilletRowCard: View {
    let row: CodalBilletRow
    let usd: Bool
    @Environment(\.openURL) private var openURL

    var body: some View {
        let unit = usd ? "usd" : "rial"
        VStack(alignment: .leading, spacing: DS.Space.s) {
            HStack {
                Text(Fmt.jDate(row.ym)).font(.fa(.headline, weight: .bold))
                if row.isAmendment { Tag(text: "اصلاحیه") }
                Spacer()
                if let url = codalURL(row.url) {
                    Button { openURL(url) } label: {
                        Image(systemName: "arrow.up.forward").font(.system(size: 13, weight: .bold))
                            .frame(width: 32, height: 32)
                    }
                    .buttonStyle(.plain)
                    .glassCircle()
                    .accessibilityLabel("گزارش در کدال")
                }
            }
            ValueRow(title: "داخلی", value: Fmt.money(usd ? row.domesticRateUsd : row.domesticRate, unit: unit), unit: Fmt.tons(row.domesticQty) + " تن")
            ValueRow(title: "صادراتی", value: Fmt.money(usd ? row.exportRateUsd : row.exportRate, unit: unit), unit: Fmt.tons(row.exportQty) + " تن")
            ValueRow(title: "میانگین وزنی", value: Fmt.money(usd ? row.blendRateUsd : row.blendRate, unit: unit))
            ValueRow(title: "تولید", value: Fmt.tons(row.prodQty), unit: "تن")
            if !usd { ValueRow(title: "دلار آزاد", value: Fmt.rial(row.usdFree), unit: "ریال") }
        }
        .font(.fa(.subheadline))
        .card(padding: DS.Space.l, radius: DS.Radius.tile)
        .contextMenu {
            if let url = codalURL(row.url) {
                Button { openURL(url) } label: { Label("باز کردن در کدال", systemImage: "safari") }
            }
            if let t = row.tracingNo {
                Button { UIPasteboard.general.string = String(t) } label: { Label("کپی شماره پیگیری", systemImage: "doc.on.doc") }
            }
        }
    }
}

// MARK: Company

private struct CodalCompanyPage: View {
    @Environment(AppSession.self) private var session
    @AppStorage("codal.ticker") private var ticker = ""
    @State private var month: String?

    var body: some View {
        let companies = session.meta?.companies ?? []
        let t = ticker.isEmpty ? (companies.first?.ticker ?? "فخوز") : ticker
        let id = ["cc", t, String(session.isDemo)].joined(separator: "|")
        DataScreen(id: id,
                   emptyTitle: "برای این شرکت گزارش خوانده‌شده‌ای نیست",
                   emptyHint: "فهرست گزارش‌ها و وضعیت خواندن آن‌ها را در بخش «گزارش‌ها» ببینید.",
                   emptySymbol: "building.2",
                   isEmpty: { r in r.x.isEmpty },
                   header: AnyView(HStack {
                       MenuPill(title: "شرکت", items: companies.map { SegmentItem(value: $0.ticker, title: $0.nameFa) },
                                selection: Binding(get: { t }, set: { ticker = $0; month = nil }))
                       Spacer()
                   }),
                   load: { try await session.source.codalCompany(ticker: t) }) { r in
            CompanyContent(r: r, month: $month)
        }
    }
}

private struct CompanyContent: View {
    let r: CodalCompanyResponse
    @Binding var month: String?

    private func at(_ a: [Double?], _ i: Int) -> Double? { i < a.count ? a[i] : nil }

    var body: some View {
        let ym = month.flatMap { r.x.contains($0) ? $0 : nil } ?? r.x.last ?? ""
        let i = r.x.firstIndex(of: ym)
        VStack(alignment: .leading, spacing: DS.Space.m) {
            VStack(alignment: .leading, spacing: 2) {
                Text("نرخ فروش محصولات").font(.fa(.headline, weight: .bold))
                Text("میلیون ریال/تن").font(.fa(.caption)).foregroundStyle(.secondary)
            }
            ScrubChart(x: r.x,
                       series: r.products.filter { $0.rate.contains { $0 != nil } }.map {
                           ChartSeries(id: $0.id, name: $0.rawName + " · " + Fmt.label(Fmt.marketLabel, $0.market),
                                       values: $0.rate.map { Fmt.toPlot($0, unit: "rial") })
                       },
                       format: { Fmt.num($0, digits: 1) }, height: 230)
        }
        .card()
        SectionTitle(title: "جزئیات ماه")
        ChipPicker(items: r.x.reversed().map { SegmentItem(value: $0, title: Fmt.jDate($0)) },
                   selection: Binding(get: { ym }, set: { month = $0 }))
        if let i {
            ForEach(r.products) { p in
                DetailCard(title: p.rawName, tag: Fmt.label(Fmt.marketLabel, p.market), symbol: "shippingbox.fill", rows: [
                    ("نرخ", Fmt.millionRial(at(p.rate, i)), "میلیون ریال/تن"),
                    ("فروش", Fmt.tons(at(p.salesQty, i)), "تن"),
                    ("تولید", Fmt.tons(at(p.prodQty, i)), "تن"),
                    ("مبلغ", Fmt.millionRial(at(p.amount, i)), "میلیون ریال"),
                ])
            }
            if !r.energy.isEmpty {
                SectionTitle(title: "انرژی")
                ForEach(r.energy) { e in
                    DetailCard(title: Fmt.label(Fmt.carrierLabel, e.carrier), tag: nil, symbol: e.carrier == "gas" ? "flame.fill" : (e.carrier == "elec" ? "bolt.fill" : "drop.fill"), rows: [
                        ("مقدار", Fmt.num(at(e.qty, i)), Fmt.codalCarrierUnit[e.carrier] ?? ""),
                        ("نرخ", Fmt.rial(at(e.rate, i)), "ریال"),
                        ("مبلغ", Fmt.millionRial(at(e.amount, i)), "میلیون ریال"),
                    ])
                }
            }
            if !r.inputs.isEmpty {
                SectionTitle(title: "خرید مواد اولیه")
                ForEach(r.inputs) { inp in
                    DetailCard(title: inp.rawName, tag: nil, symbol: "cart.fill", rows: [
                        ("مقدار", Fmt.tons(at(inp.qty, i)), "تن"),
                        ("نرخ", Fmt.millionRial(at(inp.rate, i)), "میلیون ریال/تن"),
                        ("مبلغ", Fmt.millionRial(at(inp.amount, i)), "میلیون ریال"),
                    ])
                }
            }
        }
    }
}

private struct DetailCard: View {
    let title: String
    let tag: String?
    let symbol: String
    let rows: [(String, String, String)]

    var body: some View {
        VStack(alignment: .leading, spacing: DS.Space.s) {
            HStack(spacing: DS.Space.s) {
                SymbolBadge(symbol: symbol, color: DS.Palette.series(3), size: 28)
                Text(title).font(.fa(.subheadline, weight: .bold)).lineLimit(2)
                if let tag { Tag(text: tag, color: DS.Palette.accent) }
                Spacer(minLength: 0)
            }
            ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                ValueRow(title: row.0, value: row.1, unit: row.2.isEmpty ? nil : row.2)
                    .font(.fa(.subheadline))
            }
        }
        .card(padding: DS.Space.l, radius: DS.Radius.tile)
    }
}

// MARK: Letters

private struct CodalLettersPage: View {
    @Environment(AppSession.self) private var session
    @State private var ticker = ""
    @State private var status = ""
    @State private var search = ""

    var body: some View {
        let companies = session.meta?.companies ?? []
        let id = ["cl", ticker, status, String(session.isDemo)].joined(separator: "|")
        let companyItems = [SegmentItem(value: "", title: "همه")] + companies.map { SegmentItem(value: $0.ticker, title: $0.nameFa) }
        let statusItems = [SegmentItem(value: "", title: "همه")]
            + ["pending", "parsed", "needs_review", "failed", "deferred"].map { SegmentItem(value: $0, title: Fmt.parseStatusLabel[$0] ?? $0) }
        Loader(id: id,
               emptyTitle: "گزارشی با این شرایط نیست",
               emptyHint: "فیلترها را تغییر دهید یا جمع‌آور کدال را اجرا کنید.",
               isEmpty: { r in r.isEmpty },
               header: AnyView(Section {
                   VStack(alignment: .leading, spacing: DS.Space.m) {
                       HStack(spacing: DS.Space.s) {
                           MenuPill(title: "شرکت", items: companyItems, selection: $ticker)
                           MenuPill(title: "وضعیت", items: statusItems, selection: $status)
                       }
                       SearchFieldRow(prompt: "جستجوی عنوان یا شماره پیگیری", text: $search)
                   }
                   .listRowBackground(Color.clear)
                   .listRowInsets(EdgeInsets(top: 4, leading: 0, bottom: 4, trailing: 0))
               }),
               load: { try await session.source.codalLetters(ticker: ticker.isEmpty ? nil : ticker, status: status.isEmpty ? nil : status) }) { r in
            let q = normalize(search)
            let rows = r.filter { q.isEmpty || $0.title.contains(search) || String($0.tracingNo).contains(q) || $0.ticker.contains(search) }
            Section {
                ForEach(rows) { l in LetterRow(l: l) }
            } footer: {
                Text(Fmt.faDigits(rows.count) + " گزارش · برای باز کردن یا کپی، ردیف را بکشید یا نگه دارید")
            }
        }
    }
}

private struct LetterRow: View {
    let l: CodalLetter
    @Environment(\.openURL) private var openURL

    var body: some View {
        let published = Fmt.dateTimeParts(l.publishDt)
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(l.ticker).font(.fa(.subheadline, weight: .bold))
                if l.isAmendment { Tag(text: "اصلاحیه") }
                Spacer()
                StatusDot(status: l.parseStatus)
                Text(Fmt.label(Fmt.parseStatusLabel, l.parseStatus)).font(.fa(.caption)).foregroundStyle(.secondary)
            }
            Text(Fmt.faDigits(l.title)).font(.fa(.footnote)).lineLimit(3)
            // Separate Text views keep date and time in reading order under RTL.
            HStack(spacing: 4) {
                Image(systemName: "calendar").imageScale(.small)
                Text("دوره")
                Text(Fmt.jDate(l.periodEnd)).fontWeight(.semibold)
                Text("·")
                Text("انتشار")
                Text(published.date).fontWeight(.semibold)
                if let t = published.time { Text(t) }
            }
            .font(.fa(.caption2))
            .foregroundStyle(.secondary)
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
            if let url = codalURL(l.url) {
                Button { openURL(url) } label: { Label("کدال", systemImage: "safari") }
                    .tint(DS.Palette.accent)
            }
        }
        .swipeActions(edge: .leading) {
            Button { UIPasteboard.general.string = String(l.tracingNo) } label: { Label("کپی", systemImage: "doc.on.doc") }
                .tint(.gray)
        }
        .contextMenu {
            if let url = codalURL(l.url) {
                Button { openURL(url) } label: { Label("باز کردن در کدال", systemImage: "safari") }
            }
            Button { UIPasteboard.general.string = String(l.tracingNo) } label: {
                Label("کپی شماره پیگیری " + Fmt.faDigits(l.tracingNo), systemImage: "doc.on.doc")
            }
            Button { UIPasteboard.general.string = l.title } label: { Label("کپی عنوان", systemImage: "text.quote") }
        }
    }
}
