import Foundation

/// The two market series the trade journal reads (TradeJournal.swift). Kept apart so a test can
/// record exactly what the journal asks for: whole ranges of every product, never a deal's details.
protocol MarketFeed: AnyObject {
    func prices(products: [String], source: String, unit: String, grain: String, from: String?, to: String?) async throws -> Loaded<PriceSeriesResponse>
    func fx(grain: String, from: String?, to: String?) async throws -> Loaded<FxResponse>
}

/// Every read endpoint the app uses. LiveDataSource calls the backend; DemoDataSource serves
/// responses captured from the real backend (DemoData/demo.json and game.json).
/// Nothing the player does is ever sent: the game reads content only (no POST exists).
protocol DataSource: MarketFeed {
    var isDemo: Bool { get }
    func meta() async throws -> Loaded<Meta>
    func overview(source: String, ref: String, method: String, unit: String) async throws -> Loaded<Overview>
    func ratiosRef(source: String, ref: String, from: String?, to: String?) async throws -> Loaded<RatiosRefResponse>
    func ratioMatrix(ym: String, source: String) async throws -> Loaded<RatioMatrixResponse>
    func ratioPair(a: String, b: String, sourceA: String, sourceB: String, from: String?, to: String?) async throws -> Loaded<RatioPairResponse>
    func margins(method: String, unit: String, source: String, from: String?, to: String?) async throws -> Loaded<MarginsResponse>
    func balance(product: String) async throws -> Loaded<BalanceResponse>
    func codalBillet(from: String?, to: String?) async throws -> Loaded<CodalBilletResponse>
    func codalCompany(ticker: String) async throws -> Loaded<CodalCompanyResponse>
    func codalLetters(ticker: String?, status: String?) async throws -> Loaded<[CodalLetter]>
    // Admin (editor role), read-only in the app.
    func adminLinks() async throws -> Loaded<[AdminLink]>
    func adminTariffs() async throws -> Loaded<[Tariff]>
    func adminOfficialRatios() async throws -> Loaded<[OfficialRatioRow]>
    func adminUnmapped(source: String) async throws -> Loaded<[UnmappedName]>
    func adminRules(source: String?) async throws -> Loaded<[MappingRule]>
    func adminNationalStats(product: String?, year: Int?) async throws -> Loaded<[NationalStat]>
    func adminPrices(source: String, product: String?) async throws -> Loaded<[ManualPrice]>
    func adminCollectorRuns(limit: Int) async throws -> Loaded<[CollectorRun]>
    func adminUsers() async throws -> Loaded<[AdminUser]>
    // Game content, opportunities, data quality and provenance (docs/api-contract.md, "Mobile").
    /// The raw bytes of a day's game content (nil = today, Tehran); the app caches them as sent.
    func gameContent(day: String?, since: String?) async throws -> Data
    /// The raw bytes of the call outcomes (nil = the server's default range).
    func gameOutcomes(from: String?) async throws -> Data
    func opportunities(family: String?, limit: Int) async throws -> Loaded<OpportunitiesResponse>
    func quality() async throws -> Loaded<QualityResponse>
    func provenance(_ ref: ProvRef) async throws -> Loaded<Provenance>
}

/// Endpoints shared by the live source and the tests that check what leaves the phone.
extension Endpoint {
    static func prices(products: [String], source: String, unit: String, grain: String, from: String?, to: String?) -> Endpoint {
        Endpoint("/series/prices", ["products": products.joined(separator: ","), "source": source,
                                    "unit": unit, "grain": grain, "from": from, "to": to])
    }

    static func fx(grain: String, from: String?, to: String?) -> Endpoint {
        Endpoint("/fx", ["grain": grain, "from": from, "to": to])
    }

    static func gameContent(day: String?, since: String?) -> Endpoint {
        Endpoint("/game/content", ["day": day, "since": since])
    }

    static func gameOutcomes(from: String?) -> Endpoint {
        Endpoint("/game/outcomes", ["from": from])
    }
}

final class LiveDataSource: DataSource {
    let client: LiveClient
    var isDemo: Bool { false }
    init(client: LiveClient) { self.client = client }

    func meta() async throws -> Loaded<Meta> { try await client.get(Endpoint("/meta")) }

    func overview(source: String, ref: String, method: String, unit: String) async throws -> Loaded<Overview> {
        try await client.get(Endpoint("/overview", ["source": source, "ref": ref, "method": method, "unit": unit]))
    }

