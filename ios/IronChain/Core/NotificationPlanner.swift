import Foundation

// Local notifications, decided on the phone (docs/ios-design-rules.md, rules 19–20 and section 11):
// at most one a day, informational wording without guilt or the app's name, Active or Passive
// interruption level only (never Time Sensitive), quiet hours, and never an icon badge. The server
// only offers data-driven items (`top_opportunity`, `data_warning`); everything about the player
// (a call resolved, the streak) is known only here.

/// The player's notification choices («تنظیمات › اعلان‌ها»), stored with the game on the phone.
struct NotificationSettings: Codable, Equatable, Sendable {
    /// A short note at a chosen time about the day's brief.
    var dailyEnabled = true
    var hour = 8
    var minute = 30
    /// The evening note on a day not played yet; never on a day that already had a note.
    var streakEnabled = true
    var callResultsEnabled = true
    var dealsEnabled = true
    var dataWarningsEnabled = false
    /// Pauses every notification.
    var paused = false
    /// Quiet hours in minutes after midnight, Tehran (22:30–08:00 by default).
    var quietStart = 22 * 60 + 30
    var quietEnd = 8 * 60

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let d = NotificationSettings()
        dailyEnabled = (try? c.decodeIfPresent(Bool.self, forKey: .dailyEnabled)) ?? d.dailyEnabled
        hour = min(23, max(0, (try? c.decodeIfPresent(Int.self, forKey: .hour)) ?? d.hour))
        minute = min(59, max(0, (try? c.decodeIfPresent(Int.self, forKey: .minute)) ?? d.minute))
        streakEnabled = (try? c.decodeIfPresent(Bool.self, forKey: .streakEnabled)) ?? d.streakEnabled
        callResultsEnabled = (try? c.decodeIfPresent(Bool.self, forKey: .callResultsEnabled)) ?? d.callResultsEnabled
        dealsEnabled = (try? c.decodeIfPresent(Bool.self, forKey: .dealsEnabled)) ?? d.dealsEnabled
        dataWarningsEnabled = (try? c.decodeIfPresent(Bool.self, forKey: .dataWarningsEnabled)) ?? d.dataWarningsEnabled
        paused = (try? c.decodeIfPresent(Bool.self, forKey: .paused)) ?? d.paused
        quietStart = (try? c.decodeIfPresent(Int.self, forKey: .quietStart)) ?? d.quietStart
        quietEnd = (try? c.decodeIfPresent(Int.self, forKey: .quietEnd)) ?? d.quietEnd
    }
}

struct PlannedNotification: Equatable, Sendable {
    enum Kind: String, Sendable { case callResult, opportunity, dataWarning, daily, streak }
    /// UNNotificationInterruptionLevel: never time-sensitive or critical.
    enum Level: String, Sendable { case active, passive }

    var id: String
    var kind: Kind
    var title: String
    var body: String
    var fireAt: Date
    /// The Tehran game day it fires on.
    var day: String
    var level: Level
    var opportunityID: String?
}

/// What was scheduled (id → fire time). Fired entries make the once-a-day limit and the
/// deduplication of server items work across launches; pending ones are replaced by each plan.
struct NotificationLog: Codable, Equatable, Sendable {
    var fired: [String: String] = [:]

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        fired = (try? c.decodeIfPresent([String: String].self, forKey: .fired)) ?? [:]
    }

    /// Ids whose time has come (delivered, as far as the app can know).
    func delivered(by now: Date) -> Set<String> {
        Set(fired.filter { (ISOTime.parse($0.value) ?? .distantFuture) <= now }.keys)
    }

    /// Tehran days that already had a notification.
    func notifiedDays(by now: Date) -> Set<String> {
        Set(fired.values.compactMap { ISOTime.parse($0) }.filter { $0 <= now }.map { GameDay.today($0) })
    }

    /// Records a new plan: pending entries of the old plan are dropped (the new plan replaces
    /// them), fired ones are kept for 30 days.
    mutating func record(_ plan: [PlannedNotification], now: Date) {
        fired = fired.filter { _, v in
            guard let d = ISOTime.parse(v) else { return false }
            return d <= now && now.timeIntervalSince(d) < 30 * 86_400
        }
        for n in plan { fired[n.id] = ISOTime.string(n.fireAt) }
    }
}

