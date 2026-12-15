import SwiftUI

/// کدال: billet rate of Foolad Khuzestan, company monthly reports, and the report list.
struct CodalView: View {
    @AppStorage("codal.tab") private var tab = "billet"
    var body: some View {
        Group {
            switch tab {
            case "company": CodalCompanyPage(tab: $tab)
            case "letters": CodalLettersPage(tab: $tab)
            default: CodalBilletPage(tab: $tab)
            }
        }
        .navigationTitle("کدال")
    }
}

private struct CodalTabPicker: View {
    @Binding var tab: String
    var body: some View {
        Section {
            Picker("بخش", selection: $tab) {
                Text("شمش فخوز").tag("billet")
                Text("شرکت‌ها").tag("company")
                Text("گزارش‌ها").tag("letters")
            }
            .pickerStyle(.segmented)
        }
    }
}

/// Absolute link to a Codal report (the API sends absolute URLs; relative ones get codal.ir).
func codalURL(_ s: String?) -> URL? {
    guard let s, !s.isEmpty else { return nil }
    if s.hasPrefix("http://") || s.hasPrefix("https://") { return URL(string: s) }
    return URL(string: "https://www.codal.ir" + (s.hasPrefix("/") ? s : "/" + s))
}

private struct CodalBilletPage: View {
    @Environment(AppSession.self) private var session
    @Binding var tab: String
    @State private var filters = false
    @State private var search = ""
    private let show: Set<FilterKind> = [.unit, .range]

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["cb", from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        let usd = p.unit == "usd"
        Loader(id: id,
               emptyTitle: "برای این بازه گزارش ماهانه خوانده‌شده‌ای از فولاد خوزستان نیست",
               isEmpty: { r in r.rows.isEmpty },
               header: AnyView(Group {
                   CodalTabPicker(tab: $tab)
                   PageHeader(show: show, filtersPresented: $filters)
               }),
               load: { try await session.source.codalBillet(from: from, to: to) }) { r in
            let x = r.rows.map(\.ym)
            let unit = usd ? "usd" : "rial"
            Section {
                LineSeriesChart(x: x, series: [
                    ChartSeries(id: "domestic", name: "داخلی", values: r.rows.map { Fmt.toPlot(usd ? $0.domesticRateUsd : $0.domesticRate, unit: unit) }),
                    ChartSeries(id: "export", name: "صادراتی", values: r.rows.map { Fmt.toPlot(usd ? $0.exportRateUsd : $0.exportRate, unit: unit) }),
                    ChartSeries(id: "blend", name: "میانگین وزنی", values: r.rows.map { Fmt.toPlot(usd ? $0.blendRateUsd : $0.blendRate, unit: unit) }),
                ], format: { usd ? Fmt.usd($0) : Fmt.num($0, digits: 1) })
            } header: {
                Text("نرخ شمش فولاد خوزستان (بلوم، بیلت)")
            } footer: {
                Text(Fmt.moneyUnit(unit))
            }
            Section("جدول ماهانه") {
                SearchFieldRow(prompt: "جستجوی ماه", text: $search)
                ForEach(r.rows.reversed().filter { search.isEmpty || $0.ym.contains(normalize(search)) || Fmt.jDate($0.ym).contains(search) }) { row in
                    BilletRow(row: row, usd: usd)
                }
            }
        }
        .filters(show, presented: $filters)
    }
}

private struct BilletRow: View {
    let row: CodalBilletRow
    let usd: Bool
    var body: some View {
        let unit = usd ? "usd" : "rial"
        VStack(alignment: .leading, spacing: 3) {
            HStack {
                Text(Fmt.jDate(row.ym)).font(.fa(.subheadline, weight: .bold))
                if row.isAmendment {
                    Text("اصلاحیه").font(.fa(.caption2)).padding(.horizontal, 5)
                        .background(Color.orange.opacity(0.2), in: Capsule())
                }
                Spacer()
                if let url = codalURL(row.url) {
                    Link(destination: url) { Image(systemName: "arrow.up.forward.square") }
                        .accessibilityLabel("گزارش در کدال")
                }
            }
            ValueRow(title: "داخلی", value: Fmt.money(usd ? row.domesticRateUsd : row.domesticRate, unit: unit), unit: Fmt.tons(row.domesticQty) + " تن")
            ValueRow(title: "صادراتی", value: Fmt.money(usd ? row.exportRateUsd : row.exportRate, unit: unit), unit: Fmt.tons(row.exportQty) + " تن")
            ValueRow(title: "میانگین وزنی", value: Fmt.money(usd ? row.blendRateUsd : row.blendRate, unit: unit))
            ValueRow(title: "تولید", value: Fmt.tons(row.prodQty), unit: "تن")
            if !usd { ValueRow(title: "دلار آزاد", value: Fmt.rial(row.usdFree), unit: "ریال") }
        }
        .font(.fa(.caption))
    }
}

