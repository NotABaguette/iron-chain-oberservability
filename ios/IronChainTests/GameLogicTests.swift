import XCTest
@testable import IronChain

/// The pure game logic in Core/GameLogic.swift: levels, the story player, the quiz timer, countdowns.
final class GameLogicTests: XCTestCase {
    // MARK: levels

    func testLevelTable() {
        XCTAssertEqual(LevelMath.level(forXP: 0), 1)
        XCTAssertEqual(LevelMath.level(forXP: 99), 1)
        XCTAssertEqual(LevelMath.level(forXP: 100), 2)
        XCTAssertEqual(LevelMath.level(forXP: 299), 2)
        XCTAssertEqual(LevelMath.level(forXP: 300), 3)
        XCTAssertEqual(LevelMath.level(forXP: 999), 4)
        XCTAssertEqual(LevelMath.level(forXP: 1000), 5)
        XCTAssertEqual(LevelMath.level(forXP: 1500), 6)
        XCTAssertEqual(LevelMath.level(forXP: 2099), 6)
        XCTAssertEqual(LevelMath.level(forXP: 2100), 7)
        XCTAssertEqual(LevelMath.level(forXP: -5), 1)
        XCTAssertEqual(LevelMath.floor(level: 7), 2100)
        XCTAssertEqual(LevelMath.nextFloor(level: 2), 300)
        XCTAssertEqual(LevelMath.title(level: 1), "شاگرد بازار")
        XCTAssertEqual(LevelMath.title(level: 3), "معامله‌گر")
        XCTAssertEqual(LevelMath.title(level: 9), "استاد بازار")
        for xp in stride(from: 0, through: 5000, by: 37) {
            let l = LevelMath.level(forXP: xp)
            XCTAssertLessThanOrEqual(LevelMath.floor(level: l), xp)
            XCTAssertGreaterThan(LevelMath.nextFloor(level: l), xp)
        }
    }

    func testLevelProgress() {
        XCTAssertEqual(LevelMath.progress(xp: 248, floor: 100, next: 300), 0.74, accuracy: 1e-9)
        XCTAssertEqual(LevelMath.progress(xp: 50, floor: 100, next: 300), 0)
        XCTAssertEqual(LevelMath.progress(xp: 400, floor: 100, next: 300), 1)
        XCTAssertEqual(LevelMath.progress(xp: 9000, floor: 1500, next: nil), 1)
        let e = GameEngine(state: { var g = GameState(); g.xp = 248; return g }())
        XCTAssertEqual(e.profile.level, 2)
        XCTAssertEqual(e.profile.titleFa, "کارآموز")
        XCTAssertEqual(e.profile.progress, 0.74, accuracy: 1e-9)
        XCTAssertEqual(e.profile.remaining, 52)
    }

    // MARK: stories

    func testTapZonesFollowReadingOrder() {
        // Right-to-left: the right (leading) 30% goes back, the left side goes forward.
        XCTAssertEqual(StoryTapZone.zone(x: 380, width: 400, rightToLeft: true), .back)
        XCTAssertEqual(StoryTapZone.zone(x: 290, width: 400, rightToLeft: true), .back)
        XCTAssertEqual(StoryTapZone.zone(x: 270, width: 400, rightToLeft: true), .next)
        XCTAssertEqual(StoryTapZone.zone(x: 20, width: 400, rightToLeft: true), .next)
        // Left-to-right mirrors it.
        XCTAssertEqual(StoryTapZone.zone(x: 20, width: 400, rightToLeft: false), .back)
        XCTAssertEqual(StoryTapZone.zone(x: 380, width: 400, rightToLeft: false), .next)
        XCTAssertEqual(StoryTapZone.zone(x: 10, width: 0, rightToLeft: true), .next)
        XCTAssertEqual(StoryTapZone.zone(leadingFraction: 0.29), .back)
        XCTAssertEqual(StoryTapZone.zone(leadingFraction: 0.3), .next)
    }

