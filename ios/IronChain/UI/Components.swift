import SwiftUI

/// A List page that loads one response and shows loading, empty, error and offline states,
/// pull-to-refresh, and when the data was fetched. Reloads whenever id changes.
struct Loader<T, Content: View>: View {
    let id: String
    let load: () async throws -> Loaded<T>
    let isEmpty: (T) -> Bool
    let emptyTitle: String
    let emptyHint: String?
    let header: AnyView?
    let content: (T) -> Content

    @Environment(AppSession.self) private var session
    @State private var state: LoadState<T> = .loading
    @State private var lastLoaded: Loaded<T>?

    init(id: String,
         emptyTitle: String = "داده‌ای برای نمایش نیست",
         emptyHint: String? = nil,
         isEmpty: @escaping (T) -> Bool = { _ in false },
         header: AnyView? = nil,
         load: @escaping () async throws -> Loaded<T>,
         @ViewBuilder content: @escaping (T) -> Content) {
        self.id = id
        self.load = load
        self.isEmpty = isEmpty
        self.emptyTitle = emptyTitle
        self.emptyHint = emptyHint
        self.header = header
        self.content = content
    }

    var body: some View {
        List {
            if let header { header }
            switch state {
            case .loading:
                if let last = lastLoaded {
                    // Keep showing the previous data while new data loads (like keepPreviousData).
                    statusRow(last, loading: true)
                    content(last.value)
                } else {
                    Section {
                        HStack(spacing: 12) {
                            ProgressView()
                            Text("در حال دریافت داده…").foregroundStyle(.secondary)
                        }
                        .frame(maxWidth: .infinity, minHeight: 120)
                    }
                }
            case let .failed(message, status):
                Section {
                    ContentUnavailableView {
                        Label(status == 403 ? "دسترسی ندارید" : "دریافت داده ناموفق بود", systemImage: status == 403 ? "lock" : "wifi.exclamationmark")
                    } description: {
                        Text(message)
                    } actions: {
                        Button("تلاش دوباره") { Task { await reload() } }
                            .buttonStyle(.borderedProminent)
                    }
                }
            case let .loaded(l):
                statusRow(l, loading: false)
                if isEmpty(l.value) {
                    Section {
                        ContentUnavailableView {
                            Label(emptyTitle, systemImage: "tray")
                        } description: {
                            if let emptyHint { Text(emptyHint) }
                        }
                    }
                } else {
                    content(l.value)
                }
            }
        }
        .listStyle(.insetGrouped)
        .refreshable { await reload() }
        .task(id: id) { await reload() }
    }

    @ViewBuilder
    private func statusRow(_ l: Loaded<T>, loading: Bool) -> some View {
        Section {
            DataStatusRow(fetchedAt: l.fetchedAt, fromCache: l.fromCache, liveError: l.liveError, loading: loading, demo: session.isDemo)
        }
        .listRowBackground(Color.clear)
        .listRowInsets(EdgeInsets(top: 0, leading: 4, bottom: 0, trailing: 4))
    }

    private func reload() async {
        if case .loaded(let l) = state { lastLoaded = l }
        state = .loading
        do {
            let l = try await load()
            state = .loaded(l)
            lastLoaded = l
        } catch is CancellationError {
            // A newer load replaced this one.
        } catch {
            if (error as? URLError)?.code == .cancelled { return }
            let api = APIError.from(error)
            state = .failed(api.errorDescription ?? "خطا", api.status)
        }
    }
}

enum LoadState<T> {
    case loading
    case loaded(Loaded<T>)
    case failed(String, Int?)
}

