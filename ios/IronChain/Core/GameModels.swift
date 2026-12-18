import Foundation

// Response shapes of the mobile endpoints (docs/api-contract.md, "Mobile: data quality,
// provenance, opportunities, game"). Decoded with API.decoder (convertFromSnakeCase). Every enum
// in the contract is closed but arrives as a plain String here: the views map known values to
// Persian labels / symbols and show anything else as text, so a new value never breaks decoding.

// MARK: - Provenance

/// Points at the evidence behind one number; its fields are the query parameters of /api/provenance.
/// Kept as a generic field map so a field added later on the server is passed through unchanged.
struct ProvRef: Decodable, Hashable, Sendable, Identifiable {
    private(set) var fields: [String: String]

    init(_ fields: [String: String?]) {
        var f: [String: String] = [:]
        for (k, v) in fields { if let v, !v.isEmpty { f[k] = v } }
        self.fields = f
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        let raw = try c.decode([String: JSONValue].self)
        var f: [String: String] = [:]
        for (k, v) in raw {
            if v.isNull { continue }
            if let s = v.string, !s.isEmpty { f[k] = s }
        }
        guard f["kind"] != nil else {
            throw DecodingError.dataCorruptedError(in: c, debugDescription: "provenance reference without kind")
        }
        fields = f
    }

    var kind: String { fields["kind"] ?? "" }
    subscript(_ key: String) -> String? { fields[key] }

    /// Canonical query string (keys sorted): the cache key and the demo `_provenance` key.
    var queryString: String {
        fields.keys.sorted().map { $0 + "=" + (fields[$0] ?? "") }.joined(separator: "&")
    }

    var id: String { queryString }

    static func price(product: String, source: String, ym: String? = nil, day: String? = nil) -> ProvRef {
        ProvRef(["kind": "price", "product": product, "source": source, "ym": day == nil ? ym : nil, "day": day])
    }

    static func fx(_ rate: String, ym: String? = nil, day: String? = nil) -> ProvRef {
        ProvRef(["kind": "fx", "fx": rate, "ym": day == nil ? ym : nil, "day": day])
    }

    static func codal(ticker: String, ym: String, product: String? = nil) -> ProvRef {
        ProvRef(["kind": "codal", "ticker": ticker, "ym": ym, "product": product])
    }

    static func ratio(product: String, ref: String? = nil, b: String? = nil, source: String, ym: String) -> ProvRef {
        ProvRef(["kind": "ratio", "product": product, "ref": ref, "b": b, "source": source, "ym": ym])
    }

    static func margin(link: String, method: String, source: String, ym: String) -> ProvRef {
        ProvRef(["kind": "margin", "link": link, "method": method, "source": source, "ym": ym])
    }
}

struct ProvSource: Decodable, Hashable, Sendable {
    var code: String?
    var nameFa: String?
    var url: String?
}

struct ProvPeriod: Decodable, Hashable, Sendable {
    var ym: String?
    var from: String?
    var to: String?
    var day: String?
}

struct ProvComponent: Decodable, Hashable, Sendable, Identifiable {
    var labelFa: String
    var value: Double?
    var unit: String?
    var ref: ProvRef?
    var id: String { labelFa + "|" + (ref?.id ?? "") }
}

struct ProvLink: Decodable, Hashable, Sendable, Identifiable {
    var labelFa: String
    var url: String
    var id: String { url }
}

/// One evidence row; its shape depends on `evidence.type`, so fields are read by their raw keys.
struct EvidenceRow: Decodable, Hashable, Sendable {
    var fields: [String: JSONValue]

    init(fields: [String: JSONValue]) { self.fields = fields }

    init(from decoder: Decoder) throws {
        fields = try decoder.singleValueContainer().decode([String: JSONValue].self)
    }

    subscript(_ key: String) -> JSONValue? { fields[key] }
    func text(_ key: String) -> String? { fields[key].flatMap { $0.isNull ? nil : $0.string } }
    func number(_ key: String) -> Double? { fields[key]?.number }
}

