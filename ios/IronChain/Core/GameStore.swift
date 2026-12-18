import Foundation

// The player's data on the phone: the game, the trade journal and the player's settings, in one
// versioned JSON file in Application Support (not SwiftData: one small file is easy to back up,
// export and migrate). It is written atomically with complete file protection, so it is encrypted
// whenever the phone is locked. Nothing in it is ever sent to the server.
//
// Privacy note: an iPhone backup (iCloud Backup, or a Finder / iTunes backup) includes the app's
// Application Support folder, so this file travels with the phone's own backups and comes back
// when the phone is restored. «داده‌های من» in the app can also export it (Backup.swift).

/// The player's own preferences (timer, notifications). Kept with the game, never on the server.
struct PlayerSettings: Codable, Equatable, Sendable {
    var timerMode: TimerMode = .standard
    var notifications = NotificationSettings()

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        timerMode = (try? c.decodeIfPresent(TimerMode.self, forKey: .timerMode)) ?? .standard
        notifications = (try? c.decodeIfPresent(NotificationSettings.self, forKey: .notifications)) ?? NotificationSettings()
    }
}

/// The file's contents. `version` is the file format; a newer app migrates older files on load.
struct StoreFile: Codable, Equatable, Sendable {
    /// 1: game + journal + settings. 0 (never written by a release) was a bare GameState.
    static let currentVersion = 1

    var version = StoreFile.currentVersion
    var game = GameState()
    var journal = JournalState()
    var settings = PlayerSettings()
    /// Which notifications were scheduled (this phone only; not part of a backup).
    var notificationLog = NotificationLog()
    var savedAt: String?

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        version = try c.decodeIfPresent(Int.self, forKey: .version) ?? 0
        game = try c.decodeIfPresent(GameState.self, forKey: .game) ?? GameState()
        journal = try c.decodeIfPresent(JournalState.self, forKey: .journal) ?? JournalState()
        settings = (try? c.decodeIfPresent(PlayerSettings.self, forKey: .settings)) ?? PlayerSettings()
        notificationLog = (try? c.decodeIfPresent(NotificationLog.self, forKey: .notificationLog)) ?? NotificationLog()
        savedAt = try c.decodeIfPresent(String.self, forKey: .savedAt)
    }

    /// Reads any version of the file: a version-0 file (a bare GameState at the root) is wrapped.
    static func decode(_ data: Data) throws -> (file: StoreFile, sourceVersion: Int) {
        let obj = try JSONSerialization.jsonObject(with: data)
        guard let dict = obj as? [String: Any] else { throw GameStore.StoreError.notAnObject }
        let version = (dict["version"] as? Int) ?? 0
        if version == 0 && dict["game"] == nil {
            var f = StoreFile()
            f.game = try JSONDecoder().decode(GameState.self, from: data)
            return (f, 0)
        }
        var f = try JSONDecoder().decode(StoreFile.self, from: data)
        let source = f.version
        if f.version < currentVersion { f.version = currentVersion }
        return (f, source)
    }

    func encoded() throws -> Data {
        let e = JSONEncoder()
        e.outputFormatting = [.sortedKeys]
        return try e.encode(self)
    }
}

/// Loads and saves the player's file. Thread-safe; in-memory for demo mode and tests.
final class GameStore: @unchecked Sendable {
    enum StoreError: LocalizedError, Equatable {
        case notAnObject, readOnly(Int)

        var errorDescription: String? {
            switch self {
            case .notAnObject: return "پرونده داده‌های بازی خوانا نبود."
            case let .readOnly(v):
                return "این داده‌ها را نسخه تازه‌تری از برنامه (قالب " + Fmt.faDigits(v) + ") نوشته است؛ برای نگه داشتن آن‌ها، چیزی رویشان نوشته نمی‌شود. برنامه را به‌روز کنید."
            }
        }
    }

    /// What happened when the file was opened.
    enum LoadNote: Equatable, Sendable {
        case fresh
        case loaded
        case migrated(from: Int)
        /// Written by a newer app: kept untouched and opened read-only.
        case futureVersion(Int)
        /// Unreadable: moved aside (to `movedTo`) and a new file started.
        case corrupt(movedTo: String?)
    }

    let url: URL?
    private let lock = NSLock()
    private var current: StoreFile
    private(set) var note: LoadNote
    private let fileManager = FileManager.default

