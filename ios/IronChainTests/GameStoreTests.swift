import XCTest
@testable import IronChain

/// The player's file on the phone and the content cache.
final class GameStoreTests: XCTestCase {
    private var dir: URL!

    override func setUp() {
        super.setUp()
        dir = TestFiles.tempDir()
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: dir)
        super.tearDown()
    }

    private var url: URL { dir.appendingPathComponent("IronChain/player.json") }

    private func sampleFile() -> StoreFile {
        var f = StoreFile()
        f.game.xp = 248
        f.game.streak = 6
        f.game.lastPlayedDay = "1405/09/15"
        f.game.badges["first_call"] = "2026-11-22T05:42:00Z"
        f.game.calls["rebar_ime:1405/09/21"] = CallRecord(
            id: "rebar_ime:1405/09/21", target: "rebar_ime", nameFa: "میلگرد", horizon: "week", unit: "rial_per_ton",
            flatBandPct: 1, period: "1405/09/21", basePeriod: "1405/09/14", week: "1405/09/14", closesAt: "2026-12-11T20:29:59Z",
            direction: "up", stake: 2, baseValueAtCall: nil, madeAt: "2026-12-06T16:10:00Z", updatedAt: "2026-12-06T16:10:00Z")
        var j = TradeJournal()
        _ = try? j.add(DealDraft(side: .buy, product: "rebar", tons: 120, pricePerTon: 1_150_000_000, currency: .irr,
                                 date: "1405/09/12", counterparty: "بنگاه الف"), now: TestFiles.demoNow, id: "d1")
        f.journal = j.state
        f.settings.timerMode = .extended
        f.settings.notifications.hour = 9
        return f
    }

    func testRoundTripOnDisk() throws {
        let s = GameStore(url: url)
        XCTAssertEqual(s.note, .fresh)
        let f = sampleFile()
        try s.update(now: TestFiles.demoNow) { $0 = f }
        XCTAssertTrue(FileManager.default.fileExists(atPath: url.path))

        let again = GameStore(url: url)
        XCTAssertEqual(again.note, .loaded)
        XCTAssertEqual(again.game, f.game)
        XCTAssertEqual(again.journal, f.journal)
        XCTAssertEqual(again.settings.timerMode, .extended)
        XCTAssertEqual(again.settings.notifications.hour, 9)
        XCTAssertEqual(again.file.version, StoreFile.currentVersion)
        XCTAssertEqual(again.file.savedAt, "2026-12-07T09:00:00Z")
        XCTAssertFalse(again.isReadOnly)

        // The file is plain versioned JSON.
        let obj = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        XCTAssertEqual(obj["version"] as? Int, 1)
        XCTAssertNotNil(obj["game"])
        XCTAssertNotNil(obj["journal"])
    }

    /// A version-0 file (a bare GameState) is wrapped into the current format and saved.
    func testMigratesVersionZero() throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data(#"{"xp": 120, "streak": 3, "lastPlayedDay": "1405/09/10", "placementDone": true, "unknownField": 1}"#.utf8).write(to: url)
        let s = GameStore(url: url)
        XCTAssertEqual(s.note, .migrated(from: 0))
        XCTAssertEqual(s.game.xp, 120)
        XCTAssertEqual(s.game.streak, 3)
        XCTAssertTrue(s.game.placementDone)
        XCTAssertTrue(s.journal.deals.isEmpty)
        let obj = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        XCTAssertEqual(obj["version"] as? Int, StoreFile.currentVersion, "the migrated file is written back")
        XCTAssertEqual(GameStore(url: url).note, .loaded)
    }

    /// A file from a newer app is opened read-only and never overwritten.
    func testFutureVersionIsReadOnly() throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        let raw = Data(#"{"version": 7, "game": {"xp": 900, "newThing": [1, 2]}, "journal": {"deals": {}}, "hologram": true}"#.utf8)
        try raw.write(to: url)
        let s = GameStore(url: url)
        XCTAssertEqual(s.note, .futureVersion(7))
        XCTAssertTrue(s.isReadOnly)
        XCTAssertEqual(s.game.xp, 900)
        XCTAssertThrowsError(try s.update { $0.game.xp = 1 }) { XCTAssertEqual($0 as? GameStore.StoreError, .readOnly(7)) }
        XCTAssertEqual(try Data(contentsOf: url), raw)
        XCTAssertFalse(GameStore.StoreError.readOnly(7).errorDescription?.isEmpty ?? true)
    }

    /// An unreadable file is moved aside, not deleted, and a new one is started.
    func testCorruptFileIsMovedAside() throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data("{not json".utf8).write(to: url)
        let s = GameStore(url: url)
        guard case let .corrupt(movedTo) = s.note else { return XCTFail("expected corrupt, got \(s.note)") }
        let name = try XCTUnwrap(movedTo)
        XCTAssertTrue(name.hasPrefix("player.unreadable-"))
        XCTAssertTrue(FileManager.default.fileExists(atPath: url.deletingLastPathComponent().appendingPathComponent(name).path))
        XCTAssertEqual(s.game, GameState())
        try s.update { $0.game.xp = 5 }
        XCTAssertEqual(GameStore(url: url).game.xp, 5)
    }

    func testTolerantStateDecoding() throws {
        // Fields added later default; an unknown timer mode falls back to standard.
        let f = try StoreFile.decode(Data(#"{"version": 1, "game": {"xp": 10, "calls": {}}, "settings": {"timerMode": "turbo", "notifications": {"hour": 99}}}"#.utf8)).file
        XCTAssertEqual(f.game.xp, 10)
        XCTAssertEqual(f.game.records, PlayerRecords())
        XCTAssertEqual(f.settings.timerMode, .standard)
        XCTAssertEqual(f.settings.notifications.hour, 23)
        XCTAssertTrue(f.settings.notifications.dailyEnabled)
        XCTAssertThrowsError(try StoreFile.decode(Data("[1, 2]".utf8)))
    }

    func testEraseAllAndInMemory() throws {
        let s = GameStore(url: url)
        try s.update { $0 = self.sampleFile() }
        let cache = ContentCache(dir: dir.appendingPathComponent("IronChain/content"))
        cache.store(Data("{}".utf8), day: "1405/09/16")
        try MyData.eraseAll(store: s, cache: cache)
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
        XCTAssertEqual(s.game, GameState())
        XCTAssertTrue(s.journal.deals.isEmpty)
        XCTAssertNil(cache.content(day: "1405/09/16"))
        XCTAssertEqual(GameStore(url: url).note, .fresh)

        let m = GameStore.inMemory(sampleFile())
        try m.update { $0.game.xp += 1 }
        XCTAssertEqual(m.game.xp, 249)
        XCTAssertNil(m.url)
        XCTAssertTrue(GameStore.standardURL.path.hasSuffix("IronChain/player.json"))
    }

    func testContentCacheKeepsTheFirstCopyOfADay() throws {
        let cache = ContentCache(dir: dir.appendingPathComponent("content"))
        let first = try TestFiles.fixture("game_content")
        cache.store(first, day: "1405/09/16")
        cache.store(Data(#"{"day": "1405/09/16", "week": "1405/09/14"}"#.utf8), day: "1405/09/16")
        XCTAssertEqual(cache.content(day: "1405/09/16"), first, "ids stay stable for the day")
        // A new cache over the same folder (a relaunch) reads it back.
        let relaunch = ContentCache(dir: dir.appendingPathComponent("content"))
        XCTAssertEqual(relaunch.content(day: "1405/09/16"), first)
        relaunch.store(try TestFiles.fixture("game_content_saturday"), day: "1405/09/14")
        XCTAssertEqual(relaunch.days(), ["1405/09/14", "1405/09/16"])
        XCTAssertEqual(relaunch.firstDay(ofWeek: "1405/09/14"), "1405/09/14")
        XCTAssertNil(relaunch.firstDay(ofWeek: "1405/09/07"))

        relaunch.storeOutcomes(Data("{}".utf8), at: TestFiles.demoNow)
        XCTAssertEqual(ContentCache(dir: dir.appendingPathComponent("content")).outcomes()?.0, Data("{}".utf8))
        XCTAssertEqual(relaunch.days().count, 2, "outcomes.json is not a day")

        relaunch.store(Data("{}".utf8), day: "1405/07/01")
        relaunch.prune(today: "1405/09/16")
        XCTAssertNil(relaunch.content(day: "1405/07/01"))
        XCTAssertNotNil(relaunch.content(day: "1405/09/14"))

        let mem = ContentCache.inMemory()
        mem.store(first, day: "1405/09/16")
        XCTAssertEqual(mem.days(), ["1405/09/16"])
    }
}
