import SwiftUI

/// قیمت‌ها: product trends by source, unit and grain, chart + month table.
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
                ContentUnavailableView {
                    Label("محصولی انتخاب نشده است", systemImage: "cart")
                } description: {
                    Text("یک یا چند محصول انتخاب کنید.")
                } actions: {
                    Button("انتخاب محصول") { picking = true }.buttonStyle(.borderedProminent)
                }
            } else {
                Loader(id: id,
                       emptyTitle: "برای محصولات انتخاب‌شده در «" + sourceName + "» داده‌ای در این بازه نیست",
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
                Button { picking = true } label: { Label("محصولات", systemImage: "checklist") }
            }
        }
        .sheet(isPresented: $picking) {
            ProductPicker(selected: Binding(
                get: { Set(selected) },
                set: { set in
                    let order = session.meta?.products.map(\.code) ?? Array(set)
                    productsCSV = order.filter { set.contains($0) }.joined(separator: ",")
                }))
        }
    }

    private func header(_ products: [String]) -> some View {
        Group {
            PageHeader(show: show, filtersPresented: $filters)
            Section {
                Picker("بازه زمانی", selection: $grain) {
                    Text("ماهانه").tag("month")
                    Text("روزانه").tag("day")
                }
                .pickerStyle(.segmented)
                Button { picking = true } label: {
                    HStack {
                        Text("محصولات").foregroundStyle(.secondary)
                        Spacer()
                        Text(products.map { session.meta?.productName($0) ?? $0 }.joined(separator: "، "))
                            .lineLimit(2).multilineTextAlignment(.trailing)
                    }
                }
                .tint(.primary)
            }
        }
    }
}

/// Chart + searchable month table for a PriceSeriesResponse (also used by ProductPriceView).
struct PricesContent: View {
    let r: PriceSeriesResponse
    @State private var log: Bool?
    @State private var search = ""

    private var autoLog: Bool { r.unit == "rial" && r.grain == "month" && r.x.count > 60 }

    var body: some View {
        let useLog = log ?? autoLog
        Section {
            LineSeriesChart(x: r.x,
                            series: r.series.map { s in ChartSeries(id: s.key, name: s.nameFa, values: s.data.map { Fmt.toPlot($0, unit: r.unit) }) },
                            format: { r.unit == "usd" ? Fmt.usd($0) : Fmt.num($0, digits: 1) },
                            log: useLog)
            Toggle("محور لگاریتمی", isOn: Binding(get: { useLog }, set: { log = $0 }))
        } header: {
            Text("روند قیمت")
        } footer: {
            Text(Fmt.moneyUnit(r.unit) + (useLog ? " · مقیاس لگاریتمی (قیمت‌های اسمی ریالی بیش از ۱۰۰ برابر شده‌اند)" : ""))
        }

        Section {
            SearchFieldRow(prompt: "جستجوی ماه (مثلاً ۱۴۰۴ یا آبان)", text: $search)
            ForEach(rows, id: \.self) { i in
                VStack(alignment: .leading, spacing: 4) {
                    Text(Fmt.jDate(r.x[i])).font(.fa(.subheadline, weight: .bold))
                    ForEach(r.series) { s in
                        HStack {
                            Text(s.nameFa).foregroundStyle(.secondary)
                            Spacer()
                            Text(Fmt.money(i < s.data.count ? s.data[i] : nil, unit: r.unit)).monospacedDigit()
                            if let vol = s.volume, i < vol.count, let v = vol[i] {
                                Text("(" + Fmt.tons(v) + " تن)").font(.fa(.caption2)).foregroundStyle(.tertiary)
                            }
                        }
                        .font(.fa(.caption))
                    }
                }
                .accessibilityElement(children: .combine)
            }
        } header: {
            Text("جدول")
        } footer: {
            Text(Fmt.moneyUnit(r.unit) + " · " + Fmt.faDigits(rows.count) + " ردیف")
        }
    }

    /// Newest first, filtered by the search text (Jalali name or digits).
    private var rows: [Int] {
        let q = normalize(search)
        return r.x.indices.reversed().filter { i in
            q.isEmpty || r.x[i].contains(q) || Fmt.jDate(r.x[i]).contains(search.trimmingCharacters(in: .whitespaces))
        }
    }
}

