import SwiftUI
import Charts

struct RelationsView: View {
    @Environment(AppSession.self) private var session
    @State private var section = ScreenshotMode.insightsSection ?? "corr"

    var body: some View {
        DataScreen(id: analyticsID(session, "rel"),
                   isEmpty: { b in b.codes.isEmpty },
                   header: AnyView(SegmentedPills(items: [
                       SegmentItem(value: "corr", title: "همبستگی"),
                       SegmentItem(value: "lead", title: "پیشرو/پسرو"),
                       SegmentItem(value: "fx", title: "دلار و واقعی"),
                       SegmentItem(value: "season", title: "فصلی"),
                   ], selection: $section)),
                   load: { try await loadAnalytics(session) }) { b in
            switch section {
            case "lead": LeadLagSection(b: b)
            case "fx": FXDecompositionSection(b: b)
            case "season": SeasonSection(b: b)
            default: CorrelationSection(b: b)
            }
        }
        .navigationTitle("روابط و دلار")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Series used in relationship analysis: products with data + FX free + FX nima, monthly log returns.
struct RelationSeries: Identifiable {
    let id: String
    let name: String
    let short: String
    let returns: [Double?]
}

func relationSeries(_ b: AnalyticsBundle) -> [RelationSeries] {
    var out = b.codes.map { c -> RelationSeries in
        let n = b.name(c)
        return RelationSeries(id: c, name: n, short: String(n.prefix(6)), returns: Stats.alignedLogReturns(b.rialSeries(c)))
    }
    let fx = b.fxAligned
    if fx.contains(where: { $0 != nil }) {
        out.append(RelationSeries(id: "fx_free", name: "دلار آزاد", short: "دلار آزاد", returns: Stats.alignedLogReturns(fx)))
    }
    let nima = b.nimaAligned
    if nima.contains(where: { $0 != nil }) {
        out.append(RelationSeries(id: "fx_nima", name: "دلار نیما", short: "نیما", returns: Stats.alignedLogReturns(nima)))
    }
    return out
}

func corrColor(_ r: Double?) -> Color {
    guard let r else { return DS.Palette.fill }
    return r >= 0 ? DS.Palette.accent.opacity(0.12 + 0.75 * min(1, r)) : DS.Palette.down.opacity(0.12 + 0.75 * min(1, -r))
}

private struct CorrelationSection: View {
    let b: AnalyticsBundle
    var body: some View {
        let rs = relationSeries(b)
        VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("ماتریس همبستگی بازده ماهانه").font(.fa(.headline, weight: .bold))
            ScrollView(.horizontal, showsIndicators: false) {
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 3) {
                        Color.clear.frame(width: 70, height: 44)
                        ForEach(rs) { s in
                            Text(s.short).font(.fa(.caption2, weight: .bold)).lineLimit(2).multilineTextAlignment(.center)
                                .frame(width: 44, height: 44)
                        }
                    }
                    ForEach(rs) { row in
                        HStack(spacing: 3) {
                            Text(row.short).font(.fa(.caption2, weight: .bold)).lineLimit(2).frame(width: 70, alignment: .leading)
                            ForEach(rs) { col in
                                CorrCell(row: row, col: col)
                            }
                        }
                    }
                }
            }
            HStack(spacing: 12) {
                Label("مثبت", systemImage: "square.fill").foregroundStyle(DS.Palette.accent)
                Label("منفی", systemImage: "square.fill").foregroundStyle(DS.Palette.down)
            }
            .font(.fa(.caption2))
            MethodNote(text: "ضریب همبستگی پیرسون روی بازده لگاریتمی ماهانه قیمت ریالی (هم‌زمان). همبستگی رابطه علّی نیست. جدول را برای دیدن همه ستون‌ها به چپ و راست بکشید.")
        }
        .card()
    }
}

private struct CorrCell: View {
    let row: RelationSeries
    let col: RelationSeries
    var body: some View {
        let c = row.id == col.id ? (r: 1.0, n: 0) : Stats.pearson(row.returns, col.returns)
        let txt = c.map { Fmt.num($0.r, digits: 2).replacingOccurrences(of: "۰٫", with: "٫").replacingOccurrences(of: "−۰٫", with: "−٫") } ?? "—"
        return Text(row.id == col.id ? "۱" : txt)
            .font(.fa(.caption2, weight: .semibold)).monospacedDigit()
            .frame(width: 44, height: 30)
            .background(corrColor(c?.r), in: RoundedRectangle(cornerRadius: 6, style: .continuous))
            .accessibilityLabel(row.name + " و " + col.name + ": " + (c.map { Fmt.num($0.r, digits: 2) } ?? "—"))
    }
}

private struct LeadLagSection: View {
    let b: AnalyticsBundle
    @State private var x = "fx_free"
    @State private var y = "billet"