    /// The standard location: Application Support/IronChain/player.json.
    static var standardURL: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return base.appendingPathComponent("IronChain", isDirectory: true).appendingPathComponent("player.json")
    }

    static func standard() -> GameStore { GameStore(url: standardURL) }

    /// An in-memory store (demo mode and tests): nothing touches the disk.
    static func inMemory(_ file: StoreFile = StoreFile()) -> GameStore {
        let s = GameStore(url: nil)
        s.current = file
        return s
    }

    init(url: URL?) {
        self.url = url
        current = StoreFile()
        note = .fresh
        guard let url, let data = try? Data(contentsOf: url) else { return }
        do {
            let (file, source) = try StoreFile.decode(data)
            current = file
            if source > StoreFile.currentVersion {
                note = .futureVersion(source)
            } else if source < StoreFile.currentVersion {
                note = .migrated(from: source)
                try? write(file)
            } else {
                note = .loaded
            }
        } catch {
            note = .corrupt(movedTo: moveAside(url))
            current = StoreFile()
        }
    }

    var isReadOnly: Bool {
        if case .futureVersion = note { return true }
        return false
    }

    var file: StoreFile { lock.lock(); defer { lock.unlock() }; return current }
    var game: GameState { file.game }
    var journal: JournalState { file.journal }
    var settings: PlayerSettings { file.settings }

    /// Changes the file and saves it. In a read-only store the change is refused.
    @discardableResult
    func update(now: Date = Date(), _ change: (inout StoreFile) -> Void) throws -> StoreFile {
        lock.lock(); defer { lock.unlock() }
        if case let .futureVersion(v) = note { throw StoreError.readOnly(v) }
        var f = current
        change(&f)
        f.version = StoreFile.currentVersion
        f.savedAt = ISOTime.string(now)
        try write(f)
        current = f
        return f
    }

    /// Deletes everything: the file and the in-memory copy. Also allowed in a read-only store
    /// (the player asked for it explicitly, behind a confirmation).
    func eraseAll() throws {
        lock.lock(); defer { lock.unlock() }
        if let url, fileManager.fileExists(atPath: url.path) { try fileManager.removeItem(at: url) }
        current = StoreFile()
        note = .fresh
    }

    // MARK: disk

    private func write(_ f: StoreFile) throws {
        guard let url else { return }
        try fileManager.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try ProtectedFile.write(try f.encoded(), to: url)
    }

    private func moveAside(_ url: URL) -> String? {
        let stamp = ISOTime.string(Date()).replacingOccurrences(of: ":", with: "-")
        let dest = url.deletingLastPathComponent().appendingPathComponent("player.unreadable-" + stamp + ".json")
        do {
            try fileManager.moveItem(at: url, to: dest)
            return dest.lastPathComponent
        } catch {
            return nil
        }
    }
}

/// Atomic writes with complete data protection (the file is encrypted while the phone is locked).
enum ProtectedFile {
    static func write(_ data: Data, to url: URL) throws {
        #if os(iOS) || os(macOS) || os(watchOS) || os(tvOS) || os(visionOS)
        try data.write(to: url, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: url, options: [.atomic])
        #endif
    }
}

/// The day's game content as the server sent it, one file per day, plus the last outcomes.
/// The first content fetched for a day is kept for the whole day, so question ids stay stable.
final class ContentCache: @unchecked Sendable {
    let dir: URL?
    private let lock = NSLock()
    private var memory: [String: Data] = [:]
    private var memoryOutcomes: (Data, Date)?
    private let fileManager = FileManager.default

    static let keepDays = 45

    static var standardDir: URL {
        GameStore.standardURL.deletingLastPathComponent().appendingPathComponent("content", isDirectory: true)
    }

    static func standard() -> ContentCache { ContentCache(dir: standardDir) }
    static func inMemory() -> ContentCache { ContentCache(dir: nil) }

    init(dir: URL?) { self.dir = dir }

    private static func fileName(_ day: String) -> String { day.replacingOccurrences(of: "/", with: "-") + ".json" }

    private func file(_ day: String) -> URL? { dir?.appendingPathComponent(Self.fileName(day)) }

    func content(day: String) -> Data? {
        lock.lock(); defer { lock.unlock() }
        if let d = memory[day] { return d }
        guard let f = file(day), let d = try? Data(contentsOf: f) else { return nil }
        memory[day] = d
        return d
    }

    /// Stores a day's content unless one is already kept (`replace` only for tests and repairs).
    func store(_ data: Data, day: String, replace: Bool = false) {
        lock.lock(); defer { lock.unlock() }
        if !replace, memory[day] != nil { return }
        if !replace, let f = file(day), fileManager.fileExists(atPath: f.path) { return }
        memory[day] = data
        guard let dir, let f = file(day) else { return }
        try? fileManager.createDirectory(at: dir, withIntermediateDirectories: true)
        try? ProtectedFile.write(data, to: f)
    }

    /// Days with stored content, oldest first.
    func days() -> [String] {
        lock.lock(); defer { lock.unlock() }
        var set = Set(memory.keys)
        if let dir, let names = try? fileManager.contentsOfDirectory(atPath: dir.path) {
            for n in names where n.hasSuffix(".json") && n != "outcomes.json" {
                set.insert(String(n.dropLast(5)).replacingOccurrences(of: "-", with: "/"))
            }
        }
        return set.filter { GameDay.date($0) != nil }.sorted()
    }

    /// The first stored day of a game week (its boss is the week's boss).
    func firstDay(ofWeek week: String) -> String? {
        days().first { GameDay.weekStart($0) == week }
    }

    func storeOutcomes(_ data: Data, at: Date) {
        lock.lock(); defer { lock.unlock() }
        memoryOutcomes = (data, at)
        guard let dir else { return }
        try? fileManager.createDirectory(at: dir, withIntermediateDirectories: true)
        try? ProtectedFile.write(data, to: dir.appendingPathComponent("outcomes.json"))
    }

    func outcomes() -> (Data, Date)? {
        lock.lock(); defer { lock.unlock() }
        if let m = memoryOutcomes { return m }
        guard let f = dir?.appendingPathComponent("outcomes.json"), let d = try? Data(contentsOf: f) else { return nil }
        let at = (try? f.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
        return (d, at)
    }

    /// Drops content older than `keepDays` before `today`.
    func prune(today: String) {
        for d in days() where (GameDay.distance(d, today) ?? 0) > Self.keepDays {
            lock.lock()
            memory[d] = nil
            if let f = file(d) { try? fileManager.removeItem(at: f) }
            lock.unlock()
        }
    }

    func removeAll() {
        lock.lock(); defer { lock.unlock() }
        memory = [:]
        memoryOutcomes = nil
        if let dir { try? fileManager.removeItem(at: dir) }
    }
}
