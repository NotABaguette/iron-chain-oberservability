import XCTest
@testable import IronChain

/// At most one notification a day, informational, quiet hours, no badge (docs/ios-design-rules.md).
/// Times: 2026-12-07 is 1405/09/16; Tehran is UTC+03:30.
final class NotificationPlannerTests: XCTestCase {
    private func at(_ iso: String) -> Date { ISOTime.parse(iso)! }

    private func streak(_ n: Int = 6, freezes: Int = 0, played: Bool = false) -> StreakStatus {
        StreakStatus(current: n, best: 9, freezes: freezes, playedToday: played, freezesNeeded: 0, broken: false, lastRun: 0)
    }

    private func input(_ now: String, played: Bool = false, streak s: StreakStatus? = nil, settings: NotificationSettings = NotificationSettings(),
                       resolved: [CallRecord] = [], server: [ContentNotification] = [], log: NotificationLog = NotificationLog(),
                       lastOpened: String? = nil) -> NotificationPlanner.Input {
        NotificationPlanner.Input(now: at(now), settings: settings, playedToday: played, streak: s ?? streak(played: played),
                                  resolved: resolved, server: server, log: log, lastOpened: lastOpened.map(at))
    }

    private func wonCall() -> CallRecord {
        var c = CallRecord(id: "billet_ime:1405/09/07", target: "billet_ime", nameFa: "شمش (بورس کالا)", horizon: "week", unit: nil,
                           flatBandPct: 1, period: "1405/09/07", basePeriod: "1405/08/30", week: "1405/08/30", closesAt: nil,
                           direction: "up", stake: 2, baseValueAtCall: nil, madeAt: "2026-11-22T05:42:00Z", updatedAt: "2026-11-22T05:42:00Z")
        c.status = "won"
        c.changePct = 10.97
        c.actualDirection = "up"
        c.points = 20
        c.resolvedAt = "2026-12-07T06:00:00Z"
        return c
    }

    private func server(_ id: String, kind: String, at: String?) -> ContentNotification {
        try! API.decode(ContentNotification.self, from: Data(("{\"id\": \"" + id + "\", \"kind\": \"" + kind + "\", \"title_fa\": \"عنوان\", \"body_fa\": \"متن\", \"at\": "
                                                              + (at.map { "\"" + $0 + "\"" } ?? "null") + ", \"opportunity_id\": \"x\"}").utf8))
    }

    private func perDay(_ plan: [PlannedNotification]) -> [String: Int] {
        Dictionary(grouping: plan, by: \.day).mapValues(\.count)
    }

    func testDailyRemindersOnePerDayAndAutoPause() {
        // 07:00 Tehran, opened now: reminders at 08:30 today and the next three days, nothing after.
        let plan = NotificationPlanner.plan(input("2026-12-07T03:30:00Z", lastOpened: "2026-12-07T03:30:00Z"))
        XCTAssertEqual(plan.map(\.id), ["daily-1405/09/16", "daily-1405/09/17", "daily-1405/09/18", "daily-1405/09/19"])
        XCTAssertEqual(ISOTime.string(plan[0].fireAt), "2026-12-07T05:00:00Z")
        XCTAssertTrue(perDay(plan).values.allSatisfy { $0 == 1 })
        XCTAssertTrue(plan.allSatisfy { $0.level == .active && !$0.title.isEmpty && !$0.body.contains("!") })
        XCTAssertFalse(plan.contains { $0.kind == .streak }, "never on a day with the reminder")
        // Not opened for three days: only today; for five: no reminders at all.
        XCTAssertEqual(NotificationPlanner.plan(input("2026-12-07T03:30:00Z", lastOpened: "2026-12-04T10:00:00Z")).map(\.id),
                       ["daily-1405/09/16"])
        XCTAssertTrue(NotificationPlanner.plan(input("2026-12-07T03:30:00Z", lastOpened: "2026-12-02T10:00:00Z")).isEmpty)
        // Played today: today's reminder is dropped.
        let played = NotificationPlanner.plan(input("2026-12-07T03:30:00Z", played: true, lastOpened: "2026-12-07T03:30:00Z"))
        XCTAssertEqual(played.first?.day, "1405/09/17")
        // Paused: nothing.
        var paused = NotificationSettings()
        paused.paused = true
        XCTAssertTrue(NotificationPlanner.plan(input("2026-12-07T03:30:00Z", settings: paused)).isEmpty)
    }

