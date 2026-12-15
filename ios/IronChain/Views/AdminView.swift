import SwiftUI

/// مدیریت داده (editor role): read-only views of the web admin tables. Editing stays in the
/// web app; every list here uses the same GET endpoints as frontend/src/pages/admin.
struct AdminView: View {
    var body: some View {
        List {
            Section {
                NavigationLink { UnmappedPage() } label: { Label("صف نگاشت نام‌ها", systemImage: "questionmark.folder") }
                NavigationLink { RulesPage() } label: { Label("قواعد نگاشت", systemImage: "arrow.triangle.branch") }
                NavigationLink { NationalStatsPage() } label: { Label("آمار ملی", systemImage: "building.columns") }
                NavigationLink { AdminLinksPage() } label: { Label("حلقه‌های زنجیره", systemImage: "link") }
                NavigationLink { TariffsPage() } label: { Label("تعرفه انرژی", systemImage: "bolt") }
                NavigationLink { OfficialRatiosPage() } label: { Label("نسبت‌های رسمی", systemImage: "percent") }
                NavigationLink { ManualPricesPage() } label: { Label("قیمت‌های دستی", systemImage: "square.and.pencil") }
                NavigationLink { CollectorRunsPage() } label: { Label("اجرای جمع‌آورها", systemImage: "arrow.clockwise.circle") }
                NavigationLink { UsersPage() } label: { Label("کاربران", systemImage: "person.2") }
            } footer: {
                Text("فقط خواندنی. برای ویرایش، بارگذاری فایل و تأیید آمار از داشبورد وب استفاده کنید.")
            }
        }
        .navigationTitle("مدیریت داده")
    }
}

private struct UnmappedPage: View {
    @Environment(AppSession.self) private var session
    @State private var source = "ime"
    @State private var search = ""
    var body: some View {
        Loader(id: "au|" + source + "|" + String(session.isDemo),
               emptyTitle: "نام نگاشت‌نشده‌ای نیست",
               isEmpty: { r in r.isEmpty },
               header: AnyView(Section {
                   Picker("منبع", selection: $source) {
                       ForEach(["ime", "codal", "bazaar"], id: \.self) { Text(Fmt.ruleSourceLabel[$0] ?? $0).tag($0) }
                   }
                   .pickerStyle(.segmented)
                   SearchFieldRow(prompt: "جستجوی نام", text: $search)
               }),
               load: { try await session.source.adminUnmapped(source: source) }) { r in
            Section {
                ForEach(r.filter { search.isEmpty || $0.rawName.contains(search) || ($0.company ?? "").contains(search) }) { u in
                    VStack(alignment: .leading, spacing: 3) {
                        Text(u.rawName).font(.fa(.subheadline, weight: .bold))
                        HStack {
                            if let c = u.category { Text(c) }
                            if let c = u.company { Text(c) }
                            Spacer()
                            Text(Fmt.faDigits(u.count) + " بار")
                            if let d = u.lastSeen { Text(Fmt.jDate(d)) }
                        }
                        .font(.fa(.caption)).foregroundStyle(.secondary)
                    }
                }
            }
        }
        .navigationTitle("صف نگاشت نام‌ها")
    }
}

private struct RulesPage: View {
    @Environment(AppSession.self) private var session
    @State private var source = ""
    @State private var search = ""
    var body: some View {
        Loader(id: "ar|" + source + "|" + String(session.isDemo),
               emptyTitle: "قاعده‌ای نیست",
               isEmpty: { r in r.isEmpty },
               header: AnyView(Section {
                   Picker("منبع", selection: $source) {
                       Text("همه").tag("")
                       ForEach(["ime", "codal", "bazaar"], id: \.self) { Text(Fmt.ruleSourceLabel[$0] ?? $0).tag($0) }
                   }
                   .pickerStyle(.segmented)
                   SearchFieldRow(prompt: "جستجوی الگو یا محصول", text: $search)
               }),
               load: { try await session.source.adminRules(source: source.isEmpty ? nil : source) }) { r in
            let names = session.meta
            Section {
                ForEach(r.filter { matches($0, names) }) { rule in
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text(names?.productName(rule.product) ?? rule.product).font(.fa(.subheadline, weight: .bold))
                            if rule.isBenchmark { Image(systemName: "star.fill").foregroundStyle(.yellow).accessibilityLabel("معیار") }
                            Spacer()
                            Text(Fmt.label(Fmt.ruleSourceLabel, rule.source)).font(.fa(.caption)).foregroundStyle(.secondary)
                        }
                        if let p = rule.pattern { LTR { Text(p).font(.system(.caption, design: .monospaced)) } }
                        HStack {
                            if let c = rule.category { Text("دسته: " + c) }
                            if let c = rule.company { Text("شرکت: " + c) }
                            if let m = rule.market { Text(Fmt.label(Fmt.marketLabel, m)) }
                            Spacer()
                            Text("اولویت " + Fmt.faDigits(rule.priority))
                        }
                        .font(.fa(.caption2)).foregroundStyle(.secondary)
                    }
                }
            } footer: {
                Text(Fmt.faDigits(r.count) + " قاعده")
            }
        }
        .navigationTitle("قواعد نگاشت")
    }

    private func matches(_ rule: MappingRule, _ meta: Meta?) -> Bool {
        if search.isEmpty { return true }
        let fields: [String] = [rule.pattern ?? "", rule.category ?? "", rule.company ?? "", rule.product,
                                meta?.productName(rule.product) ?? ""]
        return fields.contains { $0.contains(search) }
    }
}

