import XCTest
@testable import IronChain

/// «داده‌های من»: export, import with a merge and a dry run, erase.
final class BackupTests: XCTestCase {
    let now = TestFiles.demoNow

    private func deal(_ id: String, price: Double, updated: String) -> Deal {
        Deal(id: id, side: .buy, product: "rebar", tons: 10, pricePerTon: price, currency: .irr, date: "1405/09/10",
             counterparty: "طرف " + id, location: nil, note: nil, createdAt: "2026-12-01T08:00:00Z", updatedAt: updated)
    }

    private func call(_ id: String, status: String, updated: String, resolved: String? = nil) -> CallRecord {
        var c = CallRecord(id: id, target: "billet_ime", nameFa: "شمش", horizon: "week", unit: nil, flatBandPct: 1,
                           period: "1405/09/07", basePeriod: "1405/08/30", week: "1405/08/30", closesAt: nil, direction: "up",
                           stake: 1, baseValueAtCall: nil, madeAt: "2026-11-22T05:00:00Z", updatedAt: updated)
        c.status = status
        c.resolvedAt = resolved
        return c
    }

    private func answer(_ id: String, day: String, concept: String = "prices.x.y", correct: Bool = true) -> AnswerRecord {
        AnswerRecord(questionID: id, day: day, round: .daily, skill: "prices", concept: concept, difficulty: 1, choice: "a",
                     correct: correct, inTime: true, ms: 2_000, xp: correct ? 15 : 0, speedBonus: 5, ratingBefore: 1000,
                     ratingAfter: 1010, at: "2026-12-07T09:00:00Z")
    }

    private func phone() -> StoreFile {
        var f = StoreFile()
        f.game.xp = 300
        f.game.streak = 4
        f.game.bestStreak = 9
        f.game.freezes = 1
        f.game.lastPlayedDay = "1405/09/15"
        f.game.updatedAt = "2026-12-06T18:00:00Z"
        f.game.days["1405/09/15"] = { var d = DayRecord(day: "1405/09/15"); d.briefDone = true; d.xp = 40; return d }()
        f.game.answers["q1"] = answer("q1", day: "1405/09/15")
        f.game.badges["first_call"] = "2026-11-22T05:00:00Z"
        f.game.calls["c-open"] = call("c-open", status: "open", updated: "2026-11-22T05:00:00Z")
        f.game.skills["prices"] = SkillState(rating: 1040, answered: 8, correct: 6)
        f.journal.deals["same"] = deal("same", price: 1_000, updated: "2026-12-01T08:00:00Z")
        f.journal.deals["mine-newer"] = deal("mine-newer", price: 2_000, updated: "2026-12-05T08:00:00Z")
        f.journal.deals["theirs-newer"] = deal("theirs-newer", price: 3_000, updated: "2026-12-01T08:00:00Z")
        f.journal.deals["deleted-there"] = deal("deleted-there", price: 4_000, updated: "2026-12-01T08:00:00Z")
        f.journal.deleted["deleted-here"] = "2026-12-04T08:00:00Z"
        f.settings.timerMode = .off
        return f
    }

    private func otherPhone() -> StoreFile {
        var f = StoreFile()
        f.game.xp = 280
        f.game.streak = 11
        f.game.bestStreak = 11
        f.game.freezes = 2
        f.game.lastPlayedDay = "1405/09/16"
        f.game.updatedAt = "2026-12-07T08:00:00Z"
        f.game.days["1405/09/15"] = { var d = DayRecord(day: "1405/09/15"); d.roundAnswered = 3; d.xp = 55; return d }()
        f.game.days["1405/09/16"] = { var d = DayRecord(day: "1405/09/16"); d.briefDone = true; d.xp = 20; return d }()
        f.game.answers["q1"] = answer("q1", day: "1405/09/15", correct: false)
        f.game.answers["q2"] = answer("q2", day: "1405/09/16")
        f.game.badges["first_call"] = "2026-11-20T05:00:00Z"
        f.game.badges["streak_7"] = "2026-12-03T05:00:00Z"
        f.game.calls["c-open"] = call("c-open", status: "won", updated: "2026-11-22T05:00:00Z", resolved: "2026-12-06T10:00:00Z")
        f.game.calls["c-new"] = call("c-new", status: "open", updated: "2026-12-06T11:00:00Z")
        f.game.skills["prices"] = SkillState(rating: 1060, answered: 10, correct: 8)
        f.journal.deals["same"] = deal("same", price: 1_000, updated: "2026-12-01T08:00:00Z")
        f.journal.deals["mine-newer"] = deal("mine-newer", price: 1_999, updated: "2026-12-02T08:00:00Z")
        f.journal.deals["theirs-newer"] = deal("theirs-newer", price: 3_333, updated: "2026-12-06T08:00:00Z")
        f.journal.deals["new-there"] = deal("new-there", price: 5_000, updated: "2026-12-06T09:00:00Z")
        f.journal.deals["deleted-here"] = deal("deleted-here", price: 6_000, updated: "2026-12-02T08:00:00Z")
        f.journal.deleted["deleted-there"] = "2026-12-03T08:00:00Z"
        f.settings.timerMode = .standard
        return f
    }