    func testStreakNoteOnlyWhenNothingElseThatDay() {
        var noDaily = NotificationSettings()
        noDaily.dailyEnabled = false
        // Not played, streak alive: an evening note today (passive), not tomorrow without a freeze.
        let p = NotificationPlanner.plan(input("2026-12-07T06:30:00Z", settings: noDaily))
        XCTAssertEqual(p.map(\.id), ["streak-1405/09/16"])
        XCTAssertEqual(ISOTime.string(p[0].fireAt), "2026-12-07T17:30:00Z")
        XCTAssertEqual(p[0].level, .passive)
        XCTAssertEqual(p[0].title, "۶ روز پیاپی")
        XCTAssertFalse(p[0].body.contains("خطر"), "no guilt or fear copy")
        // With a freeze, tomorrow's note is planned too.
        XCTAssertEqual(NotificationPlanner.plan(input("2026-12-07T06:30:00Z", streak: streak(freezes: 1), settings: noDaily)).map(\.id),
                       ["streak-1405/09/16", "streak-1405/09/17"])
        // Played today: no note today; tomorrow's evening note.
        XCTAssertEqual(NotificationPlanner.plan(input("2026-12-07T06:30:00Z", played: true, streak: streak(played: true), settings: noDaily)).map(\.id),
                       ["streak-1405/09/17"])
        // No streak, or a broken one: nothing.
        XCTAssertTrue(NotificationPlanner.plan(input("2026-12-07T06:30:00Z", streak: streak(0), settings: noDaily)).isEmpty)
        // The reminder already went today: no streak note on the same day.
        var log = NotificationLog()
        log.fired["daily-1405/09/16"] = "2026-12-07T05:00:00Z"
        let afterReminder = NotificationPlanner.plan(input("2026-12-07T06:30:00Z", log: log, lastOpened: "2026-12-07T06:30:00Z"))
        XCTAssertFalse(afterReminder.contains { $0.day == "1405/09/16" })
        // Reminders on but today's time has passed and none went: the evening note is allowed.
        let late = NotificationPlanner.plan(input("2026-12-07T06:30:00Z", lastOpened: "2026-12-07T06:30:00Z"))
        XCTAssertEqual(late.first?.id, "streak-1405/09/16")
        XCTAssertEqual(perDay(late)["1405/09/16"], 1)
    }

    func testInformationalNotesWinTheDay() {
        let now = "2026-12-07T06:30:00Z" // 10:00 Tehran
        // A resolved call beats a top opportunity; the day's reminder is then skipped.
        let opp = server("opp-cheap_vs_chain:rebar:1405/08", kind: "top_opportunity", at: "2026-12-07T04:00:00Z")
        let p = NotificationPlanner.plan(input(now, resolved: [wonCall()], server: [opp], lastOpened: now))
        XCTAssertEqual(p.first?.kind, .callResult)
        XCTAssertEqual(p.first?.id, "call-billet_ime:1405/09/07")
        XCTAssertEqual(p.first?.title, "نتیجه پیش‌بینی شمش (بورس کالا)")
        XCTAssertTrue(p.first?.body.contains("درست بود") ?? false)
        XCTAssertEqual(perDay(p)["1405/09/16"], 1)
        XCTAssertFalse(p.contains { $0.kind == .opportunity })
        XCTAssertEqual(p.dropFirst().map(\.kind), [.daily, .daily, .daily])

        // Without a call: the opportunity, with its id for the deep link.
        let o = NotificationPlanner.plan(input(now, server: [opp], lastOpened: now))
        XCTAssertEqual(o.first?.id, "srv-opp-cheap_vs_chain:rebar:1405/08")
        XCTAssertEqual(o.first?.opportunityID, "x")
        // Deduplicated by id once delivered; too old (over a day) is skipped; unknown kinds ignored.
        var log = NotificationLog()
        log.fired["srv-opp-cheap_vs_chain:rebar:1405/08"] = "2026-12-06T06:00:00Z"
        XCTAssertFalse(NotificationPlanner.plan(input(now, server: [opp], log: log)).contains { $0.kind == .opportunity })
        let old = server("opp-old", kind: "top_opportunity", at: "2026-12-05T06:00:00Z")
        XCTAssertFalse(NotificationPlanner.plan(input(now, server: [old])).contains { $0.kind == .opportunity })
        let odd = server("9", kind: "level_up", at: "2026-12-07T06:00:00Z")
        XCTAssertFalse(NotificationPlanner.plan(input(now, server: [odd])).contains { $0.kind == .opportunity || $0.kind == .dataWarning })
        // Data warnings only when asked for; deals can be turned off.
        let warn = server("warn-fx-1405/09/14", kind: "data_warning", at: "2026-12-07T05:00:00Z")
        XCTAssertFalse(NotificationPlanner.plan(input(now, server: [warn])).contains { $0.kind == .dataWarning })
        var s = NotificationSettings()
        s.dataWarningsEnabled = true
        s.dealsEnabled = false
        let w = NotificationPlanner.plan(input(now, settings: s, server: [opp, warn]))
        XCTAssertEqual(w.first?.kind, .dataWarning)
        XCTAssertEqual(w.first?.level, .passive)
    }

