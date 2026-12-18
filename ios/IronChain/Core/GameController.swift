import Foundation
import Observation

// Glue between the content API, the rules engine and the phone's storage (no UI). The same code
// runs live and in demo mode: the demo uses captured content, an in-memory store seeded with a
// sample player, and a clock that starts at the capture time.

/// The day's game for the screens.
@MainActor
@Observable
final class GameController {
    let source: DataSource
    let store: GameStore
    let cache: ContentCache
    let now: () -> Date

    private(set) var engine: GameEngine
    private(set) var content: GameContent?
    private(set) var boss: [Question] = []
    private(set) var day: DayView?
    private(set) var isLoading = false
    /// Why today's content could not be shown (offline before the first fetch of the day).
    private(set) var errorText: String?
    /// Today's content came from the phone (fetched earlier today).
    private(set) var contentFromCache = false
    /// The outcomes could not be refreshed (calls resolve next time).
    private(set) var outcomesError: String?
    /// Calls resolved since the player last looked at the results.
    private(set) var unseenResults: [CallRecord] = []
    /// Set when the player's file cannot be written (opened read-only).
    private(set) var saveError: String?
    /// The clock of the question on screen.
    private(set) var timer: QuizTimer?
    private(set) var timerQuestionID: String?

    init(source: DataSource, store: GameStore, cache: ContentCache, now: @escaping () -> Date = { Date() }) {
        self.source = source
        self.store = store
        self.cache = cache
        self.now = now
        engine = GameEngine(state: store.game)
        if case let .futureVersion(v) = store.note { saveError = GameStore.StoreError.readOnly(v).errorDescription }
    }

    /// Live: the player's file and content cache in Application Support. Demo: in memory.
    static func make(for source: DataSource) -> GameController {
        if let demo = source as? DemoDataSource {
            var f = StoreFile()
            if let p = demo.demoPlayer { f.game = p }
            return GameController(source: demo, store: .inMemory(f), cache: .inMemory(), now: demo.makeClock())
        }
        return GameController(source: source, store: .standard(), cache: .standard())
    }

    var today: String { GameDay.today(now()) }
    var settings: PlayerSettings { store.settings }
    var state: GameState { engine.state }

    // MARK: - Loading

    /// Today's content (the phone's copy if it has one, else the server's, kept for the day),
    /// the week's boss, then the outcomes for open calls.
    func load() async {
        isLoading = true
        defer { isLoading = false }
        errorText = nil
        let day = today
        var data = cache.content(day: day)
        contentFromCache = data != nil
        if data == nil {
            do {
                data = try await fetchContent(day: day)
            } catch {
                errorText = APIError.from(error).errorDescription
            }
        }
        guard let data else { return }
        let c: GameContent
        do {
            c = try API.decode(GameContent.self, from: data)
        } catch {
            errorText = APIError.from(error).errorDescription
            return
        }
        content = c
        boss = bossQuestions(for: c)
        await refreshOutcomes()
        prepare()
        cache.prune(today: c.day)
    }

    /// Fetches a day's content and keeps it. When the phone's day is ahead of the server's (422),
    /// the server's today is used.
    private func fetchContent(day: String) async throws -> Data {
        var d: Data
        do {
            d = try await source.gameContent(day: day, since: nil)
        } catch let e as APIError where e.status == 422 {
            d = try await source.gameContent(day: nil, since: nil)
        }
        let c = try API.decode(GameContent.self, from: d)
        cache.store(d, day: c.day)
        return cache.content(day: c.day) ?? d
    }

    /// The boss of the week: from the first content kept this week (the same all week).
    func bossQuestions(for c: GameContent) -> [Question] {
        if let first = cache.firstDay(ofWeek: c.week), first != c.day, let d = cache.content(day: first),
           let fc = try? API.decode(GameContent.self, from: d), !fc.boss.isEmpty {
            return fc.boss
        }
        return c.boss
    }

    /// The outcomes request depends only on today's date (a year back), never on the player's calls.
    static func outcomesFrom(today: String) -> String { GameDay.add(today, -360) }

    func refreshOutcomes() async {
        guard engine.state.calls.values.contains(where: \.isOpen) else { return }
        var data: Data?
        do {
            let d = try await source.gameOutcomes(from: Self.outcomesFrom(today: today))
            cache.storeOutcomes(d, at: now())
            data = d
            outcomesError = nil
        } catch {
            outcomesError = APIError.from(error).errorDescription
            data = cache.outcomes()?.0
        }
        guard let data, let o = try? API.decode(GameOutcomes.self, from: data) else { return }
        let week = content?.week ?? GameDay.weekStart(today)
        let r = engine.resolveCalls(o, today: today, week: week, now: now())
        if !r.resolved.isEmpty {
            unseenResults += r.resolved
            persist()
        }
    }

    private func prepare() {
        guard let c = content else { return }
        day = engine.prepare(c, boss: boss, now: now())
        persist()
    }

    private func refreshDay() {
        guard let c = content else { return }
        day = engine.dayView(c, boss: boss, now: now())
    }

    private func persist() {
        let s = engine.state
        do {
            try store.update(now: now()) { $0.game = s }
            saveError = nil
        } catch {
            saveError = error.localizedDescription
        }
    }

    // MARK: - Actions

    @discardableResult
    func finishBrief() -> GameProgress? {
        guard let c = content else { return nil }
        let p = engine.finishBrief(day: c.day, week: c.week, now: now())
        persist()
        refreshDay()
        return p
    }

    /// Starts the clock of a question; VoiceOver turns the standard timer off.
    func startTimer(for q: Question, voiceOver: Bool) {
        timer = QuizTimer(limit: q.timeLimitS, mode: settings.timerMode.effective(voiceOver: voiceOver), start: now())
        timerQuestionID = q.id
    }