    func prices(products: [String], source: String, unit: String, grain: String, from: String?, to: String?) async throws -> Loaded<PriceSeriesResponse> {
        try await client.get(.prices(products: products, source: source, unit: unit, grain: grain, from: from, to: to))
    }

    func fx(grain: String, from: String?, to: String?) async throws -> Loaded<FxResponse> {
        try await client.get(.fx(grain: grain, from: from, to: to))
    }

    func ratiosRef(source: String, ref: String, from: String?, to: String?) async throws -> Loaded<RatiosRefResponse> {
        try await client.get(Endpoint("/ratios/ref", ["source": source, "ref": ref, "from": from, "to": to]))
    }

    func ratioMatrix(ym: String, source: String) async throws -> Loaded<RatioMatrixResponse> {
        try await client.get(Endpoint("/ratios/matrix", ["ym": ym, "source": source]))
    }

    func ratioPair(a: String, b: String, sourceA: String, sourceB: String, from: String?, to: String?) async throws -> Loaded<RatioPairResponse> {
        try await client.get(Endpoint("/ratios/pair", ["a": a, "b": b, "source_a": sourceA, "source_b": sourceB, "from": from, "to": to]))
    }

    func margins(method: String, unit: String, source: String, from: String?, to: String?) async throws -> Loaded<MarginsResponse> {
        try await client.get(Endpoint("/margins", ["method": method, "unit": unit, "source": source, "from": from, "to": to]))
    }

    func balance(product: String) async throws -> Loaded<BalanceResponse> {
        try await client.get(Endpoint("/balance", ["product": product]))
    }

    func codalBillet(from: String?, to: String?) async throws -> Loaded<CodalBilletResponse> {
        try await client.get(Endpoint("/codal/billet", ["from": from, "to": to]))
    }

    func codalCompany(ticker: String) async throws -> Loaded<CodalCompanyResponse> {
        try await client.get(Endpoint("/codal/company", ["ticker": ticker]))
    }

    func codalLetters(ticker: String?, status: String?) async throws -> Loaded<[CodalLetter]> {
        try await client.get(Endpoint("/codal/letters", ["ticker": ticker, "status": status]))
    }

    func adminLinks() async throws -> Loaded<[AdminLink]> { try await client.get(Endpoint("/admin/links")) }
    func adminTariffs() async throws -> Loaded<[Tariff]> { try await client.get(Endpoint("/admin/tariffs")) }
    func adminOfficialRatios() async throws -> Loaded<[OfficialRatioRow]> { try await client.get(Endpoint("/admin/official-ratios")) }
    func adminUnmapped(source: String) async throws -> Loaded<[UnmappedName]> {
        try await client.get(Endpoint("/admin/mapping/unmapped", ["source": source]))
    }
    func adminRules(source: String?) async throws -> Loaded<[MappingRule]> {
        try await client.get(Endpoint("/admin/mapping/rules", ["source": source]))
    }
    func adminNationalStats(product: String?, year: Int?) async throws -> Loaded<[NationalStat]> {
        try await client.get(Endpoint("/admin/national-stats", ["product": product, "year": year.map(String.init)]))
    }
    func adminPrices(source: String, product: String?) async throws -> Loaded<[ManualPrice]> {
        try await client.get(Endpoint("/admin/prices", ["source": source, "product": product]))
    }
    func adminCollectorRuns(limit: Int) async throws -> Loaded<[CollectorRun]> {
        try await client.get(Endpoint("/admin/collector-runs", ["limit": String(limit)]))
    }
    func adminUsers() async throws -> Loaded<[AdminUser]> { try await client.get(Endpoint("/admin/users")) }

    // MARK: game & mobile

    func gameContent(day: String?, since: String?) async throws -> Data {
        try await raw(.gameContent(day: day, since: since))
    }

    func gameOutcomes(from: String?) async throws -> Data {
        try await raw(.gameOutcomes(from: from))
    }

    private func raw(_ ep: Endpoint) async throws -> Data {
        try await client.send("GET", path: ep.path, query: ep.query.mapValues { Optional($0) })
    }

    func opportunities(family: String?, limit: Int) async throws -> Loaded<OpportunitiesResponse> {
        try await client.get(Endpoint("/opportunities", ["family": family, "limit": String(min(100, max(1, limit)))]))
    }

    func quality() async throws -> Loaded<QualityResponse> { try await client.get(Endpoint("/quality")) }

    func provenance(_ ref: ProvRef) async throws -> Loaded<Provenance> {
        try await client.get(Endpoint("/provenance", ref.fields.mapValues { Optional($0) }))
    }
}
