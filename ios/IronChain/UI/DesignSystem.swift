import SwiftUI
import UIKit

// MARK: - Design system «Forge»
//
// One confident accent (cobalt), semantic up/down colours, a first-class dark palette with
// raised surfaces, Vazirmatn in seven weights with Persian digits, and 4-pt spacing.
// Liquid Glass is used only for the control layer (tab bar, toolbars, segmented pills,
// floating buttons) as the HIG asks; content sits on opaque cards.

extension UIColor {
    convenience init(hex: UInt32, alpha: CGFloat = 1) {
        self.init(red: CGFloat((hex >> 16) & 0xFF) / 255,
                  green: CGFloat((hex >> 8) & 0xFF) / 255,
                  blue: CGFloat(hex & 0xFF) / 255,
                  alpha: alpha)
    }
}

extension Color {
    /// Adaptive colour with light / dark and optional Increase Contrast variants.
    init(light: UInt32, dark: UInt32, lightHC: UInt32? = nil, darkHC: UInt32? = nil, alpha: CGFloat = 1, darkAlpha: CGFloat? = nil) {
        self.init(uiColor: UIColor { t in
            let isDark = t.userInterfaceStyle == .dark
            let hc = t.accessibilityContrast == .high
            let hex: UInt32 = isDark ? (hc ? (darkHC ?? dark) : dark) : (hc ? (lightHC ?? light) : light)
            return UIColor(hex: hex, alpha: isDark ? (darkAlpha ?? alpha) : alpha)
        })
    }
}

enum DS {
    enum Palette {
        static let accent = Color(light: 0x2D5BE3, dark: 0x6E8EFF, lightHC: 0x1B3FB0, darkHC: 0xA3B6FF)
        static let accentSoft = Color(light: 0x2D5BE3, dark: 0x6E8EFF, alpha: 0.12, darkAlpha: 0.20)
        static let up = Color(light: 0x0F9F6E, dark: 0x34D399, lightHC: 0x067A52, darkHC: 0x6EE7B7)
        static let down = Color(light: 0xE0464E, dark: 0xFF6B70, lightHC: 0xB4232B, darkHC: 0xFFA3A6)
        static let warn = Color(light: 0xC96A04, dark: 0xFBBF24, lightHC: 0x9A4F00, darkHC: 0xFDE68A)
        static let canvas = Color(light: 0xF2F3F7, dark: 0x0A0B0F)
        static let surface = Color(light: 0xFFFFFF, dark: 0x15171D)
        static let surfaceRaised = Color(light: 0xFFFFFF, dark: 0x1D2028)
        static let fill = Color(light: 0x767680, dark: 0x8E8E9A, alpha: 0.10, darkAlpha: 0.18)
        static let stroke = Color(light: 0x000000, dark: 0xFFFFFF, alpha: 0.06, darkAlpha: 0.08)
        static let ember = Color(light: 0xF2701F, dark: 0xFF8A3D)

        /// Chart series colours, distinguishable in both modes.
        static let series: [Color] = [
            accent,
            ember,
            Color(light: 0x0D9488, dark: 0x2DD4BF),
            Color(light: 0x7C3AED, dark: 0xA78BFA),
            Color(light: 0xDB2777, dark: 0xF472B6),
            Color(light: 0xB7791F, dark: 0xFACC15),
            Color(light: 0x475569, dark: 0x94A3B8),
        ]
        static func series(_ i: Int) -> Color { series[((i % series.count) + series.count) % series.count] }

        /// Brand mesh for onboarding / hero cards (always dark, white text on top).
        static let meshColors: [Color] = [
            Color(red: 0.04, green: 0.06, blue: 0.16), Color(red: 0.07, green: 0.12, blue: 0.33), Color(red: 0.10, green: 0.18, blue: 0.52),
            Color(red: 0.06, green: 0.09, blue: 0.26), Color(red: 0.16, green: 0.29, blue: 0.80), Color(red: 0.32, green: 0.24, blue: 0.70),
            Color(red: 0.05, green: 0.07, blue: 0.20), Color(red: 0.55, green: 0.25, blue: 0.20), Color(red: 0.95, green: 0.45, blue: 0.16),
        ]
    }

