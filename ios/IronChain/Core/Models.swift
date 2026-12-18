import Foundation

// Response shapes of the FastAPI backend (backend/orechain/api), mirrored from
// frontend/src/api/types.ts. Months are Jalali "1405/08" strings, days "1405/08/30".
// Missing values are null -> Swift optionals. Keys are snake_case on the wire and are
// converted with JSONDecoder.KeyDecodingStrategy.convertFromSnakeCase (see API.decoder).

typealias Num = Double?

enum Role: String, Codable, Sendable { case viewer, editor }

struct Me: Codable, Hashable, Sendable {
    var username: String
    var role: Role
}

struct OkResponse: Decodable, Sendable { var ok: Bool }

struct APIErrorBody: Decodable, Sendable { var detail: String }

// MARK: - Meta

struct Product: Decodable, Hashable, Identifiable, Sendable {
    var code: String
    var nameFa: String
    var stage: String
    var sortOrder: Int
    var id: String { code }
}

struct LinkInput: Decodable, Hashable, Sendable {
    var product: String
    var tonsPerTon: Double
}

struct ChainLink: Decodable, Hashable, Identifiable, Sendable {
    var code: String
    var nameFa: String
    var output: String
    var inputs: [LinkInput]
    var gasM3: Double
    var elecKwh: Double
    var id: String { code }
}

struct Company: Decodable, Hashable, Identifiable, Sendable {
    var ticker: String
    var nameFa: String
    var profile: String
    var id: String { ticker }
}

struct SourceInfo: Decodable, Hashable, Identifiable, Sendable {
    var code: String
    var nameFa: String
    var id: String { code }
}

struct Freshness: Decodable, Hashable, Identifiable, Sendable {
    var source: String
    var nameFa: String
    var lastDate: String?
    var status: String // ok | stale | empty
    var id: String { source }
}

struct MonthBounds: Decodable, Hashable, Sendable {
    var min: String
    var max: String
}

struct Meta: Decodable, Sendable {
    var products: [Product]
    var links: [ChainLink]
    var companies: [Company]
    var sources: [SourceInfo]
    var freshness: [Freshness]
    var months: MonthBounds

    func productName(_ code: String) -> String {
        products.first { $0.code == code }?.nameFa ?? code
    }
}

// MARK: - Overview

struct OfficialRatio: Decodable, Hashable, Sendable {
    var minPct: Num
    var maxPct: Num
    var refProduct: String
}

struct OverviewNode: Decodable, Hashable, Identifiable, Sendable {
    var product: String
    var nameFa: String
    var stage: String
    var price: Num
    var priceYm: String?
    var changePct: Num
    var ratioToRef: Num
    var official: OfficialRatio?
    var lastWeekPrice: Num
    var lastWeekDate: String?
    var volume: Num
    var id: String { product }

    /// True when the ratio to the reference billet is outside the official band (percent).
    var outsideOfficial: Bool {
        guard let r = ratioToRef, let o = official, o.refProduct == "billet" else { return false }
        let p = r * 100
        if let mx = o.maxPct, p > mx { return true }
        if let mn = o.minPct, p < mn { return true }
        return false
    }
}

struct OverviewLink: Decodable, Hashable, Identifiable, Sendable {
    var code: String
    var nameFa: String
    var output: String
    var inputs: [LinkInput]
    var spread: Num
    var energyCost: Num
    var margin: Num
    var marginPct: Num
    var ym: String?
    var id: String { code }
}

struct OverviewRef: Decodable, Hashable, Sendable {
    var code: String
    var nameFa: String
    var value: Num
    var ym: String?
}

struct OverviewFx: Decodable, Hashable, Sendable {
    var free: Num
    var nima: Num
    var date: String?
}

struct Overview: Decodable, Sendable {
    var ym: String?
    var unit: String
    var ref: OverviewRef
    var fx: OverviewFx
    var nodes: [OverviewNode]
    var links: [OverviewLink]
}

// MARK: - Series

struct Series: Decodable, Hashable, Identifiable, Sendable {
    var key: String
    var nameFa: String
    var data: [Double?]
    var volume: [Double?]?
    var id: String { key }
}

struct PriceSeriesResponse: Decodable, Sendable {
    var x: [String]
    var unit: String
    var grain: String
    var series: [Series]
}

struct FxResponse: Decodable, Sendable {
    var x: [String]
    var series: [Series] // keys: free, nima, gap_pct
}

// MARK: - Ratios

struct RatioBand: Decodable, Hashable, Sendable {
    var product: String
    var refProduct: String
    var minPct: Num
    var maxPct: Num
    var from: String
    var to: String?
    var note: String?
}

struct NamedCode: Decodable, Hashable, Identifiable, Sendable {
    var code: String
    var nameFa: String
    var id: String { code }
}

struct RatiosRefResponse: Decodable, Sendable {
    var x: [String]
    var ref: NamedCode
    var series: [Series]
    var bands: [RatioBand]
}

struct RatioMatrixResponse: Decodable, Sendable {
    var ym: String
    var products: [NamedCode]
    var matrix: [[Double?]]
}

struct RatioPairResponse: Decodable, Sendable {
    var x: [String]
    var series: [Series]
}

// MARK: - Margins

