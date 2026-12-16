import SwiftUI

// MARK: - Loading state

enum LoadState<T> {
    case loading
    case loaded(Loaded<T>)
    case failed(String, Int?)
}

/// Shared fetch logic for list and card screens.
@MainActor
func performLoad<T>(_ load: () async throws -> Loaded<T>) async -> LoadState<T>? {
    do {
        return .loaded(try await load())
    } catch is CancellationError {
        return nil
    } catch {
        if (error as? URLError)?.code == .cancelled { return nil }
        let api = APIError.from(error)
        return .failed(api.errorDescription ?? "خطا", api.status)
    }
}

/// Card-based screen: header (always shown), freshness pill, skeleton → content / empty / error.
struct DataScreen<T, Content: View>: View {
    let id: String
    let load: () async throws -> Loaded<T>
    let isEmpty: (T) -> Bool
    let emptyTitle: String
    let emptyHint: String?
    let emptySymbol: String
    let header: AnyView?
    let content: (T) -> Content

    @Environment(AppSession.self) private var session
    @State private var state: LoadState<T> = .loading
    @State private var lastLoaded: Loaded<T>?

    init(id: String,
         emptyTitle: String = "داده‌ای برای نمایش نیست",
         emptyHint: String? = nil,
         emptySymbol: String = "chart.line.text.clipboard",
         isEmpty: @escaping (T) -> Bool = { _ in false },
         header: AnyView? = nil,
         load: @escaping () async throws -> Loaded<T>,
         @ViewBuilder content: @escaping (T) -> Content) {
        self.id = id
        self.load = load
        self.isEmpty = isEmpty
        self.emptyTitle = emptyTitle
        self.emptyHint = emptyHint
        self.emptySymbol = emptySymbol
        self.header = header
        self.content = content
    }

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: DS.Space.l) {
                if let header { header }
                stateContent
            }
            .padding(.horizontal, DS.Space.l)
            .padding(.top, DS.Space.xs)
            .padding(.bottom, DS.Space.xxxl)
        }
        .scrollDismissesKeyboard(.interactively)
        .canvasBackground()
        .refreshable { await reload() }
        .task(id: id) { await reload() }
    }

    @ViewBuilder
    private var stateContent: some View {
        switch state {
        case .loading:
            if let last = lastLoaded {
                DataStatusPill(loaded: last, loading: true, demo: session.isDemo)
                content(last.value)
            } else {
                SkeletonStack()
            }
        case let .failed(message, status):
            StateView.failure(message: message, status: status) { Task { await reload() } }
                .card()
        case let .loaded(l):
            DataStatusPill(loaded: l, loading: false, demo: session.isDemo)
            if isEmpty(l.value) {
                StateView(symbol: emptySymbol, title: emptyTitle, message: emptyHint).card()
            } else {
                content(l.value)
                    .transition(.opacity.combined(with: .offset(y: 8)))
            }
        }
    }

    private func reload() async {
        if case .loaded(let l) = state { lastLoaded = l }
        state = .loading
        if let s = await performLoad(load) {
            DS.Motion.animate(DS.Motion.smooth) { state = s }
            if case .loaded(let l) = s { lastLoaded = l }
        }
    }
}

/// List-based screen (admin, letters): same states, grouped list styling on the canvas.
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
                    statusRow(last, loading: true)
                    content(last.value)
                } else {
                    Section { SkeletonRows() }
                }
            case let .failed(message, status):
                Section {
                    StateView.failure(message: message, status: status) { Task { await reload() } }
                }
            case let .loaded(l):
                statusRow(l, loading: false)
                if isEmpty(l.value) {
                    Section { StateView(symbol: "tray", title: emptyTitle, message: emptyHint) }
                } else {
                    content(l.value)
                }
            }
        }
        .listStyle(.insetGrouped)
        .listSectionSpacing(.compact)
        .scrollContentBackground(.hidden)
        .canvasBackground()
        .refreshable { await reload() }
        .task(id: id) { await reload() }
    }

    @ViewBuilder
    private func statusRow(_ l: Loaded<T>, loading: Bool) -> some View {
        Section {
            DataStatusPill(loaded: l, loading: loading, demo: session.isDemo)
        }
        .listRowBackground(Color.clear)
        .listRowInsets(EdgeInsets(top: 0, leading: 4, bottom: 0, trailing: 4))
    }

    private func reload() async {
        if case .loaded(let l) = state { lastLoaded = l }
        state = .loading
        if let s = await performLoad(load) {
            state = s
            if case .loaded(let l) = s { lastLoaded = l }
        }
    }
}

