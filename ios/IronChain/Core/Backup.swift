import Foundation

// «داده‌های من»: the player's data (game, journal, settings) as one versioned JSON file for the
// share sheet, an import that merges a backup into what is on the phone (with a dry-run summary
// first), and erase-all. The file never goes to the server; the player decides where it goes.
// An iPhone backup (iCloud or Finder) already includes the app's data (see GameStore.swift); this
// export is for moving to another phone or keeping a copy elsewhere.

struct BackupFile: Codable, Equatable, Sendable {
    static let formatName = "ironchain-backup"
    static let currentVersion = 1

    var format = BackupFile.formatName
    var version = BackupFile.currentVersion
    var exportedAt: String
    var game: GameState
    var journal: JournalState
    var settings: PlayerSettings?

    init(exportedAt: String, game: GameState, journal: JournalState, settings: PlayerSettings?) {
        self.exportedAt = exportedAt
        self.game = game
        self.journal = journal
        self.settings = settings
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        format = try c.decodeIfPresent(String.self, forKey: .format) ?? ""
        version = try c.decodeIfPresent(Int.self, forKey: .version) ?? 0
        exportedAt = try c.decodeIfPresent(String.self, forKey: .exportedAt) ?? ""
        game = try c.decodeIfPresent(GameState.self, forKey: .game) ?? GameState()
        journal = try c.decodeIfPresent(JournalState.self, forKey: .journal) ?? JournalState()
        settings = try? c.decodeIfPresent(PlayerSettings.self, forKey: .settings)
    }
}

enum BackupError: LocalizedError, Equatable {
    case notABackup, newerVersion(Int), unreadable

    var errorDescription: String? {
        switch self {
        case .notABackup: return "این پرونده، پشتیبان داده‌های این برنامه نیست."
        case let .newerVersion(v): return "این پشتیبان را نسخه تازه‌تری از برنامه ساخته است (قالب " + Fmt.faDigits(v) + "). اول برنامه را به‌روز کنید."
        case .unreadable: return "پرونده پشتیبان خوانا نبود."
        }
    }
}

/// What an import would change, computed before anything is written (the dry run).
struct MergePlan: Equatable, Sendable {
    var dealsAdded = 0
    var dealsUpdated = 0
    var dealsUnchanged = 0
    /// Deals the phone has in a newer version than the backup (kept).
    var dealsKeptNewer = 0
    /// Deals removed because the other side deleted them after their last change.
    var dealsRemoved = 0
    var callsAdded = 0
    var callsUpdated = 0
    var answersAdded = 0
    var daysAdded = 0
    var badgesAdded: [String] = []
    var xpBefore = 0
    var xpAfter = 0
    /// The phone's data after the import.
    var merged: StoreFile

    var changesSomething: Bool {
        dealsAdded + dealsUpdated + dealsRemoved + callsAdded + callsUpdated + answersAdded + daysAdded + badgesAdded.count > 0
            || xpAfter != xpBefore
    }

    /// Lines for the confirmation sheet.
    var summaryFa: [String] {
        var out: [String] = []
        func line(_ n: Int, _ text: String) { if n > 0 { out.append(Fmt.faDigits(n) + " " + text) } }
        line(dealsAdded, "معامله تازه")
        line(dealsUpdated, "معامله به‌روز می‌شود")
        line(dealsRemoved, "معامله حذف‌شده برداشته می‌شود")
        line(dealsKeptNewer, "معامله روی این گوشی تازه‌تر است و همان می‌ماند")
        line(callsAdded, "پیش‌بینی تازه")
        line(callsUpdated, "پیش‌بینی به‌روز می‌شود")
        line(answersAdded, "پاسخ تازه")
        line(daysAdded, "روز بازی تازه")
        line(badgesAdded.count, "نشان تازه")
        if xpAfter != xpBefore { out.append("امتیاز: " + Fmt.faDigits(xpBefore) + " ← " + Fmt.faDigits(xpAfter)) }
        if out.isEmpty { out.append("چیز تازه‌ای در این پشتیبان نیست.") }
        return out
    }
}