    var body: some View {
        let rs = relationSeries(b)
        let sx = rs.first { $0.id == x } ?? rs.first
        let sy = rs.first { $0.id == y } ?? rs.dropFirst().first
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack {
                MenuPill(title: "الف", items: rs.map { SegmentItem(value: $0.id, title: $0.name) }, selection: $x)
                MenuPill(title: "ب", items: rs.map { SegmentItem(value: $0.id, title: $0.name) }, selection: $y)
            }
        }
        if let sx, let sy, sx.id != sy.id {
            leadCard(sx, sy)
        }
        chainLeadTable(rs)
    }

    private func leadCard(_ sx: RelationSeries, _ sy: RelationSeries) -> some View {
        let ll = Stats.leadLag(sx.returns, sy.returns, maxLag: 6)
        let best = ll.max { abs($0.r) < abs($1.r) }
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("همبستگی متقاطع: " + sx.name + " و " + sy.name).font(.fa(.headline, weight: .bold))
            LTR {
                Chart {
                    ForEach(Array(ll.enumerated()), id: \.offset) { _, p in
                        BarMark(x: .value("وقفه", p.lag), y: .value("r", p.r), width: .ratio(0.6))
                            .foregroundStyle(p.lag == best?.lag ? DS.Palette.ember : DS.Palette.accent.opacity(0.7))
                            .cornerRadius(3)
                    }
                    RuleMark(y: .value("صفر", 0)).foregroundStyle(Color.secondary.opacity(0.5))
                }
                .chartXAxis {
                    AxisMarks(values: Array(-6...6)) { v in
                        AxisValueLabel { if let i = v.as(Int.self) { Text(Fmt.faDigits(i)).font(.fa(.caption2)) } }
                    }
                }
                .chartYScale(domain: -1...1)
                .frame(height: 200)
            }
            if let best {
                Text(interpretation(sx, sy, best)).font(.fa(.subheadline, weight: .medium))
                    .fixedSize(horizontal: false, vertical: true)
                StatGrid {
                    StatCell(label: "وقفه برتر", value: Fmt.faDigits(best.lag) + " ماه")
                    StatCell(label: "همبستگی", value: Fmt.num(best.r, digits: 2))
                    StatCell(label: "نمونه", value: Fmt.faDigits(best.n))
                    StatCell(label: "p تقریبی", value: Fmt.num(Stats.correlationP(best.r, n: best.n), digits: 3))
                }
            }
            MethodNote(text: "محور افقی: وقفه k (ماه). مقدار = همبستگی بازده «الف» در ماه t با بازده «ب» در ماه t+k. k مثبت یعنی حرکت «الف» پیش از «ب» رخ داده است. بیشینه بر اساس قدر مطلق انتخاب می‌شود؛ با ۱۳ وقفه، احتمال یافتن یک رابطه تصادفی وجود دارد.")
        }
        .card()
    }

    private func interpretation(_ sx: RelationSeries, _ sy: RelationSeries, _ best: (lag: Int, r: Double, n: Int)) -> String {
        if best.lag == 0 { return "قوی‌ترین رابطه هم‌زمان است؛ هیچ‌کدام آشکارا پیشرو نیست." }
        let leader = best.lag > 0 ? sx.name : sy.name
        let follower = best.lag > 0 ? sy.name : sx.name
        return "«" + leader + "» حدود " + Fmt.faDigits(abs(best.lag)) + " ماه پیش از «" + follower + "» حرکت می‌کند (r = " + Fmt.num(best.r, digits: 2) + ")."
    }

    private func chainLeadTable(_ rs: [RelationSeries]) -> some View {
        let order = ["ore", "concentrate", "pellet", "dri", "billet", "rebar"]
        let chain = order.compactMap { c in rs.first { $0.id == c } }
        var rows: [(String, Int, Double, Int)] = []
        for i in 0..<max(0, chain.count - 1) {
            let a = chain[i], c = chain[i + 1]
            if let best = Stats.leadLag(a.returns, c.returns, maxLag: 4).max(by: { abs($0.r) < abs($1.r) }) {
                rows.append((a.name + " ← " + c.name, best.lag, best.r, best.n))
            }
        }
        return VStack(alignment: .leading, spacing: DS.Space.s) {
            Text("زنجیره: کدام حلقه زودتر حرکت می‌کند؟").font(.fa(.headline, weight: .bold))
            ForEach(Array(rows.enumerated()), id: \.offset) { _, r in
                HStack {
                    Text(r.0).font(.fa(.subheadline))
                    Spacer()
                    Text(r.1 == 0 ? "هم‌زمان" : (r.1 > 0 ? "اولی " + Fmt.faDigits(r.1) + " ماه جلوتر" : "دومی " + Fmt.faDigits(-r.1) + " ماه جلوتر"))
                        .font(.fa(.caption, weight: .semibold)).foregroundStyle(DS.Palette.accent)
                    Text(Fmt.num(r.2, digits: 2)).font(.fa(.caption)).monospacedDigit().foregroundStyle(.secondary).frame(width: 44, alignment: .trailing)
                }
                .padding(.vertical, 4)
            }
            MethodNote(text: "برای هر جفت متوالی، وقفه با بیشترین |همبستگی| در بازه ۴− تا ۴+ ماه.")
        }
        .card()
    }
}

