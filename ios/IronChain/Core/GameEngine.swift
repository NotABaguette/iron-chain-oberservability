import Foundation

// The game's rules, applied on the phone (docs/api-contract.md, "Rules the app applies"). Pure
// Swift: the engine mutates a GameState value; GameController feeds it content and outcomes and
// GameStore saves it. The server never learns what the player did.

/// A badge of the contract with its Persian name; earned dates live in GameState.badges.
struct BadgeInfo: Hashable, Sendable, Identifiable {
    let code: String
    let nameFa: String
    let descFa: String
    let icon: String
    var id: String { code }
}

enum BadgeCatalog {
    static let all: [BadgeInfo] = [
        BadgeInfo(code: "first_call", nameFa: "اولین پیش‌بینی", descFa: "اولین پیش‌بینی‌ات را ثبت کردی.", icon: "chart.line.uptrend.xyaxis"),
        BadgeInfo(code: "streak_7", nameFa: "هفت روز پیاپی", descFa: "هفت روز پشت سر هم بازی کردی.", icon: "flame"),
        BadgeInfo(code: "perfect_round", nameFa: "دور بی‌نقص", descFa: "به هر سه سؤال یک روز، درست و به‌موقع جواب دادی.", icon: "star.circle.fill"),
        BadgeInfo(code: "all_skills", nameFa: "همه‌فن‌حریف", descFa: "در هر پنج حوزه دست‌کم به یک سؤال جواب دادی.", icon: "square.grid.3x3.fill"),
        BadgeInfo(code: "boss_slayer", nameFa: "غول‌کش", descFa: "همه سؤال‌های غول هفته را درست جواب دادی.", icon: "shield.lefthalf.filled"),
        BadgeInfo(code: "deal_hunter", nameFa: "شکارچی فرصت", descFa: "جزئیات پنج فرصت را باز کردی.", icon: "binoculars.fill"),
        BadgeInfo(code: "calls_5_in_row", nameFa: "پنج پیش‌بینی درست پیاپی", descFa: "پنج پیش‌بینی پشت سر هم درست بود.", icon: "target"),
        BadgeInfo(code: "streak_30", nameFa: "یک ماه پیاپی", descFa: "سی روز پشت سر هم بازی کردی.", icon: "flame.fill"),
        BadgeInfo(code: "streak_100", nameFa: "صد روز پیاپی", descFa: "صد روز پشت سر هم بازی کردی.", icon: "crown.fill"),
    ]

    static func info(_ code: String) -> BadgeInfo {
        all.first { $0.code == code } ?? BadgeInfo(code: code, nameFa: code, descFa: "", icon: "seal.fill")
    }
}

struct LevelUp: Hashable, Sendable {
    var level: Int
    var titleFa: String
}

struct MissionState: Hashable, Sendable, Identifiable {
    var id: String
    var titleFa: String
    var progress: Int
    var target: Int
    /// Fixed XP of the mission; nil when it depends on the answers (quiz3).
    var xp: Int?
    var done: Bool
}

struct StreakStatus: Hashable, Sendable {
    /// Days in the current run (0 when it ended).
    var current: Int
    var best: Int
    var freezes: Int
    var playedToday: Bool
    /// Missed days that freezes will cover when the player plays today.
    var freezesNeeded: Int
    /// The last run ended (more missed days than freezes); `lastRun` was its length.
    var broken: Bool
    var lastRun: Int
}

struct PlayerProfile: Hashable, Sendable {
    var xp: Int
    var level: Int
    var titleFa: String
    var floorXP: Int
    var nextXP: Int
    var progress: Double
    var remaining: Int
    var skills: [String: SkillState]
    var badgesEarned: Int
    var placementDone: Bool
}

/// What one action earned.
struct GameProgress: Sendable {
    var xp = 0
    var bonusXP = 0
    var levelUp: LevelUp?
    var badges: [BadgeInfo] = []
    var streakChanged = false
}

/// How long the player took, and whether the timer was on.
struct AnswerTiming: Sendable {
    var elapsed: TimeInterval
    var limit: TimeInterval?
    /// Relaxed mode: no timer, no time-out, no speed bonus.
    var relaxed: Bool

