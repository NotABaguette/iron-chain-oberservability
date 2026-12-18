import Foundation
@testable import IronChain

/// Finds test inputs: in the test bundle first (Xcode copies the fixtures there), else next to
/// this source file, so the same tests also run from a plain `swift test` checkout.
enum TestFiles {
    private final class Marker {}

    static let testsDir = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    static let demoDir = testsDir.deletingLastPathComponent().appendingPathComponent("IronChain/Resources/DemoData")

    static func fixtureURL(_ name: String) -> URL? {
        if let u = Bundle(for: Marker.self).url(forResource: name, withExtension: "json") { return u }
        let u = testsDir.appendingPathComponent("Fixtures/backend/" + name + ".json")
        return FileManager.default.fileExists(atPath: u.path) ? u : nil
    }

    static func fixture(_ name: String) throws -> Data {
        guard let u = fixtureURL(name) else { throw APIError.http(404, "missing fixture " + name) }
        return try Data(contentsOf: u)
    }

    /// demo.json / game.json from the app bundle, else from the source tree.
    static func demoURL(_ name: String) -> URL? {
        if let u = Bundle(for: DemoDataSource.self).url(forResource: name, withExtension: "json") { return u }
        let u = demoDir.appendingPathComponent(name + ".json")
        return FileManager.default.fileExists(atPath: u.path) ? u : nil
    }

    /// The capture clock: 1405/09/16 12:30 Tehran (a Tuesday), the demo's "now".
    static let demoNow = ISOTime.parse("2026-12-07T09:00:00Z") ?? Date()

    static func demoSource() -> DemoDataSource {
        DemoDataSource(demoURL: demoURL("demo"), gameURL: demoURL("game"))
    }

    static func content(_ name: String = "game_content") throws -> GameContent {
        try API.decode(GameContent.self, from: fixture(name))
    }

    static func outcomes() throws -> GameOutcomes {
        try API.decode(GameOutcomes.self, from: fixture("game_outcomes"))
    }

    /// A fresh folder in the temporary directory, removed by the caller.
    static func tempDir() -> URL {
        let u = FileManager.default.temporaryDirectory.appendingPathComponent("ironchain-tests-" + UUID().uuidString, isDirectory: true)
        try? FileManager.default.createDirectory(at: u, withIntermediateDirectories: true)
        return u
    }
}
