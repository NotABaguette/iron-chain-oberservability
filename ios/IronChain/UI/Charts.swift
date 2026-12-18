import SwiftUI
import Charts

struct ChartSeries: Identifiable {
    let id: String
    let name: String
    let values: [Double?]
    var color: Color? = nil
}

private struct ChartPoint: Identifiable {
    let id: Int
    let x: String
    let series: String
    let name: String
    let value: Double
}

private func niceDomain(_ values: [Double], log: Bool, includeZero: Bool = false) -> ClosedRange<Double> {
    guard var lo = values.min(), var hi = values.max() else { return 0...1 }
    if includeZero { lo = min(lo, 0); hi = max(hi, 0) }
    if lo == hi { lo -= abs(lo) * 0.1 + 1; hi += abs(hi) * 0.1 + 1 }
    let pad = (hi - lo) * 0.08
    if log {
        lo = max(lo * 0.92, 1e-9)
        hi = hi * 1.06
    } else {
        lo = includeZero && lo >= 0 ? 0 : lo - pad
        hi += pad
    }
    return lo...hi
}

/// Evenly spaced category labels so the axis never crowds (about four labels).
func axisTicks(_ x: [String], target: Int = 4) -> [String] {
    guard x.count > target else { return x }
    let step = max(1, Int((Double(x.count - 1) / Double(target - 1)).rounded(.up)))
    var out: [String] = []
    var i = 0
    while i < x.count { out.append(x[i]); i += step }
    if let last = x.last, out.last != last {
        if out.count > 1 && x.count - 1 - (x.firstIndex(of: out[out.count - 1]) ?? 0) < step / 2 { out.removeLast() }
        out.append(last)
    }
    return out
}

/// Interactive time-series chart: monotone lines, gradient area (single series), drag to scrub
/// with a lollipop rule, value bubble and selection haptics. Time runs left → right (finance convention).
struct ScrubChart: View {
    let x: [String]
    let series: [ChartSeries]
    var format: (Double) -> String
    var height: CGFloat = 230
    var log = false
    var rules: [(String, Double)] = []
    var band: (Double, Double)? = nil
    var showLegend = true
    var onSelect: ((String?) -> Void)? = nil

    @State private var selected: String?

    private var single: Bool { series.count == 1 }

    private func color(_ i: Int) -> Color { series[i].color ?? DS.Palette.series(i) }

    private var points: [ChartPoint] {
        var out: [ChartPoint] = []
        for (si, s) in series.enumerated() {
            for (i, v) in s.values.enumerated() where i < x.count {
                if let v, !log || v > 0 {
                    out.append(ChartPoint(id: si * 100_000 + i, x: x[i], series: s.id, name: s.name, value: v))
                }
            }
        }
        return out
    }

    var body: some View {
        let pts = points
        var all = pts.map(\.value) + rules.map { $0.1 }
        if let band { all += [band.0, band.1] }
        let domain = niceDomain(all, log: log)
        let names = series.map(\.name)
        let colors = series.indices.map { color($0) }
        return VStack(alignment: .leading, spacing: DS.Space.s) {
            if showLegend && !single { legend }
            LTR {
                chart(pts, domain: domain)
                    .chartForegroundStyleScale(domain: names, range: colors)
            }
            .frame(height: height)
        }
        .sensoryFeedback(.selection, trigger: selected)
        .onChange(of: selected) { _, v in onSelect?(v) }
    }

