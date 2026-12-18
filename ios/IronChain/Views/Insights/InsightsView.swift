import SwiftUI
import Charts

enum InsightRoute: Hashable {
    case signals, chain, ratios, relations, scenario, quality, companies
    case product(String)
}

extension InsightTarget {
    var route: InsightRoute {
        switch self {
        case .product(let c): return .product(c)
        case .chain: return .chain
        case .ratios: return .ratios
        case .relations: return .relations
        case .quality: return .quality
        case .scenario: return .scenario
        case .companies: return .companies
        }
    }
}

extension InsightSeverity {
    var color: Color {
        switch self {
        case .alert: return DS.Palette.down
        case .watch: return DS.Palette.warn
        case .info: return DS.Palette.accent
        }
    }
    var symbol: String {
        switch self {
        case .alert: return "exclamationmark.octagon.fill"
        case .watch: return "exclamationmark.triangle.fill"
        case .info: return "info.circle.fill"
        }
    }
}

@MainActor
func loadAnalytics(_ session: AppSession) async throws -> Loaded<AnalyticsBundle> {
    if session.meta == nil { await session.loadMeta() }
    let p = session.params
    return try await AnalyticsLoader.load(session: session.source, meta: session.meta, priceSource: p.source, ref: p.ref, method: p.method)
}

@MainActor
func analyticsID(_ session: AppSession, _ tag: String) -> String {
    let p = session.params
    return [tag, p.source, p.ref, p.method, session.meta == nil ? "nometa" : "meta", String(session.isDemo)].joined(separator: "|")
}

// MARK: - Shared bits

struct SeverityBadge: View {
    let severity: InsightSeverity
    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: severity.symbol).font(.system(size: 10, weight: .bold))
            Text(severity.titleFa).font(.fa(.caption2, weight: .bold))
        }
        .padding(.horizontal, 8).padding(.vertical, 3)
        .foregroundStyle(severity.color)
        .background(severity.color.opacity(0.13), in: Capsule())
    }
}

/// Small labelled statistic used in dense grids.
struct StatCell: View {
    let label: String
    let value: String
    var color: Color = .primary
    var hint: String? = nil
    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(label).font(.fa(.caption2)).foregroundStyle(.secondary).lineLimit(1)
            Text(value).font(.num(17, weight: .bold, relativeTo: .headline)).monospacedDigit()
                .foregroundStyle(color).lineLimit(1).minimumScaleFactor(0.6)
            if let hint { Text(hint).font(.fa(.caption2)).foregroundStyle(.tertiary).lineLimit(1) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(DS.Palette.fill, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .accessibilityElement(children: .combine)
    }
}

struct StatGrid<Content: View>: View {
    @Environment(\.dynamicTypeSize) private var size
    @ViewBuilder var content: Content
    var body: some View {
        let n = size.isAccessibilitySize ? 2 : 3
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8, alignment: .top), count: n), spacing: 8) {
            content
        }
    }
}

/// Method and sample-size footnote.
struct MethodNote: View {
    let text: String
    var body: some View {
        Label(text, systemImage: "function")
            .font(.fa(.caption2))
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}

func pctSigned(_ v: Double?, digits: Int = 1) -> String { Fmt.pct(v, signed: true) }
func numFa(_ v: Double?, digits: Int = 2) -> String { Fmt.num(v, digits: digits) }

// MARK: - Hub

struct InsightsView: View {
    @Environment(AppSession.self) private var session
    @State private var filters = false

    var body: some View {
        DataScreen(id: analyticsID(session, "ins"),
                   emptyTitle: "برای تحلیل داده کافی نیست",
                   emptyHint: "سری قیمت ماهانه در این منبع ثبت نشده است.",
                   emptySymbol: "waveform.path.ecg",
                   isEmpty: { b in b.codes.isEmpty },
                   header: AnyView(FilterSummary(show: [.source, .ref, .method], presented: $filters)),
                   load: { try await loadAnalytics(session) }) { b in
            InsightsHub(b: b)
        }
        .navigationTitle("تحلیل")
        .filters([.source, .ref, .method], presented: $filters)
        .navigationDestination(for: InsightRoute.self) { route in
            InsightDestination(route: route)
        }
    }
}

struct InsightDestination: View {
    let route: InsightRoute
    var body: some View {
        switch route {
        case .signals: SignalsListView()
        case .product(let c): ProductSignalPager(initial: c)
        case .chain: ChainEconomicsView()
        case .ratios: RatioAnalyticsView()
        case .relations: RelationsView()
        case .scenario: ScenarioView()
        case .quality: DataQualityView()
        case .companies: CompanyAnalyticsView()
        }
    }
}

private struct InsightsHub: View {
    let b: AnalyticsBundle

    var body: some View {
        let insights = InsightEngine.insights(b)
        BriefCard(b: b, lines: InsightEngine.brief(b), count: insights.count)
        SectionTitle(title: "بخش‌های تحلیل", subtitle: "محاسبه روی دستگاه از داده‌های همین سرور")
        AnalysisTiles(b: b)
        SectionTitle(title: "بینش‌ها", subtitle: Fmt.faDigits(insights.count) + " مورد، مرتب بر اساس اهمیت — برای نمودار پشتیبان بزنید")
        if insights.isEmpty {
            StateView(symbol: "checkmark.seal", title: "بینش قابل توجهی پیدا نشد", message: "هیچ قاعده‌ای فعال نشد.", tint: DS.Palette.up).card()
        }
        ForEach(insights) { i in
            NavigationLink(value: i.target.route) { InsightCard(insight: i) }
                .buttonStyle(PressableStyle())
        }
        MethodNote(text: "همه اعداد از داده‌های ثبت‌شده محاسبه می‌شوند؛ هر کارت روش و حجم نمونه خود را دارد. این تحلیل توصیه سرمایه‌گذاری نیست.")
    }
}

private struct BriefCard: View {
    @Environment(AppSession.self) private var session
    let b: AnalyticsBundle
    let lines: [String]
    let count: Int