private struct CodalCompanyPage: View {
    @Environment(AppSession.self) private var session
    @Binding var tab: String
    @AppStorage("codal.ticker") private var ticker = ""
    @State private var month: String?

    var body: some View {
        let companies = session.meta?.companies ?? []
        let t = ticker.isEmpty ? (companies.first?.ticker ?? "فخوز") : ticker
        let id = ["cc", t, String(session.isDemo)].joined(separator: "|")
        Loader(id: id,
               emptyTitle: "برای این شرکت گزارش خوانده‌شده‌ای نیست",
               emptyHint: "فهرست گزارش‌ها و وضعیت خواندن آن‌ها را در بخش «گزارش‌ها» ببینید.",
               isEmpty: { r in r.x.isEmpty },
               header: AnyView(Group {
                   CodalTabPicker(tab: $tab)
                   Section {
                       Picker("شرکت", selection: Binding(get: { t }, set: { ticker = $0; month = nil })) {
                           ForEach(companies) { c in Text(c.nameFa + " (" + c.ticker + ")").tag(c.ticker) }
                       }
                   }
               }),
               load: { try await session.source.codalCompany(ticker: t) }) { r in
            CompanyContent(r: r, month: $month)
        }
    }
}

private struct CompanyContent: View {
    let r: CodalCompanyResponse
    @Binding var month: String?

    var body: some View {
        let ym = month.flatMap { r.x.contains($0) ? $0 : nil } ?? r.x.last ?? ""
        let i = r.x.firstIndex(of: ym)
        Section {
            LineSeriesChart(x: r.x,
                            series: r.products.filter { $0.rate.contains { $0 != nil } }.map {
                                ChartSeries(id: $0.id, name: $0.rawName + " · " + Fmt.label(Fmt.marketLabel, $0.market),
                                            values: $0.rate.map { Fmt.toPlot($0, unit: "rial") })
                            },
                            format: { Fmt.num($0, digits: 1) })
        } header: {
            Text("نرخ فروش محصولات")
        } footer: {
            Text("میلیون ریال/تن")
        }
        Section {
            Picker("ماه", selection: Binding(get: { ym }, set: { month = $0 })) {
                ForEach(r.x.reversed(), id: \.self) { Text(Fmt.jDate($0)).tag($0) }
            }
        }
        if let i {
            Section("تولید و فروش — " + Fmt.jDate(ym)) {
                ForEach(r.products) { p in
                    VStack(alignment: .leading, spacing: 3) {
                        Text(p.rawName + " · " + Fmt.label(Fmt.marketLabel, p.market)).font(.fa(.subheadline, weight: .bold))
                        ValueRow(title: "نرخ", value: Fmt.millionRial(at(p.rate, i)), unit: "میلیون ریال/تن")
                        ValueRow(title: "فروش", value: Fmt.tons(at(p.salesQty, i)), unit: "تن")
                        ValueRow(title: "تولید", value: Fmt.tons(at(p.prodQty, i)), unit: "تن")
                        ValueRow(title: "مبلغ", value: Fmt.millionRial(at(p.amount, i)), unit: "میلیون ریال")
                    }
                    .font(.fa(.caption))
                }
            }
            if !r.energy.isEmpty {
                Section("انرژی — " + Fmt.jDate(ym)) {
                    ForEach(r.energy) { e in
                        VStack(alignment: .leading, spacing: 3) {
                            Text(Fmt.label(Fmt.carrierLabel, e.carrier)).font(.fa(.subheadline, weight: .bold))
                            ValueRow(title: "مقدار", value: Fmt.num(at(e.qty, i)), unit: Fmt.codalCarrierUnit[e.carrier])
                            ValueRow(title: "نرخ", value: Fmt.rial(at(e.rate, i)), unit: "ریال")
                            ValueRow(title: "مبلغ", value: Fmt.millionRial(at(e.amount, i)), unit: "میلیون ریال")
                        }
                        .font(.fa(.caption))
                    }
                }
            }
            if !r.inputs.isEmpty {
                Section("خرید مواد اولیه — " + Fmt.jDate(ym)) {
                    ForEach(r.inputs) { inp in
                        VStack(alignment: .leading, spacing: 3) {
                            Text(inp.rawName).font(.fa(.subheadline, weight: .bold))
                            ValueRow(title: "مقدار", value: Fmt.tons(at(inp.qty, i)), unit: "تن")
                            ValueRow(title: "نرخ", value: Fmt.millionRial(at(inp.rate, i)), unit: "میلیون ریال/تن")
                            ValueRow(title: "مبلغ", value: Fmt.millionRial(at(inp.amount, i)), unit: "میلیون ریال")
                        }
                        .font(.fa(.caption))
                    }
                }
            }
        }
    }

