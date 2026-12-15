import SwiftUI
import UIKit

/// Vazirmatn (SIL OFL 1.1, bundled from the vazirmatn npm package the web app uses) with
/// Dynamic Type: every style scales relative to the matching system text style.
extension Font {
    static func fa(_ style: Font.TextStyle, weight: Font.Weight = .regular) -> Font {
        let name: String
        switch weight {
        case .bold, .heavy, .black, .semibold: name = "Vazirmatn-Bold"
        case .medium: name = "Vazirmatn-Medium"
        default: name = "Vazirmatn-Regular"
        }
        return .custom(name, size: Theme.size(for: style), relativeTo: style)
    }
}

enum Theme {
    static let accent = Color("AccentColor")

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

    /// UIKit chrome (navigation bars, tab bar, segmented controls) in Vazirmatn too.
    static func configureAppearance() {
        let nav = UINavigationBarAppearance()
        nav.configureWithDefaultBackground()
        nav.titleTextAttributes = [.font: uiFont("Vazirmatn-Bold", 17, .headline)]
        nav.largeTitleTextAttributes = [.font: uiFont("Vazirmatn-Bold", 32, .largeTitle)]
        UINavigationBar.appearance().standardAppearance = nav
        UINavigationBar.appearance().compactAppearance = nav
        let navEdge = UINavigationBarAppearance()
        navEdge.configureWithTransparentBackground()
        navEdge.titleTextAttributes = nav.titleTextAttributes
        navEdge.largeTitleTextAttributes = nav.largeTitleTextAttributes
        UINavigationBar.appearance().scrollEdgeAppearance = navEdge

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

        UISegmentedControl.appearance().setTitleTextAttributes([.font: uiFont("Vazirmatn-Medium", 13, .footnote)], for: .normal)
        UIBarButtonItem.appearance().setTitleTextAttributes([.font: uiFont("Vazirmatn-Regular", 17, .body)], for: .normal)
    }

    static func color(forStatus s: String) -> Color {
        switch s {
        case "ok", "parsed", "approved": return .green
        case "stale", "needs_review", "pending", "draft", "running", "deferred": return .orange
        case "failed": return .red
        default: return .gray
        }
    }

    static func changeColor(_ v: Double?) -> Color {
        guard let v else { return .secondary }
        return v > 0 ? .green : (v < 0 ? .red : .secondary)
    }
}

/// Status shown with a shape and a label, never colour alone (like the web Freshness strip).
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

/// Numbers and codes that must stay left-to-right inside RTL text.
struct LTR<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View { content.environment(\.layoutDirection, .leftToRight) }
}
