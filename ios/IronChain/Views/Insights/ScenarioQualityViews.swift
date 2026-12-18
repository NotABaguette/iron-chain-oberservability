import SwiftUI

struct ScenarioView: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        DataScreen(id: analyticsID(session, "scn"),
                   isEmpty: { b in b.codes.isEmpty },
                   load: { try await loadAnalytics(session) }) { b in
            ScenarioContent(b: b)
        }
        .navigationTitle("شبیه‌ساز سناریو")
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct ScenarioContent: View {
    let b: AnalyticsBundle
    @State private var input = ScenarioInput()

    private var result: ScenarioResult {
        ScenarioEngine.run(input: input,
                           products: b.codes.map { (code: $0, name: b.name($0), rial: b.rialSeries($0)) },
                           fx: b.fxAligned, links: b.meta?.links ?? [], margins: b.margins)
    }

    var body: some View {
        let r = result
        controls
        priceTable(r)
        marginTable(r)
        ratioTable(r)
        MethodNote(text: "مدل: قیمت جدید هر محصول = قیمت فعلی × (۱ + شوک دلار) ^ β، که β ضریب انتقال تاریخی دلار برای همان محصول است. شوک سنگ آهن و شمش فقط روی همان محصول اعمال می‌شود و از طریق فرمول حاشیه حلقه‌ها (ضرایب مصرف) به حاشیه و نسبت‌ها منتقل می‌شود. حاشیه = قیمت محصول − Σ ضریب × قیمت نهاده − انرژی × (۱ + شوک انرژی). این یک محاسبه «اگر… آنگاه» است، نه پیش‌بینی.")
    }

    private var controls: some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack {
                Text("فرض‌های سناریو").font(.fa(.headline, weight: .bold))
                Spacer()
                Button("بازنشانی") { DS.Motion.animate { input = ScenarioInput() } }
                    .font(.fa(.caption, weight: .semibold))
            }
            slider("دلار آزاد", value: $input.fxShockPct, range: -30...60, symbol: "dollarsign.circle.fill", color: DS.Palette.ember)
            slider("سنگ آهن (علاوه بر دلار)", value: $input.oreShockPct, range: -30...30, symbol: "mountain.2.fill", color: DS.Palette.series(6))
            slider("شمش (علاوه بر دلار)", value: $input.billetShockPct, range: -30...30, symbol: "rectangle.stack.fill", color: DS.Palette.accent)
            slider("تعرفه انرژی", value: $input.energyShockPct, range: -50...100, symbol: "bolt.fill", color: DS.Palette.warn)
        }
        .card()
        .sensoryFeedback(.selection, trigger: Int(input.fxShockPct) + Int(input.oreShockPct) + Int(input.billetShockPct) + Int(input.energyShockPct))
    }

    private func slider(_ title: String, value: Binding<Double>, range: ClosedRange<Double>, symbol: String, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                Label(title, systemImage: symbol).font(.fa(.subheadline, weight: .semibold)).foregroundStyle(color)
                Spacer()
                Text(Fmt.pct(value.wrappedValue, signed: true)).font(.num(17, weight: .bold, relativeTo: .headline)).monospacedDigit()
                    .contentTransition(.numericText())
            }
            Slider(value: Binding(get: { value.wrappedValue }, set: { value.wrappedValue = $0.rounded() }), in: range, step: 1)
                .tint(color)
                .accessibilityLabel(title)
                .accessibilityValue(Fmt.pct(value.wrappedValue, signed: true))
        }
    }

    private func priceTable(_ r: ScenarioResult) -> some View {
        VStack(alignment: .leading, spacing: DS.Space.s) {
            Text("قیمت محصولات").font(.fa(.headline, weight: .bold))
            headerRow(["فعلی", "سناریو", "تغییر"])
            ForEach(r.products) { p in
                HStack {
                    Text(p.name).font(.fa(.subheadline)).lineLimit(1)
                    Spacer()
                    cell(Fmt.millionRial(p.base))
                    cell(Fmt.millionRial(p.shocked), bold: true)
                    Text(pctSigned(p.changePct)).font(.fa(.caption, weight: .bold)).monospacedDigit()
                        .foregroundStyle(Theme.changeColor(p.changePct)).frame(width: 62, alignment: .trailing)
                }
                .padding(.vertical, 3)
                .accessibilityElement(children: .combine)
                if p.betaN == 0 {
                    Text("β برای این محصول برآورد نشد؛ اثر دلار صفر فرض شد.").font(.fa(.caption2)).foregroundStyle(DS.Palette.warn)
                }
            }
        }
        .card()
    }

    private func marginTable(_ r: ScenarioResult) -> some View {
        VStack(alignment: .leading, spacing: DS.Space.s) {
            Text("حاشیه حلقه‌ها (٪ قیمت محصول)").font(.fa(.headline, weight: .bold))
            headerRow(["فعلی", "سناریو", "اختلاف"])
            ForEach(r.links) { l in
                let diff: Double? = (l.baseMarginPct != nil && l.shockedMarginPct != nil) ? l.shockedMarginPct! - l.baseMarginPct! : nil
                HStack {
                    Text(l.name).font(.fa(.subheadline)).lineLimit(1)
                    Spacer()
                    cell(Fmt.pct(l.baseMarginPct))
                    cell(Fmt.pct(l.shockedMarginPct), bold: true, color: (l.shockedMarginPct ?? 0) < 0 ? DS.Palette.down : .primary)
                    Text(diff.map { Fmt.num($0, digits: 1, signed: true) } ?? "—").font(.fa(.caption, weight: .bold)).monospacedDigit()
                        .foregroundStyle(Theme.changeColor(diff)).frame(width: 62, alignment: .trailing)
                }
                .padding(.vertical, 3)
                .accessibilityElement(children: .combine)
            }
        }
        .card()
    }

    private func ratioTable(_ r: ScenarioResult) -> some View {
        let bands = b.ratios?.bands ?? []
        let ym = b.x.last ?? ""
        return VStack(alignment: .leading, spacing: DS.Space.s) {
            Text("نسبت به شمش").font(.fa(.headline, weight: .bold))
            headerRow(["فعلی", "سناریو", "سقف"])
            ForEach(Array(r.ratios.enumerated()), id: \.offset) { _, x in
                let band = RatioEngine.band(bands, product: x.code, ym: ym)
                let breach = band?.maxPct.map { x.shocked > $0 } ?? false
                let below = band?.minPct.map { x.shocked < $0 } ?? false
                HStack {
                    Text(x.name).font(.fa(.subheadline)).lineLimit(1)
                    if breach || below { Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(DS.Palette.down).imageScale(.small) }
                    Spacer()
                    cell(Fmt.pct(x.base))
                    cell(Fmt.pct(x.shocked), bold: true, color: (breach || below) ? DS.Palette.down : .primary)
                    cell(band?.maxPct.map { Fmt.pct($0) } ?? "—")
                        .frame(width: 62, alignment: .trailing)
                }
                .padding(.vertical, 3)
                .accessibilityElement(children: .combine)
            }
        }
        .card()
    }

    private func headerRow(_ titles: [String]) -> some View {
        HStack {
            Spacer()
            ForEach(Array(titles.enumerated()), id: \.offset) { i, t in
                Text(t).font(.fa(.caption2, weight: .bold)).foregroundStyle(.secondary)
                    .frame(width: i == 2 ? 62 : 70, alignment: .trailing)
            }
        }
    }

    private func cell(_ t: String, bold: Bool = false, color: Color = .primary) -> some View {
        Text(t).font(.fa(.caption, weight: bold ? .bold : .regular)).monospacedDigit().foregroundStyle(color)
            .frame(width: 70, alignment: .trailing).lineLimit(1).minimumScaleFactor(0.7)
    }
}

