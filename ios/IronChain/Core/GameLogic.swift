import Foundation

// Pure game logic (no SwiftUI), unit-tested in IronChainTests/GameLogicTests.swift.

// MARK: - Levels

/// Level table from the contract: 1 شاگرد بازار (0 XP), 2 کارآموز (100), 3 معامله‌گر (300),
/// 4 تحلیل‌گر (600), 5 کارشناس زنجیره (1000), 6 استاد بازار (1500), then one level per 600 XP
/// with the title of level 6. The server's profile fields win when present.
enum LevelMath {
    static let titles = ["شاگرد بازار", "کارآموز", "معامله‌گر", "تحلیل‌گر", "کارشناس زنجیره", "استاد بازار"]
    static let floors = [0, 100, 300, 600, 1000, 1500]
    static let stepAfterTable = 600

    static func floor(level: Int) -> Int {
        let l = max(1, level)
        if l <= floors.count { return floors[l - 1] }
        return floors[floors.count - 1] + (l - floors.count) * stepAfterTable
    }

    static func level(forXP xp: Int) -> Int {
        let x = max(0, xp)
        if x >= floors[floors.count - 1] {
            return floors.count + (x - floors[floors.count - 1]) / stepAfterTable
        }
        var l = 1
        for (i, f) in floors.enumerated() where x >= f { l = i + 1 }
        return l
    }

    static func title(level: Int) -> String {
        titles[min(max(1, level), titles.count) - 1]
    }

    static func nextFloor(level: Int) -> Int { floor(level: level + 1) }

    /// 0…1 progress inside the current level; 1 when there is no next level.
    static func progress(xp: Int, floor: Int, next: Int?) -> Double {
        guard let next, next > floor else { return 1 }
        return min(1, max(0, Double(xp - floor) / Double(next - floor)))
    }

    /// Progress of a profile, using the server's floor / next when it sends them.
    static func progress(_ p: GameProfile) -> Double {
        let f = p.levelFloorXp ?? floor(level: p.level)
        let n: Int? = p.levelFloorXp == nil && p.nextLevelXp == nil ? nextFloor(level: p.level) : p.nextLevelXp
        return progress(xp: p.xp, floor: f, next: n)
    }

    /// XP still needed for the next level (nil at the top).
    static func remaining(_ p: GameProfile) -> Int? {
        let n: Int? = p.levelFloorXp == nil && p.nextLevelXp == nil ? nextFloor(level: p.level) : p.nextLevelXp
        guard let n else { return nil }
        return max(0, n - p.xp)
    }

    static func displayTitle(_ p: GameProfile) -> String {
        if let t = p.levelTitleFa, !t.isEmpty { return t }
        return title(level: p.level)
    }
}

// MARK: - Story player (the 60-second brief)

/// Which side of a story card was tapped, in reading order. The leading 30% goes back, the rest
/// goes forward — in a right-to-left layout the leading edge is the right one, so tapping the left
/// side advances, the same direction the progress segments fill.
enum StoryTapZone: Equatable {
    case back, next

    static let backShare = 0.3

    /// `fraction` is the tap position from the leading edge (0) to the trailing edge (1).
    static func zone(leadingFraction fraction: Double) -> StoryTapZone {
        fraction < backShare ? .back : .next
    }

    /// From a raw x position measured from the left edge of the card.
    static func zone(x: Double, width: Double, rightToLeft: Bool) -> StoryTapZone {
        guard width > 0 else { return .next }
        let fromLeft = min(1, max(0, x / width))
        return zone(leadingFraction: rightToLeft ? 1 - fromLeft : fromLeft)
    }
}

/// Story player state machine: segments, auto-advance after `duration`, tap next / back,
/// press-and-hold pause, finish after the last card.
struct StoryPlayer: Equatable {
    let count: Int
    var duration: TimeInterval
    private(set) var index = 0
    private(set) var elapsed: TimeInterval = 0
    private(set) var isFinished = false
    /// Pause reasons (hold, sheet, background, VoiceOver) — playing only when none is active.
    private(set) var pauses: Set<String> = []

    init(count: Int, duration: TimeInterval = 8, start: Int = 0) {
        self.count = max(0, count)
        self.duration = max(1, duration)
        self.index = min(max(0, start), max(0, count - 1))
        if count == 0 { isFinished = true }
    }