    private func at(_ a: [Double?], _ i: Int) -> Double? { i < a.count ? a[i] : nil }
}

private struct CodalLettersPage: View {
    @Environment(AppSession.self) private var session
    @Binding var tab: String
    @State private var ticker = ""
    @State private var status = ""
    @State private var search = ""

    var body: some View {
        let companies = session.meta?.companies ?? []
        let id = ["cl", ticker, status, String(session.isDemo)].joined(separator: "|")
        Loader(id: id,
               emptyTitle: "گزارشی با این شرایط نیست",
               emptyHint: "فیلترها را تغییر دهید یا جمع‌آور کدال را اجرا کنید.",
               isEmpty: { r in r.isEmpty },
               header: AnyView(Group {
                   CodalTabPicker(tab: $tab)
                   Section {
                       Picker("شرکت", selection: $ticker) {
                           Text("همه").tag("")
                           ForEach(companies) { c in Text(c.nameFa).tag(c.ticker) }
                       }
                       Picker("وضعیت خواندن", selection: $status) {
                           Text("همه").tag("")
                           ForEach(["pending", "parsed", "needs_review", "failed", "deferred"], id: \.self) {
                               Text(Fmt.parseStatusLabel[$0] ?? $0).tag($0)
                           }
                       }
                       SearchFieldRow(prompt: "جستجوی عنوان یا شماره پیگیری", text: $search)
                   }
               }),
               load: { try await session.source.codalLetters(ticker: ticker.isEmpty ? nil : ticker, status: status.isEmpty ? nil : status) }) { r in
            let q = normalize(search)
            let rows = r.filter { q.isEmpty || $0.title.contains(search) || String($0.tracingNo).contains(q) || $0.ticker.contains(search) }
            Section {
                ForEach(rows) { l in LetterRow(l: l) }
            } footer: {
                Text(Fmt.faDigits(rows.count) + " گزارش")
            }
        }
    }
}

private struct LetterRow: View {
    let l: CodalLetter
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                Text(l.ticker).font(.fa(.subheadline, weight: .bold))
                if l.isAmendment {
                    Text("اصلاحیه").font(.fa(.caption2)).padding(.horizontal, 5)
                        .background(Color.orange.opacity(0.2), in: Capsule())
                }
                Spacer()
                StatusDot(status: l.parseStatus)
                Text(Fmt.label(Fmt.parseStatusLabel, l.parseStatus)).font(.fa(.caption)).foregroundStyle(.secondary)
            }
            Text(l.title).font(.fa(.footnote))
            HStack {
                Text("دوره: " + Fmt.jDate(l.periodEnd))
                Text("انتشار: " + Fmt.jDate(l.publishDt))
                Spacer()
                if let url = codalURL(l.url) {
                    Link(destination: url) { Label("کدال", systemImage: "arrow.up.forward.square") }
                }
            }
            .font(.fa(.caption2)).foregroundStyle(.secondary)
        }
    }
}