enum NotificationPlanner {
    static let streakHour = 21
    /// A server item older than this is not worth a notification any more.
    static let maxAge: TimeInterval = 86_400
    /// Reminders stop this many days after the app was last opened (auto-pause when ignored).
    static let reminderDaysAfterOpen = 3
    /// The server kinds the app accepts; anything else is ignored.
    static let serverKinds: Set<String> = ["top_opportunity", "data_warning"]

    struct Input {
        var now: Date
        var settings: NotificationSettings
        /// Today's goal (the brief or one answer) is done.
        var playedToday: Bool
        /// The streak as it stands today.
        var streak: StreakStatus?
        /// Calls the app resolved that the player has not seen yet.
        var resolved: [CallRecord] = []
        /// The content's `notifications`.
        var server: [ContentNotification] = []
        var log = NotificationLog()
        /// When the app was last in the foreground (planning on launch: now).
        var lastOpened: Date?
        var days = 7
    }

    static var tehranGregorian: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = Jalali.tehran
        return c
    }

    static func plan(_ i: Input, calendar cal: Calendar = tehranGregorian) -> [PlannedNotification] {
        let s = i.settings
        guard !s.paused else { return [] }
        let today = GameDay.today(i.now)
        var taken = i.log.notifiedDays(by: i.now)
        let delivered = i.log.delivered(by: i.now)
        var out: [PlannedNotification] = []
        let startOfToday = cal.startOfDay(for: i.now)

        func at(_ dayOffset: Int, minutes: Int) -> Date? {
            guard let day = cal.date(byAdding: .day, value: dayOffset, to: startOfToday) else { return nil }
            return cal.date(bySettingHour: minutes / 60, minute: minutes % 60, second: 0, of: day)
        }

        // 1. One informational note, as soon as quiet hours allow: a call result, then a top
        //    opportunity, then a data warning.
        var info: [PlannedNotification] = []
        let soon = outOfQuietHours(i.now.addingTimeInterval(2), settings: s, calendar: cal)
        if s.callResultsEnabled, let c = i.resolved.filter({ $0.isResolved }).max(by: { ($0.resolvedAt ?? "") < ($1.resolvedAt ?? "") }) {
            info.append(callNote(c, at: soon))
        }
        let fresh = i.server.filter { n in
            guard serverKinds.contains(n.kind), !delivered.contains(serverID(n)) else { return false }
            if let a = ISOTime.parse(n.at), i.now.timeIntervalSince(a) > maxAge { return false }
            return true
        }
        if s.dealsEnabled, let n = fresh.first(where: { $0.kind == "top_opportunity" }) {
            info.append(serverNote(n, kind: .opportunity, level: .active, at: soon))
        }
        if s.dataWarningsEnabled, let n = fresh.first(where: { $0.kind == "data_warning" }) {
            info.append(serverNote(n, kind: .dataWarning, level: .passive, at: soon))
        }
        if let first = info.first(where: { !delivered.contains($0.id) }), !taken.contains(first.day) {
            out.append(first)
            taken.insert(first.day)
        }

        // 2. Reminders, only while the app is being opened, and only on days without a note.
        let opened = i.lastOpened ?? i.now
        let lastReminderDay = GameDay.add(GameDay.today(opened), reminderDaysAfterOpen)
        let alive = (i.streak?.current ?? 0) > 0 && !(i.streak?.broken ?? true)
        let freezes = i.streak?.freezes ?? 0
        for off in 0..<max(1, i.days) {
            let day = GameDay.add(today, off)
            guard (GameDay.distance(day, lastReminderDay) ?? -1) >= 0, !taken.contains(day) else { continue }
            let played = off == 0 && i.playedToday
            if s.dailyEnabled, !played, let t = at(off, minutes: s.hour * 60 + s.minute), t > i.now {
                out.append(PlannedNotification(id: "daily-" + day, kind: .daily, title: "خلاصه بازار امروز",
                                               body: "قیمت‌های تازه آهن و فولاد و سه سؤال کوتاه امروز آماده است.",
                                               fireAt: t, day: day, level: .active))
                taken.insert(day)
                continue
            }
            // The evening note: today if not played, tomorrow if the streak will still be alive.
            guard s.streakEnabled, alive, !played, off <= 1 else { continue }
            if off == 1 && !(i.playedToday || freezes > 0) { continue }
            guard let t = at(off, minutes: streakHour * 60), t > i.now else { continue }
            let run = i.streak?.current ?? 0
            out.append(PlannedNotification(id: "streak-" + day, kind: .streak,
                                           title: Fmt.faDigits(run) + " روز پیاپی",
                                           body: "یک سؤال یا خلاصه امروز، این رشته را ادامه می‌دهد.",
                                           fireAt: t, day: day, level: .passive))
            taken.insert(day)
        }
        return out.sorted { $0.fireAt < $1.fireAt }
    }

    static func serverID(_ n: ContentNotification) -> String { "srv-" + n.id }

    static func serverNote(_ n: ContentNotification, kind: PlannedNotification.Kind, level: PlannedNotification.Level,
                           at: Date) -> PlannedNotification {
        PlannedNotification(id: serverID(n), kind: kind, title: n.titleFa, body: n.bodyFa ?? "", fireAt: at,
                            day: GameDay.today(at), level: level, opportunityID: n.opportunityId)
    }

    static func callNote(_ c: CallRecord, at: Date) -> PlannedNotification {
        let dir = Fmt.callDirectionLabel[c.direction] ?? c.direction
        let body: String
        switch c.status {
        case CallRecord.won:
            body = "«" + dir + "» درست بود: " + GameEngine.moveText(c) + "."
        default:
            body = "«" + dir + "» زده بودی؛ " + GameEngine.moveText(c) + "."
        }
        return PlannedNotification(id: "call-" + c.id, kind: .callResult, title: "نتیجه پیش‌بینی " + c.nameFa,
                                   body: body, fireAt: at, day: GameDay.today(at), level: .active)
    }

    /// Inside the quiet hours → their end; otherwise unchanged.
    static func outOfQuietHours(_ d: Date, settings s: NotificationSettings, calendar cal: Calendar) -> Date {
        let minutes = cal.component(.hour, from: d) * 60 + cal.component(.minute, from: d)
        let start = s.quietStart, end = s.quietEnd
        guard start != end else { return d }
        let quiet = start > end ? (minutes >= start || minutes < end) : (minutes >= start && minutes < end)
        guard quiet else { return d }
        let base = cal.startOfDay(for: d)
        let nextDay = start > end && minutes >= start
        let day = nextDay ? (cal.date(byAdding: .day, value: 1, to: base) ?? base) : base
        return cal.date(bySettingHour: end / 60, minute: end % 60, second: 0, of: day) ?? d
    }
}