/// Persian/Arabic digits -> ASCII, trimmed (for searching "1404/08" style keys).
func normalize(_ s: String) -> String {
    let fa = Array("۰۱۲۳۴۵۶۷۸۹"), ar = Array("٠١٢٣٤٥٦٧٨٩")
    return String(s.trimmingCharacters(in: .whitespaces).map { ch -> Character in
        if let i = fa.firstIndex(of: ch) { return Character(String(i)) }
        if let i = ar.firstIndex(of: ch) { return Character(String(i)) }
        return ch
    })
}

/// Multi-select product list with search.
struct ProductPicker: View {
    @Environment(AppSession.self) private var session
    @Environment(\.dismiss) private var dismiss
    @Binding var selected: Set<String>
    @State private var search = ""

    var body: some View {
        NavigationStack {
            List {
                ForEach(filtered) { p in
                    Button {
                        if selected.contains(p.code) { selected.remove(p.code) } else { selected.insert(p.code) }
                    } label: {
                        HStack {
                            Text(p.nameFa)
                            Spacer()
                            if selected.contains(p.code) { Image(systemName: "checkmark").foregroundStyle(Color.accentColor) }
                        }
                    }
                    .tint(.primary)
                }
            }
            .searchable(text: $search, prompt: "جستجوی محصول")
            .navigationTitle("محصولات")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("تمام") { dismiss() } }
                ToolbarItem(placement: .cancellationAction) {
                    Button("هیچ‌کدام") { selected = [] }.disabled(selected.isEmpty)
                }
            }
        }
    }

    private var filtered: [Product] {
        let all = (session.meta?.products ?? []).sorted { $0.sortOrder < $1.sortOrder }
        let q = search.trimmingCharacters(in: .whitespaces)
        return q.isEmpty ? all : all.filter { $0.nameFa.contains(q) || $0.code.contains(q.lowercased()) }
    }
}

/// دلار: free-market dollar vs NIMA and their gap.
struct FxView: View {
    @Environment(AppSession.self) private var session
    @AppStorage("fx.grain") private var grain = "month"
    @State private var filters = false
    @State private var search = ""
    private let show: Set<FilterKind> = [.range]

    var body: some View {
        let p = session.params
        let from = p.effectiveFrom(session.meta), to = p.effectiveTo(session.meta)
        let id = ["fx", grain, from ?? "", to ?? "", String(session.isDemo)].joined(separator: "|")
        Loader(id: id,
               emptyTitle: "نرخ دلار هنوز جمع‌آوری نشده است",
               emptyHint: "جمع‌آور fx_tgju را اجرا کنید و وضعیت آن را در «اجرای جمع‌آورها» ببینید.",
               isEmpty: { r in r.x.isEmpty },
               header: AnyView(Group {
                   PageHeader(show: show, filtersPresented: $filters)
                   Section {
                       Picker("بازه زمانی", selection: $grain) {
                           Text("ماهانه").tag("month")
                           Text("روزانه").tag("day")
                       }
                       .pickerStyle(.segmented)
                   }
               }),
               load: { try await session.source.fx(grain: grain, from: from, to: to) }) { r in
            let rates = r.series.filter { $0.key != "gap_pct" }
            let gap = r.series.first { $0.key == "gap_pct" }
            Section("نرخ دلار (ریال)") {
                LineSeriesChart(x: r.x, series: rates.map { ChartSeries(id: $0.key, name: $0.nameFa, values: $0.data) },
                                format: { Fmt.rial($0) })
            }
            if let gap {
                Section(gap.nameFa) {
                    LineSeriesChart(x: r.x, series: [ChartSeries(id: gap.key, name: gap.nameFa, values: gap.data)],
                                    format: { Fmt.pct($0) }, height: 180)
                }
            }
            Section("جدول") {
                SearchFieldRow(prompt: "جستجوی تاریخ", text: $search)
                ForEach(r.x.indices.reversed().filter { i in search.isEmpty || r.x[i].contains(normalize(search)) || Fmt.jDate(r.x[i]).contains(search) }, id: \.self) { i in
                    VStack(alignment: .leading, spacing: 3) {
                        Text(Fmt.jDate(r.x[i])).font(.fa(.subheadline, weight: .bold))
                        ForEach(r.series) { s in
                            ValueRow(title: s.nameFa,
                                     value: s.key == "gap_pct" ? Fmt.pct(i < s.data.count ? s.data[i] : nil) : Fmt.rial(i < s.data.count ? s.data[i] : nil))
                                .font(.fa(.caption))
                        }
                    }
                }
            }
        }
        .navigationTitle("دلار")
        .filters(show, presented: $filters)
    }
}