    @ChartContentBuilder
    private func marks(_ pts: [ChartPoint], domain: ClosedRange<Double>) -> some ChartContent {
        if let band, let f = x.first, let l = x.last {
            RectangleMark(xStart: .value("ماه", f), xEnd: .value("ماه", l),
                          yStart: .value("حداقل", band.0), yEnd: .value("حداکثر", band.1))
                .foregroundStyle(DS.Palette.up.opacity(0.10))
        }
        ForEach(Array(rules.enumerated()), id: \.offset) { _, r in
            RuleMark(y: .value(r.0, r.1))
                .foregroundStyle(DS.Palette.up.opacity(0.8))
                .lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 3]))
                .annotation(position: .top, alignment: .leading) {
                    Text(r.0 + " " + format(r.1)).font(.fa(.caption2)).foregroundStyle(DS.Palette.up)
                }
        }
        if single && !log {
            ForEach(pts) { p in
                AreaMark(x: .value("ماه", p.x), yStart: .value("پایه", domain.lowerBound), yEnd: .value("مقدار", p.value))
                    .interpolationMethod(.monotone)
                    .foregroundStyle(LinearGradient(colors: [color(0).opacity(0.28), color(0).opacity(0.0)], startPoint: .top, endPoint: .bottom))
            }
        }
        ForEach(pts) { p in
            LineMark(x: .value("ماه", p.x), y: .value("مقدار", p.value), series: .value("سری", p.series))
                .interpolationMethod(.monotone)
                .lineStyle(StrokeStyle(lineWidth: single ? 2.4 : 2, lineCap: .round, lineJoin: .round))
                .foregroundStyle(by: .value("سری", p.name))
                .accessibilityLabel(Fmt.jDate(p.x))
                .accessibilityValue(p.name + " " + format(p.value))
        }
        if let sel = selected {
            RuleMark(x: .value("ماه", sel))
                .foregroundStyle(Color.secondary.opacity(0.45))
                .lineStyle(StrokeStyle(lineWidth: 1))
                .annotation(position: .top, spacing: 6, overflowResolution: .init(x: .fit(to: .chart), y: .disabled)) {
                    bubble(sel)
                }
            ForEach(pts.filter { $0.x == sel }) { p in
                PointMark(x: .value("ماه", p.x), y: .value("مقدار", p.value))
                    .symbolSize(90)
                    .foregroundStyle(by: .value("سری", p.name))
            }
        }
    }

    private func chart(_ pts: [ChartPoint], domain: ClosedRange<Double>) -> some View {
        Chart { marks(pts, domain: domain) }
            .chartYScale(domain: domain, type: log ? .log : .linear)
            .chartXScale(domain: x)
            .chartLegend(.hidden)
            .chartXSelection(value: $selected)
            .chartXAxis {
                AxisMarks(values: axisTicks(x)) { v in
                    AxisGridLine().foregroundStyle(DS.Palette.stroke)
                    AxisValueLabel {
                        if let s = v.as(String.self) { Text(Fmt.axis(s)).font(.fa(.caption2)) }
                    }
                }
            }
            .chartYAxis {
                AxisMarks(position: .trailing, values: .automatic(desiredCount: 4)) { v in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [3, 3])).foregroundStyle(DS.Palette.stroke)
                    AxisValueLabel {
                        if let d = v.as(Double.self) { Text(format(d)).font(.fa(.caption2)) }
                    }
                }
            }
            .chartPlotStyle { $0.padding(.top, selected == nil ? 0 : 4) }
            .animation(DS.Motion.reduce ? nil : DS.Motion.smooth, value: x)
    }

    private func bubble(_ sel: String) -> some View {
        VStack(alignment: .trailing, spacing: 3) {
            Text(Fmt.jDate(sel)).font(.fa(.caption2, weight: .medium)).foregroundStyle(.secondary)
            ForEach(Array(series.enumerated()), id: \.offset) { i, s in
                if let idx = x.firstIndex(of: sel), idx < s.values.count, let v = s.values[idx] {
                    HStack(spacing: 5) {
                        Text(format(v)).font(.fa(.caption, weight: .bold)).monospacedDigit()
                        if !single {
                            Text(s.name).font(.fa(.caption2)).foregroundStyle(.secondary)
                            Circle().fill(color(i)).frame(width: 7, height: 7)
                        }
                    }
                }
            }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .padding(.horizontal, 10).padding(.vertical, 7)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .shadow(color: .black.opacity(0.12), radius: 8, y: 3)
    }

    private var legend: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: DS.Space.m) {
                ForEach(Array(series.enumerated()), id: \.offset) { i, s in
                    HStack(spacing: 5) {
                        Capsule().fill(color(i)).frame(width: 12, height: 4)
                        Text(s.name).font(.fa(.caption, weight: .medium))
                        if let li = lastIndex(s.values), let v = s.values[li] {
                            Text(format(v)).font(.fa(.caption)).foregroundStyle(.secondary).monospacedDigit()
                        }
                    }
                    .accessibilityElement(children: .combine)
                }
            }
        }
    }
}

