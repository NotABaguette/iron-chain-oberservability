import XCTest

/// Launches the app once per screen with screenshot launch arguments (demo data) and attaches a
/// PNG. CI exports the attachments from the .xcresult with xcresulttool.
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

    override func setUp() {
        continueAfterFailure = true
    }

    func testCaptureAllScreens() {
        for (screen, name) in Self.screens {
            let app = XCUIApplication()
            app.launchArguments = ["-screenshot-demo", "-screenshot-screen", screen]
            app.launch()
            // Wait for data: demo responses answer after ~150 ms; charts and lists need a moment.
            let deadline = Date().addingTimeInterval(12)
            while Date() < deadline {
                if app.staticTexts["در حال دریافت داده…"].exists { Thread.sleep(forTimeInterval: 0.5); continue }
                break
            }
            Thread.sleep(forTimeInterval: 2.5)
            XCTAssertEqual(app.state, .runningForeground, "app not in foreground on " + screen)
            let shot = XCUIScreen.main.screenshot()
            let att = XCTAttachment(screenshot: shot)
            att.name = name
            att.lifetime = .keepAlways
            add(att)
            app.terminate()
        }
    }
}