    enum Space {
        static let xxs: CGFloat = 2
        static let xs: CGFloat = 4
        static let s: CGFloat = 8
        static let m: CGFloat = 12
        static let l: CGFloat = 16
        static let xl: CGFloat = 20
        static let xxl: CGFloat = 28
        static let xxxl: CGFloat = 40
    }

    enum Radius {
        static let chip: CGFloat = 10
        static let control: CGFloat = 14
        static let tile: CGFloat = 18
        static let card: CGFloat = 26
        static let sheet: CGFloat = 34
    }

    enum Motion {
        static let snappy = Animation.snappy(duration: 0.32)
        static let smooth = Animation.smooth(duration: 0.45)
        static let spring = Animation.spring(response: 0.42, dampingFraction: 0.84)
        static var reduce: Bool { UIAccessibility.isReduceMotionEnabled }
        /// Runs a state change with a spring, or instantly when Reduce Motion is on.
        static func animate(_ a: Animation = snappy, _ body: () -> Void) {
            if reduce { body() } else { withAnimation(a, body) }
        }
    }
}

// MARK: - Typography

extension Font {
    static func vazir(_ weight: Font.Weight) -> String {
        switch weight {
        case .black, .heavy: return "Vazirmatn-Black"
        case .bold: return "Vazirmatn-Bold"
        case .semibold: return "Vazirmatn-SemiBold"
        case .medium: return "Vazirmatn-Medium"
        case .light, .thin, .ultraLight: return "Vazirmatn-Light"
        default: return "Vazirmatn-Regular"
        }
    }

    /// Vazirmatn at the HIG default size of a text style, scaling with Dynamic Type.
    static func fa(_ style: Font.TextStyle, weight: Font.Weight = .regular) -> Font {
        .custom(vazir(weight), size: Theme.size(for: style), relativeTo: style)
    }

    /// Display numbers (hero prices, KPIs): Vazirmatn with Persian digits, scaling with Dynamic Type.
    static func num(_ size: CGFloat, weight: Font.Weight = .bold, relativeTo style: Font.TextStyle = .title) -> Font {
        .custom(vazir(weight), size: size, relativeTo: style)
    }
}

enum Theme {
    static let accent = DS.Palette.accent

    static func size(for style: Font.TextStyle) -> CGFloat {
        switch style {
        case .largeTitle: return 34
        case .title: return 28
        case .title2: return 22
        case .title3: return 20
        case .headline: return 17
        case .subheadline: return 15
        case .callout: return 16
        case .footnote: return 13
        case .caption: return 12
        case .caption2: return 11
        default: return 17
        }
    }

    private static func uiFont(_ name: String, _ size: CGFloat, _ style: UIFont.TextStyle) -> UIFont {
        let base = UIFont(name: name, size: size) ?? .systemFont(ofSize: size)
        return UIFontMetrics(forTextStyle: style).scaledFont(for: base)
    }