struct Evidence: Decodable, Hashable, Sendable {
    var type: String
    var count: Int?
    var shown: Int?
    var qtyTotal: Double?
    // codal_letter
    var tracingNo: JSONValue?
    var title: String?
    var publishDt: String?
    var url: String?
    var isAmendment: Bool?
    @OrEmpty var rows: [EvidenceRow] = []
}

struct Provenance: Decodable, Sendable {
    var kind: String?
    var titleFa: String
    var value: Double?
    var unit: String?
    var methodFa: String?
    var source: ProvSource?
    var period: ProvPeriod?
    var updatedAt: String?
    var evidence: Evidence?
    @OrEmpty var components: [ProvComponent] = []
    @OrEmpty var links: [ProvLink] = []
}

// MARK: - Data quality

struct QualityRun: Decodable, Hashable, Sendable {
    var at: String?
    var status: String?
    var rows: Int?
}

struct QualityIssue: Decodable, Hashable, Sendable {
    var level: String
    var code: String
    var messageFa: String
    var detail: [String: JSONValue]?
}

struct QualitySource: Decodable, Hashable, Sendable, Identifiable {
    var source: String
    var nameFa: String
    var status: String
    var lastDate: String?
    var lastRun: QualityRun?
    var summaryFa: String?
    @OrEmpty var issues: [QualityIssue] = []
    var id: String { source }
}

struct Completeness: Decodable, Hashable, Sendable, Identifiable {
    var source: String
    var key: String
    var nameFa: String
    var first: String?
    var last: String?
    var expected: Int?
    var present: Int?
    var pct: Double?
    @OrEmpty var missing: [String] = []
    var id: String { source + "|" + key }
}

struct CodalBackfill: Decodable, Hashable, Sendable, Identifiable {
    var ticker: String
    var nameFa: String
    var first: String?
    var expected: Int?
    var resolved: Int?
    var queued: Int?
    var failed: Int?
    var needsReview: Int?
    var identity: String?
    var codalName: String?
    var id: String { ticker }
}

struct AuditCheck: Decodable, Hashable, Sendable, Identifiable {
    var source: String?
    var check: String
    var status: String
    var messageFa: String?
    var counts: [String: JSONValue]?
    @OrEmpty var samples: [JSONValue] = []
    var id: String { (source ?? "") + "|" + check }
}

struct AuditRun: Decodable, Hashable, Sendable {
    var runAt: String?
    var refetch: Int?
    @OrEmpty var checks: [AuditCheck] = []
}

struct QualityResponse: Decodable, Sendable {
    var generatedAt: String?
    var overall: String
    @OrEmpty var sources: [QualitySource] = []
    @OrEmpty var completeness: [Completeness] = []
    @OrEmpty var codalBackfill: [CodalBackfill] = []
    var audit: AuditRun?
}

// MARK: - Opportunities

struct Spark: Decodable, Hashable, Sendable {
    @OrEmpty var x: [String] = []
    @OrEmpty var data: [Double?] = []
    var unit: String?

    var hasLine: Bool { data.compactMap { $0 }.count > 1 }
}

struct OppSubject: Decodable, Hashable, Sendable {
    var type: String
    @LooseString var code: String = ""
    var nameFa: String?
}

struct Metric: Decodable, Hashable, Sendable, Identifiable {
    var key: String
    var labelFa: String
    var value: Double?
    var unit: String?
    var id: String { key }
}

struct Opportunity: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var id: String = ""
    var family: String
    var familyFa: String?
    var direction: String?
    var score: Double
    var ym: String?
    var titleFa: String
    var summaryFa: String?
    var whyFa: String?
    var subject: OppSubject?
    @OrEmpty var metrics: [Metric] = []
    var spark: Spark?
    @OrEmpty var provenance: [ProvRef] = []
}

struct OppWarning: Decodable, Hashable, Sendable {
    var source: String?
    var messageFa: String
}

struct OpportunitiesResponse: Decodable, Sendable {
    var asOf: String?
    var generatedAt: String?
    @OrEmpty var items: [Opportunity] = []
    @OrEmpty var warnings: [OppWarning] = []
}

// MARK: - Game objects

