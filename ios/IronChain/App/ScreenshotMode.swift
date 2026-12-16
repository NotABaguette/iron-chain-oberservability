import Foundation
import SwiftUI

/// Screenshot / UI-test launch modes (CI only; never used by a normal launch).
///
///   -screenshot-demo            skip onboarding and sign in to demo mode (web mock data)
///   -screenshot-appearance light|dark   force a colour scheme
///   -screenshot-large-type      render at Dynamic Type xxxLarge
///   -screenshot-screen <name>   show one screen: onboarding | login | overview | overview-detail |
///                               prices | prices-products | ratios | ratios-matrix | ratios-pair |
///                               margins | more | fx | codal | codal-company | codal-letters |
///                               balance | settings | admin | admin-runs
///
/// Nothing is written to UserDefaults in this mode, so a later normal launch is unaffected.
enum ScreenshotMode {
    static let args = ProcessInfo.processInfo.arguments

    static var demo: Bool { args.contains("-screenshot-demo") || (screen != nil && screen != "onboarding" && screen != "login") }

    static let screen: String? = {
        guard let i = args.firstIndex(of: "-screenshot-screen"), i + 1 < args.count else { return nil }
        return args[i + 1]
    }()

    static var active: Bool { demo || screen != nil }

    static let appearance: ColorScheme? = {
        guard let i = args.firstIndex(of: "-screenshot-appearance"), i + 1 < args.count else { return nil }
        return args[i + 1] == "dark" ? .dark : .light
    }()

    static var largeType: Bool { args.contains("-screenshot-large-type") }

    /// Tab index shown first: 0 زنجیره, 1 قیمت‌ها, 2 نسبت‌ها, 3 حاشیه سود, 4 بیشتر.
    static var tab: Int {
        switch screen ?? "overview" {
        case let s? where s.hasPrefix("insights"): return 0
        case "prices", "prices-products": return 2
        case "ratios", "ratios-matrix", "ratios-pair": return 3
        case "overview", "overview-detail": return 1
        case "more", "fx", "codal", "codal-company", "codal-letters", "balance", "settings", "admin", "admin-runs", "margins": return 4
        default: return 1
        }
    }

    /// Pages pushed on the «بیشتر» stack.
    static var morePath: [MoreRoute] {
        switch screen {
        case "fx": return [.fx]
        case "codal", "codal-company", "codal-letters": return [.codal]
        case "balance": return [.balance]
        case "settings": return [.settings]
        case "admin": return [.admin]
        case "admin-runs": return [.admin, .adminRuns]
        case "margins": return [.margins]
        default: return []
        }
    }

    /// Defaults for segmented sub-tabs, read at view creation (only in screenshot mode).
    static func registerDefaults() {
        guard active else { return }
        // Volatile argument domain: overrides stored values and is not saved.
        let ratios = ["ratios-matrix": "matrix", "ratios-pair": "pair"][screen ?? ""] ?? "ref"
        let codal = ["codal-company": "company", "codal-letters": "letters"][screen ?? ""] ?? "billet"
        UserDefaults.standard.setVolatileDomain(["ratios.tab": ratios, "codal.tab": codal],
                                                forName: UserDefaults.argumentDomain)
    }

    /// Sub-section preselected on the relations screen.
    static var insightsSection: String? {
        ["insights-leadlag": "lead", "insights-fx": "fx", "insights-season": "season"][screen ?? ""]
    }

    /// Pages pushed on the «تحلیل» stack.
    static var insightsPath: [InsightRoute] {
        switch screen {
        case "insights-signals": return [.signals]
        case "insights-product": return [.product("billet")]
        case "insights-chain": return [.chain]
        case "insights-ratios": return [.ratios]
        case "insights-relations", "insights-leadlag", "insights-fx", "insights-season": return [.relations]
        case "insights-scenario": return [.scenario]
        case "insights-quality": return [.quality]
        case "insights-companies": return [.companies]
        default: return []
        }
    }

    static var openProductPicker: Bool { screen == "prices-products" }
}

enum MoreRoute: Hashable {
    case fx, codal, balance, settings, admin, adminRuns, margins
}