// MARK: - Data quality

struct DataQualityView: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        DataScreen(id: analyticsID(session, "dq"),
                   isEmpty: { b in b.codes.isEmpty },
                   load: { try await loadAnalytics(session) }) { b in
            QualityContent(b: b)
        }
        .navigationTitle("کیفیت داده")
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct QualityContent: View {
    let b: AnalyticsBundle

    var body: some View {
        let anomalies = InsightEngine.allAnomalies(b)
        let rows = b.codes.map { c -> SeriesQuality in
            AnomalyEngine.quality(key: c, name: b.name(c), data: b.rialSeries(c),
                                  anomalies: anomalies.filter { $0.series == c }.count)
        }
        HStack(spacing: 8) {
            StatCell(label: "سری‌ها", value: Fmt.faDigits(rows.count))
            StatCell(label: "نقاط پرت", value: Fmt.faDigits(anomalies.count), color: anomalies.isEmpty ? DS.Palette.up : DS.Palette.warn)
            StatCell(label: "ماه‌های خالی", value: Fmt.faDigits(rows.map(\.missing).reduce(0, +)))
        }
        SectionTitle(title: "وضعیت سری‌ها")
        VStack(spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.element.id) { k, q in
                HStack(spacing: 8) {
                    Image(systemName: q.staleMonths > 2 || q.missing > 3 ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                        .foregroundStyle(q.staleMonths > 2 || q.missing > 3 ? DS.Palette.warn : DS.Palette.up)
                    Text(q.name).font(.fa(.subheadline, weight: .medium)).lineLimit(1)
                    Spacer()
                    VStack(alignment: .trailing, spacing: 1) {
                        Text(Fmt.faDigits(q.n) + " ماه داده").font(.fa(.caption))
                        Text("خالی: " + Fmt.faDigits(q.missing) + " · تأخیر: " + Fmt.faDigits(q.staleMonths) + " · پرت: " + Fmt.faDigits(q.anomalies))
                            .font(.fa(.caption2)).foregroundStyle(.secondary)
                    }
                }
                .padding(.vertical, 8)
                .accessibilityElement(children: .combine)
                if k < rows.count - 1 { Divider() }
            }
        }
        .card(padding: DS.Space.l)
        SectionTitle(title: "نقاط پرت شناسایی‌شده", subtitle: Fmt.faDigits(anomalies.count) + " مورد")
        if anomalies.isEmpty {
            StateView(symbol: "checkmark.seal", title: "نقطه پرتی پیدا نشد", tint: DS.Palette.up).card()
        }
        ForEach(anomalies) { a in
            HStack(spacing: DS.Space.m) {
                Image(systemName: "waveform.path.badge.minus").foregroundStyle(DS.Palette.warn)
                VStack(alignment: .leading, spacing: 2) {
                    Text(a.name).font(.fa(.subheadline, weight: .bold))
                    Text(Fmt.jDate(a.x)).font(.fa(.caption)).foregroundStyle(.secondary)
                }
                Spacer()
                VStack(alignment: .trailing, spacing: 2) {
                    Text(pctSigned(a.returnPct)).font(.fa(.subheadline, weight: .bold)).foregroundStyle(Theme.changeColor(a.returnPct))
                    Text("z اصلاح‌شده " + Fmt.num(a.score, digits: 1)).font(.fa(.caption2)).foregroundStyle(.secondary)
                }
            }
            .card(padding: DS.Space.m + 2, radius: DS.Radius.tile)
            .accessibilityElement(children: .combine)
        }
        if let meta = b.meta {
            SectionTitle(title: "تازگی منابع")
            VStack(spacing: 0) {
                ForEach(Array(meta.freshness.enumerated()), id: \.offset) { k, f in
                    HStack {
                        StatusDot(status: f.status)
                        Text(f.nameFa).font(.fa(.subheadline))
                        Spacer()
                        Text(f.lastDate.map { Fmt.jDate($0) } ?? "بدون داده").font(.fa(.subheadline)).foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 8)
                    if k < meta.freshness.count - 1 { Divider() }
                }
            }
            .card(padding: DS.Space.l)
        }
        MethodNote(text: "نقطه پرت: بازده لگاریتمی ماهانه‌ای که z اصلاح‌شده آن (۰٫۶۷۴۵ × (x − میانه) ÷ MAD) بزرگ‌تر از ۳٫۵ باشد (قاعده ایگلویچ–هوگلین). نقطه پرت لزوماً خطا نیست؛ ممکن است شوک واقعی بازار باشد.")
    }
}