/// «به‌روزرسانی: ۵ دقیقه پیش» or the offline note when a cached copy is shown.
struct DataStatusRow: View {
    let fetchedAt: Date
    let fromCache: Bool
    let liveError: String?
    let loading: Bool
    let demo: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 6) {
                if loading { ProgressView().controlSize(.mini) }
                if fromCache {
                    Image(systemName: "icloud.slash").foregroundStyle(.orange)
                    Text("آفلاین — نسخه ذخیره‌شده از " + Jalali.display(fetchedAt))
                        .foregroundStyle(.orange)
                } else {
                    Image(systemName: "clock")
                    Text("دریافت: " + Jalali.relative(fetchedAt))
                }
                Spacer()
                if demo {
                    Text("داده نمونه").font(.fa(.caption2, weight: .bold))
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(Color.orange.opacity(0.18), in: Capsule())
                }
            }
            if fromCache, let liveError {
                Text(liveError).foregroundStyle(.secondary)
            }
        }
        .font(.fa(.caption))
        .foregroundStyle(.secondary)
    }
}

/// Last date per source with a status symbol (the web FreshnessStrip).
struct FreshnessStrip: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        if let meta = session.meta {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 14) {
                    Text("آخرین داده:").foregroundStyle(.secondary)
                    ForEach(meta.freshness) { f in
                        HStack(spacing: 4) {
                            StatusDot(status: f.status)
                            Text(f.nameFa)
                            Text(f.lastDate.map { Fmt.jDate($0) } ?? "بدون داده").foregroundStyle(.secondary)
                        }
                        .accessibilityElement(children: .combine)
                    }
                }
                .font(.fa(.caption))
            }
        }
    }
}

/// A tappable summary of the active global controls that opens the filter sheet.
struct FilterSummary: View {
    @Environment(AppSession.self) private var session
    let show: Set<FilterKind>
    @Binding var presented: Bool
    var body: some View {
        Button { presented = true } label: {
            HStack {
                Image(systemName: "line.3.horizontal.decrease.circle")
                Text(session.params.summary(session.meta, show: show))
                    .multilineTextAlignment(.leading)
                    .lineLimit(2)
                Spacer()
                Image(systemName: "chevron.left").foregroundStyle(.tertiary)
            }
            .font(.fa(.subheadline))
        }
        .tint(.primary)
    }
}

/// The page header used by data pages: freshness strip and the filter summary.
struct PageHeader: View {
    let show: Set<FilterKind>
    @Binding var filtersPresented: Bool
    var body: some View {
        Section {
            FreshnessStrip()
            if !show.isEmpty { FilterSummary(show: show, presented: $filtersPresented) }
        }
    }
}

/// The web Controls panel as a native sheet.
struct FilterSheet: View {
    @Environment(AppSession.self) private var session
    @Environment(\.dismiss) private var dismiss
    let show: Set<FilterKind>

