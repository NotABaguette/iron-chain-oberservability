import XCTest
@testable import IronChain

/// The controller plays a day end to end on the captured demo content, the same path the live
/// app takes (content cached per day, outcomes resolve calls, every action saved on the phone).
@MainActor
final class GameControllerTests: XCTestCase {
    private var dir: URL!

    override func setUp() {
        super.setUp()
        dir = TestFiles.tempDir()
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: dir)
        super.tearDown()
    }

    private func right(_ q: Question, _ g: GameController) -> String {
        for o in q.options {
            var e = GameEngine()
            if let out = try? e.submit(q, round: .daily, roundIDs: [q.id], day: g.today, week: "1405/09/14", choice: o.key,
                                       timing: AnswerTiming(elapsed: 1, limit: 30), now: g.now()), out.reveal.correct {
                return o.key
            }
        }
        return ""
    }

    func testDemoDayEndToEnd() async throws {
        let demo = TestFiles.demoSource()
        var clock = TestFiles.demoNow
        var f = StoreFile()
        f.game = try XCTUnwrap(demo.demoPlayer)
        let store = GameStore(url: dir.appendingPathComponent("player.json"))
        try store.update { $0 = f }
        let cache = ContentCache(dir: dir.appendingPathComponent("content"))
        let g = GameController(source: demo, store: store, cache: cache, now: { clock })

        await g.load()
        XCTAssertNil(g.errorText)
        XCTAssertFalse(g.contentFromCache)
        let day = try XCTUnwrap(g.day)
        XCTAssertEqual(day.day, "1405/09/16")
        XCTAssertEqual(day.roundKind, .daily)
        XCTAssertEqual(day.round.count, 3)
        XCTAssertNotNil(cache.content(day: "1405/09/16"), "today's content is kept on the phone")

        // The seeded calls resolve against the captured outcomes: billet up (won, +20 XP), rebar
        // flat (lost), the dollar down (won, +10 XP); this week's rebar call stays open.
        XCTAssertEqual(Set(g.unseenResults.map(\.status)), ["won", "lost"])
        XCTAssertEqual(g.unseenResults.count, 3)
        XCTAssertEqual(g.state.xp, 248 + 20 + 10)
        XCTAssertEqual(day.openCalls.map(\.id), ["rebar_ime:1405/09/21"])
        XCTAssertEqual(day.chipsLeft, 4)
        XCTAssertEqual(day.cards.first?.kind, "recap", "the app's own recap card leads the brief")
        // The missed concept due today is in the round.
        XCTAssertTrue(day.round.contains { $0.concept == "ratios.ratio_vs_mean.rebar" })
        XCTAssertEqual(day.steps, [.brief, .quiz, .results], "a call was already made this week, but not today")
            == false ? () : ()

        // The brief: +20, the streak goes to 7 and earns a freeze.
        let brief = try XCTUnwrap(g.finishBrief())
        XCTAssertEqual(brief.xp, 20)
        XCTAssertEqual(g.state.streak, 7)
        XCTAssertEqual(g.state.freezes, 2)

        // The quiz: one right, one wrong, one time-out; the timer pauses in the background.
        let q = try XCTUnwrap(g.day?.round)
        g.startTimer(for: q[0], voiceOver: false)
        clock = clock.addingTimeInterval(3)
        g.pauseTimer()
        clock = clock.addingTimeInterval(600) // ten minutes in the background
        g.resumeTimer()
        clock = clock.addingTimeInterval(2)
        let a1 = try g.submit(q[0], choice: right(q[0], g))
        XCTAssertTrue(a1.reveal.correct)
        XCTAssertEqual(a1.record.ms, 5_000, "the background time does not count")
        XCTAssertTrue(a1.record.inTime)

        g.startTimer(for: q[1], voiceOver: false)
        let wrong = q[1].options.first { $0.key != right(q[1], g) }?.key
        let a2 = try g.submit(q[1], choice: wrong)
        XCTAssertFalse(a2.reveal.correct)
        XCTAssertEqual(g.reveal(q[1])?.correctChoice, right(q[1], g))

        g.startTimer(for: q[2], voiceOver: false)
        clock = clock.addingTimeInterval(TimeInterval(q[2].timeLimitS ?? 30) + 1)
        XCTAssertTrue(g.timer?.isOver(at: clock) ?? false)
        let a3 = try g.submit(q[2], choice: nil)
        XCTAssertFalse(a3.reveal.correct)
        XCTAssertNil(g.timer)

        // VoiceOver: no timer at all.
        g.startTimer(for: q[0], voiceOver: true)
        XCTAssertEqual(g.timer?.mode, .off)

        // A call, then everything is saved on the phone.
        let billet = try XCTUnwrap(g.content?.targets.first { $0.target == "billet_ime" })
        let p = try g.placeCall(billet, direction: "flat", stake: 1)
        XCTAssertEqual(p.xp, 5 + 30, "the call and the missions bonus")
        XCTAssertTrue(g.day?.allDone ?? false)
        XCTAssertEqual(g.day?.chipsLeft, 3)

        let saved = GameStore(url: dir.appendingPathComponent("player.json"))
        XCTAssertEqual(saved.game, g.state)
        XCTAssertEqual(saved.game.answers.count, 3)

        // A relaunch the same day reads the kept content, not the server's.
        let g2 = GameController(source: demo, store: saved, cache: ContentCache(dir: dir.appendingPathComponent("content")), now: { clock })
        await g2.load()
        XCTAssertTrue(g2.contentFromCache)
        XCTAssertEqual(g2.day?.round.map(\.id), q.map(\.id))
        XCTAssertTrue(g2.day?.allDone ?? false)
        XCTAssertTrue(g2.unseenResults.isEmpty, "already resolved")

        // Notifications: today is played, so the plan starts tomorrow; at most one a day.
        let plan = g2.notificationPlan(lastOpened: clock)
        XCTAssertFalse(plan.contains { $0.day == "1405/09/16" })
        XCTAssertTrue(Dictionary(grouping: plan, by: \.day).values.allSatisfy { $0.count == 1 })
        g2.recordNotifications(plan)
        XCTAssertEqual(saved.file.notificationLog.fired.count, plan.count)
    }

    func testDemoControllerIsInMemoryAndOpportunityBadge() async throws {
        let demo = TestFiles.demoSource()
        let g = GameController.make(for: demo)
        XCTAssertNil(g.store.url, "demo progress is never written to disk")
        XCTAssertEqual(g.today, "1405/09/16", "the demo clock starts at the capture time")
        await g.load()
        XCTAssertEqual(g.state.level, 2)
        for id in ["o1", "o2", "o3"] { _ = g.openedOpportunity(id) }
        XCTAssertNotNil(g.state.badges["deal_hunter"], "two opened in the seed + three")
        g.updateSettings { $0.timerMode = .extended }
        g.startTimer(for: try XCTUnwrap(g.day?.round.first), voiceOver: true)
        XCTAssertEqual(g.timer?.mode, .extended)
        XCTAssertEqual(g.store.settings.timerMode, .extended)
        // The outcomes request depends only on today's date.
        XCTAssertEqual(GameController.outcomesFrom(today: "1405/09/16"), GameDay.add("1405/09/16", -360))
    }

    func testOfflineWithoutContentShowsAnError() async {
        let empty = DemoDataSource(demoURL: nil, gameURL: nil)
        let g = GameController(source: empty, store: .inMemory(), cache: .inMemory(), now: { TestFiles.demoNow })
        await g.load()
        XCTAssertNil(g.day)
        XCTAssertNotNil(g.errorText)
    }
}
