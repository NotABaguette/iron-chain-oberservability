import Foundation

/// Demo mode's game. DemoData/game.json holds API responses keyed by endpoint — the path under
/// /api plus the sorted query, exactly like `Endpoint.cacheKey` ("/game/today",
/// "/game/leaderboard?period=week", "/opportunities", "/quality") — plus three private maps:
///  - `_answers`: question id → {correct_choice, explanation_fa, chart, provenance, xp}
///  - `_provenance`: canonical ProvRef query string ("kind=price&product=rebar&source=ime&ym=1405/08") → /api/provenance response
///  - `_placement`: the placement round (a `quiz` object) used when the placement is replayed
/// The responses can be swapped for ones captured from the real backend in the same format.
/// Everything below keeps an in-memory game state on top of them (XP, levels, streak, missions,
/// chips, calls, badges, league points), following the contract's rules, so demo mode is playable.
final class DemoGame {
    struct AnswerKey: Decodable, Sendable {
        var correctChoice: String
        var explanationFa: String?
        var chart: QuizChart?
        @OrEmpty var provenance: [ProvRef] = []
        var xp: Int?
    }

    private let raw: [String: Any]
    private var today: GameToday
    private var dailyQuiz: QuizBlock?
    private let placement: QuizBlock?
    private var profileResp: GameProfileResponse?
    private var boards: [String: LeaderboardResponse] = [:]
    private let answers: [String: AnswerKey]
    private var gained = 0
    private let lock = NSLock()
    let clock: () -> Date