    var isPaused: Bool { !pauses.isEmpty }
    var isLast: Bool { index >= count - 1 }

    /// Progress 0…1 of the current card.
    var current: Double { isFinished ? 1 : min(1, elapsed / duration) }

    /// Fill of progress segment i.
    func segment(_ i: Int) -> Double {
        if isFinished || i < index { return 1 }
        if i > index { return 0 }
        return current
    }

    /// Advances the clock; returns true when the card changed (or the player finished).
    @discardableResult
    mutating func tick(_ dt: TimeInterval) -> Bool {
        guard !isFinished, !isPaused, dt > 0 else { return false }
        elapsed += dt
        if elapsed >= duration {
            next()
            return true
        }
        return false
    }

    mutating func next() {
        guard !isFinished else { return }
        if index >= count - 1 {
            elapsed = duration
            isFinished = true
        } else {
            index += 1
            elapsed = 0
        }
    }

    /// Back goes to the previous card; on the first card it restarts it.
    mutating func back() {
        guard !isFinished else { return }
        if index > 0 { index -= 1 }
        elapsed = 0
    }

    mutating func tap(_ zone: StoryTapZone) {
        switch zone {
        case .back: back()
        case .next: next()
        }
    }

    mutating func jump(to i: Int) {
        guard count > 0 else { return }
        index = min(max(0, i), count - 1)
        elapsed = 0
        isFinished = false
    }

    mutating func pause(_ reason: String = "hold") { pauses.insert(reason) }
    mutating func resume(_ reason: String = "hold") { pauses.remove(reason) }

    /// Freezes the current card at a given fill (screenshots).
    mutating func freeze(at fill: Double) {
        elapsed = duration * min(0.99, max(0, fill))
        pauses.insert("frozen")
    }

    /// Seconds the whole brief takes without taps.
    var totalSeconds: TimeInterval { Double(count) * duration }
}

// MARK: - Quiz clock, speed bonus and combo

struct QuizClock: Equatable {
    let limit: TimeInterval
    let startedAt: Date

    init(limit: TimeInterval?, startedAt: Date) {
        self.limit = max(1, limit ?? 20)
        self.startedAt = startedAt
    }

    func elapsed(at now: Date) -> TimeInterval { max(0, now.timeIntervalSince(startedAt)) }
    func remaining(at now: Date) -> TimeInterval { max(0, limit - elapsed(at: now)) }
    /// 1 at the start, 0 when the time is up.
    func fractionRemaining(at now: Date) -> Double { remaining(at: now) / limit }
    func isOver(at now: Date) -> Bool { elapsed(at: now) >= limit }
    /// The `ms` sent with the answer.
    func milliseconds(at now: Date) -> Int { Int((elapsed(at: now) * 1000).rounded()) }
    /// Whole seconds left, rounded up (shown in the ring).
    func secondsLeft(at now: Date) -> Int { Int(remaining(at: now).rounded(.up)) }
}

/// The speed bonus shown while answering (the server's `speed_bonus` is authoritative after).
/// Up to 5 points, falling linearly to 0 at the time limit; nothing after the limit.
enum SpeedBonus {
    static let max = 5

    static func estimate(elapsed: TimeInterval, limit: TimeInterval) -> Int {
        guard limit > 0, elapsed < limit else { return 0 }
        let left = 1 - Swift.max(0, elapsed) / limit
        return Swift.min(max, Int((Double(max) * left).rounded(.up)))
    }

    static func label(_ bonus: Int) -> String {
        bonus > 0 ? "+" + Fmt.faDigits(bonus) + " جایزه سرعت" : "بدون جایزه سرعت"
    }
}

/// Consecutive correct answers in a round.
struct ComboCounter: Equatable {
    private(set) var current = 0
    private(set) var best = 0

    mutating func record(correct: Bool) {
        current = correct ? current + 1 : 0
        best = Swift.max(best, current)
    }

    /// «کمبو ×۳» from two in a row.
    var label: String? { current >= 2 ? "کمبو ×" + Fmt.faDigits(current) : nil }
}

// MARK: - Countdown