    static func configureAppearance() {
        let title: [NSAttributedString.Key: Any] = [.font: uiFont("Vazirmatn-Bold", 17, .headline)]
        let large: [NSAttributedString.Key: Any] = [.font: uiFont("Vazirmatn-Black", 32, .largeTitle)]
        if #available(iOS 26, *) {
            // Keep the system Liquid Glass bars: only swap the title fonts.
            let nav = UINavigationBarAppearance()
            nav.configureWithTransparentBackground()
            nav.titleTextAttributes = title
            nav.largeTitleTextAttributes = large
            UINavigationBar.appearance().standardAppearance = nav
            UINavigationBar.appearance().scrollEdgeAppearance = nav
            UINavigationBar.appearance().compactAppearance = nav
        } else {
            let nav = UINavigationBarAppearance()
            nav.configureWithDefaultBackground()
            nav.titleTextAttributes = title
            nav.largeTitleTextAttributes = large
            UINavigationBar.appearance().standardAppearance = nav
            UINavigationBar.appearance().compactAppearance = nav
            let edge = UINavigationBarAppearance()
            edge.configureWithTransparentBackground()
            edge.titleTextAttributes = title
            edge.largeTitleTextAttributes = large
            UINavigationBar.appearance().scrollEdgeAppearance = edge

            let tab = UITabBarAppearance()
            tab.configureWithDefaultBackground()
            let item = UITabBarItemAppearance()
            let tabFont = uiFont("Vazirmatn-Medium", 10, .caption2)
            item.normal.titleTextAttributes = [.font: tabFont]
            item.selected.titleTextAttributes = [.font: tabFont]
            tab.stackedLayoutAppearance = item
            tab.inlineLayoutAppearance = item
            tab.compactInlineLayoutAppearance = item
            UITabBar.appearance().standardAppearance = tab
            UITabBar.appearance().scrollEdgeAppearance = tab
        }
        UISegmentedControl.appearance().setTitleTextAttributes([.font: uiFont("Vazirmatn-Medium", 13, .footnote)], for: .normal)
        UIBarButtonItem.appearance().setTitleTextAttributes([.font: uiFont("Vazirmatn-Medium", 17, .body)], for: .normal)
    }

    static func color(forStatus s: String) -> Color {
        switch s {
        case "ok", "parsed", "approved": return DS.Palette.up
        case "stale", "needs_review", "pending", "draft", "running", "deferred": return DS.Palette.warn
        case "failed": return DS.Palette.down
        default: return .gray
        }
    }

    static func changeColor(_ v: Double?) -> Color {
        guard let v else { return .secondary }
        return v > 0 ? DS.Palette.up : (v < 0 ? DS.Palette.down : .secondary)
    }

    /// SF Symbol for a chain product.
    static func symbol(forProduct code: String) -> String {
        switch code {
        case "ore": return "mountain.2.fill"
        case "concentrate": return "aqi.medium"
        case "pellet": return "circle.hexagongrid.fill"
        case "dri": return "flame.fill"
        case "billet", "slab": return "rectangle.stack.fill"
        case "rebar": return "square.stack.3d.up.fill"
        case "hrc", "crc", "coil": return "scroll.fill"
        default: return "cube.fill"
        }
    }
}

// MARK: - Surfaces & glass

struct CardSurface: ViewModifier {
    var padding: CGFloat = DS.Space.l
    var radius: CGFloat = DS.Radius.card
    @Environment(\.colorScheme) private var scheme

    func body(content: Content) -> some View {
        content
            .padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background {
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .fill(DS.Palette.surface)
                    .shadow(color: .black.opacity(scheme == .dark ? 0 : 0.045), radius: 14, x: 0, y: 6)
            }
            .overlay {
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .strokeBorder(DS.Palette.stroke, lineWidth: 0.6)
            }
    }
}

extension View {
    func card(padding: CGFloat = DS.Space.l, radius: CGFloat = DS.Radius.card) -> some View {
        modifier(CardSurface(padding: padding, radius: radius))
    }