    /// The app left the foreground, or a sheet covers the question.
    func pauseTimer() { timer?.pause(at: now()) }
    func resumeTimer() { timer?.resume(at: now()) }

    /// The round a question belongs to today.
    func roundOf(_ q: Question) -> (kind: RoundKind, ids: [String])? {
        guard let d = day else { return nil }
        if d.round.contains(where: { $0.id == q.id }) { return (d.roundKind, d.round.map(\.id)) }
        if let b = d.boss, b.questions.contains(where: { $0.id == q.id }) { return (.boss, b.questions.map(\.id)) }
        return nil
    }

    /// Grades an answer (nil = the time ran out) on the phone and returns the reveal.
    func submit(_ q: Question, choice: String?) throws -> AnswerOutcome {
        guard let c = content, let r = roundOf(q) else { throw GameError.notInRound }
        let timing: AnswerTiming
        if let t = timer, timerQuestionID == q.id {
            timing = t.timing(at: now())
        } else {
            timing = AnswerTiming(elapsed: 0, limit: q.timeLimitS, relaxed: true)
        }
        let out = try engine.submit(q, round: r.kind, roundIDs: r.ids, day: c.day, week: c.week, choice: choice,
                                    timing: timing, now: now())
        timer = nil
        timerQuestionID = nil
        persist()
        refreshDay()
        return out
    }

    func reveal(_ q: Question) -> AnswerReveal? { engine.reveal(q) }

    @discardableResult
    func placeCall(_ t: GameTarget, direction: String, stake: Int) throws -> GameProgress {
        guard let c = content else { throw GameError.unknownTarget }
        guard c.targets.contains(where: { $0.id == t.id }) else { throw GameError.unknownTarget }
        let r = try engine.placeCall(t, week: c.week, day: c.day, direction: direction, stake: stake, now: now())
        persist()
        refreshDay()
        return r.progress
    }

    @discardableResult
    func openedOpportunity(_ id: String) -> GameProgress {
        let p = engine.openedOpportunity(id, now: now())
        persist()
        return p
    }

    func markResultsSeen() { unseenResults = [] }

    // MARK: - Settings and notifications

    func updateSettings(_ change: (inout PlayerSettings) -> Void) {
        do {
            try store.update(now: now()) { change(&$0.settings) }
        } catch {
            saveError = error.localizedDescription
        }
    }

    /// The notification plan for now (the caller hands it to LocalNotifications and records it).
    func notificationPlan(lastOpened: Date?) -> [PlannedNotification] {
        let t = content?.day ?? today
        let streak = engine.streakStatus(today: t)
        let input = NotificationPlanner.Input(now: now(), settings: settings.notifications, playedToday: streak.playedToday,
                                              streak: streak, resolved: unseenResults,
                                              server: content?.notifications ?? [], log: store.file.notificationLog,
                                              lastOpened: lastOpened)
        return NotificationPlanner.plan(input)
    }

    func recordNotifications(_ plan: [PlannedNotification]) {
        let at = now()
        _ = try? store.update(now: at) { $0.notificationLog.record(plan, now: at) }
    }

    // MARK: - My data

    func exportBackup() throws -> Data { try Backup.export(store.file, now: now()) }

    /// The dry run of an import.
    func previewImport(_ data: Data) throws -> MergePlan {
        try Backup.plan(local: store.file, incoming: Backup.read(data), now: now())
    }

    func applyImport(_ plan: MergePlan) throws {
        let merged = plan.merged
        try store.update(now: now()) { f in
            f.game = merged.game
            f.journal = merged.journal
        }
        reloadFromStore()
    }

    func eraseAll() throws {
        try MyData.eraseAll(store: store, cache: cache)
        content = nil
        boss = []
        day = nil
        unseenResults = []
        reloadFromStore()
    }

    func reloadFromStore() {
        engine = GameEngine(state: store.game)
        if content != nil { prepare() }
    }
}

/// The trade journal for the screens: deals on the phone, compared with the downloaded market.
@MainActor
@Observable
final class JournalController {
    let feed: MarketFeed
    let store: GameStore
    let now: () -> Date
    private(set) var journal: TradeJournal
    private(set) var market: JournalMarket?
    private(set) var marketErrors: [String] = []
    private(set) var isLoadingMarket = false
    private(set) var saveError: String?

    init(feed: MarketFeed, store: GameStore, now: @escaping () -> Date = { Date() }) {
        self.feed = feed
        self.store = store
        self.now = now
        journal = TradeJournal(state: store.journal)
    }

    var deals: [Deal] { journal.deals }
    var summary: [MonthSummary] { journal.monthlySummary(market: market) }
    func comparisons(_ d: Deal) -> [DealComparison] { market?.compare(d) ?? [] }

    /// Downloads the fixed market series (every product from /api/meta).
    func loadMarket(products: [String]) async {
        isLoadingMarket = true
        defer { isLoadingMarket = false }
        let r = await JournalMarket.load(feed: feed, products: products, today: GameDay.today(now()))
        market = r.market
        marketErrors = r.errors
    }

    @discardableResult
    func add(_ draft: DealDraft) throws -> Deal {
        var j = journal
        let d = try j.add(draft, now: now())
        try save(j)
        return d
    }

    @discardableResult
    func update(_ id: String, with draft: DealDraft) throws -> Deal {
        var j = journal
        let d = try j.update(id, with: draft, now: now())
        try save(j)
        return d
    }

    func delete(_ id: String) throws {
        var j = journal
        j.delete(id, now: now())
        try save(j)
    }

    private func save(_ j: TradeJournal) throws {
        let s = j.state
        try store.update(now: now()) { $0.journal = s }
        journal = j
    }

    func reloadFromStore() { journal = TradeJournal(state: store.journal) }
}
