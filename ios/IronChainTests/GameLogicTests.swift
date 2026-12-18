import XCTest
@testable import IronChain

/// The pure game logic in Core/GameLogic.swift and Core/NotificationPlanner.swift.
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
        var p = GameProfile(xp: 248, level: 2, streak: 6)
        XCTAssertEqual(LevelMath.progress(p), 0.74, accuracy: 1e-9)
        XCTAssertEqual(LevelMath.remaining(p), 52)
        XCTAssertEqual(LevelMath.displayTitle(p), "کارآموز")
        // The server's fields win; nil next = top level.
        p.levelFloorXp = 0
        p.nextLevelXp = nil
        p.levelTitleFa = "ویژه"
        XCTAssertNil(LevelMath.remaining(p))
        XCTAssertEqual(LevelMath.progress(p), 1)
        XCTAssertEqual(LevelMath.displayTitle(p), "ویژه")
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

    func testDemoBriefFitsSixtySeconds() throws {
        let t = try XCTUnwrap(TestFiles.demoSource().game).todaySnapshot()
        let cards = t.brief?.cards ?? []
        XCTAssertGreaterThanOrEqual(cards.count, 5)
        XCTAssertLessThanOrEqual(StoryPlayer(count: cards.count).totalSeconds, 60)
    }

    // MARK: quiz

    func testQuizClock() {
        let start = Date(timeIntervalSince1970: 1_000)
        let c = QuizClock(limit: 20, startedAt: start)
        let at5 = start.addingTimeInterval(5.2)
        XCTAssertEqual(c.remaining(at: at5), 14.8, accuracy: 1e-6)
        XCTAssertEqual(c.secondsLeft(at: at5), 15)
        XCTAssertEqual(c.milliseconds(at: at5), 5_200)
        XCTAssertEqual(c.fractionRemaining(at: at5), 0.74, accuracy: 1e-6)
        XCTAssertFalse(c.isOver(at: at5))
        XCTAssertTrue(c.isOver(at: start.addingTimeInterval(20)))
        XCTAssertEqual(c.remaining(at: start.addingTimeInterval(99)), 0)
        XCTAssertEqual(c.elapsed(at: start.addingTimeInterval(-3)), 0)
        XCTAssertEqual(QuizClock(limit: nil, startedAt: start).limit, 20)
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
        // The demo's weekly call closes at the end of Friday, Tehran.
        let now = TestFiles.demoNow
        let close = DemoGame.closing(horizon: "week", now: now)
        XCTAssertEqual(ISOTime.string(close), "2026-12-11T20:29:59Z")
        XCTAssertEqual(Countdown.text(from: now, to: close), "۵ روز و ۱۵ ساعت")
        XCTAssertEqual(ISOTime.string(DemoGame.closing(horizon: "day", now: now)), "2026-12-06T20:29:59Z")
        // On a Friday the week closes the same night.
        let friday = ISOTime.parse("2026-12-11T10:00:00Z")!
        XCTAssertEqual(ISOTime.string(DemoGame.closing(horizon: "week", now: friday)), "2026-12-11T20:29:59Z")
    }

    func testISOTime() {
        XCTAssertNotNil(ISOTime.parse("2026-12-18T19:00:00Z"))
        XCTAssertNotNil(ISOTime.parse("2026-12-18T19:00:00.123Z"))
        XCTAssertNotNil(ISOTime.parse("2026-12-18T19:00:00+03:30"))
        XCTAssertEqual(ISOTime.parse("2026-12-18T19:00:00"), ISOTime.parse("2026-12-18T19:00:00Z"))
        XCTAssertNil(ISOTime.parse("فردا"))
        XCTAssertNil(ISOTime.parse(nil))
    }

    // MARK: notifications

    private func input(_ now: String, played: Bool = false, streak: Int = 6, freezes: Int = 0,
                       server: [GameNotification] = [], delivered: Set<String> = [],
                       settings: ReminderSettings = ReminderSettings(), days: Int = 3) -> NotificationPlanner.Input {
        NotificationPlanner.Input(now: ISOTime.parse(now)!, settings: settings, gameDay: "1405/09/15", playedToday: played,
                                  streak: streak, freezes: freezes, server: server, delivered: delivered,
                                  includeAchievements: false, days: days)
    }

    private func tehran(_ d: Date) -> String {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = Jalali.tehran
        f.dateFormat = "yyyy-MM-dd HH:mm"
        return f.string(from: d)
    }

    func testDailyAndStreakReminders() {
        // 07:00 Tehran on 1405/09/15, not played yet.
        let early = NotificationPlanner.plan(input("2026-12-06T03:30:00Z"))
        XCTAssertEqual(early.filter { $0.kind == .daily }.map { tehran($0.fireAt) },
                       ["2026-12-06 08:30", "2026-12-07 08:30", "2026-12-08 08:30"])
        XCTAssertEqual(early.filter { $0.kind == .streak }.map { tehran($0.fireAt) }, ["2026-12-06 21:00"])
        XCTAssertEqual(early.first?.id, "daily-2026-12-06")
        XCTAssertTrue(early.first { $0.kind == .streak }?.title.contains("۶") ?? false)

        // 10:00, played: no reminder today; the streak note moves to tomorrow.
        let played = NotificationPlanner.plan(input("2026-12-06T06:30:00Z", played: true, streak: 7))
        XCTAssertEqual(played.filter { $0.kind == .daily }.map { tehran($0.fireAt) }, ["2026-12-07 08:30", "2026-12-08 08:30"])
        XCTAssertEqual(played.filter { $0.kind == .streak }.map(\.id), ["streak-2026-12-07"])

        // 10:00, not played, a freeze in hand: today's and tomorrow's streak notes.
        let freeze = NotificationPlanner.plan(input("2026-12-06T06:30:00Z", freezes: 1))
        XCTAssertEqual(freeze.filter { $0.kind == .streak }.map(\.id), ["streak-2026-12-06", "streak-2026-12-07"])

        // 22:00, not played: too late for today's notes.
        let late = NotificationPlanner.plan(input("2026-12-06T18:30:00Z"))
        XCTAssertTrue(late.filter { $0.kind == .streak }.isEmpty)
        XCTAssertEqual(late.first?.id, "daily-2026-12-07")

        // No streak, reminders off, a custom time.
        var s = ReminderSettings()
        s.hour = 19
        s.minute = 5
        s.streakEnabled = false
        let custom = NotificationPlanner.plan(input("2026-12-06T03:30:00Z", streak: 0, settings: s, days: 1))
        XCTAssertEqual(custom.map { tehran($0.fireAt) }, ["2026-12-06 19:05"])
        s.dailyEnabled = false
        XCTAssertTrue(NotificationPlanner.plan(input("2026-12-06T03:30:00Z", settings: s)).isEmpty)

        // The game state of another day does not count as played today.
        var other = input("2026-12-06T03:30:00Z", played: true)
        other.gameDay = "1405/09/14"
        XCTAssertEqual(NotificationPlanner.plan(other).first?.id, "daily-2026-12-06")
    }

    func testServerNotifications() {
        let n = [
            GameNotification(id: "pred-41", kind: "prediction_resolved", titleFa: "پیش‌بینی دلار باخت", bodyFa: "…", at: "2026-12-06T04:00:00Z"),
            GameNotification(id: "opp-1", kind: "top_opportunity", titleFa: "فرصت تازه", bodyFa: nil, at: "2026-12-06T04:30:00Z"),
            GameNotification(id: "dw-1", kind: "data_warning", titleFa: "داده عقب است", bodyFa: nil, at: nil),
            GameNotification(id: "lv-3", kind: "level_up", titleFa: "سطح ۳", bodyFa: nil, at: nil),
            GameNotification(id: "old", kind: "prediction_resolved", titleFa: "قدیمی", bodyFa: nil, at: "2026-12-01T04:00:00Z"),
            GameNotification(id: "x", kind: "something_new", titleFa: "؟", bodyFa: nil, at: nil),
        ]
        let p = NotificationPlanner.plan(input("2026-12-06T06:30:00Z", played: true, server: n, delivered: ["opp-1"], days: 1))
        let server = p.filter { $0.kind == .server }
        XCTAssertEqual(server.map(\.id), ["srv-pred-41"], "delivered, off by default, achievements, too old and unknown are skipped")
        XCTAssertEqual(server.first?.body, "…")

        var s = ReminderSettings()
        s.dataWarningsEnabled = true
        s.callResultsEnabled = false
        var i = input("2026-12-06T06:30:00Z", played: true, server: n, settings: s, days: 1)
        i.includeAchievements = true
        XCTAssertEqual(Set(NotificationPlanner.plan(i).filter { $0.kind == .server }.map(\.id)), ["srv-opp-1", "srv-dw-1", "srv-lv-3"])

        // Inside the quiet hours (23:00) server notes wait until 08:00.
        let night = NotificationPlanner.plan(input("2026-12-06T19:30:00Z", played: true, server: [n[0]], days: 1))
        XCTAssertEqual(night.filter { $0.kind == .server }.map { tehran($0.fireAt) }, ["2026-12-07 08:00"])
        let cal = NotificationPlanner.tehranGregorian
        let earlyMorning = ISOTime.parse("2026-12-06T02:00:00Z")! // 05:30 Tehran
        XCTAssertEqual(tehran(NotificationPlanner.outOfQuietHours(earlyMorning, calendar: cal)), "2026-12-06 08:00")
        let noon = ISOTime.parse("2026-12-06T08:30:00Z")!
        XCTAssertEqual(NotificationPlanner.outOfQuietHours(noon, calendar: cal), noon)
    }

    func testReminderSettingsRoundTrip() throws {
        let d = try XCTUnwrap(UserDefaults(suiteName: "game-logic-tests"))
        d.removePersistentDomain(forName: "game-logic-tests")
        XCTAssertEqual(ReminderSettings.load(d), ReminderSettings())
        var s = ReminderSettings()
        s.hour = 7
        s.dealsEnabled = false
        s.save(d)
        XCTAssertEqual(ReminderSettings.load(d), s)
        d.removePersistentDomain(forName: "game-logic-tests")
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