enum Countdown {
    /// "۲ روز و ۵ ساعت", "۳ ساعت و ۱۲ دقیقه", "۸ دقیقه", "کمتر از یک دقیقه", "بسته شد".
    static func text(seconds: TimeInterval) -> String {
        guard seconds > 0 else { return "بسته شد" }
        let s = Int(seconds)
        let d = s / 86_400, h = (s % 86_400) / 3_600, m = (s % 3_600) / 60
        if d > 0 { return h > 0 ? Fmt.faDigits(d) + " روز و " + Fmt.faDigits(h) + " ساعت" : Fmt.faDigits(d) + " روز" }
        if h > 0 { return m > 0 ? Fmt.faDigits(h) + " ساعت و " + Fmt.faDigits(m) + " دقیقه" : Fmt.faDigits(h) + " ساعت" }
        if m > 0 { return Fmt.faDigits(m) + " دقیقه" }
        return "کمتر از یک دقیقه"
    }

    static func text(from now: Date, to end: Date?) -> String? {
        guard let end else { return nil }
        return text(seconds: end.timeIntervalSince(now))
    }

    /// Quiz ring: "۷" under a minute, "۱:۰۵" above.
    static func clock(seconds: Int) -> String {
        let s = max(0, seconds)
        if s < 60 { return Fmt.faDigits(s) }
        return Fmt.faDigits(String(format: "%d:%02d", s / 60, s % 60))
    }
}

// MARK: - Daily loop

enum LoopStep: String, Hashable, Sendable, CaseIterable {
    case brief, quiz, calls, results
}

enum LoopPlanner {
    /// Questions of the round not answered yet, in order.
    static func unanswered(_ quiz: QuizBlock?) -> [Question] {
        guard let quiz else { return [] }
        return quiz.questions.filter { quiz.state(of: $0.id) == nil }
    }

    /// Targets a call can still be made on (unlocked, open, not yet called).
    static func openTargets(_ t: GameToday, now: Date) -> [PredictionTarget] {
        guard let p = t.predictions else { return [] }
        return p.targets.filter { !$0.isLocked && !$0.isClosed(now: now) && $0.mine == nil }
    }

    static func callMissionDone(_ t: GameToday) -> Bool {
        t.missions.first { $0.id == "call" }?.done ?? false
    }

    /// The steps of today's loop: brief stories → challenge round → call of the week → results.
    static func steps(for t: GameToday, now: Date) -> [LoopStep] {
        var s: [LoopStep] = []
        if let b = t.brief, !b.done, !b.cards.isEmpty { s.append(.brief) }
        if !unanswered(t.quiz).isEmpty { s.append(.quiz) }
        if !callMissionDone(t), (t.predictions?.chipsLeft ?? 0) > 0, !openTargets(t, now: now).isEmpty { s.append(.calls) }
        s.append(.results)
        return s
    }

    /// Nothing left to play today (the boss is separate).
    static func allDone(_ t: GameToday, now: Date) -> Bool {
        steps(for: t, now: now) == [.results]
    }

    static func isPlacement(_ t: GameToday) -> Bool {
        t.quiz?.round == "placement" || t.profile.placementDone == false
    }

    /// Boss questions still to answer.
    static func bossQuestions(_ t: GameToday) -> [Question] {
        guard let b = t.boss, !b.done else { return [] }
        return b.questions.filter { t.quiz?.state(of: $0.id) == nil }
    }

    /// Started today (something done, something left).
    static func inProgress(_ t: GameToday, now: Date) -> Bool {
        let started = (t.brief?.done ?? false) || !(t.quiz?.answered ?? [:]).isEmpty
        return started && !allDone(t, now: now)
    }
}

/// What the results screen shows for one run of the loop.
struct LoopSummary: Equatable, Sendable {
    var xpBefore: Int
    var xpAfter: Int
    var answered = 0
    var correct = 0
    var bestCombo = 0
    var briefXP = 0
    var callsMade = 0
    var levelUp: LevelUp?
    var badges: [Badge] = []
    var ratingChanges: [String: Double] = [:]

    var xpGained: Int { max(0, xpAfter - xpBefore) }
    var perfect: Bool { answered > 0 && correct == answered }
}