#if canImport(UserNotifications)
import UserNotifications

/// Hands a plan to iOS. Replaces the app's pending notifications; never sets an icon badge.
enum LocalNotifications {
    static let prefix = "ironchain."

    static func apply(_ plan: [PlannedNotification]) async {
        let center = UNUserNotificationCenter.current()
        let settings = await center.notificationSettings()
        guard settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional else { return }
        let pending = await center.pendingNotificationRequests().map(\.identifier).filter { $0.hasPrefix(prefix) }
        center.removePendingNotificationRequests(withIdentifiers: pending)
        let cal = Calendar(identifier: .gregorian)
        for n in plan {
            let c = UNMutableNotificationContent()
            c.title = n.title
            c.body = n.body
            c.interruptionLevel = n.level == .passive ? .passive : .active
            c.sound = n.level == .active ? .default : nil
            c.threadIdentifier = n.kind.rawValue
            if let o = n.opportunityID { c.userInfo = ["opportunity_id": o] }
            let comps = cal.dateComponents(in: TimeZone.current, from: n.fireAt)
            var when = DateComponents()
            when.year = comps.year
            when.month = comps.month
            when.day = comps.day
            when.hour = comps.hour
            when.minute = comps.minute
            when.second = comps.second
            let trigger = UNCalendarNotificationTrigger(dateMatching: when, repeats: false)
            try? await center.add(UNNotificationRequest(identifier: prefix + n.id, content: c, trigger: trigger))
        }
    }
}
#endif