/// Minimal trend line with a soft gradient — for cards and tiles.
struct Sparkline: View {
    let values: [Double?]
    var color: Color? = nil
    var height: CGFloat = 34
    var lineWidth: CGFloat = 1.8

    var body: some View {
        let pts: [IndexedValue] = values.enumerated().compactMap { i, v in v.map { IndexedValue(id: i, value: $0) } }
        let vals = pts.map(\.value)
        let lo = vals.min() ?? 0, hi = vals.max() ?? 1
        let span = hi - lo
        let domain = span == 0 ? (lo - 1)...(hi + 1) : (lo - span * 0.1)...(hi + span * 0.1)
        let trend = (vals.last ?? 0) >= (vals.first ?? 0)
        let c = color ?? (trend ? DS.Palette.up : DS.Palette.down)
        return Chart {
            ForEach(pts) { p in
                AreaMark(x: .value("i", p.id), yStart: .value("پایه", domain.lowerBound), yEnd: .value("v", p.value))
                    .interpolationMethod(.monotone)
                    .foregroundStyle(LinearGradient(colors: [c.opacity(0.25), c.opacity(0)], startPoint: .top, endPoint: .bottom))
                LineMark(x: .value("i", p.id), y: .value("v", p.value))
                    .interpolationMethod(.monotone)
                    .lineStyle(StrokeStyle(lineWidth: lineWidth, lineCap: .round))
                    .foregroundStyle(c)
            }
        }
        .chartXAxis(.hidden)
        .chartYAxis(.hidden)
        .chartLegend(.hidden)
        .chartYScale(domain: domain)
        .chartXScale(domain: 0...max(1, values.count - 1))
        .frame(height: height)
        .environment(\.layoutDirection, .leftToRight)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

struct IndexedValue: Identifiable {
    let id: Int
    let value: Double
}

struct LabeledValue: Identifiable {
    let id: String
    let value: Double
}

struct BarPoint: Identifiable {
    let group: String
    let label: String
    let index: Int
    let value: Double
    var id: String { group + "|" + String(index) }
}

/// Grouped bars (e.g. months × years) with touch selection and a value bubble.
struct GroupedBarChart: View {
    let labels: [String]
    let points: [BarPoint]
    var format: (Double) -> String
    var height: CGFloat = 220
    var fullLabel: ((String) -> String)? = nil

    @State private var selected: String?

    var body: some View {
        let groups = Array(Set(points.map(\.group))).sorted()
        let colors = groups.indices.map { i in DS.Palette.series(i + max(0, 3 - groups.count)) }
        return LTR {
            Chart {
                ForEach(points) { p in
                    BarMark(x: .value("ماه", p.label), y: .value("مقدار", p.value), width: .ratio(0.8))
                        .position(by: .value("سال", p.group))
                        .foregroundStyle(by: .value("سال", Fmt.faDigits(p.group)))
                        .cornerRadius(3)
                        .opacity(selected == nil || selected == p.label ? 1 : 0.35)
                        .accessibilityLabel(Fmt.faDigits(p.group) + " " + (fullLabel?(p.label) ?? p.label))
                        .accessibilityValue(format(p.value))
                }
                if let sel = selected {
                    RuleMark(x: .value("ماه", sel))
                        .foregroundStyle(.clear)
                        .annotation(position: .top, spacing: 2, overflowResolution: .init(x: .fit(to: .chart), y: .disabled)) {
                            bubble(sel, groups: groups, colors: colors)
                        }
                }
            }
            .chartXScale(domain: labels)
            .chartXSelection(value: $selected)
            .chartForegroundStyleScale(domain: groups.map { Fmt.faDigits($0) }, range: colors)
            .chartLegend(position: .top, alignment: .trailing, spacing: 8) {
                HStack(spacing: 12) {
                    ForEach(Array(groups.enumerated()), id: \.offset) { i, g in
                        HStack(spacing: 4) {
                            RoundedRectangle(cornerRadius: 2).fill(colors[i]).frame(width: 10, height: 10)
                            Text(Fmt.faDigits(g)).font(.fa(.caption2))
                        }
                    }
                }
            }
            .chartXAxis {
                AxisMarks(values: labels) { v in
                    AxisValueLabel {
                        if let s = v.as(String.self) { Text(s).font(.fa(.caption2)) }
                    }
                }
            }
            .chartYAxis {
                AxisMarks(position: .trailing, values: .automatic(desiredCount: 4)) { v in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [3, 3])).foregroundStyle(DS.Palette.stroke)
                    AxisValueLabel {
                        if let d = v.as(Double.self) { Text(format(d)).font(.fa(.caption2)) }
                    }
                }
            }
            .frame(height: height)
        }
        .sensoryFeedback(.selection, trigger: selected)
    }

