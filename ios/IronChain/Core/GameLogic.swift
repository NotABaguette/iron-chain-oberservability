import Foundation

// Pure game logic (no SwiftUI), unit-tested in IronChainTests/GameLogicTests.swift.

// MARK: - Levels

/// Level table from the contract: 1 شاگرد بازار (0 XP), 2 کارآموز (100), 3 معامله‌گر (300),
/// 4 تحلیل‌گر (600), 5 کارشناس زنجیره (1000), 6 استاد بازار (1500), then one level per 600 XP
/// with the title of level 6. XP never goes down, so neither does the level.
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

// MARK: - Quiz timer, speed bonus and combo

/// How the quiz clock runs (docs/ios-design-rules.md, rule 15 and WCAG 2.2.1): the question's own
/// limit, ten times that limit, or no timer at all. VoiceOver turns the standard timer off.
enum TimerMode: String, Codable, Sendable, CaseIterable {
    case standard, extended, off

    static let extendFactor = 10.0

    /// The mode in effect: VoiceOver users never get the standard timer.
    func effective(voiceOver: Bool) -> TimerMode {
        voiceOver && self == .standard ? .off : self
    }

    /// Relaxed modes have no speed bonus.
    var isRelaxed: Bool { self != .standard }

    var labelFa: String {
        switch self {
        case .standard: return "زمان‌دار"
        case .extended: return "زمان ده برابر"
        case .off: return "بدون زمان"
        }
    }
}

/// The clock of one question. It counts only while running: the app pauses it when it leaves the
/// foreground (or a sheet covers the question) and resumes it on return. With `.off` there is no
/// limit and the time never runs out.
struct QuizTimer: Equatable {
    /// The question's own limit (time_limit_s).
    let baseLimit: TimeInterval
    let mode: TimerMode
    private(set) var accumulated: TimeInterval = 0
    private(set) var runningSince: Date?

    init(limit: TimeInterval?, mode: TimerMode = .standard, start: Date) {
        baseLimit = max(1, limit ?? 30)
        self.mode = mode
        runningSince = start
    }

    /// The limit in effect; nil without a timer.
    var limit: TimeInterval? {
        switch mode {
        case .standard: return baseLimit
        case .extended: return baseLimit * TimerMode.extendFactor
        case .off: return nil
        }
    }

    var isPaused: Bool { runningSince == nil }
    var hasLimit: Bool { limit != nil }

    func elapsed(at now: Date) -> TimeInterval {
        accumulated + max(0, runningSince.map { now.timeIntervalSince($0) } ?? 0)
    }

    mutating func pause(at now: Date) {
        guard let since = runningSince else { return }
        accumulated += max(0, now.timeIntervalSince(since))
        runningSince = nil
    }

    mutating func resume(at now: Date) {
        guard runningSince == nil else { return }
        runningSince = now
    }

    /// Seconds left; nil without a timer.
    func remaining(at now: Date) -> TimeInterval? {
        limit.map { max(0, $0 - elapsed(at: now)) }
    }

    /// 1 at the start, 0 when the time is up; nil without a timer.
    func fractionRemaining(at now: Date) -> Double? {
        guard let limit, let r = remaining(at: now) else { return nil }
        return r / limit
    }

    func isOver(at now: Date) -> Bool {
        guard let limit else { return false }
        return elapsed(at: now) >= limit
    }

    /// Whole seconds left, rounded up (shown as a number next to the ring); nil without a timer.
    func secondsLeft(at now: Date) -> Int? {
        remaining(at: now).map { Int($0.rounded(.up)) }
    }

    /// The speed bonus if the player answered now (0 in relaxed modes).
    func bonus(at now: Date) -> Int {
        mode == .standard ? SpeedBonus.estimate(elapsed: elapsed(at: now), limit: baseLimit) : 0
    }

    /// What GameEngine.submit needs.
    func timing(at now: Date) -> AnswerTiming {
        AnswerTiming(elapsed: elapsed(at: now), limit: limit ?? baseLimit, relaxed: mode.isRelaxed)
    }
}

/// The speed bonus (contract: ceil(5 × time left ÷ time_limit_s)).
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

// MARK: - Results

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
    var badges: [BadgeInfo] = []
    var ratingChanges: [String: Double] = [:]

    var xpGained: Int { max(0, xpAfter - xpBefore) }
    var perfect: Bool { answered > 0 && correct == answered }
}
