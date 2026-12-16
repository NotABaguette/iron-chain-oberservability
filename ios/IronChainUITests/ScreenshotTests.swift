import XCTest

/// Captures every page in light and dark mode plus large Dynamic Type samples (demo data).
/// Attachment names: "<light|dark|large>-NN-page"; CI sorts them into folders.
final class ScreenshotTests: XCTestCase {
    static let screens: [(String, String)] = [
        ("onboarding", "01-onboarding"),
        ("login", "02-login-demo"),
        ("overview", "03-tab-overview"),
        ("overview-detail", "04-overview-product-detail"),
        ("prices", "05-tab-prices"),
        ("prices-products", "06-prices-product-picker"),
        ("ratios", "07-tab-ratios"),
        ("ratios-matrix", "08-ratios-matrix"),
        ("ratios-pair", "09-ratios-pair"),
        ("margins", "10-tab-margins"),
        ("more", "11-tab-more"),
        ("fx", "12-more-fx"),
        ("codal", "13-more-codal-billet"),
        ("codal-company", "14-more-codal-company"),
        ("codal-letters", "15-more-codal-letters"),
        ("balance", "16-more-balance"),
        ("settings", "17-more-settings"),
        ("admin", "18-more-admin"),
        ("admin-runs", "19-admin-collector-runs"),
    ]

    static let largeTypeScreens: Set<String> = ["overview", "prices", "margins"]

    override func setUp() {
        continueAfterFailure = true
    }

    private func capture(_ screen: String, name: String, extra: [String]) {
        let app = XCUIApplication()
        app.launchArguments = ["-screenshot-demo", "-screenshot-screen", screen] + extra
        app.launch()
        let loading = app.descendants(matching: .any)["در حال دریافت داده"]
        let deadline = Date().addingTimeInterval(12)
        while Date() < deadline && loading.exists {
            Thread.sleep(forTimeInterval: 0.4)
        }
        Thread.sleep(forTimeInterval: 2.0)
        XCTAssertEqual(app.state, .runningForeground, "app not in foreground on " + screen)
        let att = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        att.name = name
        att.lifetime = .keepAlways
        add(att)
        app.terminate()
    }

    func testCaptureAllScreens() {
        for mode in ["light", "dark"] {
            for (screen, name) in Self.screens {
                capture(screen, name: mode + "-" + name, extra: ["-screenshot-appearance", mode])
            }
        }
        for (screen, name) in Self.screens where Self.largeTypeScreens.contains(screen) {
            capture(screen, name: "large-" + name, extra: ["-screenshot-appearance", "light", "-screenshot-large-type"])
        }
    }
}