private struct FXDecompositionSection: View {
    let b: AnalyticsBundle
    @State private var months = 12

    var body: some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            SegmentedPills(items: [SegmentItem(value: 3, title: "۳ ماه"), SegmentItem(value: 6, title: "۶ ماه"),
                                   SegmentItem(value: 12, title: "۱۲ ماه"), SegmentItem(value: 36, title: "۳۶ ماه")], selection: $months)
            Text("تجزیه تغییر قیمت ریالی به دلار و قیمت واقعی").font(.fa(.headline, weight: .bold))
            ForEach(b.codes, id: \.self) { c in
                if let d = DecompositionEngine.decompose(rial: b.rialSeries(c), usd: b.usdSeries(c), fx: b.fxAligned, months: months) {
                    VStack(alignment: .leading, spacing: 6) {
                        NavigationLink(value: InsightRoute.product(c)) {
                            HStack {
                                Text(b.name(c)).font(.fa(.subheadline, weight: .bold)).foregroundStyle(.primary)
                                Spacer()
                                Image(systemName: "chevron.left").font(.system(size: 11, weight: .semibold)).foregroundStyle(.tertiary)
                            }
                        }
                        DecompositionBars(d: d)
                    }
                    .padding(.vertical, 6)
                    Divider()
                }
            }
            MethodNote(text: "ln(قیمت ریالی) = ln(قیمت دلاری) + ln(دلار آزاد)؛ تغییرات لگاریتمی (٪) در بازه انتخابی. قیمت دلاری = قیمت ریالی ÷ دلار آزاد.")
        }
        .card()
        betaCard
    }

    private var betaCard: some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("ضریب انتقال دلار (β)").font(.fa(.headline, weight: .bold))
            ForEach(b.codes, id: \.self) { c in
                let beta = ScenarioEngine.fxBeta(product: b.rialSeries(c), fx: b.fxAligned)
                HStack {
                    Text(b.name(c)).font(.fa(.subheadline))
                    Spacer()
                    Text(Fmt.num(beta?.beta, digits: 2)).font(.fa(.subheadline, weight: .bold)).monospacedDigit()
                    Text("n=" + Fmt.faDigits(beta?.n ?? 0)).font(.fa(.caption2)).foregroundStyle(.secondary).frame(width: 44, alignment: .trailing)
                }
                .padding(.vertical, 3)
            }
            MethodNote(text: "β = شیب رگرسیون بازده ماهانه محصول بر بازده ماهانه دلار آزاد. β نزدیک ۱ یعنی قیمت ریالی تقریباً هم‌پای دلار حرکت کرده است.")
        }
        .card()
    }
}

private struct SeasonSection: View {
    let b: AnalyticsBundle
    var body: some View {
        let codes = b.codes
        let s = SeasonalityEngine.compute(x: b.x, series: codes.map { b.rialSeries($0) })
        let maxAbs = s.values.flatMap { $0 }.compactMap { $0 }.map { abs($0) }.max() ?? 1
        return VStack(alignment: .leading, spacing: DS.Space.m) {
            Text("نقشه فصلی: میانگین بازده ماهانه ریالی").font(.fa(.headline, weight: .bold))
            ScrollView(.horizontal, showsIndicators: false) {
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 3) {
                        Color.clear.frame(width: 64, height: 40)
                        ForEach(codes, id: \.self) { c in
                            Text(String(b.name(c).prefix(6))).font(.fa(.caption2, weight: .bold)).lineLimit(2)
                                .multilineTextAlignment(.center).frame(width: 46, height: 40)
                        }
                    }
                    ForEach(0..<12, id: \.self) { m in
                        HStack(spacing: 3) {
                            Text(Fmt.monthsFa[m]).font(.fa(.caption2, weight: .bold)).frame(width: 64, alignment: .leading)
                            ForEach(Array(codes.enumerated()), id: \.offset) { j, c in
                                seasonCell(s.values[m][j], maxAbs: maxAbs, label: Fmt.monthsFa[m] + " " + b.name(c))
                            }
                        }
                    }
                }
            }
            MethodNote(text: "هر خانه: میانگین بازده لگاریتمی آن ماه شمسی در سال‌های موجود (حداقل ۲ سال). سبز: معمولاً صعودی، قرمز: معمولاً نزولی.")
        }
        .card()
    }

    private func seasonCell(_ v: Double?, maxAbs: Double, label: String) -> some View {
        let color: Color = {
            guard let v else { return DS.Palette.fill }
            let a = 0.12 + 0.7 * min(1, abs(v) / max(maxAbs, 0.01))
            return v >= 0 ? DS.Palette.up.opacity(a) : DS.Palette.down.opacity(a)
        }()
        return Text(v.map { Fmt.num($0, digits: 1) } ?? "—")
            .font(.fa(.caption2, weight: .semibold)).monospacedDigit()
            .frame(width: 46, height: 28)
            .background(color, in: RoundedRectangle(cornerRadius: 6, style: .continuous))
            .accessibilityLabel(label + ": " + Fmt.pct(v, signed: true))
    }
}
