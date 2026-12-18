import XCTest
@testable import IronChain

/// Decodes the mobile endpoints (docs/api-contract.md, "Mobile") from real backend output:
/// Fixtures/backend was captured by ios/tools/capture-backend.py from the backend running on a copy
/// of the data (clock 2026-12-07T09:00:00Z = 1405/09/16 Tehran). `*_tolerant` and `*_no_audit`
/// are those captures with values the app does not know yet.
final class GameDecodingTests: XCTestCase {
    private func decode<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
        try API.decode(T.self, from: TestFiles.fixture(name))
    }

    func testContent() throws {
        let c = try decode(GameContent.self, "game_content")
        XCTAssertEqual(c.day, "1405/09/16")
        XCTAssertEqual(c.week, "1405/09/14")
        XCTAssertEqual(c.weekday, 2)
        XCTAssertEqual(GameDay.weekday(c.day), 2)
        XCTAssertEqual(GameDay.weekStart(c.day), c.week)
        XCTAssertEqual(c.asOf, ["ime": "1405/09/15", "fx": "1405/09/14", "codal": "1405/08"])
        XCTAssertNotNil(ISOTime.parse(c.generatedAt))

        // Brief: 5–7 cards, never a recap (the app makes its own).
        XCTAssertTrue((5...7).contains(c.cards.count))
        XCTAssertFalse(c.cards.contains { $0.kind == "recap" })
        XCTAssertEqual(Set(c.cards.map(\.kind)), ["mood", "mover", "opportunity", "fx", "fact"])
        let mover = try XCTUnwrap(c.cards.first { $0.kind == "mover" })
        XCTAssertEqual(mover.provenance?.queryString, "day=1405/09/15&kind=price&product=ore&source=ime")
        XCTAssertEqual(c.cards.first { $0.kind == "opportunity" }?.opportunityId, "cheap_vs_chain:rebar:1405/08")

        // Pool: every question playable, ids q…, difficulty 1–3, a concept skill.template[.subject].
        XCTAssertEqual(c.pool.count, 33)
        XCTAssertTrue(c.pool.allSatisfy { $0.isPlayable && $0.id.hasPrefix("q") && (1...3).contains($0.difficulty ?? 0) })
        XCTAssertTrue(c.pool.allSatisfy { q in (q.concept ?? "").hasPrefix((q.skill ?? "?") + ".") })
        XCTAssertTrue(c.pool.allSatisfy { [30, 45, 60].contains($0.timeLimitS ?? 0) && (3...4).contains($0.options.count) })
        XCTAssertEqual(Set(c.pool.compactMap(\.skill)), Set(Fmt.skillAreas))
        XCTAssertEqual(c.pool.first?.opportunityId, "cheap_vs_chain:crc:1405/08")
        XCTAssertTrue(c.pool.first?.chart?.hasData ?? false)

        // Placement: one per skill, difficulty 1, 2, 1, 2, 1. Boss: five difficulty-3, no chart.
        XCTAssertEqual(c.placement.compactMap(\.skill), Fmt.skillAreas)
        XCTAssertEqual(c.placement.compactMap(\.difficulty), [1, 2, 1, 2, 1])
        XCTAssertTrue(c.placement.allSatisfy { $0.id.hasPrefix("p") && $0.isPlayable })
        XCTAssertEqual(c.boss.count, 5)
        XCTAssertTrue(c.boss.allSatisfy { $0.id.hasPrefix("b") && $0.difficulty == 3 && $0.chart == nil && $0.isPlayable })

        // Targets.
        XCTAssertEqual(c.targets.map(\.target), ["billet_ime", "rebar_ime", "usd_free", "hrc_ime", "concentrate_ime"])
        XCTAssertEqual(c.targets.compactMap(\.unlockLevel), [1, 1, 1, 3, 3])
        let usd = try XCTUnwrap(c.targets.first { $0.target == "usd_free" })
        XCTAssertEqual(usd.horizon, "day")
        XCTAssertEqual(usd.flatBandPct, 0.3)
        XCTAssertEqual(usd.period, "1405/09/17")
        XCTAssertEqual(usd.basePeriod, "1405/09/16")
        XCTAssertEqual(usd.closesAt, "2026-12-07T20:29:59Z")
        let billet = c.targets[0]
        XCTAssertEqual(billet.period, "1405/09/21")
        XCTAssertEqual(billet.basePeriod, "1405/09/14")
        XCTAssertEqual(billet.closesAt, "2026-12-11T20:29:59Z")
        XCTAssertNil(billet.baseValue)
        XCTAssertEqual(billet.spark?.data.count, 12)
        XCTAssertFalse(billet.isClosed(now: ISOTime.parse("2026-12-07T09:00:00Z")!))
        XCTAssertTrue(billet.isClosed(now: ISOTime.parse("2026-12-11T20:30:00Z")!))
        XCTAssertTrue(c.notifications.isEmpty)
        XCTAssertTrue(c.staleSources.isEmpty)
    }

    /// Placement and boss are the same every day of a week.
    func testWeekStability() throws {
        let today = try decode(GameContent.self, "game_content")
        let sat = try decode(GameContent.self, "game_content_saturday")
        XCTAssertEqual(sat.weekday, 0)
        XCTAssertEqual(sat.day, sat.week)
        XCTAssertEqual(sat.week, today.week)
        XCTAssertEqual(sat.placement.map(\.id), today.placement.map(\.id))
        XCTAssertEqual(sat.boss.map(\.id), today.boss.map(\.id))
        XCTAssertNotEqual(Set(sat.pool.map(\.id)), Set(today.pool.map(\.id)))
    }

    /// Unknown kinds and skills, a numeric id, a broken question, an empty boss and extra
    /// sections must not break decoding.
    func testTolerantContent() throws {
        let c = try decode(GameContent.self, "game_content_tolerant")
        XCTAssertEqual(c.cards[1].kind, "heatmap")
        XCTAssertEqual(c.cards[1].tone, "sparkle")
        XCTAssertEqual(c.cards.last?.id, "77")
        XCTAssertEqual(c.cards.last?.kind, "poll")
        XCTAssertNil(c.cards.last?.lineFa)
        XCTAssertEqual(c.pool.count, 33, "the question whose options are not a list is skipped")
        XCTAssertFalse(c.pool.contains { $0.id == "q_bad" })
        XCTAssertEqual(c.pool[0].skill, "weather")
        XCTAssertEqual(c.pool[0].level, 3, "difficulty 4 is played as 3")
        XCTAssertEqual(c.targets.first?.horizon, "month")
        XCTAssertEqual(c.notifications.first?.id, "9")
        XCTAssertEqual(c.notifications.first?.kind, "streak_reminder")
        XCTAssertTrue(c.boss.isEmpty)
        // The planner ignores server kinds it does not know.
        let plan = NotificationPlanner.plan(.init(now: ISOTime.parse("2026-12-07T09:00:00Z")!, settings: NotificationSettings(),
                                                  playedToday: true, streak: nil, server: c.notifications, lastOpened: nil, days: 1))
        XCTAssertTrue(plan.isEmpty)
    }

    func testOutcomes() throws {
        let o = try decode(GameOutcomes.self, "game_outcomes")
        XCTAssertEqual(o.from, "1405/06/23")
        XCTAssertEqual(o.targets.map(\.target), ["billet_ime", "rebar_ime", "usd_free", "hrc_ime", "concentrate_ime"])
        let billet = try XCTUnwrap(o.series("billet_ime"))
        XCTAssertEqual(billet.horizon, "week")
        XCTAssertEqual(billet.value("1405/09/07")?.value, 1_021_446_006)
        XCTAssertEqual(billet.value("1405/09/07")?.n, 23)
        XCTAssertEqual(billet.value("1405/09/07")?.isFinal, true)
        XCTAssertNil(billet.value("1405/09/14"), "a period without data is absent")
        XCTAssertEqual(o.series("concentrate_ime")?.value("1405/09/14")?.isFinal, false)
        let usd = try XCTUnwrap(o.series("usd_free"))
        XCTAssertEqual(usd.value("1405/09/12")?.value, 2_940_500)
        XCTAssertNil(usd.value("1405/09/13"))
        XCTAssertNil(o.series("weather"))
    }

    func testOpportunities() throws {
        let o = try decode(OpportunitiesResponse.self, "opportunities")
        XCTAssertEqual(o.asOf, "1405/09")
        XCTAssertEqual(o.items.count, 23)
        XCTAssertEqual(o.items.map(\.score), o.items.map(\.score).sorted(by: >))
        XCTAssertEqual(Set(o.items.map(\.family)), ["cheap_vs_chain", "margin_swing", "company"])
        XCTAssertTrue(o.items.allSatisfy { !$0.provenance.isEmpty && !$0.metrics.isEmpty && ($0.spark?.hasLine ?? false) })
        let top = try XCTUnwrap(o.items.first)
        XCTAssertEqual(top.id, "cheap_vs_chain:rebar:1405/08")
        XCTAssertEqual(top.score, 96)
        XCTAssertEqual(top.subject?.type, "product")
        XCTAssertEqual(top.subject?.code, "rebar")
        let company = try XCTUnwrap(o.items.first { $0.family == "company" })
        XCTAssertEqual(company.subject?.code, "فخوز")
        XCTAssertEqual(company.subject?.product, "slab")
        XCTAssertEqual(company.subject?.market, "domestic")
        XCTAssertTrue(o.warnings.isEmpty)
    }

    func testQuality() throws {
        let q = try decode(QualityResponse.self, "quality")
        XCTAssertEqual(q.overall, "fail")
        XCTAssertEqual(q.sources.map(\.source), ["ime", "codal", "fx", "bazaar", "global", "national"])
        XCTAssertEqual(q.sources.map(\.status), ["warn", "warn", "fail", "empty", "empty", "empty"])
        XCTAssertNil(q.sources.first { $0.source == "bazaar" }?.lastRun)
        XCTAssertEqual(q.sources.first?.issues.map(\.code), ["stale", "stale", "gap"])
        XCTAssertEqual(q.completeness.count, 18)
        XCTAssertTrue(q.completeness.allSatisfy { $0.missing.count <= 24 })
        XCTAssertEqual(q.codalBackfill.first?.ticker, "فخوز")
        XCTAssertEqual(q.codalBackfill.first?.identity, "confirmed")
        XCTAssertNil(q.audit, "no audit has run on this data")

        let n = try decode(QualityResponse.self, "quality_no_audit")
        XCTAssertNil(n.audit)
        XCTAssertEqual(n.overall, "degraded")
        XCTAssertEqual(n.sources.first?.issues.last?.level, "critical")
        XCTAssertEqual(n.sources.first?.issues.last?.code, "new_code")
        XCTAssertNil(n.sources.first?.issues.last?.detail)
    }

    func testProvenance() throws {
        let price = try decode(Provenance.self, "provenance_price")
        XCTAssertEqual(price.kind, "price")
        XCTAssertEqual(price.value, 71_055_000)
        XCTAssertEqual(price.period?.day, "1405/09/08")
        XCTAssertEqual(price.evidence?.type, "ime_trades")
        XCTAssertEqual(price.evidence?.rows.count, 1)
        XCTAssertEqual(price.evidence?.rows.first?.text("goods_name"), "سنگ آهن دانه بندی")
        XCTAssertEqual(price.evidence?.rows.first?.number("value_rial"), 1_776_375_000_000)
        XCTAssertEqual(price.links.count, 1)

        let codal = try decode(Provenance.self, "provenance_codal")
        XCTAssertEqual(codal.evidence?.type, "codal_letter")
        XCTAssertEqual(codal.evidence?.tracingNo?.number, 1_643_680)
        XCTAssertEqual(codal.evidence?.isAmendment, false)
        XCTAssertEqual(codal.evidence?.rows.first?.text("raw_name"), "اسلب")
        XCTAssertEqual(codal.evidence?.rows.first?.number("rate"), codal.value)
        XCTAssertNil(codal.evidence?.rows.first?.text("check_note"))

        let fx = try decode(Provenance.self, "provenance_fx")
        XCTAssertEqual(fx.evidence?.type, "fx_days")
        XCTAssertEqual(fx.evidence?.rows.first?.number("value"), fx.value)

        // No manual price exists in the data yet: this one is hand-made to the contract.
        let manual = try decode(Provenance.self, "provenance_manual")
        XCTAssertEqual(manual.evidence?.type, "manual")

        let ratio = try decode(Provenance.self, "provenance_ratio")
        XCTAssertEqual(ratio.evidence?.type, "computed")
        XCTAssertEqual(ratio.unit, "ratio")
        XCTAssertEqual(ratio.components.compactMap(\.ref?.kind), ["price", "codal"])

        let margin = try decode(Provenance.self, "provenance_margin")
        XCTAssertEqual(margin.components.count, 3)
        XCTAssertEqual(margin.components.filter { $0.ref == nil }.count, 1)
        XCTAssertLessThan(margin.value ?? 0, 0)
    }

    func testProvRef() throws {
        let r = try API.decode(ProvRef.self, from: Data(#"{"kind": "ratio", "product": "rebar", "ref": "codal_domestic", "source": "ime", "ym": "1405/08", "b": null, "extra": 3}"#.utf8))
        // Unknown fields pass through to /api/provenance; nulls are dropped.
        XCTAssertEqual(r.queryString, "extra=3&kind=ratio&product=rebar&ref=codal_domestic&source=ime&ym=1405/08")
        XCTAssertNil(r["b"])
        XCTAssertEqual(ProvRef.price(product: "rebar", source: "ime", ym: "1405/08").queryString,
                       "kind=price&product=rebar&source=ime&ym=1405/08")
        XCTAssertThrowsError(try API.decode(ProvRef.self, from: Data(#"{"product": "rebar"}"#.utf8)))
        let o = try API.decode(Opportunity.self, from: Data(#"{"id": 5, "family": "x", "score": 50, "title_fa": "t", "provenance": [{"product": "a"}, {"kind": "fx", "fx": "free", "day": "1405/09/15"}]}"#.utf8))
        XCTAssertEqual(o.id, "5")
        XCTAssertEqual(o.provenance.map(\.kind), ["fx"])
        XCTAssertNil(o.spark)
    }

    /// Snake-case conversion leaves raw dictionary keys (evidence fields, data_as_of) alone.
    func testRawKeysAreKept() throws {
        let c = try API.decode(GameContent.self, from: Data(#"{"day": "1405/09/16", "week": "1405/09/14", "data_as_of": {"ime_day": "1405/09/15", "codal": null}}"#.utf8))
        XCTAssertEqual(c.asOf, ["ime_day": "1405/09/15"])
        XCTAssertTrue(c.pool.isEmpty)
        XCTAssertTrue(c.targets.isEmpty)
    }

    func testErrorDetails() throws {
        XCTAssertEqual(API.errorDetail(try TestFiles.fixture("error_404_provenance"), status: 404),
                       "برای شمش (بیلت/بلوم) از بورس کالا در 1405/09/15 قیمتی ثبت نشده است.")
        XCTAssertEqual(API.errorDetail(try TestFiles.fixture("error_422_game_day"), status: 422),
                       "روز 1405/09/19 هنوز نرسیده است؛ امروز 1405/09/16 است.")
        XCTAssertEqual(API.errorDetail(try TestFiles.fixture("error_422_validation"), status: 422), "limit باید بین ۱ و 100 باشد.")
        XCTAssertEqual(API.errorDetail(Data("<html>".utf8), status: 422), "ورودی نامعتبر است.")
        XCTAssertFalse(API.errorDetail(Data(), status: 503).isEmpty)
    }
}

/// The bundled demo (DemoData/game.json, captured from the real backend) serves every game endpoint.
final class DemoGameDataTests: XCTestCase {
    func testDemoServesTheCapturedWeek() async throws {
        let demo = TestFiles.demoSource()
        XCTAssertTrue(demo.hasGame)
        XCTAssertEqual(demo.demoNow, ISOTime.parse("2026-12-07T09:00:00Z"))
        let today = try API.decode(GameContent.self, from: await demo.gameContent(day: nil, since: nil))
        XCTAssertEqual(today.day, "1405/09/16")
        XCTAssertEqual(GameDay.today(try XCTUnwrap(demo.demoNow)), today.day)
        for i in 0..<7 {
            let d = GameDay.add(today.day, -i)
            let c = try API.decode(GameContent.self, from: await demo.gameContent(day: d, since: nil))
            XCTAssertEqual(c.day, d)
            XCTAssertEqual(c.week, GameDay.weekStart(d))
            XCTAssertFalse(c.pool.isEmpty)
        }
        do {
            _ = try await demo.gameContent(day: "1405/09/19", since: nil)
            XCTFail("a future day was served")
        } catch { XCTAssertEqual((error as? APIError)?.status, 422) }

        let o = try API.decode(GameOutcomes.self, from: await demo.gameOutcomes(from: nil))
        XCTAssertEqual(o.targets.count, 5)
        let since = try API.decode(GameOutcomes.self, from: await demo.gameOutcomes(from: "1405/09/01"))
        XCTAssertEqual(since.from, "1405/09/01")
        XCTAssertTrue(since.targets.allSatisfy { $0.values.allSatisfy { $0.period >= "1405/09/01" } })

        let opp = try await demo.opportunities(family: nil, limit: 100).value
        XCTAssertEqual(opp.items.count, 23)
        let companies = try await demo.opportunities(family: "company", limit: 100).value
        XCTAssertEqual(companies.items.count, 5)
        let three = try await demo.opportunities(family: nil, limit: 3).value
        XCTAssertEqual(three.items.count, 3)
        let quality = try await demo.quality().value
        XCTAssertEqual(quality.overall, "fail")

        // A stored sample, and a synthetic answer for a number game.json has no sample for.
        let stored = try await demo.provenance(.price(product: "rebar", source: "ime", ym: "1405/08")).value
        XCTAssertEqual(stored.evidence?.type, "ime_trades")
        let synthetic = try await demo.provenance(.price(product: "pipe", source: "codal", ym: "1405/08")).value
        XCTAssertTrue(synthetic.methodFa?.contains("داده نمونه") ?? false)
        var seen = Set<String>()
        for r in today.cards.compactMap(\.provenance) + opp.items.flatMap(\.provenance) where seen.insert(r.queryString).inserted {
            let p = try await demo.provenance(r).value
            XCTAssertFalse(p.titleFa.isEmpty, r.queryString)
        }
        do {
            _ = try await demo.provenance(ProvRef(["kind": "weather"])).value
            XCTFail("unknown kind accepted")
        } catch { XCTAssertEqual((error as? APIError)?.status, 404) }
    }

    func testDemoPlayer() throws {
        let p = try XCTUnwrap(TestFiles.demoSource().demoPlayer)
        XCTAssertEqual(p.level, 2)
        XCTAssertEqual(p.streak, 6)
        XCTAssertEqual(p.lastPlayedDay, "1405/09/15")
        XCTAssertTrue(p.placementDone)
        XCTAssertEqual(p.calls.count, 4)
        XCTAssertTrue(p.calls.values.allSatisfy(\.isOpen))
        XCTAssertEqual(p.missed.values.first?.dueDay, "1405/09/16")
    }

    /// Every captured question grades exactly one of its options as right.
    func testEveryQuestionHasOneRightOption() async throws {
        let demo = TestFiles.demoSource()
        var checked = 0
        for i in 0..<7 {
            let c = try API.decode(GameContent.self, from: await demo.gameContent(day: GameDay.add("1405/09/16", -i), since: nil))
            for q in (c.pool + c.placement + c.boss) where q.isPlayable {
                var right = 0
                for o in q.options {
                    var e = GameEngine()
                    let out = try e.submit(q, round: .daily, roundIDs: [q.id], day: c.day, week: c.week, choice: o.key,
                                           timing: AnswerTiming(elapsed: 1, limit: q.timeLimitS), now: Date())
                    if out.reveal.correct { right += 1 }
                    XCTAssertTrue(q.options.contains { $0.key == out.reveal.correctChoice }, q.id)
                }
                XCTAssertEqual(right, 1, q.id)
                checked += 1
            }
        }
        XCTAssertGreaterThan(checked, 200)
    }
}