    func testStoryPlayerAdvancesPausesAndFinishes() {
        var s = StoryPlayer(count: 3, duration: 8)
        XCTAssertEqual(s.index, 0)
        XCTAssertFalse(s.tick(4))
        XCTAssertEqual(s.segment(0), 0.5, accuracy: 1e-9)
        XCTAssertEqual(s.segment(1), 0)
        XCTAssertTrue(s.tick(4))
        XCTAssertEqual(s.index, 1)
        XCTAssertEqual(s.segment(0), 1)
        XCTAssertEqual(s.current, 0)

        s.pause()
        XCTAssertTrue(s.isPaused)
        XCTAssertFalse(s.tick(20))
        XCTAssertEqual(s.index, 1)
        s.pause("sheet")
        s.resume()
        XCTAssertTrue(s.isPaused, "another pause reason is still active")
        s.resume("sheet")
        XCTAssertFalse(s.isPaused)

        s.tap(.back)
        XCTAssertEqual(s.index, 0)
        s.tick(3)
        s.tap(.back)
        XCTAssertEqual(s.index, 0, "back on the first card restarts it")
        XCTAssertEqual(s.current, 0)

        s.tap(.next)
        s.tap(.next)
        XCTAssertTrue(s.isLast)
        XCTAssertFalse(s.isFinished)
        s.tick(8)
        XCTAssertTrue(s.isFinished)
        XCTAssertEqual((0..<3).map { s.segment($0) }, [1, 1, 1])
        s.tap(.next)
        s.tap(.back)
        XCTAssertTrue(s.isFinished, "taps after the end do nothing")
        s.jump(to: 1)
        XCTAssertFalse(s.isFinished)
        XCTAssertEqual(s.index, 1)

        var f = StoryPlayer(count: 2)
        f.freeze(at: 0.4)
        XCTAssertEqual(f.current, 0.4, accuracy: 1e-9)
        XCTAssertFalse(f.tick(100))

        XCTAssertTrue(StoryPlayer(count: 0).isFinished)
        XCTAssertEqual(StoryPlayer(count: 5, start: 9).index, 4)
    }

    func testBriefFitsSixtySeconds() throws {
        let c = try API.decode(GameContent.self, from: TestFiles.fixture("game_content"))
        XCTAssertGreaterThanOrEqual(c.cards.count, 5)
        XCTAssertLessThanOrEqual(StoryPlayer(count: c.cards.count + 1).totalSeconds, 64, "brief + the app's recap card")
        XCTAssertLessThanOrEqual(StoryPlayer(count: c.cards.count).totalSeconds, 60)
    }

    // MARK: quiz

    func testQuizTimerPausesAndRelaxes() {
        let start = Date(timeIntervalSince1970: 1_000)
        var t = QuizTimer(limit: 20, start: start)
        let at5 = start.addingTimeInterval(5.2)
        XCTAssertEqual(t.remaining(at: at5) ?? -1, 14.8, accuracy: 1e-6)
        XCTAssertEqual(t.secondsLeft(at: at5), 15)
        XCTAssertEqual(t.fractionRemaining(at: at5) ?? -1, 0.74, accuracy: 1e-6)
        XCTAssertEqual(t.bonus(at: at5), 4)
        XCTAssertFalse(t.isOver(at: at5))
        XCTAssertTrue(t.isOver(at: start.addingTimeInterval(20)))
        XCTAssertEqual(t.remaining(at: start.addingTimeInterval(99)), 0)
        XCTAssertEqual(t.elapsed(at: start.addingTimeInterval(-3)), 0)
        XCTAssertEqual(QuizTimer(limit: nil, start: start).limit, 30)

        // The app leaves the foreground for a minute: the clock stops and resumes where it was.
        t.pause(at: start.addingTimeInterval(10))
        XCTAssertTrue(t.isPaused)
        XCTAssertEqual(t.elapsed(at: start.addingTimeInterval(70)), 10, accuracy: 1e-9)
        XCTAssertFalse(t.isOver(at: start.addingTimeInterval(70)))
        t.pause(at: start.addingTimeInterval(80))
        XCTAssertEqual(t.elapsed(at: start.addingTimeInterval(80)), 10, accuracy: 1e-9, "a second pause is a no-op")
        t.resume(at: start.addingTimeInterval(70))
        XCTAssertEqual(t.elapsed(at: start.addingTimeInterval(75)), 15, accuracy: 1e-9)
        XCTAssertEqual(t.timing(at: start.addingTimeInterval(75)).elapsed, 15, accuracy: 1e-9)
        XCTAssertFalse(t.timing(at: start).relaxed)

        // Relaxed modes: ten times the limit, or no timer; no speed bonus either way.
        let ext = QuizTimer(limit: 30, mode: .extended, start: start)
        XCTAssertEqual(ext.limit, 300)
        XCTAssertFalse(ext.isOver(at: start.addingTimeInterval(299)))
        XCTAssertEqual(ext.bonus(at: start), 0)
        XCTAssertTrue(ext.timing(at: start).relaxed)
        let off = QuizTimer(limit: 30, mode: .off, start: start)
        XCTAssertNil(off.limit)
        XCTAssertNil(off.secondsLeft(at: start))
        XCTAssertNil(off.fractionRemaining(at: start))
        XCTAssertFalse(off.isOver(at: start.addingTimeInterval(86_400)))
        // VoiceOver turns the standard timer off, but keeps a chosen extension.
        XCTAssertEqual(TimerMode.standard.effective(voiceOver: true), .off)
        XCTAssertEqual(TimerMode.standard.effective(voiceOver: false), .standard)
        XCTAssertEqual(TimerMode.extended.effective(voiceOver: true), .extended)
    }