struct MarginLinkSeries: Decodable, Hashable, Identifiable, Sendable {
    var code: String
    var nameFa: String
    var output: String
    var spread: [Double?]
    var energy: [Double?]
    var margin: [Double?]
    var marginPct: [Double?]
    var id: String { code }
}

struct CalibrationRow: Decodable, Hashable, Identifiable, Sendable {
    var ticker: String
    var nameFa: String
    var ym: String
    var k: Num
    var flag: Bool
    var id: String { ticker + ym }
}

struct MarginsResponse: Decodable, Sendable {
    var x: [String]
    var unit: String
    var method: String
    var links: [MarginLinkSeries]
    var calibration: [CalibrationRow]
    var caveats: [String]
}

// MARK: - Balance

typealias YearMap = [String: [Double?]] // "1404" -> 12 values (Farvardin..Esfand)

struct CodalBalance: Decodable, Sendable {
    var production: YearMap
    var sales: YearMap
    var sharePct: YearMap
    var companies: [String]
}

struct BalanceResponse: Decodable, Sendable {
    var product: String
    var nameFa: String
    var years: [Int]
    var measures: [String]
    var monthly: [String: YearMap]
    var cumulative: [String: YearMap]
    var codal: CodalBalance
    var hasNational: Bool
}

// MARK: - Codal

struct CodalBilletRow: Decodable, Hashable, Identifiable, Sendable {
    var ym: String
    var domesticRate: Num
    var domesticQty: Num
    var exportRate: Num
    var exportQty: Num
    var blendRate: Num
    var usdFree: Num
    var domesticRateUsd: Num
    var exportRateUsd: Num
    var blendRateUsd: Num
    var prodQty: Num
    var tracingNo: Int?
    var url: String?
    var isAmendment: Bool
    var id: String { ym + "-" + String(tracingNo ?? 0) }
}

struct CodalBilletResponse: Decodable, Sendable {
    var x: [String]
    var rows: [CodalBilletRow]
}

struct CodalCompanyProduct: Decodable, Hashable, Identifiable, Sendable {
    var rawName: String
    var product: String?
    var market: String
    var rate: [Double?]
    var salesQty: [Double?]
    var prodQty: [Double?]
    var amount: [Double?]
    var id: String { rawName + "|" + market }
}

struct CodalCompanyEnergy: Decodable, Hashable, Identifiable, Sendable {
    var carrier: String
    var qty: [Double?]
    var rate: [Double?]
    var amount: [Double?]
    var id: String { carrier }
}

struct CodalCompanyInput: Decodable, Hashable, Identifiable, Sendable {
    var rawName: String
    var product: String?
    var qty: [Double?]
    var rate: [Double?]
    var amount: [Double?]
    var id: String { rawName }
}

struct CodalCompanyResponse: Decodable, Sendable {
    var ticker: String
    var nameFa: String
    var x: [String]
    var products: [CodalCompanyProduct]
    var energy: [CodalCompanyEnergy]
    var inputs: [CodalCompanyInput]
}

struct CodalLetter: Decodable, Hashable, Identifiable, Sendable {
    var tracingNo: Int
    var ticker: String
    var title: String
    var periodEnd: String
    var publishDt: String
    var isAmendment: Bool
    var parseStatus: String
    var url: String?
    var id: Int { tracingNo }
}

// MARK: - Admin (read-only in the app)

struct AdminLink: Decodable, Hashable, Identifiable, Sendable {
    var id: Int
    var code: String
    var nameFa: String
    var output: String
    var inputs: [LinkInput]
    var gasM3: Double
    var elecKwh: Double
    var note: String?
}

struct Tariff: Decodable, Hashable, Identifiable, Sendable {
    var id: Int
    var carrier: String
    var ym: String
    var rialPerUnit: Double
    var note: String?
}

struct OfficialRatioRow: Decodable, Hashable, Identifiable, Sendable {
    var id: Int
    var product: String
    var refProduct: String
    var minPct: Num
    var maxPct: Num
    var from: String
    var to: String?
    var note: String?
}

struct UnmappedName: Decodable, Hashable, Identifiable, Sendable {
    var source: String
    var rawName: String
    var category: String?
    var company: String?
    var count: Int
    var lastSeen: String?
    var id: String { source + "|" + rawName + "|" + (company ?? "") + "|" + (category ?? "") }
}

struct MappingRule: Decodable, Hashable, Identifiable, Sendable {
    var id: Int
    var source: String
    var category: String?
    var pattern: String?
    var company: String?
    var product: String
    var market: String?
    var isBenchmark: Bool
    var priority: Int
    var note: String?
}

struct NationalStat: Decodable, Hashable, Identifiable, Sendable {
    var id: Int
    var product: String
    var year: Int
    var month: Int
    var measure: String
    var cumulativeValue: Num
    var status: String
    var sourceNote: String?
}

struct ManualPrice: Decodable, Hashable, Identifiable, Sendable {
    var id: Int
    var product: String
    var source: String
    var date: String
    var price: Double
    var currency: String
    var basis: String
    var location: String?
    var note: String?
}

struct CollectorRun: Decodable, Hashable, Sendable {
    var id: Int?
    var collector: String
    var window: String
    var status: String
    var rows: Int?
    var error: String?
    var startedAt: String?
    var finishedAt: String?
}

struct AdminUser: Decodable, Hashable, Identifiable, Sendable {
    var id: Int
    var username: String
    var role: Role
    var active: Bool
}
