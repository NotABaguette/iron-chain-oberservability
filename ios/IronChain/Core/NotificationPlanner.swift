import Foundation

/// Reminder settings (بیشتر › تنظیمات › یادآوری‌ها), stored in UserDefaults.
struct ReminderSettings: Codable, Equatable, Sendable {
    var dailyEnabled = true
    var hour = 8
    var minute = 30
    var streakEnabled = true
    var callResultsEnabled = true
    var dealsEnabled = true
    var dataWarningsEnabled = false

    static let key = "reminders.settings"

    static func load(_ d: UserDefaults = .standard) -> ReminderSettings {
        guard let data = d.data(forKey: key), let s = try? JSONDecoder().decode(ReminderSettings.self, from: data) else { return ReminderSettings() }
        return s
    }

    func save(_ d: UserDefaults = .standard) {
        if let data = try? JSONEncoder().encode(self) { d.set(data, forKey: Self.key) }
    }
}

struct PlannedNotification: Equatable, Sendable {
    enum Kind: String, Sendable { case daily, streak, server }
    var id: String
    var kind: Kind
    var title: String
    var body: String
    var fireAt: Date
}

/// Plans the local notifications. Pure: the app hands in the time, the settings, today's game
/// state and the server's `notifications` list, and schedules what comes back (replacing the
/// previous plan). The same plan can later feed APNs on the server side.
///
/// - Daily reminder at the chosen time (default 08:30) for the next `days` days; today only if
///   not played yet and the time is still ahead.
/// - "Streak at risk" at 21:00 today when the streak is alive and today is not played yet; also
///   tomorrow when the streak will still be alive then (played today, or a freeze in hand).
/// - Server notifications (resolved call, top opportunity, data warning, level up, badge) once
///   each, deduplicated by id, filtered by the settings, not older than a day, and moved out of
///   the quiet hours (22:30–08:00) to 08:00.
enum NotificationPlanner {
    static let streakHour = 21
    static let quietStart = (hour: 22, minute: 30)
    static let quietEnd = (hour: 8, minute: 0)
    static let maxAge: TimeInterval = 86_400

    struct Input {
        var now: Date
        var settings: ReminderSettings
        /// Tehran day of the game state below ("1405/09/27"); when it is not today, today counts as not played.
        var gameDay: String?
        var playedToday: Bool
        var streak: Int
        var freezes: Int
        var server: [GameNotification]
        var delivered: Set<String>
        /// Level-ups and badges are shown in the app; only notify about them from the background.
        var includeAchievements: Bool
        var days = 7
    }

    static var tehranGregorian: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = Jalali.tehran
        return c
    }

    static func plan(_ i: Input, calendar: Calendar = tehranGregorian) -> [PlannedNotification] {
        var out: [PlannedNotification] = []
        let cal = calendar
        let todayJalali = Jalali.dateString(i.now, timeZone: cal.timeZone)
        let played = i.playedToday && (i.gameDay == nil || i.gameDay == todayJalali)
        let startOfToday = cal.startOfDay(for: i.now)

        func at(_ dayOffset: Int, _ hour: Int, _ minute: Int) -> Date? {
            guard let day = cal.date(byAdding: .day, value: dayOffset, to: startOfToday) else { return nil }
            return cal.date(bySettingHour: hour, minute: minute, second: 0, of: day)
        }

        func dayID(_ d: Date) -> String {
            let p = cal.dateComponents([.year, .month, .day], from: d)
            return String(format: "%04d-%02d-%02d", p.year ?? 0, p.month ?? 0, p.day ?? 0)
        }

        if i.settings.dailyEnabled {
            for off in 0..<max(1, i.days) {
                guard let t = at(off, i.settings.hour, i.settings.minute), t > i.now else { continue }
                if off == 0 && played { continue }
                out.append(PlannedNotification(id: "daily-" + dayID(t), kind: .daily,
                                               title: "خلاصه ۶۰ ثانیه‌ای امروز آماده است",
                                               body: "چند کارت بازار، سه سؤال و پیش‌بینی هفته منتظر توست.",
                                               fireAt: t))
            }
        }

        if i.settings.streakEnabled && i.streak > 0 {
            if !played, let t = at(0, streakHour, 0), t > i.now {
                out.append(streakNote(t, streak: i.streak, id: "streak-" + dayID(t)))
            }
            if played || i.freezes > 0, let t = at(1, streakHour, 0) {
                out.append(streakNote(t, streak: i.streak, id: "streak-" + dayID(t)))
            }
        }

        for n in i.server where !i.delivered.contains(n.id) {
            guard allowed(n.kind, i.settings, includeAchievements: i.includeAchievements) else { continue }
            if let a = ISOTime.parse(n.at), i.now.timeIntervalSince(a) > maxAge { continue }
            let fire = outOfQuietHours(i.now.addingTimeInterval(2), calendar: cal)
            out.append(PlannedNotification(id: "srv-" + n.id, kind: .server, title: n.titleFa,
                                           body: n.bodyFa ?? "", fireAt: fire))
        }
        return out.sorted { $0.fireAt < $1.fireAt }
    }

    static func allowed(_ kind: String, _ s: ReminderSettings, includeAchievements: Bool) -> Bool {
        switch kind {
        case "prediction_resolved": return s.callResultsEnabled
        case "top_opportunity": return s.dealsEnabled
        case "data_warning": return s.dataWarningsEnabled
        case "level_up", "badge": return includeAchievements
        default: return false
        }
    }

    static func streakNote(_ t: Date, streak: Int, id: String) -> PlannedNotification {
        PlannedNotification(id: id, kind: .streak,
                            title: "رکورد " + Fmt.faDigits(streak) + " روزه‌ات در خطر است",
                            body: "تا نیمه‌شب فقط یک سؤال جواب بده یا خلاصه را ببین تا شعله خاموش نشود.",
                            fireAt: t)
    }

    /// Inside 22:30–08:00 → the next 08:00; otherwise unchanged.
    static func outOfQuietHours(_ d: Date, calendar cal: Calendar) -> Date {
        let h = cal.component(.hour, from: d), m = cal.component(.minute, from: d)
        let minutes = h * 60 + m
        let start = quietStart.hour * 60 + quietStart.minute
        let end = quietEnd.hour * 60 + quietEnd.minute
        guard minutes >= start || minutes < end else { return d }
        let base = cal.startOfDay(for: d)
        let day = minutes >= start ? (cal.date(byAdding: .day, value: 1, to: base) ?? base) : base
        return cal.date(bySettingHour: quietEnd.hour, minute: quietEnd.minute, second: 0, of: day) ?? d
    }
}