    var body: some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            HStack {
                Label("خلاصه تحلیلی", systemImage: "sparkles")
                    .font(.fa(.subheadline, weight: .bold))
                    .foregroundStyle(.white.opacity(0.9))
                Spacer()
                Text(b.x.last.map { Fmt.jDate($0) } ?? "")
                    .font(.fa(.caption, weight: .medium))
                    .padding(.horizontal, 10).padding(.vertical, 4)
                    .background(.white.opacity(0.14), in: Capsule())
                    .foregroundStyle(.white)
            }
            if lines.isEmpty {
                Text("داده کافی برای خلاصه نیست.").foregroundStyle(.white.opacity(0.8))
            }
            ForEach(Array(lines.enumerated()), id: \.offset) { _, l in
                HStack(alignment: .top, spacing: 8) {
                    Circle().fill(.white.opacity(0.7)).frame(width: 5, height: 5).padding(.top, 8)
                    Text(l).font(.fa(.subheadline)).foregroundStyle(.white).fixedSize(horizontal: false, vertical: true)
                }
            }
            HStack(spacing: 6) {
                if session.isDemo { Tag(text: "داده نمونه", color: .white) }
                Text(Fmt.faDigits(b.codes.count) + " محصول · " + Fmt.faDigits(b.x.count) + " ماه · " + Fmt.faDigits(count) + " بینش")
                    .font(.fa(.caption2)).foregroundStyle(.white.opacity(0.7))
            }
        }
        .padding(DS.Space.xl)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            MeshBackdrop(animated: false)
                .clipShape(RoundedRectangle(cornerRadius: DS.Radius.card + 4, style: .continuous))
                .shadow(color: DS.Palette.accent.opacity(0.28), radius: 20, y: 10)
        }
        .environment(\.colorScheme, .dark)
    }
}

private struct InsightCard: View {
    let insight: Insight
    var body: some View {
        HStack(alignment: .top, spacing: DS.Space.m) {
            RoundedRectangle(cornerRadius: 2).fill(insight.severity.color).frame(width: 4)
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    SeverityBadge(severity: insight.severity)
                    Text(insight.category).font(.fa(.caption2, weight: .semibold)).foregroundStyle(.secondary)
                    Spacer()
                    Text(insight.metric).font(.num(16, weight: .heavy, relativeTo: .headline)).monospacedDigit()
                        .foregroundStyle(insight.severity.color)
                }
                Text(insight.title).font(.fa(.headline, weight: .bold)).foregroundStyle(.primary)
                    .fixedSize(horizontal: false, vertical: true)
                Text(insight.detail).font(.fa(.footnote)).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                HStack(alignment: .top) {
                    MethodNote(text: insight.method)
                    Spacer(minLength: 4)
                    Image(systemName: "chevron.left").font(.system(size: 12, weight: .semibold)).foregroundStyle(.tertiary)
                }
            }
        }
        .card(padding: DS.Space.l, radius: DS.Radius.tile)
        .accessibilityElement(children: .combine)
    }
}

private struct AnalysisTiles: View {
    let b: AnalyticsBundle
    private struct Tile: Identifiable {
        let route: InsightRoute
        let title: String
        let subtitle: String
        let symbol: String
        let color: Color
        var id: String { title }
    }

    var body: some View {
        let tiles = [
            Tile(route: .signals, title: "سیگنال محصولات", subtitle: "روند، مومنتوم، صدک، نوسان", symbol: "gauge.with.dots.needle.67percent", color: DS.Palette.accent),
            Tile(route: .chain, title: "اقتصاد زنجیره", subtitle: "آبشار حاشیه و فشار حاشیه", symbol: "chart.bar.doc.horizontal", color: DS.Palette.ember),
            Tile(route: .ratios, title: "نسبت‌های رسمی", subtitle: "فاصله تا سقف و بازگشت به میانگین", symbol: "divide.circle.fill", color: DS.Palette.series(2)),
            Tile(route: .relations, title: "روابط و دلار", subtitle: "همبستگی، پیشرو/پسرو، فصلی", symbol: "point.3.connected.trianglepath.dotted", color: DS.Palette.series(3)),
            Tile(route: .scenario, title: "شبیه‌ساز سناریو", subtitle: "شوک دلار، سنگ آهن، انرژی", symbol: "slider.horizontal.3", color: DS.Palette.series(4)),
            Tile(route: .quality, title: "کیفیت داده", subtitle: "نقاط پرت و داده‌های ناقص", symbol: "checkmark.shield.fill", color: DS.Palette.up),
            Tile(route: .companies, title: "شرکت‌های کدال", subtitle: "رشد، روند نرخ، مقایسه همتایان", symbol: "building.2.fill", color: DS.Palette.series(6)),
        ]
        AdaptiveGrid {
            ForEach(tiles) { t in
                NavigationLink(value: t.route) {
                    VStack(alignment: .leading, spacing: DS.Space.s) {
                        SymbolBadge(symbol: t.symbol, color: t.color, size: 36)
                        Text(t.title).font(.fa(.subheadline, weight: .bold)).foregroundStyle(.primary)
                        Text(t.subtitle).font(.fa(.caption2)).foregroundStyle(.secondary).lineLimit(2)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .card(padding: DS.Space.m + 2, radius: DS.Radius.tile)
                }
                .buttonStyle(PressableStyle())
            }
        }
    }
}