    func testQuietHours() {
        // 23:00 Tehran: the result waits for 08:00 and takes tomorrow's slot.
        let now = "2026-12-07T19:30:00Z"
        let p = NotificationPlanner.plan(input(now, played: true, streak: streak(played: true), resolved: [wonCall()], lastOpened: now))
        XCTAssertEqual(p.first?.kind, .callResult)
        XCTAssertEqual(p.first?.day, "1405/09/17")
        XCTAssertEqual(ISOTime.string(p[0].fireAt), "2026-12-08T04:30:00Z")
        XCTAssertFalse(p.contains { $0.day == "1405/09/17" && $0.kind == .daily })
        let cal = NotificationPlanner.tehranGregorian
        let s = NotificationSettings()
        XCTAssertEqual(NotificationPlanner.outOfQuietHours(at("2026-12-07T01:00:00Z"), settings: s, calendar: cal), at("2026-12-07T04:30:00Z"))
        XCTAssertEqual(NotificationPlanner.outOfQuietHours(at("2026-12-07T09:00:00Z"), settings: s, calendar: cal), at("2026-12-07T09:00:00Z"))
        // Quiet hours inside one day (13:00–15:00).
        var day = NotificationSettings()
        day.quietStart = 13 * 60
        day.quietEnd = 15 * 60
        XCTAssertEqual(NotificationPlanner.outOfQuietHours(at("2026-12-07T10:00:00Z"), settings: day, calendar: cal), at("2026-12-07T11:30:00Z"))
    }

    func testLogRecordsFiredAndReplacesPending() {
        var log = NotificationLog()
        let now = at("2026-12-07T03:30:00Z")
        let plan = NotificationPlanner.plan(input("2026-12-07T03:30:00Z", lastOpened: "2026-12-07T03:30:00Z"))
        log.record(plan, now: now)
        XCTAssertEqual(log.fired.count, 4)
        XCTAssertTrue(log.delivered(by: now).isEmpty)
        let later = at("2026-12-07T06:00:00Z")
        XCTAssertEqual(log.delivered(by: later), ["daily-1405/09/16"])
        XCTAssertEqual(log.notifiedDays(by: later), ["1405/09/16"])
        // Replanning drops the pending entries and keeps the fired one.
        log.record([], now: later)
        XCTAssertEqual(Set(log.fired.keys), ["daily-1405/09/16"])
        // Fired entries are forgotten after 30 days.
        log.record([], now: later.addingTimeInterval(31 * 86_400))
        XCTAssertTrue(log.fired.isEmpty)
    }

    func testNeverABadgeOrTimeSensitive() {
        let labels = Mirror(reflecting: PlannedNotification(id: "x", kind: .daily, title: "", body: "", fireAt: Date(), day: "", level: .active))
            .children.compactMap(\.label)
        XCTAssertFalse(labels.contains { $0.lowercased().contains("badge") })
        XCTAssertEqual(Set([PlannedNotification.Level.active, .passive].map(\.rawValue)), ["active", "passive"])
        let s = try? API.decode(NotificationSettings.self, from: Data(#"{"hour": -4, "minute": 75, "paused": "yes"}"#.utf8))
        XCTAssertEqual(s?.hour, 0)
        XCTAssertEqual(s?.minute, 59)
        XCTAssertEqual(s?.paused, false)
    }
}