struct SkillRating: Decodable, Hashable, Sendable, Identifiable {
    var area: String
    var nameFa: String?
    var rating: Double
    var answered: Int?
    var correct: Int?
    var id: String { area }
}

struct GameProfile: Decodable, Hashable, Sendable {
    var username: String?
    var xp: Int
    var level: Int
    var levelTitleFa: String?
    var levelFloorXp: Int?
    /// nil at the top level.
    var nextLevelXp: Int?
    var streak: Int
    var bestStreak: Int?
    var freezes: Int?
    var playedToday: Bool?
    var placementDone: Bool?
    @OrEmpty var skills: [SkillRating] = []
    var badgesCount: Int?
    var leaguePointsWeek: Int?
}

struct Mission: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var id: String = ""
    var titleFa: String
    var progress: Int
    var target: Int
    var xp: Int?
    var done: Bool
}

struct MissionsBonus: Decodable, Hashable, Sendable {
    var xp: Int
    var claimed: Bool
}

struct GameCard: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var id: String = ""
    var kind: String
    var titleFa: String
    var lineFa: String?
    var value: Double?
    var unit: String?
    var changePct: Double?
    var tone: String?
    var spark: Spark?
    var extra: [String: JSONValue]?
    var provenance: ProvRef?
    var opportunityId: String?
}

struct QuizOption: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var key: String = ""
    var labelFa: String
    var id: String { key }
}

struct ChartLine: Decodable, Hashable, Sendable, Identifiable {
    var key: String
    var nameFa: String?
    @OrEmpty var data: [Double?] = []
    var id: String { key }
}

struct QuizChart: Decodable, Hashable, Sendable {
    @OrEmpty var x: [String] = []
    @OrEmpty var series: [ChartLine] = []
    var unit: String?

    var hasData: Bool { !x.isEmpty && series.contains { $0.data.contains { $0 != nil } } }
}

struct Question: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var id: String = ""
    var round: String?
    var skill: String?
    var difficulty: Int?
    var template: String?
    var promptFa: String
    @OrEmpty var options: [QuizOption] = []
    var timeLimitS: Double?
    var chart: QuizChart?
}

struct AnswerState: Decodable, Hashable, Sendable {
    var correct: Bool
    var choice: String?
    var correctChoice: String?
}

struct QuizBlock: Decodable, Hashable, Sendable {
    var round: String?
    @OrEmpty var questions: [Question] = []
    /// Question id → answer, keyed by the raw id.
    var answered: [String: AnswerState]?

    func state(of id: String) -> AnswerState? { answered?[id] }
}

struct BossBlock: Decodable, Hashable, Sendable {
    var day: String?
    var done: Bool
    var hp: Int?
    @OrEmpty var questions: [Question] = []
}

struct BriefBlock: Decodable, Hashable, Sendable {
    var done: Bool
    var xp: Int?
    @OrEmpty var cards: [GameCard] = []
}

struct Prediction: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var id: String = ""
    var target: String
    var nameFa: String?
    var horizon: String?
    var period: String?
    var direction: String
    var stake: Int
    var baseValue: Double?
    var basePeriod: String?
    var status: String
    var resultValue: Double?
    var changePct: Double?
    var actualDirection: String?
    var points: Int?
    var madeAt: String?
    var resolvedAt: String?
}

struct PredictionTarget: Decodable, Hashable, Sendable, Identifiable {
    var target: String
    var nameFa: String
    var horizon: String?
    var period: String?
    var closesAt: String?
    var unit: String?
    var baseValue: Double?
    var basePeriod: String?
    var spark: Spark?
    var mine: Prediction?
    var locked: Bool?
    var unlockLevel: Int?
    var id: String { target }

    var isLocked: Bool { locked ?? false }

    func isClosed(now: Date) -> Bool {
        guard let c = ISOTime.parse(closesAt) else { return false }
        return now >= c
    }
}

struct PredictionsBlock: Decodable, Hashable, Sendable {
    var chipsLeft: Int
    var chipsTotal: Int?
    @OrEmpty var targets: [PredictionTarget] = []
    @OrEmpty var recent: [Prediction] = []
}