    func testSpeedBonus() {
        XCTAssertEqual(SpeedBonus.estimate(elapsed: 0, limit: 20), 5)
        XCTAssertEqual(SpeedBonus.estimate(elapsed: 2, limit: 20), 5)
        XCTAssertEqual(SpeedBonus.estimate(elapsed: 4, limit: 20), 4)
        XCTAssertEqual(SpeedBonus.estimate(elapsed: 10, limit: 20), 3)
        XCTAssertEqual(SpeedBonus.estimate(elapsed: 19.9, limit: 20), 1)
        XCTAssertEqual(SpeedBonus.estimate(elapsed: 20, limit: 20), 0)
        XCTAssertEqual(SpeedBonus.estimate(elapsed: 31, limit: 20), 0)
        XCTAssertEqual(SpeedBonus.label(3), "+۳ جایزه سرعت")
        XCTAssertEqual(SpeedBonus.label(0), "بدون جایزه سرعت")
    }

    func testCombo() {
        var c = ComboCounter()
        c.record(correct: true)
        XCTAssertNil(c.label)
        c.record(correct: true)
        XCTAssertEqual(c.label, "کمبو ×۲")
        c.record(correct: true)
        c.record(correct: false)
        XCTAssertEqual(c.current, 0)
        XCTAssertEqual(c.best, 3)
        XCTAssertNil(c.label)
    }

    // MARK: countdown

    func testCountdownText() {
        XCTAssertEqual(Countdown.text(seconds: 2 * 86_400 + 5 * 3_600 + 30), "۲ روز و ۵ ساعت")
        XCTAssertEqual(Countdown.text(seconds: 3 * 86_400), "۳ روز")
        XCTAssertEqual(Countdown.text(seconds: 3 * 3_600 + 12 * 60), "۳ ساعت و ۱۲ دقیقه")
        XCTAssertEqual(Countdown.text(seconds: 3_600), "۱ ساعت")
        XCTAssertEqual(Countdown.text(seconds: 8 * 60 + 59), "۸ دقیقه")
        XCTAssertEqual(Countdown.text(seconds: 42), "کمتر از یک دقیقه")
        XCTAssertEqual(Countdown.text(seconds: 0), "بسته شد")
        XCTAssertEqual(Countdown.text(seconds: -10), "بسته شد")
        XCTAssertNil(Countdown.text(from: Date(), to: nil))
        XCTAssertEqual(Countdown.clock(seconds: 7), "۷")
        XCTAssertEqual(Countdown.clock(seconds: 65), "۱:۰۵")
        XCTAssertEqual(Countdown.clock(seconds: -1), "۰")
        // The week's calls close at the end of Friday 1405/09/20, Tehran.
        let now = ISOTime.parse("2026-12-06T05:00:00Z")!
        XCTAssertEqual(Countdown.text(from: now, to: ISOTime.parse("2026-12-11T20:29:59Z")), "۵ روز و ۱۵ ساعت")
    }

    func testISOTime() {
        XCTAssertNotNil(ISOTime.parse("2026-12-18T19:00:00Z"))
        XCTAssertNotNil(ISOTime.parse("2026-12-18T19:00:00.123Z"))
        XCTAssertNotNil(ISOTime.parse("2026-12-18T19:00:00+03:30"))
        XCTAssertEqual(ISOTime.parse("2026-12-18T19:00:00"), ISOTime.parse("2026-12-18T19:00:00Z"))
        XCTAssertNil(ISOTime.parse("فردا"))
        XCTAssertNil(ISOTime.parse(nil))
    }

    // MARK: formatting of contract units

    func testUnitFormatting() {
        XCTAssertEqual(Fmt.value(0.946, unit: "ratio"), "۹۴٫۶٪")
        XCTAssertEqual(Fmt.value(29.2, unit: "pct"), "۲۹٫۲٪")
        XCTAssertEqual(Fmt.value(nil, unit: "pct"), Fmt.dash)
        XCTAssertFalse(Fmt.value(781_186_199, unit: "rial_per_ton").isEmpty)
        XCTAssertFalse(Fmt.value(2_934_000, unit: "rial").isEmpty)
        XCTAssertFalse(Fmt.value(12, unit: "unknown_unit").isEmpty)
        XCTAssertEqual(Fmt.codeText(Fmt.familyLabel, "cheap_vs_chain"), Fmt.familyLabel["cheap_vs_chain"])
        XCTAssertEqual(Fmt.codeText(Fmt.familyLabel, "brand_new"), "brand_new")
    }
}