    init(elapsed: TimeInterval, limit: TimeInterval? = nil, relaxed: Bool = false) {
        self.elapsed = max(0, elapsed)
        self.limit = limit
        self.relaxed = relaxed
    }
}

struct AnswerOutcome: Sendable {
    var reveal: AnswerReveal
    var record: AnswerRecord
    var progress: GameProgress
    var bossHP: Int?
}

enum GameError: LocalizedError, Equatable {
    case alreadyAnswered, notInRound, invalidChoice, badDirection, badStake, closed, unknownTarget
    case locked(Int)
    case notEnoughChips(Int)

    var errorDescription: String? {
        switch self {
        case .alreadyAnswered: return "به این سؤال قبلاً جواب داده‌ای."
        case .notInRound: return "این سؤال در دور امروز نیست."
        case .invalidChoice: return "این گزینه در سؤال نیست."
        case .badDirection: return "جهت پیش‌بینی نامعتبر است."
        case .badStake: return "ژتون هر پیش‌بینی ۱ تا ۳ است."
        case .closed: return "مهلت این پیش‌بینی تمام شده است."
        case .unknownTarget: return "این هدف پیش‌بینی وجود ندارد."
        case let .locked(l): return "این هدف از سطح " + Fmt.faDigits(l) + " باز می‌شود."
        case let .notEnoughChips(n): return "ژتون کافی نداری (" + Fmt.faDigits(n) + " ژتون مانده)."
        }
    }
}

struct TargetView: Hashable, Sendable, Identifiable {
    var target: GameTarget
    var locked: Bool
    var closed: Bool
    var mine: CallRecord?
    var id: String { target.id }
}

struct BossView: Hashable, Sendable {
    var week: String
    var questions: [Question]
    var hp: Int
    var done: Bool
    var beaten: Bool
    var remaining: [Question]
}

struct ForecastStats: Hashable, Sendable {
    var made = 0
    var open = 0
    var won = 0
    var lost = 0
    var void = 0
    /// Won ÷ (won + lost); nil before the first resolved call.
    var hitRate: Double?
    /// How often "always flat" would have been right on the same calls.
    var baselineHitRate: Double?
    var beatsBaseline: Bool? {
        guard let h = hitRate, let b = baselineHitRate else { return nil }
        return h > b
    }
    var bestRun = 0
    var currentRun = 0
}

enum LoopStep: String, Hashable, Sendable, CaseIterable {
    case brief, quiz, calls, results
}

/// Everything the Today screen needs, built from the day's content and the player's state.
struct DayView: Sendable {
    var day: String
    var week: String
    var weekday: Int?
    var profile: PlayerProfile
    var streak: StreakStatus
    var missions: [MissionState]
    var bonusXP: Int
    var bonusClaimed: Bool
    var cards: [GameCard]
    var briefDone: Bool
    var roundKind: RoundKind
    var round: [Question]
    var answered: [String: AnswerRecord]
    var boss: BossView?
    var targets: [TargetView]
    var chipsLeft: Int
    var chipsTotal: Int
    var openCalls: [CallRecord]
    var recentResolved: [CallRecord]
    var staleSources: [String]
    var dataAsOf: [String: String]
    var notifications: [ContentNotification]
    var steps: [LoopStep]

    var unanswered: [Question] { round.filter { answered[$0.id] == nil } }
    var allDone: Bool { steps == [.results] }
    var started: Bool { briefDone || round.contains { answered[$0.id] != nil } }
    var inProgress: Bool { started && !allDone }
    var isPlacement: Bool { roundKind == .placement }
}

struct GameEngine {
    var state: GameState

    static let chipsPerWeek = 6
    static let briefXP = 20
    static let callXP = 5
    static let missionsBonusXP = 30
    static let missedReturnDays = 2
    static let dailyCount = 3

    init(state: GameState = GameState()) { self.state = state }

    // MARK: - Derived

    var level: Int { state.level }

    var profile: PlayerProfile {
        let l = level
        let floor = LevelMath.floor(level: l), next = LevelMath.nextFloor(level: l)
        return PlayerProfile(xp: state.xp, level: l, titleFa: LevelMath.title(level: l), floorXP: floor, nextXP: next,
                             progress: LevelMath.progress(xp: state.xp, floor: floor, next: next),
                             remaining: max(0, next - state.xp), skills: state.skills,
                             badgesEarned: state.badges.count, placementDone: state.placementDone)
    }