// MARK: - Status

struct DataStatusPill<T>: View {
    let loaded: Loaded<T>
    let loading: Bool
    let demo: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 6) {
                if loading {
                    ProgressView().controlSize(.mini)
                } else {
                    Image(systemName: loaded.fromCache ? "icloud.slash" : "checkmark.circle.fill")
                        .foregroundStyle(loaded.fromCache ? DS.Palette.warn : DS.Palette.up)
                }
                Text(loaded.fromCache ? "آفلاین · نسخه " + Jalali.display(loaded.fetchedAt) : "به‌روز · " + Jalali.relative(loaded.fetchedAt))
                    .foregroundStyle(loaded.fromCache ? DS.Palette.warn : .secondary)
                Spacer(minLength: 4)
                if demo {
                    Text("داده نمونه")
                        .font(.fa(.caption2, weight: .bold))
                        .padding(.horizontal, 8).padding(.vertical, 2)
                        .foregroundStyle(DS.Palette.ember)
                        .background(DS.Palette.ember.opacity(0.14), in: Capsule())
                }
            }
            if loaded.fromCache, let e = loaded.liveError {
                Text(e).foregroundStyle(.secondary).lineLimit(2)
            }
        }
        .font(.fa(.caption))
        .padding(.horizontal, DS.Space.xs)
        .accessibilityElement(children: .combine)
    }
}

struct FreshnessStrip: View {
    @Environment(AppSession.self) private var session
    var body: some View {
        if let meta = session.meta {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: DS.Space.s) {
                    ForEach(meta.freshness) { f in
                        HStack(spacing: 5) {
                            StatusDot(status: f.status)
                            Text(f.nameFa).font(.fa(.caption, weight: .semibold))
                            Text(f.lastDate.map { Fmt.jDate($0) } ?? "بدون داده")
                                .font(.fa(.caption)).foregroundStyle(.secondary)
                        }
                        .padding(.horizontal, 10).padding(.vertical, 6)
                        .background(DS.Palette.surface, in: Capsule())
                        .overlay(Capsule().strokeBorder(DS.Palette.stroke, lineWidth: 0.6))
                        .accessibilityElement(children: .combine)
                    }
                }
                .padding(.horizontal, DS.Space.l)
            }
            .padding(.horizontal, -DS.Space.l)
        }
    }
}

// MARK: - Empty / error

struct StateView: View {
    let symbol: String
    let title: String
    var message: String? = nil
    var tint: Color = DS.Palette.accent
    var actionTitle: String? = nil
    var action: (() -> Void)? = nil

    static func failure(message: String, status: Int?, retry: @escaping () -> Void) -> StateView {
        StateView(symbol: status == 403 ? "lock.fill" : "wifi.exclamationmark",
                  title: status == 403 ? "دسترسی ندارید" : "دریافت داده ناموفق بود",
                  message: message, tint: status == 403 ? DS.Palette.warn : DS.Palette.down,
                  actionTitle: "تلاش دوباره", action: retry)
    }