private struct NationalStatsPage: View {
    @Environment(AppSession.self) private var session
    @State private var product = ""
    var body: some View {
        let products = (session.meta?.products ?? []).sorted { $0.sortOrder < $1.sortOrder }
        Loader(id: "an|" + product + "|" + String(session.isDemo),
               emptyTitle: "آمار ملی وارد نشده است",
               isEmpty: { r in r.isEmpty },
               header: AnyView(Section {
                   Picker("محصول", selection: $product) {
                       Text("همه").tag("")
                       ForEach(products) { Text($0.nameFa).tag($0.code) }
                   }
               }),
               load: { try await session.source.adminNationalStats(product: product.isEmpty ? nil : product, year: nil) }) { r in
            Section {
                ForEach(r) { s in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text((session.meta?.productName(s.product) ?? s.product) + " · " + Fmt.label(Fmt.measureLabel, s.measure))
                            Text(Fmt.monthsFa[max(0, min(11, s.month - 1))] + " " + Fmt.faDigits(s.year))
                                .font(.fa(.caption)).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Text(Fmt.tons(s.cumulativeValue)).monospacedDigit()
                        StatusDot(status: s.status)
                    }
                }
            } footer: {
                Text("مقادیر تجمعی از ابتدای سال (تن)")
            }
        }
        .navigationTitle("آمار ملی")
    }
}

private struct AdminLinksPage: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        Loader(id: "al|" + String(session.isDemo), isEmpty: { r in r.isEmpty },
               load: { try await session.source.adminLinks() }) { r in
            Section {
                ForEach(r) { l in
                    VStack(alignment: .leading, spacing: 3) {
                        Text(l.nameFa).font(.fa(.subheadline, weight: .bold))
                        Text(recipe(l)).font(.fa(.caption))
                        HStack {
                            Text("گاز: " + Fmt.num(l.gasM3) + " مترمکعب")
                            Text("برق: " + Fmt.num(l.elecKwh) + " کیلووات‌ساعت")
                        }
                        .font(.fa(.caption2)).foregroundStyle(.secondary)
                        if let n = l.note, !n.isEmpty { Text(n).font(.fa(.caption2)).foregroundStyle(.tertiary) }
                    }
                }
            } footer: {
                Text("نُرم مصرف به ازای هر تن محصول")
            }
        }
        .navigationTitle("حلقه‌های زنجیره")
    }

    private func recipe(_ l: AdminLink) -> String {
        let name: (String) -> String = { code in session.meta?.productName(code) ?? code }
        let ins = l.inputs.map { inp -> String in name(inp.product) + " × " + Fmt.num(inp.tonsPerTon, digits: 2) }
        return ins.joined(separator: " + ") + " ← " + name(l.output)
    }
}

private struct TariffsPage: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        Loader(id: "at|" + String(session.isDemo), isEmpty: { r in r.isEmpty },
               load: { try await session.source.adminTariffs() }) { r in
            Section {
                ForEach(r.sorted { $0.ym > $1.ym }) { t in
                    HStack {
                        Text(Fmt.label(Fmt.carrierLabel, t.carrier))
                        Text(Fmt.jDate(t.ym)).foregroundStyle(.secondary)
                        Spacer()
                        Text(Fmt.num(t.rialPerUnit, digits: 1)).monospacedDigit()
                        Text("ریال/" + (Fmt.carrierUnit[t.carrier] ?? "")).font(.fa(.caption2)).foregroundStyle(.secondary)
                    }
                }
            }
        }
        .navigationTitle("تعرفه انرژی")
    }
}