struct LeaderRow: Decodable, Hashable, Sendable, Identifiable {
    var rank: Int?
    var username: String
    var points: Int?
    var xp: Int?
    var level: Int?
    var streak: Int?
    var me: Bool?
    var id: String { username }
    var isMe: Bool { me ?? false }
}

struct LeagueSnippet: Decodable, Hashable, Sendable {
    var period: String?
    var rank: Int?
    var of: Int?
    var points: Int?
    @OrEmpty var top: [LeaderRow] = []
}

struct GameNotification: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var id: String = ""
    var kind: String
    var titleFa: String
    var bodyFa: String?
    var at: String?
}

struct Badge: Decodable, Hashable, Sendable, Identifiable {
    var code: String
    var nameFa: String
    var descFa: String?
    var icon: String?
    var earnedAt: String?
    var id: String { code }
    var isEarned: Bool { earnedAt != nil }
}

struct LevelUp: Decodable, Hashable, Sendable {
    var level: Int
    var titleFa: String?
}

// MARK: - Game endpoints

/// GET /api/game/today
struct GameToday: Decodable, Sendable {
    var day: String
    var week: String?
    var now: String?
    var profile: GameProfile
    @OrEmpty var missions: [Mission] = []
    var missionsBonus: MissionsBonus?
    var brief: BriefBlock?
    var quiz: QuizBlock?
    var boss: BossBlock?
    var predictions: PredictionsBlock?
    var league: LeagueSnippet?
    @OrEmpty var notifications: [GameNotification] = []
    @OrEmpty var staleSources: [String] = []
}

/// POST /api/game/brief
struct BriefResult: Decodable, Sendable {
    var xp: Int
    var profile: GameProfile
    @OrEmpty var missions: [Mission] = []
    var levelUp: LevelUp?
    @OrEmpty var badges: [Badge] = []
}

struct SkillChange: Decodable, Hashable, Sendable {
    var area: String
    var ratingBefore: Double?
    var ratingAfter: Double?

    var delta: Double? {
        guard let a = ratingAfter, let b = ratingBefore else { return nil }
        return a - b
    }
}

/// POST /api/game/answer
struct AnswerResult: Decodable, Sendable {
    @LooseString var questionId: String = ""
    var correct: Bool
    var correctChoice: String?
    var explanationFa: String?
    var chart: QuizChart?
    @OrEmpty var provenance: [ProvRef] = []
    var xp: Int
    var speedBonus: Int?
    var skill: SkillChange?
    var profile: GameProfile
    @OrEmpty var missions: [Mission] = []
    var levelUp: LevelUp?
    @OrEmpty var badges: [Badge] = []
}

/// POST /api/game/predict
struct PredictResult: Decodable, Sendable {
    var prediction: Prediction
    var chipsLeft: Int
    var profile: GameProfile
    @OrEmpty var missions: [Mission] = []
}

struct SkillPoint: Decodable, Hashable, Sendable {
    var day: String
    var area: String
    var rating: Double
}

struct ForecastStats: Decodable, Hashable, Sendable {
    var made: Int
    var won: Int
    var lost: Int
    var void: Int?
    var hitRate: Double?
    var baselineHitRate: Double?
    var beatsBaseline: Bool?
    var bestRun: Int?
}

struct GameRecords: Decodable, Hashable, Sendable {
    var bestStreak: Int?
    var perfectRounds: Int?
    var bossesBeaten: Int?
}

struct XPDay: Decodable, Hashable, Sendable {
    var day: String
    var xp: Int
}

/// GET /api/game/profile
struct GameProfileResponse: Decodable, Sendable {
    var profile: GameProfile
    @OrEmpty var badges: [Badge] = []
    @OrEmpty var skillHistory: [SkillPoint] = []
    var forecast: ForecastStats?
    var records: GameRecords?
    @OrEmpty var history: [XPDay] = []
}

/// GET /api/game/leaderboard
struct LeaderboardResponse: Decodable, Sendable {
    var period: String?
    var week: String?
    @OrEmpty var rows: [LeaderRow] = []
}
