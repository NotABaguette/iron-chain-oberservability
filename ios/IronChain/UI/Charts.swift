import Charts
import SwiftUI

struct ChartSeries: Identifiable {
    let id: String
    let name: String
    let values: [Double?]
}

private struct ChartPoint: Identifiable {
    let series: String
    let index: Int
    let value: Double
    var id: String { series + "#" + String(index) }
}

/// A line chart over Jalali months/days with touch selection (drag to scrub), optional log scale
/// and optional horizontal reference lines (e.g. an official ratio band).
/// Time runs left to right, as in the web charts.
struct LineSeriesChart: View {
    let x: [String]
    let series: [ChartSeries]
    var format: (Double) -> String = { Fmt.num($0, digits: 1) }
    var log = false
    var rules: [(String, Double)] = []
    var height: CGFloat = 240
    var showLegend = true

    @State private var selected: Int?

    private var points: [ChartPoint] {
        var out: [ChartPoint] = []
        for s in series {
            for (i, v) in s.values.enumerated() {
                if let v, v.isFinite, !(log && v <= 0) { out.append(ChartPoint(series: s.name, index: i, value: v)) }
            }
        }
        return out
    }

    var body: some View {
        let pts = points
        if pts.isEmpty {
            Text("داده‌ای برای رسم نیست").foregroundStyle(.secondary).frame(maxWidth: .infinity, minHeight: 80)
        } else {
            VStack(alignment: .leading, spacing: 6) {
                selectionHeader
                chart(pts)
            }
        }
    }

    @ViewBuilder
    private var selectionHeader: some View {
        if let i = selected, x.indices.contains(i) {
            VStack(alignment: .leading, spacing: 2) {
                Text(Fmt.jDate(x[i])).font(.fa(.caption, weight: .bold))
                ForEach(series) { s in
                    let v = i < s.values.count ? s.values[i] : nil
                    HStack(spacing: 4) {
                        Text(s.name).foregroundStyle(.secondary)
                        Spacer()
                        Text(v.map(format) ?? Fmt.dash).monospacedDigit()
                    }
                    .font(.fa(.caption))
                }
            }
            .padding(8)
            .background(.background.secondary, in: RoundedRectangle(cornerRadius: 8))
        } else {
            Text("برای دیدن مقدار، روی نمودار انگشت بکشید")
                .font(.fa(.caption2)).foregroundStyle(.tertiary)
        }
    }

    private func chart(_ pts: [ChartPoint]) -> some View {
        Chart {
            ForEach(rules.indices, id: \.self) { r in
                RuleMark(y: .value(rules[r].0, rules[r].1))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 3]))
                    .foregroundStyle(.green.opacity(0.7))
                    .annotation(position: .top, alignment: .leading) {
                        Text(rules[r].0 + " " + format(rules[r].1)).font(.fa(.caption2)).foregroundStyle(.green)
                    }
            }
            ForEach(pts) { p in
                LineMark(x: .value("زمان", p.index), y: .value("مقدار", p.value))
                    .foregroundStyle(by: .value("سری", p.series))
                    .interpolationMethod(.monotone)
            }
            if let i = selected, x.indices.contains(i) {
                RuleMark(x: .value("زمان", i))
                    .foregroundStyle(.secondary.opacity(0.6))
                ForEach(pts.filter { $0.index == i }) { p in
                    PointMark(x: .value("زمان", p.index), y: .value("مقدار", p.value))
                        .foregroundStyle(by: .value("سری", p.series))
                        .symbolSize(40)
                }
            }
        }
        .chartXSelection(value: $selected)
        .chartXScale(domain: 0...max(x.count - 1, 1))
        .chartYScale(type: log ? .log : .linear)
        .chartXAxis {
            AxisMarks(values: .automatic(desiredCount: 4)) { v in
                AxisGridLine()
                AxisValueLabel {
                    if let i = v.as(Int.self), x.indices.contains(i) {
                        Text(Fmt.jShort(x[i])).font(.fa(.caption2))
                    }
                }
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading) { v in
                AxisGridLine()
                AxisValueLabel {
                    if let d = v.as(Double.self) { Text(format(d)).font(.fa(.caption2)) }
                }
            }
        }
        .chartLegend(showLegend && series.count > 1 ? .visible : .hidden)
        .frame(height: height)
        .environment(\.layoutDirection, .leftToRight)
        .accessibilityLabel("نمودار " + series.map(\.name).joined(separator: "، "))
    }
}

struct BarPoint: Identifiable {
    let group: String
    let label: String
    let index: Int
    let value: Double
    var id: String { group + "#" + String(index) }
}

/// Grouped bars (e.g. months of several years) on a categorical axis, with touch selection.
struct GroupedBarChart: View {
    let labels: [String]
    let points: [BarPoint]
    var format: (Double) -> String = { Fmt.num($0) }
    var height: CGFloat = 240
    @State private var selected: String?

    var body: some View {
        if points.isEmpty {
            Text("داده‌ای برای رسم نیست").foregroundStyle(.secondary).frame(maxWidth: .infinity, minHeight: 80)
        } else {
            VStack(alignment: .leading, spacing: 6) {
                if let sel = selected {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(sel).font(.fa(.caption, weight: .bold))
                        ForEach(points.filter { $0.label == sel }) { p in
                            HStack {
                                Text(Fmt.faDigits(p.group)).foregroundStyle(.secondary)
                                Spacer()
                                Text(format(p.value)).monospacedDigit()
                            }
                            .font(.fa(.caption))
                        }
                    }
                    .padding(8)
                    .background(.background.secondary, in: RoundedRectangle(cornerRadius: 8))
                }
                Chart(points) { p in
                    BarMark(x: .value("ماه", p.label), y: .value("مقدار", p.value))
                        .foregroundStyle(by: .value("گروه", Fmt.faDigits(p.group)))
                        .position(by: .value("گروه", p.group))
                        .opacity(selected == nil || selected == p.label ? 1 : 0.4)
                }
                .chartXSelection(value: $selected)
                .chartXScale(domain: labels)
                .chartXAxis {
                    AxisMarks { v in
                        AxisValueLabel {
                            if let s = v.as(String.self) { Text(s).font(.fa(.caption2)) }
                        }
                    }
                }
                .chartYAxis {
                    AxisMarks(position: .leading) { v in
                        AxisGridLine()
                        AxisValueLabel { if let d = v.as(Double.self) { Text(format(d)).font(.fa(.caption2)) } }
                    }
                }
                .frame(height: height)
                .environment(\.layoutDirection, .leftToRight)
            }
        }
    }
}