private struct OfficialRatiosPage: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        Loader(id: "ao|" + String(session.isDemo), isEmpty: { r in r.isEmpty },
               load: { try await session.source.adminOfficialRatios() }) { r in
            Section {
                ForEach(r) { o in
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text((session.meta?.productName(o.product) ?? o.product) + " ÷ " + (session.meta?.productName(o.refProduct) ?? o.refProduct))
                                .font(.fa(.subheadline, weight: .bold))
                            Spacer()
                            Text(Fmt.pct(o.minPct) + " تا " + Fmt.pct(o.maxPct)).monospacedDigit()
                        }
                        Text("از " + Fmt.jDate(o.from) + (o.to.map { " تا " + Fmt.jDate($0) } ?? " (جاری)"))
                            .font(.fa(.caption)).foregroundStyle(.secondary)
                        if let n = o.note, !n.isEmpty { Text(n).font(.fa(.caption2)).foregroundStyle(.tertiary) }
                    }
                }
            }
        }
        .navigationTitle("نسبت‌های رسمی")
    }
}

private struct ManualPricesPage: View {
    @Environment(AppSession.self) private var session
    @State private var source = "bazaar"
    var body: some View {
        Loader(id: "ap|" + source + "|" + String(session.isDemo),
               emptyTitle: "قیمت دستی ثبت نشده است",
               isEmpty: { r in r.isEmpty },
               header: AnyView(Section {
                   Picker("منبع", selection: $source) {
                       Text("بازار آزاد").tag("bazaar")
                       Text("جهانی").tag("global")
                   }
                   .pickerStyle(.segmented)
               }),
               load: { try await session.source.adminPrices(source: source, product: nil) }) { r in
            Section {
                ForEach(r) { m in
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text(session.meta?.productName(m.product) ?? m.product).font(.fa(.subheadline, weight: .bold))
                            Spacer()
                            Text(Fmt.num(m.price)).monospacedDigit()
                            Text(Fmt.label(Fmt.currencyLabel, m.currency)).font(.fa(.caption2)).foregroundStyle(.secondary)
                        }
                        HStack {
                            Text(Fmt.jDate(m.date))
                            Text(Fmt.label(Fmt.basisLabel, m.basis))
                            if let l = m.location { Text(l) }
                        }
                        .font(.fa(.caption)).foregroundStyle(.secondary)
                    }
                }
            }
        }
        .navigationTitle("قیمت‌های دستی")
    }
}

private struct CollectorRunsPage: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        Loader(id: "ac|" + String(session.isDemo),
               emptyTitle: "هنوز جمع‌آوری اجرا نشده است",
               isEmpty: { r in r.isEmpty },
               load: { try await session.source.adminCollectorRuns(limit: 50) }) { r in
            Section {
                ForEach(Array(r.enumerated()), id: \.offset) { _, run in
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            StatusDot(status: run.status)
                            Text(run.collector).font(.fa(.subheadline, weight: .bold))
                            Text(run.window).font(.fa(.caption)).foregroundStyle(.secondary)
                            Spacer()
                            Text(Fmt.label(Fmt.statusLabel, run.status)).font(.fa(.caption))
                        }
                        HStack {
                            if let rows = run.rows { Text(Fmt.faDigits(rows) + " ردیف") }
                            if let s = run.startedAt { Text(Fmt.faDigits(s)) }
                        }
                        .font(.fa(.caption2)).foregroundStyle(.secondary)
                        if let e = run.error, !e.isEmpty { Text(e).font(.fa(.caption2)).foregroundStyle(.red).lineLimit(3) }
                    }
                }
            }
        }
        .navigationTitle("اجرای جمع‌آورها")
    }
}

private struct UsersPage: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        Loader(id: "aus|" + String(session.isDemo), isEmpty: { r in r.isEmpty },
               load: { try await session.source.adminUsers() }) { r in
            Section {
                ForEach(r) { u in
                    HStack {
                        Image(systemName: u.active ? "person.fill" : "person.slash").foregroundStyle(u.active ? Color.primary : Color.secondary)
                        Text(u.username)
                        Spacer()
                        Text(Fmt.label(Fmt.roleLabel, u.role.rawValue)).foregroundStyle(.secondary)
                        if !u.active { Text("غیرفعال").font(.fa(.caption)).foregroundStyle(.red) }
                    }
                }
            }
        }
        .navigationTitle("کاربران")
    }
}