    func testExportRoundTrip() throws {
        let f = phone()
        let data = try Backup.export(f, now: now)
        let obj = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        XCTAssertEqual(obj["format"] as? String, "ironchain-backup")
        XCTAssertEqual(obj["version"] as? Int, 1)
        XCTAssertEqual(obj["exportedAt"] as? String, "2026-12-07T09:00:00Z")
        XCTAssertNil(obj["notificationLog"], "this phone's notification log is not exported")
        let b = try Backup.read(data)
        XCTAssertEqual(b.game, f.game)
        XCTAssertEqual(b.journal, f.journal)
        XCTAssertEqual(b.settings?.timerMode, .off)
        XCTAssertEqual(Backup.fileName(now: now), "IronChain-1405-09-16.json")

        // Importing your own export changes nothing.
        let same = Backup.plan(local: f, incoming: b, now: now)
        XCTAssertFalse(same.changesSomething)
        XCTAssertEqual(same.dealsUnchanged, 4)
        XCTAssertEqual(same.merged.game, f.game)
        XCTAssertEqual(same.merged.journal, f.journal)
        XCTAssertEqual(same.summaryFa, ["چیز تازه‌ای در این پشتیبان نیست."])
    }

    func testReadRejectsOtherFiles() {
        XCTAssertThrowsError(try Backup.read(Data("{oops".utf8))) { XCTAssertEqual($0 as? BackupError, .unreadable) }
        XCTAssertThrowsError(try Backup.read(Data(#"{"format": "something-else", "version": 1}"#.utf8))) {
            XCTAssertEqual($0 as? BackupError, .notABackup)
        }
        XCTAssertThrowsError(try Backup.read(Data(#"{"format": "ironchain-backup", "version": 9}"#.utf8))) {
            XCTAssertEqual($0 as? BackupError, .newerVersion(9))
        }
        XCTAssertThrowsError(try Backup.read(Data(#"{"format": "ironchain-backup", "version": 1, "game": "x"}"#.utf8))) {
            XCTAssertEqual($0 as? BackupError, .unreadable)
        }
        // A minimal valid backup.
        XCTAssertNoThrow(try Backup.read(Data(#"{"format": "ironchain-backup", "version": 1}"#.utf8)))
    }

    func testMergeDryRunAndApply() throws {
        let local = phone()
        let incoming = try Backup.read(Backup.export(otherPhone(), now: now))
        let plan = Backup.plan(local: local, incoming: incoming, now: now)

        // Deals: by id, the newer change wins; deletions newer than the last change win.
        XCTAssertEqual(plan.dealsAdded, 1)
        XCTAssertEqual(plan.dealsUpdated, 1)
        XCTAssertEqual(plan.dealsUnchanged, 1)
        XCTAssertEqual(plan.dealsKeptNewer, 1)
        XCTAssertEqual(plan.dealsRemoved, 1)
        let deals = plan.merged.journal.deals
        XCTAssertEqual(Set(deals.keys), ["same", "mine-newer", "theirs-newer", "new-there"])
        XCTAssertEqual(deals["mine-newer"]?.pricePerTon, 2_000)
        XCTAssertEqual(deals["theirs-newer"]?.pricePerTon, 3_333)
        XCTAssertNil(deals["deleted-here"], "deleted on this phone after its last change elsewhere")
        XCTAssertEqual(plan.merged.journal.deleted["deleted-there"], "2026-12-03T08:00:00Z")

        // Game: answers, days and badges are unioned; a resolved call beats an open one.
        let g = plan.merged.game
        XCTAssertEqual(plan.answersAdded, 1)
        XCTAssertEqual(g.answers["q1"]?.correct, true, "the phone's own answer is kept")
        XCTAssertNotNil(g.answers["q2"])
        XCTAssertEqual(plan.daysAdded, 1)
        XCTAssertEqual(g.days["1405/09/15"]?.briefDone, true)
        XCTAssertEqual(g.days["1405/09/15"]?.roundAnswered, 3)
        XCTAssertEqual(g.days["1405/09/15"]?.xp, 55)
        XCTAssertEqual(plan.callsAdded, 1)
        XCTAssertEqual(plan.callsUpdated, 1)
        XCTAssertEqual(g.calls["c-open"]?.status, "won")
        XCTAssertEqual(plan.badgesAdded, ["streak_7"])
        XCTAssertEqual(g.badges["first_call"], "2026-11-20T05:00:00Z", "the earlier date")
        // The streak comes from the side that played last; best values take the maximum.
        XCTAssertEqual(g.streak, 11)
        XCTAssertEqual(g.lastPlayedDay, "1405/09/16")
        XCTAssertEqual(g.freezes, 2)
        XCTAssertEqual(g.bestStreak, 11)
        XCTAssertEqual(g.skills["prices"]?.rating, 1060, "skills from the newer state")
        XCTAssertEqual(g.xp, 300, "XP never goes down")
        XCTAssertEqual(plan.xpBefore, 300)
        XCTAssertEqual(plan.xpAfter, 300)
        XCTAssertEqual(g.updatedAt, "2026-12-07T09:00:00Z")
        XCTAssertTrue(plan.changesSomething)
        XCTAssertEqual(plan.merged.settings.timerMode, .off, "the phone keeps its own settings")
        XCTAssertTrue(plan.summaryFa.contains("۱ معامله تازه"))
        XCTAssertTrue(plan.summaryFa.contains("۱ نشان تازه"))

        // The dry run changed nothing; applying it does, through the store.
        let store = GameStore.inMemory(local)
        XCTAssertEqual(store.file, local)
        try store.update(now: now) { $0.game = plan.merged.game; $0.journal = plan.merged.journal }
        XCTAssertEqual(store.journal.deals.count, 4)
        // Importing the same backup again is a no-op.
        let again = Backup.plan(local: store.file, incoming: incoming, now: now)
        XCTAssertEqual(again.dealsAdded + again.dealsUpdated + again.dealsRemoved + again.callsAdded + again.answersAdded, 0)
        XCTAssertFalse(again.changesSomething)
    }

    func testXPFromMergedDaysWhenLarger() {
        var a = StoreFile()
        a.game.xp = 40
        a.game.days["1405/09/10"] = { var d = DayRecord(day: "1405/09/10"); d.xp = 40; return d }()
        var b = StoreFile()
        b.game.xp = 30
        b.game.days["1405/09/11"] = { var d = DayRecord(day: "1405/09/11"); d.xp = 30; return d }()
        let p = Backup.plan(local: a, incoming: BackupFile(exportedAt: "", game: b.game, journal: b.journal, settings: nil), now: now)
        XCTAssertEqual(p.merged.game.xp, 70, "two phones played different days")
    }

    @MainActor
    func testControllerImportAndErase() async throws {
        let demo = TestFiles.demoSource()
        let store = GameStore.inMemory(phone())
        let g = GameController(source: demo, store: store, cache: .inMemory(), now: { self.now })
        let exported = try g.exportBackup()
        XCTAssertEqual(try Backup.read(exported).game, phone().game)
        let plan = try g.previewImport(Backup.export(otherPhone(), now: now))
        XCTAssertEqual(store.file.journal, phone().journal, "the preview writes nothing")
        try g.applyImport(plan)
        XCTAssertEqual(store.game.streak, 11)
        XCTAssertEqual(g.state.streak, 11)
        try g.eraseAll()
        XCTAssertEqual(store.game, GameState())
        XCTAssertTrue(store.journal.deals.isEmpty)
        XCTAssertEqual(g.state, GameState())
    }
}