    var body: some View {
        VStack(spacing: DS.Space.m) {
            ZStack {
                Circle().fill(tint.opacity(0.10)).frame(width: 88, height: 88)
                Circle().fill(tint.opacity(0.16)).frame(width: 62, height: 62)
                Image(systemName: symbol)
                    .font(.system(size: 26, weight: .semibold))
                    .foregroundStyle(tint)
                    .symbolRenderingMode(.hierarchical)
            }
            .accessibilityHidden(true)
            Text(title)
                .font(.fa(.headline, weight: .bold))
                .multilineTextAlignment(.center)
            if let message {
                Text(message)
                    .font(.fa(.subheadline))
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }
            if let actionTitle, let action {
                Button(action: action) {
                    Text(actionTitle).font(.fa(.subheadline, weight: .bold)).padding(.horizontal, DS.Space.s)
                }
                .primaryButtonStyle()
                .padding(.top, DS.Space.xs)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, DS.Space.xl)
    }
}

// MARK: - Skeleton

struct Shimmer: ViewModifier {
    @State private var phase: CGFloat = -1
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    func body(content: Content) -> some View {
        content
            .overlay {
                if !reduceMotion {
                    GeometryReader { g in
                        LinearGradient(colors: [.clear, .white.opacity(0.35), .clear], startPoint: .leading, endPoint: .trailing)
                            .frame(width: g.size.width * 0.6)
                            .offset(x: phase * g.size.width * 1.4)
                    }
                    .mask(content)
                    .allowsHitTesting(false)
                }
            }
            .onAppear {
                guard !reduceMotion else { return }
                withAnimation(.linear(duration: 1.25).repeatForever(autoreverses: false)) { phase = 1 }
            }
    }
}

extension View {
    func shimmer() -> some View { modifier(Shimmer()) }
}

struct SkeletonBlock: View {
    var width: CGFloat? = nil
    var height: CGFloat
    var radius: CGFloat = 8
    var body: some View {
        RoundedRectangle(cornerRadius: radius, style: .continuous)
            .fill(DS.Palette.fill)
            .frame(width: width, height: height)
            .frame(maxWidth: width == nil ? .infinity : nil, alignment: .leading)
    }
}

struct SkeletonStack: View {
    var body: some View {
        VStack(alignment: .leading, spacing: DS.Space.l) {
            VStack(alignment: .leading, spacing: DS.Space.m) {
                SkeletonBlock(width: 120, height: 14)
                SkeletonBlock(width: 200, height: 34)
                SkeletonBlock(height: 170, radius: 14)
            }
            .card()
            HStack(spacing: DS.Space.m) {
                ForEach(0..<2, id: \.self) { _ in
                    VStack(alignment: .leading, spacing: DS.Space.s) {
                        SkeletonBlock(width: 70, height: 12)
                        SkeletonBlock(width: 110, height: 24)
                    }
                    .card(radius: DS.Radius.tile)
                }
            }
            VStack(alignment: .leading, spacing: DS.Space.m) {
                ForEach(0..<4, id: \.self) { _ in SkeletonBlock(height: 18) }
            }
            .card()
        }
        .shimmer()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("در حال دریافت داده")
    }
}

struct SkeletonRows: View {
    var body: some View {
        VStack(alignment: .leading, spacing: DS.Space.m) {
            ForEach(0..<5, id: \.self) { i in
                SkeletonBlock(width: i % 2 == 0 ? 220 : 160, height: 14)
                SkeletonBlock(height: 10)
            }
        }
        .padding(.vertical, DS.Space.s)
        .shimmer()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("در حال دریافت داده")
    }
}

// MARK: - Controls

struct SegmentItem<V: Hashable>: Identifiable {
    let value: V
    let title: String
    var id: V { value }
}

/// Segmented control: selection pill glides between items (matchedGeometryEffect) on a glass track.
struct SegmentedPills<V: Hashable>: View {
    let items: [SegmentItem<V>]
    @Binding var selection: V
    var stretch = true
    @Namespace private var ns