    /// Difficulty unlocks with level: 1–2 → 1; 3–4 → up to 2; 5+ → up to 3.
    static func difficultyCap(level: Int) -> Int {
        switch level {
        case ...2: return 1
        case 3...4: return 2
        default: return 3
        }
    }

    func rating(_ area: String) -> Double { state.skills[area]?.rating ?? Elo.start }

    func streakStatus(today: String) -> StreakStatus {
        var s = StreakStatus(current: 0, best: max(state.bestStreak, state.records.bestStreak), freezes: state.freezes,
                             playedToday: false, freezesNeeded: 0, broken: false, lastRun: 0)
        guard let last = state.lastPlayedDay, let gap = GameDay.distance(last, today) else { return s }
        switch gap {
        case ...0:
            s.current = state.streak
            s.playedToday = true
        case 1:
            s.current = state.streak
        default:
            let missed = gap - 1
            if missed <= state.freezes {
                s.current = state.streak
                s.freezesNeeded = missed
            } else {
                s.broken = state.streak > 0
                s.lastRun = state.streak
            }
        }
        return s
    }

    func missions(day: String) -> [MissionState] {
        let d = state.days[day] ?? DayRecord(day: day)
        return [
            MissionState(id: "brief", titleFa: "خلاصه ۶۰ ثانیه‌ای امروز", progress: d.briefDone ? 1 : 0, target: 1,
                         xp: Self.briefXP, done: d.briefDone),
            MissionState(id: "quiz3", titleFa: "سه سؤال امروز", progress: min(3, d.roundAnswered), target: 3,
                         xp: nil, done: d.roundAnswered >= 3),
            MissionState(id: "call", titleFa: "یک پیش‌بینی", progress: d.callMade ? 1 : 0, target: 1,
                         xp: Self.callXP, done: d.callMade),
        ]
    }

    func chipsUsed(week: String) -> Int {
        state.calls.values.filter { $0.week == week && $0.status != CallRecord.void }.reduce(0) { $0 + $1.stake }
    }

    func chipsLeft(week: String) -> Int { max(0, Self.chipsPerWeek - chipsUsed(week: week)) }

    var forecast: ForecastStats {
        var f = ForecastStats()
        let all = state.calls.values
        f.made = all.count
        f.open = all.filter(\.isOpen).count
        f.won = all.filter { $0.status == CallRecord.won }.count
        f.lost = all.filter { $0.status == CallRecord.lost }.count
        f.void = all.filter { $0.status == CallRecord.void }.count
        let resolved = all.filter(\.isResolved)
        if !resolved.isEmpty {
            f.hitRate = Double(f.won) / Double(resolved.count)
            f.baselineHitRate = Double(resolved.filter { $0.actualDirection == "flat" }.count) / Double(resolved.count)
        }
        f.bestRun = state.records.bestCallRun
        f.currentRun = state.records.currentCallRun
        return f
    }

    /// Every badge with the time it was earned (nil = locked), earned first.
    var badgeList: [(badge: BadgeInfo, earnedAt: String?)] {
        let list = BadgeCatalog.all.map { ($0, state.badges[$0.code]) }
        return list.filter { $0.1 != nil } + list.filter { $0.1 == nil }
    }

    // MARK: - The day