    init(data: Data, clock: @escaping () -> Date = { Date() }) throws {
        let obj = ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any]) ?? [:]
        raw = obj
        self.clock = clock
        func decode<T: Decodable>(_ key: String, _ type: T.Type) throws -> T? {
            guard let v = obj[key], JSONSerialization.isValidJSONObject(v) else { return nil }
            return try API.decode(T.self, from: JSONSerialization.data(withJSONObject: v))
        }
        guard let t = try decode("/game/today", GameToday.self) else {
            throw APIError.http(404, "داده نمونه بازی (game.json) پیدا نشد.")
        }
        today = t
        dailyQuiz = t.quiz
        placement = try decode("_placement", QuizBlock.self)
        profileResp = try decode("/game/profile", GameProfileResponse.self)
        answers = (try decode("_answers", [String: AnswerKey].self)) ?? [:]
        for p in ["week", "all"] {
            if let b = try decode("/game/leaderboard?period=" + p, LeaderboardResponse.self) { boards[p] = b }
        }
    }

    // MARK: raw responses

    /// The stored response for an endpoint (exact query first, then the bare path).
    func response(_ ep: Endpoint) -> Data? {
        guard let v = raw[ep.cacheKey] ?? raw[ep.path], JSONSerialization.isValidJSONObject(v) else { return nil }
        return try? JSONSerialization.data(withJSONObject: v)
    }

    func hasResponse(_ ep: Endpoint) -> Bool { raw[ep.cacheKey] != nil }

    /// The stored /api/provenance response for a reference, if game.json has one.
    func provenance(_ ref: ProvRef) -> Provenance? {
        guard let map = raw["_provenance"] as? [String: Any], let v = map[ref.queryString],
              JSONSerialization.isValidJSONObject(v), let d = try? JSONSerialization.data(withJSONObject: v) else { return nil }
        return try? API.decode(Provenance.self, from: d)
    }

    func opportunities(family: String?, limit: Int) throws -> OpportunitiesResponse {
        let exact = Endpoint("/opportunities", ["family": family])
        guard let d = response(exact) else { throw APIError.http(404, "فرصتی در داده نمونه نیست.") }
        var r = try API.decode(OpportunitiesResponse.self, from: d)
        if !hasResponse(exact), let family, !family.isEmpty { r.items = r.items.filter { $0.family == family } }
        r.items = Array(r.items.sorted { $0.score > $1.score }.prefix(max(1, limit)))
        return r
    }

    func quality() throws -> QualityResponse {
        guard let d = response(Endpoint("/quality")) else { throw APIError.http(404, "گزارش کیفیت داده در داده نمونه نیست.") }
        return try API.decode(QualityResponse.self, from: d)
    }

    // MARK: state

    func todaySnapshot(since: String? = nil) -> GameToday {
        lock.lock(); defer { lock.unlock() }
        refreshClock()
        var t = today
        if let since = ISOTime.parse(since) {
            t.notifications = t.notifications.filter { (ISOTime.parse($0.at) ?? .distantFuture) > since }
        }
        if let week = rankedBoard("week") {
            let me = week.rows.first { $0.isMe }
            t.league = LeagueSnippet(period: "week", rank: me?.rank, of: week.rows.count, points: me?.points,
                                     top: Array(week.rows.prefix(3)))
        }
        return t
    }

    /// `now` follows the device clock and calls close at the end of the current game week
    /// (Friday 23:59:59 Tehran) — or of the day for daily targets — so the countdowns are live.
    private func refreshClock() {
        let now = clock()
        today.now = ISOTime.string(now)
        guard var p = today.predictions else { return }
        for i in p.targets.indices {
            p.targets[i].closesAt = ISOTime.string(Self.closing(horizon: p.targets[i].horizon, now: now))
        }
        today.predictions = p
    }

    static func closing(horizon: String?, now: Date) -> Date {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = Jalali.tehran
        let start = cal.startOfDay(for: now)
        if horizon == "day" { return start.addingTimeInterval(86_399) }
        let weekday = cal.component(.weekday, from: now) // 1 Sunday … 6 Friday, 7 Saturday
        let toFriday = (6 - weekday + 7) % 7
        let friday = cal.date(byAdding: .day, value: toFriday, to: start) ?? start
        return friday.addingTimeInterval(86_399)
    }

    // MARK: actions

    func brief(day: String) throws -> BriefResult {
        lock.lock(); defer { lock.unlock() }
        guard day == today.day else { throw APIError.http(404, "روز بازی عوض شده است؛ صفحه را تازه کنید.") }
        guard var b = today.brief else { throw APIError.http(404, "خلاصه امروز آماده نیست.") }
        if b.done {
            return BriefResult(xp: 0, profile: today.profile, missions: today.missions, levelUp: nil, badges: [])
        }
        b.done = true
        today.brief = b
        let levelBefore = today.profile.level
        var badges: [Badge] = []
        markPlayed(&badges)
        let xp = b.xp ?? 20
        addXP(xp)
        setMission("brief", progress: 1)
        claimBonusIfDone()
        return BriefResult(xp: xp, profile: today.profile, missions: today.missions,
                           levelUp: levelUp(from: levelBefore), badges: badges)
    }

    func answer(questionID qid: String, choice: String, ms: Int) throws -> AnswerResult {
        lock.lock(); defer { lock.unlock() }
        let found = findQuestion(qid)
        guard let q = found.question else { throw APIError.http(404, "این سؤال پیدا نشد یا مهلتش تمام شده است.") }
        if today.quiz?.answered?[qid] != nil { throw APIError.http(409, "به این سؤال قبلاً پاسخ داده‌ای.") }
        guard q.options.contains(where: { $0.key == choice }) else { throw APIError.http(422, "این گزینه در سؤال نیست.") }
        guard let key = answers[qid] else { throw APIError.http(404, "کلید پاسخ این سؤال در داده نمونه نیست.") }
        let correct = key.correctChoice == choice
        let levelBefore = today.profile.level
        var badges: [Badge] = []
        markPlayed(&badges)

        let difficulty = max(1, q.difficulty ?? 1)
        let bonus = correct ? SpeedBonus.estimate(elapsed: Double(ms) / 1000, limit: q.timeLimitS ?? 20) : 0
        let base = correct ? (key.xp ?? 10 * difficulty) : 0
        let xp = (base + bonus) * (found.boss ? 2 : 1)
        addXP(xp)

        var quiz = today.quiz ?? QuizBlock(round: "daily", questions: [], answered: [:])
        var answered = quiz.answered ?? [:]
        answered[qid] = AnswerState(correct: correct, choice: choice, correctChoice: key.correctChoice)
        quiz.answered = answered

        let area = q.skill ?? "prices"
        let before = rating(area)
        let d = Double(difficulty)
        let after = before + (correct ? 8 + 4 * d : -(14 - 3 * d))
        setRating(area, after, correct: correct)

        if found.boss {
            today.quiz = quiz
            if var boss = today.boss {
                if correct { boss.hp = max(0, (boss.hp ?? boss.questions.count) - 1) }
                if boss.questions.allSatisfy({ answered[$0.id] != nil }) || boss.hp == 0 { boss.done = true }
                if boss.done && boss.hp == 0, let b = award("boss_slayer") { badges.append(b) }
                today.boss = boss
            }
        } else {
            let done = quiz.questions.filter { answered[$0.id] != nil }.count
            if done == quiz.questions.count && !quiz.questions.isEmpty {
                if quiz.questions.allSatisfy({ answered[$0.id]?.correct == true }), let b = award("perfect_round") { badges.append(b) }
                if quiz.round == "placement" {
                    today.profile.placementDone = true
                    if let b = award("placement") { badges.append(b) }
                    // The daily round follows the placement; keep the placement answers.
                    if var daily = dailyQuiz {
                        daily.answered = answered
                        quiz = daily
                    }
                }
            }
            today.quiz = quiz
            setMission("quiz3", progress: done)
        }
        claimBonusIfDone()
        return AnswerResult(questionId: qid, correct: correct, correctChoice: key.correctChoice,
                            explanationFa: key.explanationFa, chart: key.chart, provenance: key.provenance,
                            xp: xp, speedBonus: bonus, skill: SkillChange(area: area, ratingBefore: before, ratingAfter: after),
                            profile: today.profile, missions: today.missions, levelUp: levelUp(from: levelBefore), badges: badges)
    }

    func predict(target: String, direction: String, stake: Int) throws -> PredictResult {
        lock.lock(); defer { lock.unlock() }
        refreshClock()
        guard var p = today.predictions, let i = p.targets.firstIndex(where: { $0.target == target }) else {
            throw APIError.http(404, "این هدف پیش‌بینی وجود ندارد.")
        }
        var t = p.targets[i]
        let unlock = t.unlockLevel ?? 1
        if t.isLocked || today.profile.level < unlock {
            throw APIError.http(422, "این هدف از سطح " + Fmt.faDigits(unlock) + " باز می‌شود.")
        }
        guard ["up", "flat", "down"].contains(direction) else { throw APIError.http(422, "جهت پیش‌بینی نامعتبر است.") }
        guard (1...3).contains(stake) else { throw APIError.http(422, "ژتون هر پیش‌بینی ۱ تا ۳ است.") }
        if t.isClosed(now: clock()) { throw APIError.http(409, "مهلت این پیش‌بینی تمام شده است.") }
        let available = p.chipsLeft + (t.mine?.stake ?? 0)
        guard stake <= available else {
            throw APIError.http(422, "ژتون کافی نداری (" + Fmt.faDigits(available) + " ژتون مانده).")
        }
        let isNew = t.mine == nil
        let pred = Prediction(id: t.mine?.id ?? "demo-" + target, target: target, nameFa: t.nameFa, horizon: t.horizon,
                              period: t.period, direction: direction, stake: stake, baseValue: t.baseValue,
                              basePeriod: t.basePeriod, status: "open", resultValue: nil, changePct: nil,
                              actualDirection: nil, points: nil, madeAt: ISOTime.string(clock()), resolvedAt: nil)
        t.mine = pred
        p.targets[i] = t
        p.chipsLeft = available - stake
        today.predictions = p
        if isNew {
            addXP(5)
            _ = award("first_call")
        }
        setMission("call", progress: p.targets.filter { $0.mine != nil }.count)
        claimBonusIfDone()
        return PredictResult(prediction: pred, chipsLeft: p.chipsLeft, profile: today.profile, missions: today.missions)
    }

    func profile() throws -> GameProfileResponse {
        lock.lock(); defer { lock.unlock() }
        guard var pr = profileResp else { throw APIError.http(404, "نمایه بازی در داده نمونه نیست.") }
        pr.profile = today.profile
        if gained > 0 {
            if let last = pr.history.last, last.day == today.day {
                pr.history[pr.history.count - 1].xp = last.xp + gained
            } else {
                pr.history.append(XPDay(day: today.day, xp: gained))
            }
        }
        for s in today.profile.skills {
            if let last = pr.skillHistory.last(where: { $0.area == s.area }), last.rating != s.rating {
                pr.skillHistory.append(SkillPoint(day: today.day, area: s.area, rating: s.rating))
            }
        }
        if var r = pr.records {
            r.bestStreak = max(r.bestStreak ?? 0, today.profile.bestStreak ?? today.profile.streak)
            pr.records = r
        }
        return pr
    }

    func leaderboard(period: String) throws -> LeaderboardResponse {
        lock.lock(); defer { lock.unlock() }
        guard let b = rankedBoard(period) else { throw APIError.http(404, "جدول لیگ در داده نمونه نیست.") }
        return b
    }

    private func rankedBoard(_ period: String) -> LeaderboardResponse? {
        guard var b = boards[period] else { return nil }
        if let i = b.rows.firstIndex(where: { $0.isMe }) {
            b.rows[i].points = period == "all" ? today.profile.xp : (b.rows[i].points ?? 0) + gained
            b.rows[i].xp = period == "all" ? today.profile.xp : (b.rows[i].xp ?? 0) + gained
            b.rows[i].level = today.profile.level
            b.rows[i].streak = today.profile.streak
        }
        b.rows.sort { ($0.points ?? 0) > ($1.points ?? 0) }
        for k in b.rows.indices { b.rows[k].rank = k + 1 }
        return b
    }

    // MARK: rules

    private func findQuestion(_ id: String) -> (question: Question?, boss: Bool) {
        if let q = today.quiz?.questions.first(where: { $0.id == id }) { return (q, false) }
        if let q = today.boss?.questions.first(where: { $0.id == id }) { return (q, true) }
        return (nil, false)
    }

    /// A day counts when the brief is finished or a question answered; every 7th day earns a freeze (max 2).
    private func markPlayed(_ badges: inout [Badge]) {
        guard today.profile.playedToday != true else { return }
        today.profile.playedToday = true
        today.profile.streak += 1
        today.profile.bestStreak = max(today.profile.bestStreak ?? 0, today.profile.streak)
        if today.profile.streak % 7 == 0 { today.profile.freezes = min(2, (today.profile.freezes ?? 0) + 1) }
        if today.profile.streak >= 7, let b = award("streak_7") { badges.append(b) }
    }

    private func addXP(_ n: Int) {
        guard n > 0 else { return }
        gained += n
        var p = today.profile
        p.xp += n
        p.level = max(p.level, LevelMath.level(forXP: p.xp))
        p.levelTitleFa = LevelMath.title(level: p.level)
        p.levelFloorXp = LevelMath.floor(level: p.level)
        p.nextLevelXp = LevelMath.nextFloor(level: p.level)
        p.leaguePointsWeek = (p.leaguePointsWeek ?? 0) + n
        today.profile = p
        // Targets unlock with the level.
        if var preds = today.predictions {
            for i in preds.targets.indices where preds.targets[i].isLocked && p.level >= (preds.targets[i].unlockLevel ?? 1) {
                preds.targets[i].locked = false
            }
            today.predictions = preds
        }
    }

    private func levelUp(from before: Int) -> LevelUp? {
        today.profile.level > before ? LevelUp(level: today.profile.level, titleFa: today.profile.levelTitleFa) : nil
    }

    private func setMission(_ id: String, progress: Int) {
        guard let i = today.missions.firstIndex(where: { $0.id == id }) else { return }
        today.missions[i].progress = min(today.missions[i].target, max(today.missions[i].progress, progress))
        if today.missions[i].progress >= today.missions[i].target { today.missions[i].done = true }
    }

    private func claimBonusIfDone() {
        guard var bonus = today.missionsBonus, !bonus.claimed, !today.missions.isEmpty,
              today.missions.allSatisfy({ $0.done }) else { return }
        bonus.claimed = true
        today.missionsBonus = bonus
        addXP(bonus.xp)
    }

    private func rating(_ area: String) -> Double {
        today.profile.skills.first { $0.area == area }?.rating ?? 1000
    }

    private func setRating(_ area: String, _ value: Double, correct: Bool) {
        if let i = today.profile.skills.firstIndex(where: { $0.area == area }) {
            today.profile.skills[i].rating = value
            today.profile.skills[i].answered = (today.profile.skills[i].answered ?? 0) + 1
            today.profile.skills[i].correct = (today.profile.skills[i].correct ?? 0) + (correct ? 1 : 0)
        } else {
            today.profile.skills.append(SkillRating(area: area, nameFa: Fmt.skillLabel[area], rating: value,
                                                    answered: 1, correct: correct ? 1 : 0))
        }
    }

    private func award(_ code: String) -> Badge? {
        guard var pr = profileResp, let i = pr.badges.firstIndex(where: { $0.code == code }), !pr.badges[i].isEarned else { return nil }
        pr.badges[i].earnedAt = ISOTime.string(clock())
        profileResp = pr
        today.profile.badgesCount = pr.badges.filter { $0.isEarned }.count
        return pr.badges[i]
    }

    // MARK: answer key (screenshots and tests)

    func correctChoice(for id: String) -> String? { answers[id]?.correctChoice }

    func wrongChoice(for id: String) -> String? {
        lock.lock(); defer { lock.unlock() }
        let q = findQuestion(id).question
        return q?.options.first { $0.key != answers[id]?.correctChoice }?.key
    }

    /// Replays the placement round (first play).
    func forcePlacement() {
        lock.lock(); defer { lock.unlock() }
        guard let p = placement else { return }
        today.quiz = p
        today.profile.placementDone = false
    }

    /// Plays all of today: the brief, every question of the round (correctly, quickly) and one call.
    func completeAll() {
        let start = todaySnapshot()
        _ = try? brief(day: start.day)
        for q in LoopPlanner.unanswered(start.quiz) {
            if let c = correctChoice(for: q.id) { _ = try? answer(questionID: q.id, choice: c, ms: 4_000) }
        }
        if let t = LoopPlanner.openTargets(todaySnapshot(), now: clock()).first {
            _ = try? predict(target: t.target, direction: "up", stake: 2)
        }
    }
}