    /// Liquid Glass capsule on iOS 26 (control layer only); thin material on iOS 18.
    @ViewBuilder
    func glassCapsule(interactive: Bool = true) -> some View {
        if #available(iOS 26, *) {
            self.glassEffect(.regular.interactive(interactive), in: .capsule)
        } else {
            self.background(.ultraThinMaterial, in: Capsule())
                .overlay(Capsule().strokeBorder(DS.Palette.stroke, lineWidth: 0.6))
        }
    }

    @ViewBuilder
    func glassCircle(tint: Color? = nil) -> some View {
        if #available(iOS 26, *) {
            self.glassEffect(.regular.tint(tint).interactive(), in: .circle)
        } else {
            self.background(tint.map { AnyShapeStyle($0.opacity(0.9)) } ?? AnyShapeStyle(.ultraThinMaterial), in: Circle())
                .overlay(Circle().strokeBorder(DS.Palette.stroke, lineWidth: 0.6))
        }
    }

    @ViewBuilder
    func glassRounded(_ radius: CGFloat = DS.Radius.control) -> some View {
        if #available(iOS 26, *) {
            self.glassEffect(.regular, in: .rect(cornerRadius: radius))
        } else {
            self.background(.regularMaterial, in: RoundedRectangle(cornerRadius: radius, style: .continuous))
        }
    }

    /// Primary call-to-action: glass prominent on iOS 26, filled capsule before.
    @ViewBuilder
    func primaryButtonStyle() -> some View {
        if #available(iOS 26, *) {
            self.buttonStyle(.glassProminent).tint(DS.Palette.accent).controlSize(.large)
        } else {
            self.buttonStyle(.borderedProminent).buttonBorderShape(.capsule).tint(DS.Palette.accent).controlSize(.large)
        }
    }

    @ViewBuilder
    func secondaryButtonStyle() -> some View {
        if #available(iOS 26, *) {
            self.buttonStyle(.glass).controlSize(.large)
        } else {
            self.buttonStyle(.bordered).buttonBorderShape(.capsule).controlSize(.large)
        }
    }

    /// Tab bar shrinks while reading (iOS 26).
    @ViewBuilder
    func minimizingTabBar() -> some View {
        if #available(iOS 26, *) {
            self.tabBarMinimizeBehavior(.onScrollDown)
        } else {
            self
        }
    }

    /// Canvas background for scroll screens.
    func canvasBackground() -> some View {
        background(DS.Palette.canvas.ignoresSafeArea())
    }
}

// MARK: - Small shared views

struct StatusDot: View {
    let status: String
    var body: some View {
        Image(systemName: symbol)
            .foregroundStyle(Theme.color(forStatus: status))
            .imageScale(.small)
            .accessibilityLabel(Fmt.label(Fmt.statusLabel, status))
    }
    private var symbol: String {
        switch status {
        case "ok", "parsed", "approved": return "checkmark.circle.fill"
        case "failed": return "xmark.octagon.fill"
        case "empty": return "circle.dashed"
        default: return "exclamationmark.triangle.fill"
        }
    }
}

struct LTR<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View { content.environment(\.layoutDirection, .leftToRight) }
}

/// Signed percent change in a tinted capsule (▲ / ▼ glyph so colour is not the only cue).
struct ChangeChip: View {
    let value: Double?
    var compact = false
    var onDark = false
    var body: some View {
        let c = onDark ? Color.white : Theme.changeColor(value)
        HStack(spacing: 3) {
            if let v = value, v != 0 {
                Image(systemName: v > 0 ? "arrowtriangle.up.fill" : "arrowtriangle.down.fill")
                    .font(.system(size: compact ? 7 : 8, weight: .bold))
            }
            Text(value.map { Fmt.pct(abs($0)) } ?? Fmt.dash)
                .font(.fa(compact ? .caption2 : .caption, weight: .bold))
                .monospacedDigit()
        }
        .padding(.horizontal, compact ? 6 : 8)
        .padding(.vertical, compact ? 2 : 3)
        .foregroundStyle(c)
        .background((onDark ? Theme.changeColor(value).opacity(0.85) : c.opacity(0.13)), in: Capsule())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Self.spoken(value))
    }
    static func spoken(_ v: Double?) -> String {
        guard let v else { return "تغییر نامشخص" }
        if v == 0 { return "بدون تغییر" }
        return (v > 0 ? "افزایش " : "کاهش ") + Fmt.pct(abs(v))
    }
}

/// Rounded square with an SF Symbol on a gradient — used for menu tiles and the app mark.
struct SymbolBadge: View {
    let symbol: String
    var color: Color = DS.Palette.accent
    var size: CGFloat = 40
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: size * 0.3, style: .continuous)
                .fill(LinearGradient(colors: [color.opacity(0.95), color.opacity(0.7)], startPoint: .topLeading, endPoint: .bottomTrailing))
            Image(systemName: symbol)
                .font(.system(size: size * 0.46, weight: .semibold))
                .foregroundStyle(.white)
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