    /// The round of the day: the placement until it is done, then the daily three.
    func round(_ content: GameContent) -> (kind: RoundKind, questions: [Question]) {
        let placement = content.placement.filter(\.isPlayable)
        if !state.placementDone && !placement.isEmpty { return (.placement, placement) }
        let ids = state.days[content.day]?.picked ?? []
        let byID = Dictionary(content.pool.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        return (.daily, ids.compactMap { byID[$0] })
    }

    /// Makes sure today's daily three are picked and the week's boss is set up; returns the day.
    mutating func prepare(_ content: GameContent, boss: [Question], now: Date) -> DayView {
        let day = content.day
        if state.days[day] == nil { state.days[day] = DayRecord(day: day) }
        if state.createdAt == nil { state.createdAt = ISOTime.string(now) }
        if round(content).kind == .daily, state.days[day]?.picked.isEmpty ?? true {
            let picks = Self.chooseDaily(pool: content.pool, day: day, level: level, skills: state.skills,
                                         missed: state.missed, answered: Set(state.answers.keys))
            state.days[day]?.picked = picks.map(\.id)
        }
        let bossQs = boss.filter(\.isPlayable)
        if state.bosses[content.week] == nil, !bossQs.isEmpty {
            state.bosses[content.week] = BossRecord(week: content.week, questionIDs: bossQs.map(\.id), hp: bossQs.count)
        }
        return dayView(content, boss: boss, now: now)
    }

    func dayView(_ content: GameContent, boss: [Question], now: Date) -> DayView {
        let day = content.day, week = content.week
        let rec = state.days[day] ?? DayRecord(day: day)
        let r = round(content)
        var answered: [String: AnswerRecord] = [:]
        for q in r.questions { if let a = state.answers[q.id] { answered[q.id] = a } }
        var bossView: BossView?
        if let b = state.bosses[week] {
            let byID = Dictionary(boss.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
            let qs = b.questionIDs.compactMap { byID[$0] }
            for q in qs { if let a = state.answers[q.id] { answered[q.id] = a } }
            bossView = BossView(week: week, questions: qs, hp: b.hp, done: b.done, beaten: b.beaten,
                                remaining: qs.filter { state.answers[$0.id] == nil })
        }
        let targets = content.targets.map { t in
            TargetView(target: t, locked: level < (t.unlockLevel ?? 1), closed: t.isClosed(now: now),
                       mine: state.calls[t.target + ":" + t.period])
        }
        let chips = chipsLeft(week: week)
        var cards = content.cards.filter { $0.kind != "recap" }
        if let recap = recapCard(today: day) { cards.insert(recap, at: 0) }
        let calls = state.calls.values
        let open = calls.filter(\.isOpen).sorted { ($0.period, $0.target) < ($1.period, $1.target) }
        let resolved = calls.filter { !$0.isOpen }.sorted { ($0.resolvedAt ?? "") > ($1.resolvedAt ?? "") }

        var steps: [LoopStep] = []
        if !rec.briefDone && !cards.isEmpty { steps.append(.brief) }
        if r.questions.contains(where: { state.answers[$0.id] == nil }) { steps.append(.quiz) }
        if !rec.callMade, chips > 0, targets.contains(where: { !$0.locked && !$0.closed && $0.mine == nil }) {
            steps.append(.calls)
        }
        steps.append(.results)

        return DayView(day: day, week: week, weekday: content.weekday ?? GameDay.weekday(day), profile: profile,
                       streak: streakStatus(today: day), missions: missions(day: day), bonusXP: Self.missionsBonusXP,
                       bonusClaimed: rec.bonusClaimed, cards: cards, briefDone: rec.briefDone, roundKind: r.kind,
                       round: r.questions, answered: answered, boss: bossView, targets: targets, chipsLeft: chips,
                       chipsTotal: Self.chipsPerWeek, openCalls: open, recentResolved: Array(resolved.prefix(5)),
                       staleSources: content.staleSources, dataAsOf: content.asOf,
                       notifications: content.notifications, steps: steps)
    }

    /// Picks the daily three from the pool: difficulty unlocked by level, missed concepts that are
    /// due, then the weakest skill first (it gets two of the three slots when it has questions).
    /// Deterministic for a day, so a relaunch picks the same questions.
    static func chooseDaily(pool: [Question], day: String, level: Int, skills: [String: SkillState],
                            missed: [String: MissedConcept], answered: Set<String>) -> [Question] {
        let cap = difficultyCap(level: level)
        let playable = pool.filter { $0.isPlayable && !answered.contains($0.id) }
        func order(_ q: Question) -> UInt64 { StableHash.of(day + "|" + q.id) }
        var eligible = playable.filter { $0.level <= cap }
        if eligible.count < dailyCount {
            let extra = playable.filter { $0.level > cap }.sorted { ($0.level, order($0)) < ($1.level, order($1)) }
            eligible += extra.prefix(dailyCount - eligible.count)
        }
        var picks: [Question] = []
        func free(_ q: Question) -> Bool {
            !picks.contains { $0.id == q.id } && !(q.concept != nil && picks.contains { $0.concept == q.concept })
        }
        func best(_ qs: [Question]) -> Question? {
            qs.filter(free).min { (cap - $0.level, order($0)) < (cap - $1.level, order($1)) }
        }

        // 1. Missed concepts that are due (oldest first), at most two; else the same skill and template.
        let due = missed.values.filter { (GameDay.distance($0.dueDay, day) ?? -1) >= 0 }
            .sorted { ($0.dueDay, $0.concept) < ($1.dueDay, $1.concept) }
        for m in due where picks.count < 2 {
            let family = m.concept.split(separator: ".").prefix(2).joined(separator: ".")
            if let q = best(eligible.filter { $0.concept == m.concept })
                ?? best(eligible.filter { ($0.concept ?? "").hasPrefix(family + ".") || $0.concept == family }) {
                picks.append(q)
            }
        }

        // 2. Weakest skill first: slots go weakest, second, weakest, then the others.
        var areas = Fmt.skillAreas
        for q in eligible { if let s = q.skill, !areas.contains(s) { areas.append(s) } }
        let ranked = areas.sorted {
            let a = skills[$0], b = skills[$1]
            return (a?.rating ?? Elo.start, a?.answered ?? 0, StableHash.of(day + $0))
                < (b?.rating ?? Elo.start, b?.answered ?? 0, StableHash.of(day + $1))
        }
        var sequence: [String] = []
        if ranked.count > 1 { sequence = [ranked[0], ranked[1], ranked[0]] + ranked.dropFirst(2) + [ranked[1]] } else { sequence = ranked }
        for area in sequence where picks.count < dailyCount {
            if let q = best(eligible.filter { $0.skill == area }) { picks.append(q) }
        }
        // 3. Anything left.
        while picks.count < dailyCount, let q = best(eligible) { picks.append(q) }
        return picks.sorted { ($0.level, order($0)) < ($1.level, order($1)) }
    }

    // MARK: - Actions

    mutating func finishBrief(day: String, week: String, now: Date) -> GameProgress {
        var p = GameProgress()
        if state.days[day] == nil { state.days[day] = DayRecord(day: day) }
        guard state.days[day]?.briefDone == false else { return p }
        let before = level
        if let recap = recapCard(today: day), let id = recap.extra?["call_id"]?.string { state.recapShown.append(id) }
        state.days[day]?.briefDone = true
        markPlayed(day, now: now, &p)
        addXP(Self.briefXP, day: day, week: week, &p)
        claimBonusIfDone(day: day, week: week, now: now, &p)
        finish(&p, levelBefore: before, now: now)
        return p
    }

    /// Applies an answer the caller has already graded (AnswerSeal.submit does the grading).
    mutating func applyAnswer(_ q: Question, round: RoundKind, roundIDs: [String], day: String, week: String,
                              choice: String?, correct: Bool, timing: AnswerTiming, now: Date) -> (AnswerRecord, GameProgress) {
        var p = GameProgress()
        let before = level
        if state.days[day] == nil { state.days[day] = DayRecord(day: day) }
        markPlayed(day, now: now, &p)

        let limit = max(1, timing.limit ?? q.timeLimitS ?? 30)
        let inTime = choice != nil && (timing.relaxed || timing.elapsed < limit)
        let bonus = correct && inTime && !timing.relaxed ? SpeedBonus.estimate(elapsed: timing.elapsed, limit: limit) : 0
        var xp = correct && inTime ? 10 * q.level + bonus : 0
        if round == .boss { xp *= 2 }

        let area = q.skill ?? "prices"
        let ratingBefore = rating(area)
        let ratingAfter = Elo.update(ratingBefore, difficulty: q.level, correct: correct, round: round)
        var skill = state.skills[area] ?? SkillState()
        skill.rating = ratingAfter
        skill.answered += 1
        if correct { skill.correct += 1 }
        state.skills[area] = skill
        if let i = state.skillHistory.lastIndex(where: { $0.area == area && $0.day == day }) {
            state.skillHistory[i].rating = ratingAfter
        } else {
            state.skillHistory.append(SkillPoint(day: day, area: area, rating: ratingAfter))
        }

        let record = AnswerRecord(questionID: q.id, day: day, round: round, skill: area, concept: q.concept,
                                  difficulty: q.level, choice: choice, correct: correct, inTime: inTime,
                                  ms: Int((timing.elapsed * 1000).rounded()), xp: xp, speedBonus: round == .boss ? bonus * 2 : bonus,
                                  ratingBefore: ratingBefore, ratingAfter: ratingAfter, at: ISOTime.string(now))
        state.answers[q.id] = record

        if let concept = q.concept, !concept.isEmpty {
            if correct {
                state.missed[concept] = nil
            } else {
                let times = (state.missed[concept]?.times ?? 0) + 1
                state.missed[concept] = MissedConcept(concept: concept, skill: area, missedDay: day,
                                                      dueDay: GameDay.add(day, Self.missedReturnDays), times: times)
            }
        }
        // A due concept that was not asked for a week is dropped.
        state.missed = state.missed.filter { (GameDay.distance($0.value.dueDay, day) ?? 0) <= 7 }

        addXP(xp, day: day, week: week, &p)
        if correct { state.days[day]?.correct += 1 }

        switch round {
        case .placement:
            state.days[day]?.roundAnswered += 1
            if roundIDs.allSatisfy({ state.answers[$0] != nil }) { state.placementDone = true }
        case .daily:
            state.days[day]?.roundAnswered += 1
            let answers = roundIDs.compactMap { state.answers[$0] }
            if answers.count == roundIDs.count, !roundIDs.isEmpty, state.days[day]?.perfect == false,
               answers.allSatisfy({ $0.correct && $0.inTime }) {
                state.days[day]?.perfect = true
                state.records.perfectRounds += 1
                award("perfect_round", now: now, &p)
            }
        case .boss:
            if var b = state.bosses[week] {
                if correct { b.hp = max(0, b.hp - 1) }
                if b.questionIDs.allSatisfy({ state.answers[$0] != nil }) || b.hp == 0 { b.done = true }
                if b.hp == 0 && !b.beaten {
                    b.beaten = true
                    state.records.bossesBeaten += 1
                    award("boss_slayer", now: now, &p)
                }
                state.bosses[week] = b
            }
        }
        if Fmt.skillAreas.allSatisfy({ (state.skills[$0]?.answered ?? 0) > 0 }) { award("all_skills", now: now, &p) }
        claimBonusIfDone(day: day, week: week, now: now, &p)
        finish(&p, levelBefore: before, now: now)
        return (record, p)
    }

    /// Makes or changes a call. Chips: 6 a week across all targets; a change re-stakes.
    @discardableResult
    mutating func placeCall(_ t: GameTarget, week: String, day: String, direction: String, stake: Int,
                            now: Date) throws -> (call: CallRecord, progress: GameProgress) {
        let unlock = t.unlockLevel ?? 1
        guard level >= unlock else { throw GameError.locked(unlock) }
        guard ["up", "flat", "down"].contains(direction) else { throw GameError.badDirection }
        guard (1...3).contains(stake) else { throw GameError.badStake }
        guard !t.isClosed(now: now) else { throw GameError.closed }
        let id = t.target + ":" + t.period
        let existing = state.calls[id]
        if let e = existing, !e.isOpen { throw GameError.closed }
        let chipsWeek = existing?.week ?? week
        let left = Self.chipsPerWeek - (chipsUsed(week: chipsWeek) - (existing?.stake ?? 0))
        guard stake <= left else { throw GameError.notEnoughChips(max(0, left)) }

        var p = GameProgress()
        let before = level
        let stamp = ISOTime.string(now)
        var c = existing ?? CallRecord(id: id, target: t.target, nameFa: t.nameFa, horizon: t.horizon ?? "week", unit: t.unit,
                                       flatBandPct: t.flatBandPct ?? (t.horizon == "day" ? 0.3 : 1), period: t.period,
                                       basePeriod: t.basePeriod, week: chipsWeek, closesAt: t.closesAt, direction: direction,
                                       stake: stake, baseValueAtCall: t.baseValue, madeAt: stamp, updatedAt: stamp)
        c.direction = direction
        c.stake = stake
        c.updatedAt = stamp
        c.closesAt = t.closesAt
        if t.baseValue != nil { c.baseValueAtCall = t.baseValue }
        state.calls[id] = c
        if state.days[day] == nil { state.days[day] = DayRecord(day: day) }
        state.days[day]?.callMade = true
        if existing == nil {
            addXP(Self.callXP, day: day, week: week, &p)
            award("first_call", now: now, &p)
        }
        claimBonusIfDone(day: day, week: week, now: now, &p)
        finish(&p, levelBefore: before, now: now)
        return (c, p)
    }

    /// Resolves open calls once both periods are final: change = value(period) ÷ value(base) − 1,
    /// flat within ±flat band; won → 10 × stake XP and points, lost → −5 × stake points; a period
    /// without data → void (stake returned).
    mutating func resolveCalls(_ o: GameOutcomes, today: String, week: String, now: Date) -> (resolved: [CallRecord], progress: GameProgress) {
        var p = GameProgress()
        let before = level
        var out: [CallRecord] = []
        let open = state.calls.values.filter(\.isOpen).sorted { ($0.period, $0.target) < ($1.period, $1.target) }
        for var c in open {
            guard let s = o.series(c.target) else { continue }
            if let from = o.from, from > c.basePeriod { continue }
            let pv = s.value(c.period), bv = s.value(c.basePeriod)
            if let pv, let bv, pv.isFinal, bv.isFinal, let a = pv.value, let b = bv.value, b > 0 {
                let change = (a / b - 1) * 100
                let actual = abs(change) <= c.flatBandPct ? "flat" : (change > 0 ? "up" : "down")
                let won = actual == c.direction
                c.status = won ? CallRecord.won : CallRecord.lost
                c.baseValue = b
                c.resultValue = a
                c.changePct = change
                c.actualDirection = actual
                c.points = won ? 10 * c.stake : -5 * c.stake
                c.xp = won ? 10 * c.stake : 0
                state.weekPoints[c.week, default: 0] += won ? 0 : -5 * c.stake
                if won {
                    addXP(10 * c.stake, day: today, week: c.week, &p)
                    state.records.currentCallRun += 1
                    state.records.bestCallRun = max(state.records.bestCallRun, state.records.currentCallRun)
                    if state.records.currentCallRun >= 5 { award("calls_5_in_row", now: now, &p) }
                } else {
                    state.records.currentCallRun = 0
                }
            } else {
                let missing = pv?.value == nil || bv?.value == nil
                let laterFinal = s.values.contains { $0.isFinal && $0.period > c.period }
                let end = GameDay.periodEnd(c.period, horizon: c.horizon)
                let overdue = (GameDay.distance(end, today) ?? 0) >= 14
                guard missing && (laterFinal || overdue) else { continue }
                c.status = CallRecord.void
                c.points = 0
                c.xp = 0
            }
            c.resolvedAt = ISOTime.string(now)
            state.calls[c.id] = c
            out.append(c)
        }
        finish(&p, levelBefore: before, now: now)
        return (out, p)
    }

    /// An opportunity's detail was opened (deal_hunter after five different ones).
    mutating func openedOpportunity(_ id: String, now: Date) -> GameProgress {
        var p = GameProgress()
        guard !id.isEmpty, !state.opportunitiesOpened.contains(id) else { return p }
        state.opportunitiesOpened.append(id)
        if state.opportunitiesOpened.count >= 5 { award("deal_hunter", now: now, &p) }
        state.updatedAt = ISOTime.string(now)
        return p
    }

    /// The app's own recap card: the latest call resolved in the last week, until a brief shows it.
    func recapCard(today: String) -> GameCard? {
        let recent = state.calls.values.filter { c in
            guard !c.isOpen, !state.recapShown.contains(c.id), let at = ISOTime.parse(c.resolvedAt) else { return false }
            return (GameDay.distance(GameDay.today(at), today) ?? 99) <= 7
        }
        guard let c = recent.max(by: { ($0.resolvedAt ?? "", $0.period, $0.id) < ($1.resolvedAt ?? "", $1.period, $1.id) }) else { return nil }
        let dir = Fmt.callDirectionLabel[c.direction] ?? c.direction
        let title: String, line: String, tone: String
        switch c.status {
        case CallRecord.won:
            title = "پیش‌بینی " + c.nameFa + ": درست بود"
            line = "«" + dir + "» زده بودی و " + Self.moveText(c) + "؛ " + Fmt.faDigits(c.points ?? 0) + " امتیاز گرفتی."
            tone = "up"
        case CallRecord.lost:
            title = "پیش‌بینی " + c.nameFa + ": این بار نه"
            line = "«" + dir + "» زده بودی و " + Self.moveText(c) + ". دور بعد را امتحان کن."
            tone = "down"
        default:
            title = "پیش‌بینی " + c.nameFa + ": بی‌نتیجه"
            line = "برای این دوره داده‌ای نیامد؛ ژتون‌ها برگشت."
            tone = "neutral"
        }
        var extra: [String: JSONValue] = ["call_id": .string(c.id), "status": .string(c.status)]
        if let pts = c.points { extra["points"] = .number(Double(pts)) }
        return GameCard(id: "recap:" + c.id, kind: "recap", titleFa: title, lineFa: line, value: c.changePct,
                        unit: c.changePct == nil ? nil : "pct", changePct: c.changePct, tone: tone, spark: nil,
                        extra: extra, provenance: nil, opportunityId: nil)
    }

    static func moveText(_ c: CallRecord) -> String {
        guard let ch = c.changePct else { return "نتیجه آمد" }
        let what = c.horizon == "day" ? "نرخ روز بعد" : "میانگین هفته"
        switch c.actualDirection {
        case "flat": return what + " تقریباً ثابت ماند (" + Fmt.pct(ch, signed: true) + ")"
        case "up": return what + " " + Fmt.pct(abs(ch)) + " بالا رفت"
        default: return what + " " + Fmt.pct(abs(ch)) + " پایین آمد"
        }
    }

    // MARK: - Rules

    /// A day counts when the brief is finished or a question answered. Every 7th streak day earns a
    /// freeze (at most 2); each missed day uses one instead of ending the streak.
    private mutating func markPlayed(_ day: String, now: Date, _ p: inout GameProgress) {
        guard state.lastPlayedDay != day else { return }
        if let last = state.lastPlayedDay, let gap = GameDay.distance(last, day) {
            guard gap > 0 else { return } // the clock went back: keep the streak as it is
            if gap == 1 {
                state.streak += 1
            } else if gap - 1 <= state.freezes {
                state.freezes -= gap - 1
                state.streak += 1
            } else {
                state.streak = 1
            }
        } else {
            state.streak = 1
        }
        state.lastPlayedDay = day
        state.bestStreak = max(state.bestStreak, state.streak)
        state.records.bestStreak = max(state.records.bestStreak, state.streak)
        if state.streak % 7 == 0 { state.freezes = min(2, state.freezes + 1) }
        for (n, code) in [(7, "streak_7"), (30, "streak_30"), (100, "streak_100")] where state.streak >= n {
            award(code, now: now, &p)
        }
        p.streakChanged = true
    }

    private mutating func addXP(_ n: Int, day: String, week: String, _ p: inout GameProgress) {
        guard n > 0 else { return }
        state.xp += n
        if state.days[day] == nil { state.days[day] = DayRecord(day: day) }
        state.days[day]?.xp += n
        state.weekPoints[week, default: 0] += n
        state.records.bestDayXP = max(state.records.bestDayXP, state.days[day]?.xp ?? 0)
        p.xp += n
    }

    private mutating func award(_ code: String, now: Date, _ p: inout GameProgress) {
        guard state.badges[code] == nil else { return }
        state.badges[code] = ISOTime.string(now)
        p.badges.append(BadgeCatalog.info(code))
    }

    private mutating func claimBonusIfDone(day: String, week: String, now: Date, _ p: inout GameProgress) {
        guard state.days[day]?.bonusClaimed == false, missions(day: day).allSatisfy(\.done) else { return }
        state.days[day]?.bonusClaimed = true
        let before = p.xp
        addXP(Self.missionsBonusXP, day: day, week: week, &p)
        p.bonusXP = p.xp - before
    }

    private mutating func finish(_ p: inout GameProgress, levelBefore: Int, now: Date) {
        if level > levelBefore { p.levelUp = LevelUp(level: level, titleFa: LevelMath.title(level: level)) }
        state.updatedAt = ISOTime.string(now)
    }
}

/// FNV-1a: a hash that is the same on every launch (Swift's Hasher is seeded per process).
enum StableHash {
    static func of(_ s: String) -> UInt64 {
        var h: UInt64 = 0xcbf2_9ce4_8422_2325
        for b in s.utf8 {
            h ^= UInt64(b)
            h = h &* 0x0000_0100_0000_01B3
        }
        return h
    }
}