enum Backup {
    /// The export: pretty-printed, sorted keys, everything the player owns.
    static func export(_ f: StoreFile, now: Date) throws -> Data {
        let b = BackupFile(exportedAt: ISOTime.string(now), game: f.game, journal: f.journal, settings: f.settings)
        let e = JSONEncoder()
        e.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try e.encode(b)
    }

    /// "IronChain-1405-09-16.json".
    static func fileName(now: Date) -> String {
        "IronChain-" + GameDay.today(now).replacingOccurrences(of: "/", with: "-") + ".json"
    }

    static func read(_ data: Data) throws -> BackupFile {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { throw BackupError.unreadable }
        guard (obj["format"] as? String) == BackupFile.formatName else { throw BackupError.notABackup }
        let version = (obj["version"] as? Int) ?? 0
        guard version <= BackupFile.currentVersion else { throw BackupError.newerVersion(version) }
        do {
            return try JSONDecoder().decode(BackupFile.self, from: data)
        } catch {
            throw BackupError.unreadable
        }
    }

    /// The dry run: what merging `incoming` into `local` gives. Rules: deals and calls by id, the
    /// newer `updatedAt` wins (a resolved call beats an open one); a deletion newer than a deal's
    /// last change removes it; answers, days, badges and opened items are unioned; XP, best streak
    /// and records take the larger value; the current streak comes from the side that played last;
    /// the phone keeps its own settings.
    static func plan(local: StoreFile, incoming b: BackupFile, now: Date) -> MergePlan {
        var out = local
        var plan = MergePlan(merged: local)
        let lg = local.game, ig = b.game
        plan.xpBefore = lg.xp

        // Journal.
        var deleted = local.journal.deleted
        for (id, t) in b.journal.deleted where (deleted[id] ?? "") < t { deleted[id] = t }
        var deals = local.journal.deals
        for (id, inc) in b.journal.deals {
            if let mine = deals[id] {
                if inc.updatedAt > mine.updatedAt { deals[id] = inc; plan.dealsUpdated += 1 }
                else if inc == mine { plan.dealsUnchanged += 1 }
                else if mine.updatedAt > inc.updatedAt { plan.dealsKeptNewer += 1 }
                else { plan.dealsUnchanged += 1 }
            } else if let gone = deleted[id], gone >= inc.updatedAt {
                continue
            } else {
                deals[id] = inc
                plan.dealsAdded += 1
            }
        }
        // A deal on the phone that the backup deleted after its last change.
        for (id, d) in deals {
            if let gone = deleted[id], gone >= d.updatedAt {
                deals[id] = nil
                plan.dealsRemoved += 1
            }
        }
        out.journal = JournalState(deals: deals, deleted: deleted)

        // Game.
        var g = lg
        for (id, a) in ig.answers where g.answers[id] == nil {
            g.answers[id] = a
            plan.answersAdded += 1
        }
        for (day, d) in ig.days {
            guard var mine = g.days[day] else {
                g.days[day] = d
                plan.daysAdded += 1
                continue
            }
            mine.briefDone = mine.briefDone || d.briefDone
            if mine.picked.isEmpty { mine.picked = d.picked }
            mine.roundAnswered = max(mine.roundAnswered, d.roundAnswered)
            mine.callMade = mine.callMade || d.callMade
            mine.bonusClaimed = mine.bonusClaimed || d.bonusClaimed
            mine.xp = max(mine.xp, d.xp)
            mine.correct = max(mine.correct, d.correct)
            mine.perfect = mine.perfect || d.perfect
            g.days[day] = mine
        }
        for (id, c) in ig.calls {
            guard let mine = g.calls[id] else {
                g.calls[id] = c
                plan.callsAdded += 1
                continue
            }
            let take: Bool
            if mine.isOpen != c.isOpen { take = mine.isOpen } else { take = (c.resolvedAt ?? c.updatedAt) > (mine.resolvedAt ?? mine.updatedAt) }
            if take, c != mine {
                g.calls[id] = c
                plan.callsUpdated += 1
            }
        }
        for (code, at) in ig.badges {
            if let mine = g.badges[code] {
                if at < mine { g.badges[code] = at }
            } else {
                g.badges[code] = at
                plan.badgesAdded.append(code)
            }
        }
        plan.badgesAdded.sort()
        for (week, boss) in ig.bosses {
            guard let mine = g.bosses[week] else { g.bosses[week] = boss; continue }
            if boss.hp < mine.hp || (boss.done && !mine.done) { g.bosses[week] = boss }
        }
        for (concept, m) in ig.missed {
            if let mine = g.missed[concept], mine.missedDay >= m.missedDay { continue }
            // A concept answered correctly later on this phone stays cleared.
            if g.answers.values.contains(where: { $0.concept == concept && $0.correct && $0.day > m.missedDay }) { continue }
            g.missed[concept] = m
        }
        for id in ig.opportunitiesOpened where !g.opportunitiesOpened.contains(id) { g.opportunitiesOpened.append(id) }
        for id in ig.recapShown where !g.recapShown.contains(id) { g.recapShown.append(id) }
        for (week, p) in ig.weekPoints { g.weekPoints[week] = max(g.weekPoints[week] ?? Int.min, p) }

        let incomingNewer = (ig.updatedAt ?? "") > (lg.updatedAt ?? "")
        if incomingNewer {
            g.skills = ig.skills.merging(lg.skills) { inc, _ in inc }
        } else {
            g.skills = lg.skills.merging(ig.skills) { mine, _ in mine }
        }
        var history: [String: SkillPoint] = [:]
        for p in (incomingNewer ? lg.skillHistory + ig.skillHistory : ig.skillHistory + lg.skillHistory) {
            history[p.day + "|" + p.area] = p
        }
        g.skillHistory = history.values.sorted { ($0.day, $0.area) < ($1.day, $1.area) }

        if (ig.lastPlayedDay ?? "") > (lg.lastPlayedDay ?? "")
            || (ig.lastPlayedDay == lg.lastPlayedDay && ig.streak > lg.streak) {
            g.streak = ig.streak
            g.lastPlayedDay = ig.lastPlayedDay
            g.freezes = ig.freezes
        }
        g.bestStreak = max(lg.bestStreak, ig.bestStreak, g.streak)
        g.placementDone = lg.placementDone || ig.placementDone
        var r = lg.records
        r.bestStreak = max(r.bestStreak, ig.records.bestStreak, g.bestStreak)
        r.perfectRounds = max(r.perfectRounds, ig.records.perfectRounds)
        r.bossesBeaten = max(r.bossesBeaten, ig.records.bossesBeaten)
        r.bestCallRun = max(r.bestCallRun, ig.records.bestCallRun)
        if incomingNewer { r.currentCallRun = ig.records.currentCallRun }
        r.bestDayXP = max(r.bestDayXP, ig.records.bestDayXP)
        g.records = r
        // XP never goes down: the larger total, or the sum of the merged days when that is larger.
        g.xp = max(lg.xp, ig.xp, g.days.values.reduce(0) { $0 + $1.xp })
        g.createdAt = [lg.createdAt, ig.createdAt].compactMap { $0 }.min()
        out.game = g
        plan.xpAfter = g.xp
        if plan.changesSomething { out.game.updatedAt = ISOTime.string(now) }
        plan.merged = out
        return plan
    }
}

/// Erase-all: the game, the journal, the settings and the cached content. The caller asks for
/// confirmation first.
enum MyData {
    static func eraseAll(store: GameStore, cache: ContentCache) throws {
        try store.eraseAll()
        cache.removeAll()
    }
}
