import SwiftUI
import Charts

struct RatioAnalyticsView: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        DataScreen(id: analyticsID(session, "rat"),
                   emptyTitle: "نسبتی قابل محاسبه نیست",
                   isEmpty: { b in b.ratios == nil },
                   load: { try await loadAnalytics(session) }) { b in
            if let rr = b.ratios { RatioAnalyticsContent(rr: rr) }
        }
        .navigationTitle("تحلیل نسبت‌های رسمی")
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct RatioAnalyticsContent: View {
    let rr: RatiosRefResponse
    @State private var selected = ""

    var body: some View {
        let stats = RatioEngine.compute(rr)
        let withBand = stats.filter { $0.band != nil }
        let current = stats.first { $0.code == selected } ?? withBand.first ?? stats.first
        summary(withBand)
        ChipPicker(items: stats.filter { $0.n > 0 }.map { SegmentItem(value: $0.code, title: $0.name) },
                   selection: Binding(get: { current?.code ?? "" }, set: { selected = $0 }))
        if let c = current { detail(c) }
        SectionTitle(title: "جدول نسبت‌ها", subtitle: "نسبت به " + rr.ref.nameFa)
        VStack(spacing: 0) {
            ForEach(Array(stats.filter { $0.n > 0 }.enumerated()), id: \.element.id) { k, s in
                Button { DS.Motion.animate { selected = s.code } } label: { row(s) }.buttonStyle(.plain)
                if k < stats.filter({ $0.n > 0 }).count - 1 { Divider() }
            }
        }
        .card(padding: DS.Space.l)
        MethodNote(text: "دستورالعمل‌ها فقط نسبت به شمش تعریف شده‌اند و برای هر ماه، دستورالعمل معتبر همان ماه استفاده می‌شود. نیمه‌عمر بازگشت به میانگین از مدل AR(1) به دست می‌آید؛ آزمون دیکی–فولر (با ثابت) فرض ریشه واحد را در سطح ۵٪ رد می‌کند اگر آماره < −۲٫۸۶ باشد.")
    }

    private func summary(_ s: [RatioStats]) -> some View {
        let br = s.filter(\.breached).count
        return HStack(spacing: 8) {
            StatCell(label: "دارای دستورالعمل", value: Fmt.faDigits(s.count))
            StatCell(label: "بیرون از محدوده", value: Fmt.faDigits(br), color: br > 0 ? DS.Palette.down : DS.Palette.up)
            StatCell(label: "نزدیک سقف (≤۱٫۵)", value: Fmt.faDigits(s.filter { !$0.breached && ($0.toCap ?? 99) <= 1.5 }.count), color: DS.Palette.warn)
        }
    }

    private func detail(_ s: RatioStats) -> some View {
        let serie = rr.series.first { $0.key == s.code }
        let pct: [Double?] = (serie?.data ?? []).map { $0.map { $0 * 100 } }
        var rules: [(String, Double)] = []
        if let mx = s.band?.maxPct { rules.append(("سقف", mx)) }
        if let mn = s.band?.minPct { rules.append(("کف", mn)) }
        let band: (Double, Double)? = (s.band?.minPct != nil && s.band?.maxPct != nil) ? (s.band!.minPct!, s.band!.maxPct!) : nil
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(s.name + " ÷ " + rr.ref.nameFa).font(.fa(.subheadline, weight: .semibold)).foregroundStyle(.secondary)
                    Text(Fmt.pct(s.last)).font(.num(34, weight: .black, relativeTo: .largeTitle))
                }
                Spacer()
                if s.breached { Tag(text: "بیرون از محدوده", color: DS.Palette.down) }
                else if s.band != nil { Tag(text: "داخل محدوده", color: DS.Palette.up) }
            }
            ScrubChart(x: rr.x, series: [ChartSeries(id: s.code, name: s.name, values: pct)],
                       format: { Fmt.num($0, digits: 1) + "٪" }, height: 220, rules: rules, band: band)
            StatGrid {
                StatCell(label: "فاصله تا سقف", value: s.toCap.map { Fmt.num($0, digits: 1) } ?? "—",
                         color: (s.toCap ?? 0) < 0 ? DS.Palette.down : .primary, hint: "واحد درصد")
                StatCell(label: "فاصله تا کف", value: s.toFloor.map { Fmt.num($0, digits: 1) } ?? "—",
                         color: (s.toFloor ?? 0) < 0 ? DS.Palette.down : .primary, hint: "واحد درصد")
                StatCell(label: "زمان بالای سقف", value: Fmt.pct(s.timeAboveCapPct),
                         hint: Fmt.faDigits(s.monthsAboveCap) + " از " + Fmt.faDigits(s.monthsWithBand) + " ماه")
                StatCell(label: "نیمه‌عمر بازگشت", value: s.reversion?.halfLife.map { Fmt.num($0, digits: 1) + " ماه" } ?? "—",
                         hint: "φ = " + Fmt.num(s.reversion?.phi))
                StatCell(label: "آماره DF", value: Fmt.num(s.reversion?.adfT))
                StatCell(label: "بازگشت‌پذیر ۵٪", value: s.reversion?.stationary5pct.map { $0 ? "بله" : "خیر" } ?? "—")
            }
            MethodNote(text: "نیمه‌عمر: تعداد ماه لازم برای نصف شدن فاصله از میانگین، از φ در x_t = c + φ·x_(t−1). اگر φ ≥ ۱ باشد بازگشتی برآورد نمی‌شود. n = " + Fmt.faDigits(s.n) + ".")
        }
        .card()
    }

    private func row(_ s: RatioStats) -> some View {
        HStack(spacing: 8) {
            Circle().fill(s.band == nil ? Color.secondary.opacity(0.4) : (s.breached ? DS.Palette.down : DS.Palette.up)).frame(width: 8, height: 8)
            Text(s.name).font(.fa(.subheadline, weight: .medium)).foregroundStyle(.primary)
            Spacer()
            if s.band != nil {
                Text(s.toCap.map { "تا سقف " + Fmt.num($0, digits: 1) } ?? (s.toFloor.map { "تا کف " + Fmt.num($0, digits: 1) } ?? ""))
                    .font(.fa(.caption2)).foregroundStyle(.secondary)
            }
            Text(Fmt.pct(s.last)).font(.fa(.subheadline, weight: .bold)).monospacedDigit()
                .foregroundStyle(s.breached ? DS.Palette.down : .primary)
                .frame(minWidth: 56, alignment: .trailing)
        }
        .padding(.vertical, 9)
        .accessibilityElement(children: .combine)
    }
}