    private func bubble(_ sel: String, groups: [String], colors: [Color]) -> some View {
        VStack(alignment: .trailing, spacing: 3) {
            Text(fullLabel?(sel) ?? sel).font(.fa(.caption2, weight: .medium)).foregroundStyle(.secondary)
            ForEach(Array(groups.enumerated()), id: \.offset) { i, g in
                if let p = points.first(where: { $0.group == g && $0.label == sel }) {
                    HStack(spacing: 5) {
                        Text(format(p.value)).font(.fa(.caption, weight: .bold)).monospacedDigit()
                        Text(Fmt.faDigits(g)).font(.fa(.caption2)).foregroundStyle(.secondary)
                        Circle().fill(colors[i]).frame(width: 7, height: 7)
                    }
                }
            }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .padding(.horizontal, 10).padding(.vertical, 7)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .shadow(color: .black.opacity(0.12), radius: 8, y: 3)
    }
}

/// Single-series bars coloured by sign (e.g. the free / Nima gap).
struct SignedBarChart: View {
    let x: [String]
    let values: [Double?]
    var format: (Double) -> String
    var height: CGFloat = 150
    @State private var selected: String?

    var body: some View {
        let pts: [LabeledValue] = x.indices.compactMap { i in i < values.count ? values[i].map { LabeledValue(id: x[i], value: $0) } : nil }
        return LTR {
            Chart {
                ForEach(pts) { p in
                    BarMark(x: .value("ماه", p.id), y: .value("مقدار", p.value))
                        .foregroundStyle(p.value >= 0 ? DS.Palette.warn.gradient : DS.Palette.up.gradient)
                        .cornerRadius(2)
                        .opacity(selected == nil || selected == p.id ? 1 : 0.4)
                        .accessibilityLabel(Fmt.jDate(p.id))
                        .accessibilityValue(format(p.value))
                }
                if let sel = selected, let p = pts.first(where: { $0.id == sel }) {
                    RuleMark(x: .value("ماه", sel))
                        .foregroundStyle(.clear)
                        .annotation(position: .top, spacing: 2, overflowResolution: .init(x: .fit(to: .chart), y: .disabled)) {
                            VStack(spacing: 2) {
                                Text(Fmt.jDate(sel)).font(.fa(.caption2)).foregroundStyle(.secondary)
                                Text(format(p.value)).font(.fa(.caption, weight: .bold))
                            }
                            .padding(.horizontal, 8).padding(.vertical, 5)
                            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        }
                }
            }
            .chartXScale(domain: x)
            .chartXSelection(value: $selected)
            .chartXAxis {
                AxisMarks(values: axisTicks(x)) { v in
                    AxisValueLabel {
                        if let s = v.as(String.self) { Text(Fmt.axis(s)).font(.fa(.caption2)) }
                    }
                }
            }
            .chartYAxis {
                AxisMarks(position: .trailing, values: .automatic(desiredCount: 3)) { v in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [3, 3])).foregroundStyle(DS.Palette.stroke)
                    AxisValueLabel {
                        if let d = v.as(Double.self) { Text(format(d)).font(.fa(.caption2)) }
                    }
                }
            }
            .frame(height: height)
        }
        .sensoryFeedback(.selection, trigger: selected)
    }
}
