import Foundation

// The player's game as stored on the phone (GameStore). Nothing here is ever sent to the server.
// Every field has a default and is decoded with decodeIfPresent, so a file written by an older
// version of the app still loads (new fields start at their default) and unknown keys are ignored.

/// Tehran game days as Jalali strings ("1405/09/16"), the shape the API uses.
enum GameDay {
    static var calendar: Calendar { Jalali.calendar }

    static func today(_ now: Date) -> String { Jalali.dateString(now) }

    private static let reference: Date = {
        var c = DateComponents()
        c.year = 1300
        c.month = 1
        c.day = 1
        return Jalali.calendar.date(from: c) ?? Date(timeIntervalSince1970: 0)
    }()

    static func date(_ day: String) -> Date? {
        let p = day.split(separator: "/").compactMap { Int($0) }
        guard p.count == 3 else { return nil }
        var c = DateComponents()
        c.year = p[0]
        c.month = p[1]
        c.day = p[2]
        return calendar.date(from: c)
    }

    /// A day number (days since 1300/01/01) for arithmetic; nil for a malformed string.
    static func ordinal(_ day: String) -> Int? {
        guard let d = date(day) else { return nil }
        return calendar.dateComponents([.day], from: reference, to: d).day
    }

    static func add(_ day: String, _ n: Int) -> String {
        guard let d = date(day), let r = calendar.date(byAdding: .day, value: n, to: d) else { return day }
        return Jalali.dateString(r)
    }

    /// Days from a to b (b − a); nil when either is malformed.
    static func distance(_ a: String, _ b: String) -> Int? {
        guard let x = ordinal(a), let y = ordinal(b) else { return nil }
        return y - x
    }

    /// 0 = Saturday … 6 = Friday (the contract's `weekday`).
    static func weekday(_ day: String) -> Int? {
        guard let d = date(day) else { return nil }
        var g = Calendar(identifier: .gregorian)
        g.timeZone = Jalali.tehran
        return g.component(.weekday, from: d) % 7 // gregorian: Sunday 1 … Saturday 7
    }

    /// The Saturday that starts the game week of a day.
    static func weekStart(_ day: String) -> String {
        guard let w = weekday(day) else { return day }
        return add(day, -w)
    }

    /// The first day after a period ends: the next Saturday for a week, the next day for a day.
    static func periodEnd(_ period: String, horizon: String?) -> String {
        add(period, horizon == "day" ? 1 : 7)
    }
}

struct SkillState: Codable, Equatable, Sendable {
    var rating: Double = Elo.start
    var answered = 0
    var correct = 0

    init(rating: Double = Elo.start, answered: Int = 0, correct: Int = 0) {
        self.rating = rating
        self.answered = answered
        self.correct = correct
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        rating = try c.decodeIfPresent(Double.self, forKey: .rating) ?? Elo.start
        answered = try c.decodeIfPresent(Int.self, forKey: .answered) ?? 0
        correct = try c.decodeIfPresent(Int.self, forKey: .correct) ?? 0
    }
}

enum RoundKind: String, Codable, Sendable, CaseIterable {
    case placement, daily, boss
}

/// One answered question, keyed by question id.
struct AnswerRecord: Codable, Equatable, Sendable {
    var questionID: String
    var day: String
    var round: RoundKind
    var skill: String
    var concept: String?
    var difficulty: Int
    /// nil when the time ran out.
    var choice: String?
    var correct: Bool
    /// Answered before the time limit (always true in relaxed mode).
    var inTime: Bool
    var ms: Int
    var xp: Int
    var speedBonus: Int
    var ratingBefore: Double
    var ratingAfter: Double
    var at: String
}

/// A concept the player missed; it comes back two days later.
struct MissedConcept: Codable, Equatable, Sendable {
    var concept: String
    var skill: String
    var missedDay: String
    var dueDay: String
    var times: Int
}

/// What happened on one game day.
struct DayRecord: Codable, Equatable, Sendable {
    var day: String
    var briefDone = false
    /// The daily round, fixed when first picked so it stays the same all day.
    var picked: [String] = []
    /// Placement and daily questions answered that day (the `quiz3` mission).
    var roundAnswered = 0
    var callMade = false
    var bonusClaimed = false
    var xp = 0
    var correct = 0
    var perfect = false

    init(day: String) { self.day = day }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        day = try c.decode(String.self, forKey: .day)
        briefDone = try c.decodeIfPresent(Bool.self, forKey: .briefDone) ?? false
        picked = try c.decodeIfPresent([String].self, forKey: .picked) ?? []
        roundAnswered = try c.decodeIfPresent(Int.self, forKey: .roundAnswered) ?? 0
        callMade = try c.decodeIfPresent(Bool.self, forKey: .callMade) ?? false
        bonusClaimed = try c.decodeIfPresent(Bool.self, forKey: .bonusClaimed) ?? false
        xp = try c.decodeIfPresent(Int.self, forKey: .xp) ?? 0
        correct = try c.decodeIfPresent(Int.self, forKey: .correct) ?? 0
        perfect = try c.decodeIfPresent(Bool.self, forKey: .perfect) ?? false
    }
}

/// The week's boss.
struct BossRecord: Codable, Equatable, Sendable {
    var week: String
    var questionIDs: [String]
    var hp: Int
    var done = false
    var beaten = false
}