struct AppMark: View {
    var size: CGFloat = 56
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: size * 0.26, style: .continuous)
                .fill(MeshBackdrop.gradient)
            Image(systemName: "chart.line.uptrend.xyaxis")
                .font(.system(size: size * 0.44, weight: .bold))
                .foregroundStyle(.white)
        }
        .frame(width: size, height: size)
        .shadow(color: DS.Palette.accent.opacity(0.35), radius: size * 0.2, y: size * 0.08)
        .accessibilityHidden(true)
    }
}

/// Brand MeshGradient (iOS 18+), gently animated unless Reduce Motion is on.
struct MeshBackdrop: View {
    var animated = true
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static let gradient = LinearGradient(colors: [Color(red: 0.16, green: 0.29, blue: 0.80), Color(red: 0.07, green: 0.10, blue: 0.30)],
                                         startPoint: .topTrailing, endPoint: .bottomLeading)

    var body: some View {
        if animated && !reduceMotion && !ScreenshotMode.active {
            TimelineView(.animation(minimumInterval: 1 / 30)) { ctx in
                mesh(t: ctx.date.timeIntervalSinceReferenceDate)
            }
        } else {
            mesh(t: 0)
        }
    }

    private func mesh(t: Double) -> some View {
        let s = Float(sin(t * 0.35)) * 0.08
        let c = Float(cos(t * 0.27)) * 0.08
        return MeshGradient(width: 3, height: 3, points: [
            [0, 0], [0.5, 0], [1, 0],
            [0, 0.5], [0.5 + s, 0.45 + c], [1, 0.5],
            [0, 1], [0.5 - c, 1], [1, 1],
        ], colors: DS.Palette.meshColors)
    }
}

// MARK: - Formatting helpers used by the UI

extension Fmt {
    /// Unicode first-strong isolate: keeps a mixed-direction token in its own run.
    static func isolate(_ s: String) -> String { "\u{2068}" + s + "\u{2069}" }

    /// "1405/09/15 02:00:00" → ("۱۵ آذر ۱۴۰۵", "۰۲:۰۰").
    static func dateTimeParts(_ s: String?) -> (date: String, time: String?) {
        guard let s, !s.isEmpty else { return (dash, nil) }
        let parts = s.split(separator: " ", maxSplits: 1).map(String.init)
        let date = jDate(parts[0])
        guard parts.count > 1 else { return (date, nil) }
        let t = parts[1].split(separator: ":").prefix(2).joined(separator: ":")
        return (date, faDigits(t))
    }

    /// Axis label for a month or day key: "1404/05" → "۱۴۰۴/۰۵", "1404/05/12" → "۰۵/۱۲".
    static func axis(_ x: String) -> String {
        let p = x.split(separator: "/")
        if p.count >= 3 { return faDigits(p[1] + "/" + p[2]) }
        return faDigits(x)
    }

    /// Three-letter Jalali month used on dense axes.
    static let monthsShortFa = ["فرو", "ارد", "خرد", "تیر", "مرد", "شهر", "مهر", "آبا", "آذر", "دی", "بهم", "اسف"]
}

/// Persian/Arabic digits → ASCII, for searching.
func normalize(_ s: String) -> String {
    let fa = Array("۰۱۲۳۴۵۶۷۸۹"), ar = Array("٠١٢٣٤٥٦٧٨٩")
    return String(s.trimmingCharacters(in: .whitespaces).map { ch -> Character in
        if let i = fa.firstIndex(of: ch) { return Character(String(i)) }
        if let i = ar.firstIndex(of: ch) { return Character(String(i)) }
        return ch
    })
}

func lastIndex(_ a: [Double?]) -> Int? { a.lastIndex { $0 != nil } }

/// Percent change between the last value and the one before it.
func lastChange(_ a: [Double?]) -> Double? {
    let v = a.compactMap { $0 }
    guard v.count >= 2, v[v.count - 2] != 0 else { return nil }
    return (v[v.count - 1] / v[v.count - 2] - 1) * 100
}