    var body: some View {
        @Bindable var p = session.params
        let meta = session.meta
        let months = session.months
        NavigationStack {
            Form {
                if show.contains(.unit) {
                    Section("واحد") {
                        Picker("واحد", selection: $p.unit) {
                            Text(Fmt.unitLabel["rial"] ?? "").tag("rial")
                            Text(Fmt.unitLabel["usd"] ?? "").tag("usd")
                        }
                        .pickerStyle(.segmented)
                    }
                }
                if show.contains(.source), let meta {
                    Section("منبع قیمت") {
                        Picker("منبع قیمت", selection: $p.source) {
                            ForEach(meta.sources) { s in Text(s.nameFa).tag(s.code) }
                        }
                        .pickerStyle(.segmented)
                    }
                }
                if show.contains(.range), !months.isEmpty {
                    Section("بازه") {
                        Picker("بازه سریع", selection: Binding(
                            get: { p.activePreset(meta) ?? -1 },
                            set: { p.applyPreset($0, meta: meta) })) {
                            Text("۱۲ ماه").tag(12)
                            Text("۳ سال").tag(GlobalParams.defaultRangeMonths)
                            Text("۵ سال").tag(60)
                            Text("همه").tag(0)
                            if p.activePreset(meta) == nil { Text("دلخواه").tag(-1) }
                        }
                        .pickerStyle(.segmented)
                        Picker("از ماه", selection: Binding(
                            get: { p.effectiveFrom(meta) ?? months[0] },
                            set: { p.from = $0 })) {
                            ForEach(months.reversed(), id: \.self) { m in
                                Text(Fmt.jDate(m)).tag(m)
                                    .disabled(m > (p.effectiveTo(meta) ?? m))
                            }
                        }
                        Picker("تا ماه", selection: Binding(
                            get: { p.effectiveTo(meta) ?? months[months.count - 1] },
                            set: { p.to = $0 })) {
                            ForEach(months.reversed(), id: \.self) { m in
                                Text(Fmt.jDate(m)).tag(m)
                                    .disabled(m < (p.effectiveFrom(meta) ?? m))
                            }
                        }
                    }
                }
                if show.contains(.ref) {
                    Section("شمش مرجع") {
                        Picker("شمش مرجع", selection: $p.ref) {
                            ForEach(Fmt.refCodes, id: \.self) { c in Text(Fmt.refLabel[c] ?? c).tag(c) }
                        }
                        .pickerStyle(.inline)
                        .labelsHidden()
                    }
                }
                if show.contains(.method) {
                    Section("روش هزینه انرژی") {
                        Picker("روش هزینه انرژی", selection: $p.method) {
                            Text(Fmt.methodLabel["norm"] ?? "").tag("norm")
                            Text(Fmt.methodLabel["actual"] ?? "").tag("actual")
                        }
                        .pickerStyle(.segmented)
                    }
                }
                Section {
                    Button("بازگشت به پیش‌فرض‌ها", role: .destructive) {
                        p.unit = "rial"; p.source = "ime"; p.from = nil; p.to = nil
                        p.ref = "codal_domestic"; p.method = "norm"
                    }
                }
            }
            .navigationTitle("فیلترها")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("تمام") { dismiss() } }
            }
        }
        .presentationDetents([.medium, .large])
    }
}

/// Toolbar button + sheet for the global filters.
struct FiltersToolbar: ViewModifier {
    let show: Set<FilterKind>
    @Binding var presented: Bool
    func body(content: Content) -> some View {
        content
            .toolbar {
                if !show.isEmpty {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button { presented = true } label: {
                            Label("فیلترها", systemImage: "line.3.horizontal.decrease.circle")
                        }
                    }
                }
            }
            .sheet(isPresented: $presented) { FilterSheet(show: show) }
    }
}

extension View {
    func filters(_ show: Set<FilterKind>, presented: Binding<Bool>) -> some View {
        modifier(FiltersToolbar(show: show, presented: presented))
    }
}

/// A label + value row used in tables (value stays LTR-safe and monospaced digits).
struct ValueRow: View {
    let title: String
    let value: String
    var unit: String? = nil
    var color: Color = .primary
    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).foregroundStyle(.secondary)
            Spacer(minLength: 12)
            Text(value).foregroundStyle(color).monospacedDigit()
            if let unit { Text(unit).font(.fa(.caption)).foregroundStyle(.secondary) }
        }
        .accessibilityElement(children: .combine)
    }
}

/// A KPI tile for the overview.
struct KPITile: View {
    let title: String
    let value: String
    var unit: String? = nil
    var foot: String? = nil
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.fa(.caption)).foregroundStyle(.secondary).lineLimit(2)
            Text(value).font(.fa(.title3, weight: .bold)).monospacedDigit().minimumScaleFactor(0.6).lineLimit(1)
            if let unit { Text(unit).font(.fa(.caption2)).foregroundStyle(.secondary) }
            if let foot { Text(foot).font(.fa(.caption2)).foregroundStyle(.tertiary) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(12)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 12))
        .accessibilityElement(children: .combine)
    }
}

/// A search field + filter row for long native lists.
struct SearchFieldRow: View {
    let prompt: String
    @Binding var text: String
    var body: some View {
        HStack {
            Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
            TextField(prompt, text: $text)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            if !text.isEmpty {
                Button { text = "" } label: { Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary) }
                    .buttonStyle(.plain)
                    .accessibilityLabel("پاک کردن")
            }
        }
    }
}

/// Values for a month table: the last non-nil index of an array.
func lastIndex(_ a: [Double?]) -> Int? { a.lastIndex { $0 != nil } }