/// A call (prediction). Its id is `target:period`: one call per target and period, editable
/// until `closesAt`.
struct CallRecord: Codable, Equatable, Sendable, Identifiable {
    var id: String
    var target: String
    var nameFa: String
    var horizon: String
    var unit: String?
    var flatBandPct: Double
    var period: String
    var basePeriod: String
    /// The game week whose chips the call uses.
    var week: String
    var closesAt: String?
    var direction: String
    var stake: Int
    /// The base period's value when the call was made (provisional).
    var baseValueAtCall: Double?
    var madeAt: String
    var updatedAt: String
    var status: String = CallRecord.open
    var baseValue: Double?
    var resultValue: Double?
    var changePct: Double?
    var actualDirection: String?
    var points: Int?
    var xp: Int?
    var resolvedAt: String?

    static let open = "open", won = "won", lost = "lost", void = "void"

    var isOpen: Bool { status == Self.open }
    var isResolved: Bool { status == Self.won || status == Self.lost }
}

struct PlayerRecords: Codable, Equatable, Sendable {
    var bestStreak = 0
    var perfectRounds = 0
    var bossesBeaten = 0
    var bestCallRun = 0
    var currentCallRun = 0
    var bestDayXP = 0

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        bestStreak = try c.decodeIfPresent(Int.self, forKey: .bestStreak) ?? 0
        perfectRounds = try c.decodeIfPresent(Int.self, forKey: .perfectRounds) ?? 0
        bossesBeaten = try c.decodeIfPresent(Int.self, forKey: .bossesBeaten) ?? 0
        bestCallRun = try c.decodeIfPresent(Int.self, forKey: .bestCallRun) ?? 0
        currentCallRun = try c.decodeIfPresent(Int.self, forKey: .currentCallRun) ?? 0
        bestDayXP = try c.decodeIfPresent(Int.self, forKey: .bestDayXP) ?? 0
    }
}

struct SkillPoint: Codable, Equatable, Sendable {
    var day: String
    var area: String
    var rating: Double
}

struct GameState: Codable, Equatable, Sendable {
    var xp = 0
    var streak = 0
    var bestStreak = 0
    var freezes = 0
    var lastPlayedDay: String?
    var placementDone = false
    var skills: [String: SkillState] = [:]
    var answers: [String: AnswerRecord] = [:]
    var missed: [String: MissedConcept] = [:]
    var days: [String: DayRecord] = [:]
    var bosses: [String: BossRecord] = [:]
    var calls: [String: CallRecord] = [:]
    /// Badge code → ISO time earned.
    var badges: [String: String] = [:]
    var opportunitiesOpened: [String] = []
    /// Calls already shown in a recap card.
    var recapShown: [String] = []
    var skillHistory: [SkillPoint] = []
    /// Week (its Saturday) → XP earned that week + call points.
    var weekPoints: [String: Int] = [:]
    var records = PlayerRecords()
    var createdAt: String?
    var updatedAt: String?

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        xp = try c.decodeIfPresent(Int.self, forKey: .xp) ?? 0
        streak = try c.decodeIfPresent(Int.self, forKey: .streak) ?? 0
        bestStreak = try c.decodeIfPresent(Int.self, forKey: .bestStreak) ?? 0
        freezes = try c.decodeIfPresent(Int.self, forKey: .freezes) ?? 0
        lastPlayedDay = try c.decodeIfPresent(String.self, forKey: .lastPlayedDay)
        placementDone = try c.decodeIfPresent(Bool.self, forKey: .placementDone) ?? false
        skills = try c.decodeIfPresent([String: SkillState].self, forKey: .skills) ?? [:]
        answers = try c.decodeIfPresent([String: AnswerRecord].self, forKey: .answers) ?? [:]
        missed = try c.decodeIfPresent([String: MissedConcept].self, forKey: .missed) ?? [:]
        days = try c.decodeIfPresent([String: DayRecord].self, forKey: .days) ?? [:]
        bosses = try c.decodeIfPresent([String: BossRecord].self, forKey: .bosses) ?? [:]
        calls = try c.decodeIfPresent([String: CallRecord].self, forKey: .calls) ?? [:]
        badges = try c.decodeIfPresent([String: String].self, forKey: .badges) ?? [:]
        opportunitiesOpened = try c.decodeIfPresent([String].self, forKey: .opportunitiesOpened) ?? []
        recapShown = try c.decodeIfPresent([String].self, forKey: .recapShown) ?? []
        skillHistory = try c.decodeIfPresent([SkillPoint].self, forKey: .skillHistory) ?? []
        weekPoints = try c.decodeIfPresent([String: Int].self, forKey: .weekPoints) ?? [:]
        records = try c.decodeIfPresent(PlayerRecords.self, forKey: .records) ?? PlayerRecords()
        createdAt = try c.decodeIfPresent(String.self, forKey: .createdAt)
        updatedAt = try c.decodeIfPresent(String.self, forKey: .updatedAt)
    }

    var level: Int { LevelMath.level(forXP: xp) }
    var hasPlayed: Bool { !answers.isEmpty || days.values.contains { $0.briefDone } }
}

/// Elo-style skill rating (contract: start 1000; question 900 / 1100 / 1300 for difficulty
/// 1 / 2 / 3; K = 32, 64 in the placement round).
enum Elo {
    static let start = 1000.0

    static func questionRating(difficulty: Int) -> Double {
        switch difficulty {
        case ...1: return 900
        case 2: return 1100
        default: return 1300
        }
    }

    static func k(round: RoundKind) -> Double { round == .placement ? 64 : 32 }

    static func expected(player: Double, question: Double) -> Double {
        1 / (1 + pow(10, (question - player) / 400))
    }

    static func update(_ rating: Double, difficulty: Int, correct: Bool, round: RoundKind) -> Double {
        let e = expected(player: rating, question: questionRating(difficulty: difficulty))
        return rating + k(round: round) * ((correct ? 1 : 0) - e)
    }
}
