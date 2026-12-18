import Foundation

// Response shapes of the mobile endpoints (docs/api-contract.md, "Mobile: data quality,
// provenance, opportunities, game"). Decoded with API.decoder (convertFromSnakeCase). Every enum
// in the contract is closed but arrives as a plain String here: the views map known values to
// Persian labels / symbols and show anything else as text, so a new value never breaks decoding.
// The game endpoints only deliver content; the player's progress lives on the phone (GameEngine).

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
    /// Company items: the product and market (`domestic` / `export`) of the sales line.
    var product: String?
    var market: String?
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

// MARK: - Game content (GET /api/game/content)

/// A brief card. The server never sends `recap`; the app makes its own (GameEngine.recapCard).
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

/// A question. Its answer travels with it (the app grades offline) but is sealed: see
/// AnswerSeal.swift — only GameEngine.submit opens it, after recording the player's answer.
/// Content is cached on the phone as the raw server bytes (ContentCache), so these types only decode.
struct Question: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var id: String = ""
    var skill: String?
    var difficulty: Int?
    var template: String?
    var concept: String?
    var promptFa: String
    @OrEmpty var options: [QuizOption] = []
    var timeLimitS: Double?
    var chart: QuizChart?
    var opportunityId: String?
    var answer: SealedAnswer?

    /// Playable: at least two options and an answer key.
    var isPlayable: Bool { options.count >= 2 && answer != nil && !promptFa.isEmpty }
    var level: Int { min(3, max(1, difficulty ?? 1)) }
}

/// A prediction target of the day.
struct GameTarget: Decodable, Hashable, Sendable, Identifiable {
    var target: String
    var nameFa: String
    var horizon: String?
    var unit: String?
    var unlockLevel: Int?
    var flatBandPct: Double?
    var period: String
    var basePeriod: String
    var closesAt: String?
    var baseValue: Double?
    var spark: Spark?
    var id: String { target + ":" + period }

    func isClosed(now: Date) -> Bool {
        guard let c = ISOTime.parse(closesAt) else { return false }
        return now >= c
    }
}

/// Data-driven notifications only: `top_opportunity` and `data_warning`.
struct ContentNotification: Decodable, Hashable, Sendable, Identifiable {
    @LooseString var id: String = ""
    var kind: String
    var titleFa: String
    var bodyFa: String?
    var at: String?
    var opportunityId: String?
    var source: String?
}

struct BriefContent: Decodable, Hashable, Sendable {
    @OrEmpty var cards: [GameCard] = []
}

struct GameContent: Decodable, Sendable {
    var day: String
    var week: String
    var weekday: Int?
    var generatedAt: String?
    /// Last date per source ("ime" → "1405/09/26"); a null date is dropped by `asOf`.
    var dataAsOf: [String: JSONValue]?
    var brief: BriefContent?
    @OrEmpty var pool: [Question] = []
    @OrEmpty var placement: [Question] = []
    @OrEmpty var boss: [Question] = []
    @OrEmpty var targets: [GameTarget] = []
    @OrEmpty var notifications: [ContentNotification] = []
    @OrEmpty var staleSources: [String] = []

    var cards: [GameCard] { brief?.cards ?? [] }
    var asOf: [String: String] { (dataAsOf ?? [:]).compactMapValues { $0.isNull ? nil : $0.string } }
}

// MARK: - Outcomes (GET /api/game/outcomes)

struct OutcomeValue: Decodable, Hashable, Sendable {
    var period: String
    var value: Double?
    var n: Int?
    var final: Bool?
    var isFinal: Bool { final ?? false }
}

struct OutcomeSeries: Decodable, Hashable, Sendable {
    var target: String
    var horizon: String?
    var unit: String?
    @OrEmpty var values: [OutcomeValue] = []

    func value(_ period: String) -> OutcomeValue? { values.first { $0.period == period } }
}

struct GameOutcomes: Decodable, Sendable {
    var from: String?
    @OrEmpty var targets: [OutcomeSeries] = []

    func series(_ target: String) -> OutcomeSeries? { targets.first { $0.target == target } }
}