    var body: some View {
        HStack(spacing: 2) {
            ForEach(items) { item in
                let on = item.value == selection
                Button {
                    DS.Motion.animate(DS.Motion.spring) { selection = item.value }
                } label: {
                    Text(item.title)
                        .font(.fa(.subheadline, weight: on ? .bold : .medium))
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 7)
                        .frame(maxWidth: stretch ? .infinity : nil)
                        .foregroundStyle(on ? Color.white : Color.primary)
                        .background {
                            if on {
                                Capsule().fill(DS.Palette.accent)
                                    .matchedGeometryEffect(id: "pill", in: ns)
                            }
                        }
                        .contentShape(Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(on ? .isSelected : [])
            }
        }
        .padding(3)
        .glassCapsule(interactive: false)
        .sensoryFeedback(.selection, trigger: selection)
    }
}

/// Quick range picker bound to the global date range (3M / 6M / 1Y / 3Y / All).
struct RangePicker: View {
    @Environment(AppSession.self) private var session
    static let options: [SegmentItem<Int>] = [
        SegmentItem(value: 3, title: "۳ماه"),
        SegmentItem(value: 6, title: "۶ماه"),
        SegmentItem(value: 12, title: "۱سال"),
        SegmentItem(value: GlobalParams.defaultRangeMonths, title: "۳سال"),
        SegmentItem(value: 0, title: "همه"),
    ]
    var body: some View {
        let p = session.params
        let meta = session.meta
        SegmentedPills(items: Self.options, selection: Binding(
            get: { p.activePreset(meta) ?? -1 },
            set: { p.applyPreset($0, meta: meta) }))
            .accessibilityLabel("بازه زمانی")
    }
}

/// Horizontal chip selector (products, links, months).
struct ChipPicker<V: Hashable>: View {
    let items: [SegmentItem<V>]
    @Binding var selection: V
    var body: some View {
        ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: DS.Space.s) {
                    ForEach(items) { item in
                        let on = item.value == selection
                        Button {
                            DS.Motion.animate { selection = item.value }
                        } label: {
                            Text(item.title)
                                .font(.fa(.subheadline, weight: on ? .bold : .medium))
                                .padding(.horizontal, 14).padding(.vertical, 8)
                                .foregroundStyle(on ? Color.white : Color.primary)
                                .background(on ? AnyShapeStyle(DS.Palette.accent) : AnyShapeStyle(DS.Palette.surface), in: Capsule())
                                .overlay(Capsule().strokeBorder(on ? Color.clear : DS.Palette.stroke, lineWidth: 0.6))
                        }
                        .buttonStyle(.plain)
                        .id(item.value)
                        .accessibilityAddTraits(on ? .isSelected : [])
                    }
                }
                .padding(.horizontal, DS.Space.l)
            }
            .padding(.horizontal, -DS.Space.l)
            .sensoryFeedback(.selection, trigger: selection)
            .task {
                // Wait one layout pass so the selected chip exists, then bring it into view.
                try? await Task.sleep(for: .milliseconds(80))
                proxy.scrollTo(selection, anchor: .center)
            }
        }
    }
}

/// Compact menu-backed pill: "عنوان: مقدار ⌄".
struct MenuPill<V: Hashable>: View {
    let title: String
    let items: [SegmentItem<V>]
    @Binding var selection: V
    var showTitle = true
    var body: some View {
        Menu {
            Picker(title, selection: $selection) {
                ForEach(items) { Text($0.title).tag($0.value) }
            }
        } label: {
            HStack(spacing: 6) {
                if showTitle { Text(title).foregroundStyle(.secondary) }
                Text(items.first { $0.value == selection }?.title ?? "—").fontWeight(.semibold)
                Image(systemName: "chevron.down").font(.system(size: 10, weight: .bold)).foregroundStyle(.secondary)
            }
            .font(.fa(.subheadline))
            .lineLimit(1)
            .padding(.horizontal, 14).padding(.vertical, 9)
            .foregroundStyle(.primary)
            .glassCapsule()
        }
        .accessibilityLabel(title)
    }
}

// MARK: - Filters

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
                        Picker("از ماه", selection: Binding(
                            get: { p.effectiveFrom(meta) ?? months[0] },
                            set: { p.from = $0 })) {
                            ForEach(months.reversed(), id: \.self) { m in
                                Text(Fmt.jDate(m)).tag(m).disabled(m > (p.effectiveTo(meta) ?? m))
                            }
                        }
                        Picker("تا ماه", selection: Binding(
                            get: { p.effectiveTo(meta) ?? months[months.count - 1] },
                            set: { p.to = $0 })) {
                            ForEach(months.reversed(), id: \.self) { m in
                                Text(Fmt.jDate(m)).tag(m).disabled(m < (p.effectiveFrom(meta) ?? m))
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
        .presentationCornerRadius(DS.Radius.sheet)
    }
}

struct FiltersToolbar: ViewModifier {
    let show: Set<FilterKind>
    @Binding var presented: Bool
    func body(content: Content) -> some View {
        content
            .toolbar {
                if !show.isEmpty {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button { presented = true } label: {
                            Label("فیلترها", systemImage: "slider.horizontal.3")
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

/// One-line summary of active filters, tappable to open the sheet.
struct FilterSummary: View {
    @Environment(AppSession.self) private var session
    let show: Set<FilterKind>
    @Binding var presented: Bool
    var body: some View {
        Button { presented = true } label: {
            HStack(spacing: 6) {
                Image(systemName: "slider.horizontal.3").foregroundStyle(DS.Palette.accent)
                Text(session.params.summary(session.meta, show: show))
                    .lineLimit(1)
                    .foregroundStyle(.secondary)
            }
            .font(.fa(.caption, weight: .medium))
            .padding(.horizontal, DS.Space.xs)
        }
        .buttonStyle(.plain)
        .accessibilityHint("باز کردن فیلترها")
    }
}

// MARK: - Rows & tiles

struct SectionTitle: View {
    let title: String
    var subtitle: String? = nil
    var trailing: AnyView? = nil
    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.fa(.title3, weight: .bold))
                if let subtitle {
                    Text(subtitle).font(.fa(.caption)).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 8)
            if let trailing { trailing }
        }
        .padding(.horizontal, DS.Space.xs)
        .padding(.top, DS.Space.s)
        .accessibilityAddTraits(.isHeader)
    }
}

struct ValueRow: View {
    let title: String
    let value: String
    var unit: String? = nil
    var color: Color = .primary
    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline) {
                Text(title).foregroundStyle(.secondary)
                Spacer(minLength: 12)
                valueText
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(title).foregroundStyle(.secondary)
                valueText
            }
        }
        .accessibilityElement(children: .combine)
    }
    private var valueText: some View {
        HStack(alignment: .firstTextBaseline, spacing: 4) {
            Text(value).fontWeight(.semibold).foregroundStyle(color).monospacedDigit()
            if let unit { Text(unit).font(.fa(.caption)).foregroundStyle(.secondary) }
        }
    }
}

/// Compact metric tile: label, big value, unit / footnote. Content-sized (no dead space).
struct KPITile: View {
    let title: String
    let value: String
    var unit: String? = nil
    var foot: String? = nil
    var change: Double? = nil
    var symbol: String? = nil
    var tint: Color = DS.Palette.accent

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                if let symbol {
                    Image(systemName: symbol).font(.system(size: 12, weight: .semibold)).foregroundStyle(tint)
                }
                Text(title).font(.fa(.caption, weight: .medium)).foregroundStyle(.secondary).lineLimit(1)
                Spacer(minLength: 0)
                if let change { ChangeChip(value: change, compact: true) }
            }
            Text(value)
                .font(.num(22, weight: .bold, relativeTo: .title2))
                .monospacedDigit()
                .lineLimit(1)
                .minimumScaleFactor(0.55)
            if unit != nil || foot != nil {
                Text([unit, foot].compactMap { $0 }.joined(separator: " · "))
                    .font(.fa(.caption2)).foregroundStyle(.secondary).lineLimit(1)
            }
        }
        .card(padding: DS.Space.m + 2, radius: DS.Radius.tile)
        .accessibilityElement(children: .combine)
    }
}

struct SearchFieldRow: View {
    let prompt: String
    @Binding var text: String
    var body: some View {
        HStack(spacing: 8) {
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
        .font(.fa(.subheadline))
        .padding(.horizontal, 12).padding(.vertical, 10)
        .background(DS.Palette.fill, in: RoundedRectangle(cornerRadius: DS.Radius.control, style: .continuous))
    }
}

/// Small coloured caption chip ("اصلاحیه", role, counts).
struct Tag: View {
    let text: String
    var color: Color = DS.Palette.warn
    var body: some View {
        Text(text)
            .font(.fa(.caption2, weight: .bold))
            .padding(.horizontal, 7).padding(.vertical, 2)
            .foregroundStyle(color)
            .background(color.opacity(0.14), in: Capsule())
    }
}

/// Two-column grid that collapses to one column at accessibility text sizes.
struct AdaptiveGrid<Content: View>: View {
    @Environment(\.dynamicTypeSize) private var size
    var spacing: CGFloat = DS.Space.m
    @ViewBuilder var content: Content
    var body: some View {
        let cols = size.isAccessibilitySize ? 1 : 2
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: spacing, alignment: .top), count: cols), spacing: spacing) {
            content
        }
    }
}
