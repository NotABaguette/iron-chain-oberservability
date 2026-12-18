import XCTest
@testable import IronChain

/// Decodes the mobile endpoints (docs/api-contract.md, "Mobile: data quality, provenance,
/// opportunities, game") from hand-made fixtures in Fixtures/backend (written by
/// ios/tools/make-game-demo.py to the contract), including values the app does not know yet.
final class GameDecodingTests: XCTestCase {
    private func decode<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
        try API.decode(T.self, from: TestFiles.fixture(name))
    }

    func testToday() throws {
        let t = try decode(GameToday.self, "game_today")
        XCTAssertEqual(t.day, "1405/09/15")
        XCTAssertEqual(t.week, "1405/09/14")
        XCTAssertEqual(t.profile.level, 2)
        XCTAssertEqual(t.profile.levelTitleFa, "کارآموز")
        XCTAssertEqual(t.profile.skills.count, 5)
        XCTAssertEqual(t.profile.placementDone, true)
        XCTAssertEqual(t.missions.map(\.id), ["brief", "quiz3", "call"])
        XCTAssertEqual(t.missionsBonus?.xp, 30)
        let brief = try XCTUnwrap(t.brief)
        XCTAssertFalse(brief.done)
        XCTAssertEqual(Set(brief.cards.map(\.kind)), ["recap", "mood", "mover", "opportunity", "fx", "fact", "warning"])
        let mood = try XCTUnwrap(brief.cards.first { $0.kind == "mood" })
        XCTAssertEqual(mood.extra?["up"]?.number, 9)
        let mover = try XCTUnwrap(brief.cards.first { $0.kind == "mover" })
        XCTAssertEqual(mover.unit, "rial_per_ton")
        XCTAssertTrue(mover.spark?.hasLine ?? false)
        XCTAssertEqual(mover.provenance?.kind, "price")
        XCTAssertEqual(mover.provenance?.queryString, "day=1405/09/15&kind=price&product=billet&source=ime")
        XCTAssertEqual(brief.cards.first { $0.kind == "opportunity" }?.opportunityId, "cheap_vs_chain:rebar:1405/08")
        let quiz = try XCTUnwrap(t.quiz)
        XCTAssertEqual(quiz.round, "daily")
        XCTAssertEqual(quiz.questions.count, 3)
        XCTAssertTrue(quiz.questions.allSatisfy { $0.options.count == 4 && $0.timeLimitS != nil })
        XCTAssertTrue(quiz.questions[1].chart?.hasData ?? false)
        let boss = try XCTUnwrap(t.boss)
        XCTAssertEqual(boss.hp, 5)
        XCTAssertEqual(boss.questions.count, 5)
        XCTAssertTrue(boss.questions.allSatisfy { $0.chart == nil && $0.difficulty == 3 })
        let p = try XCTUnwrap(t.predictions)
        XCTAssertEqual(p.chipsLeft, 4)
        XCTAssertEqual(p.chipsTotal, 6)
        XCTAssertEqual(p.targets.map(\.target), ["billet_ime", "rebar_ime", "usd_free", "hrc_ime", "concentrate_ime"])
        XCTAssertEqual(p.targets.filter(\.isLocked).map(\.unlockLevel), [3, 3])
        XCTAssertEqual(p.targets[1].mine?.stake, 2)
        XCTAssertNotNil(ISOTime.parse(p.targets[0].closesAt))
        XCTAssertEqual(p.recent.map(\.status), ["won", "lost", "void"])
        XCTAssertNil(p.recent[2].baseValue)
        XCTAssertEqual(t.league?.rank, 2)
        XCTAssertEqual(t.league?.top.first?.username, "sara_m")
        XCTAssertEqual(t.notifications.map(\.kind), ["prediction_resolved", "top_opportunity"])
        XCTAssertEqual(t.staleSources, ["bazaar", "global"])
    }

    /// Unknown enum values, numeric ids, nulls, a missing boss and extra fields must not break decoding.
    func testTodayTolerant() throws {
        let t = try decode(GameToday.self, "game_today_placement")
        XCTAssertEqual(t.quiz?.round, "placement")
        XCTAssertEqual(t.quiz?.questions.count, 5)
        XCTAssertEqual(t.quiz?.state(of: "p-1")?.correct, true)
        XCTAssertEqual(t.profile.placementDone, false)
        XCTAssertNil(t.boss)
        let cards = try XCTUnwrap(t.brief?.cards)
        XCTAssertEqual(cards[1].kind, "heatmap")
        XCTAssertEqual(cards[1].tone, "sparkle")
        XCTAssertEqual(cards.last?.id, "77")
        XCTAssertNil(cards.last?.lineFa)
        XCTAssertEqual(t.predictions?.targets.first?.horizon, "month")
        XCTAssertEqual(t.notifications.last?.id, "9")
        XCTAssertNil(t.league?.rank)
        XCTAssertTrue(LoopPlanner.isPlacement(t))
    }

    /// Snake-case conversion must leave raw dictionary keys (question ids, evidence fields) alone.
    func testRawKeysAreKept() throws {
        let json = Data(#"{"round": "daily", "questions": [], "answered": {"q_rebar_1": {"correct": false, "choice": "a", "correct_choice": "b"}}}"#.utf8)
        let q = try API.decode(QuizBlock.self, from: json)
        XCTAssertEqual(q.state(of: "q_rebar_1")?.correctChoice, "b")
        let p = try decode(Provenance.self, "provenance_price")
        XCTAssertNotNil(p.evidence?.rows.first?.text("goods_name"))
        XCTAssertNotNil(p.evidence?.rows.first?.number("value_rial"))
    }

    func testActions() throws {
        let b = try decode(BriefResult.self, "game_brief")
        XCTAssertEqual(b.xp, 20)
        XCTAssertEqual(b.profile.streak, 7)
        XCTAssertEqual(b.badges.first?.code, "streak_7")
        XCTAssertTrue(b.badges.first?.isEarned ?? false)
        XCTAssertNil(b.levelUp)

        let a = try decode(AnswerResult.self, "game_answer")
        XCTAssertTrue(a.correct)
        XCTAssertEqual(a.correctChoice, "c")
        XCTAssertEqual(a.xp, 35)
        XCTAssertEqual(a.speedBonus, 5)
        XCTAssertEqual(a.skill?.delta, 20)
        XCTAssertEqual(a.levelUp?.level, 3)
        XCTAssertEqual(a.levelUp?.titleFa, "معامله‌گر")
        XCTAssertTrue(a.chart?.hasData ?? false)
        XCTAssertEqual(a.provenance.map(\.kind), ["margin", "margin"])

        let w = try decode(AnswerResult.self, "game_answer_wrong")
        XCTAssertFalse(w.correct)
        XCTAssertEqual(w.xp, 0)
        XCTAssertNil(w.chart)
        XCTAssertEqual(w.skill?.delta, -11)

        let p = try decode(PredictResult.self, "game_predict")
        XCTAssertEqual(p.prediction.status, "open")
        XCTAssertEqual(p.prediction.direction, "up")
        XCTAssertEqual(p.chipsLeft, 2)
    }

    func testProfileAndLeague() throws {
        let p = try decode(GameProfileResponse.self, "game_profile")
        XCTAssertEqual(p.badges.count, 12)
        XCTAssertEqual(p.badges.filter(\.isEarned).count, 6)
        XCTAssertEqual(Set(p.skillHistory.map(\.area)), Set(Fmt.skillAreas))
        XCTAssertEqual(p.forecast?.beatsBaseline, true)
        XCTAssertEqual(p.forecast?.hitRate ?? 0, 0.636, accuracy: 1e-9)
        XCTAssertEqual(p.records?.bestStreak, 9)
        XCTAssertFalse(p.history.isEmpty)

        let w = try decode(LeaderboardResponse.self, "game_leaderboard")
        XCTAssertEqual(w.period, "week")
        XCTAssertEqual(w.rows.first { $0.isMe }?.rank, 2)
        let all = try decode(LeaderboardResponse.self, "game_leaderboard_all")
        XCTAssertNil(all.week)
        XCTAssertEqual(all.rows.map(\.rank), Array(1...all.rows.count).map { Optional($0) })
    }

    func testOpportunities() throws {
        let o = try decode(OpportunitiesResponse.self, "opportunities")
        XCTAssertEqual(o.asOf, "1405/09")
        XCTAssertEqual(o.items.map(\.score), o.items.map(\.score).sorted(by: >))
        XCTAssertEqual(Set(o.items.map(\.family)), ["cheap_vs_chain", "margin_swing", "company"])
        XCTAssertTrue(o.items.allSatisfy { !$0.provenance.isEmpty && !$0.metrics.isEmpty && ($0.spark?.hasLine ?? false) })
        let top = try XCTUnwrap(o.items.first)
        XCTAssertEqual(top.id, "cheap_vs_chain:rebar:1405/08")
        XCTAssertEqual(top.subject?.type, "product")
        XCTAssertEqual(top.subject?.code, "rebar")
        XCTAssertEqual(top.metrics.first?.unit, "ratio")
        XCTAssertEqual(o.items.first { $0.family == "company" }?.subject?.code, "فخوز")
        XCTAssertEqual(o.warnings.map(\.source), ["bazaar", "global"])
    }

    func testQuality() throws {
        let q = try decode(QualityResponse.self, "quality")
        XCTAssertEqual(q.overall, "warn")
        XCTAssertEqual(q.sources.map(\.source), ["ime", "codal", "fx", "bazaar", "global", "national"])
        XCTAssertEqual(q.sources.first { $0.source == "national" }?.status, "empty")
        XCTAssertNil(q.sources.first { $0.source == "bazaar" }?.lastRun)
        XCTAssertFalse(q.completeness.isEmpty)
        XCTAssertTrue(q.completeness.allSatisfy { $0.missing.count <= 24 })
        XCTAssertEqual(q.codalBackfill.first?.ticker, "فخوز")
        XCTAssertEqual(Set(q.codalBackfill.compactMap(\.identity)), ["confirmed", "mismatch", "unknown"])
        let audit = try XCTUnwrap(q.audit)
        XCTAssertEqual(audit.refetch, 5)
        XCTAssertTrue(audit.checks.contains { $0.status == "skipped" })
        XCTAssertEqual(audit.checks.first?.counts?["diff_rows"]?.number, 0)

        let n = try decode(QualityResponse.self, "quality_no_audit")
        XCTAssertNil(n.audit)
        XCTAssertEqual(n.overall, "degraded")
        XCTAssertEqual(n.sources.first?.issues.last?.level, "critical")
        XCTAssertNil(n.sources.first?.issues.last?.detail)
    }

    func testProvenance() throws {
        let price = try decode(Provenance.self, "provenance_price")
        XCTAssertEqual(price.evidence?.type, "ime_trades")
        XCTAssertEqual(price.evidence?.count, 47)
        XCTAssertEqual(price.evidence?.rows.count, price.evidence?.shown)
        XCTAssertEqual(price.period?.ym, "1405/08")
        XCTAssertFalse(price.links.isEmpty)

        let codal = try decode(Provenance.self, "provenance_codal")
        XCTAssertEqual(codal.evidence?.type, "codal_letter")
        XCTAssertEqual(codal.evidence?.tracingNo?.number, 1_643_680)
        XCTAssertEqual(codal.evidence?.isAmendment, true)
        XCTAssertEqual(codal.evidence?.rows.first?.text("raw_name"), "بلوم، بیلت")
        XCTAssertNotNil(codal.evidence?.rows.first?.number("sales_qty"))

        let fx = try decode(Provenance.self, "provenance_fx")
        XCTAssertEqual(fx.evidence?.type, "fx_days")
        XCTAssertEqual(fx.evidence?.rows.first?.number("value"), fx.value)

        let manual = try decode(Provenance.self, "provenance_manual")
        XCTAssertEqual(manual.evidence?.type, "manual")
        XCTAssertNil(manual.evidence?.rows.last?.text("note"))

        let ratio = try decode(Provenance.self, "provenance_ratio")
        XCTAssertEqual(ratio.evidence?.type, "computed")
        XCTAssertEqual(ratio.components.compactMap(\.ref?.kind), ["price", "codal"])

        let margin = try decode(Provenance.self, "provenance_margin")
        XCTAssertEqual(margin.components.count, 5)
        XCTAssertEqual(margin.components.filter { $0.ref == nil }.count, 2)
    }

    func testProvRef() throws {
        let r = try API.decode(ProvRef.self, from: Data(#"{"kind": "ratio", "product": "rebar", "ref": "codal_domestic", "source": "ime", "ym": "1405/08", "b": null, "extra": 3}"#.utf8))
        // Unknown fields pass through to /api/provenance; nulls are dropped.
        XCTAssertEqual(r.queryString, "extra=3&kind=ratio&product=rebar&ref=codal_domestic&source=ime&ym=1405/08")
        XCTAssertNil(r["b"])
        XCTAssertEqual(ProvRef.price(product: "rebar", source: "ime", ym: "1405/08").queryString,
                       "kind=price&product=rebar&source=ime&ym=1405/08")
        XCTAssertEqual(ProvRef.price(product: "billet", source: "ime", ym: "1405/09", day: "1405/09/15")["ym"], nil)
        XCTAssertThrowsError(try API.decode(ProvRef.self, from: Data(#"{"product": "rebar"}"#.utf8)))
        // A list with one bad reference keeps the good ones.
        let o = try API.decode(Opportunity.self, from: Data(#"{"id": 5, "family": "x", "score": 50, "title_fa": "t", "provenance": [{"product": "a"}, {"kind": "fx", "fx": "free", "day": "1405/09/15"}]}"#.utf8))
        XCTAssertEqual(o.id, "5")
        XCTAssertEqual(o.provenance.map(\.kind), ["fx"])
        XCTAssertNil(o.spark)
    }

    func testErrorDetails() throws {
        XCTAssertEqual(API.errorDetail(try TestFiles.fixture("error_409"), status: 409), "به این سؤال قبلاً پاسخ داده‌ای.")
        XCTAssertEqual(API.errorDetail(try TestFiles.fixture("error_404_provenance"), status: 404), "برای این عدد مقداری ثبت نشده است.")
        XCTAssertTrue(API.errorDetail(try TestFiles.fixture("error_422_validation"), status: 422).contains("Field required"))
        XCTAssertEqual(API.errorDetail(Data("<html>".utf8), status: 422), "ورودی نامعتبر است.")
        XCTAssertFalse(API.errorDetail(Data(), status: 503).isEmpty)
    }
}

/// The bundled demo game (DemoData/game.json) decodes and plays by the contract's rules.
final class DemoGameTests: XCTestCase {
    func testGameFileDecodes() throws {
        let demo = TestFiles.demoSource()
        let game = try XCTUnwrap(demo.game, "game.json missing or not decodable")
        let t = game.todaySnapshot()
        XCTAssertEqual(t.day, "1405/09/15")
        // Every question has an answer key whose choice is one of its options.
        for q in (t.quiz?.questions ?? []) + (t.boss?.questions ?? []) {
            let c = try XCTUnwrap(game.correctChoice(for: q.id), q.id)
            XCTAssertTrue(q.options.contains { $0.key == c }, q.id)
        }
        game.forcePlacement()
        for q in game.todaySnapshot().quiz?.questions ?? [] {
            let c = try XCTUnwrap(game.correctChoice(for: q.id), q.id)
            XCTAssertTrue(q.options.contains { $0.key == c }, q.id)
        }
        // Every provenance reference in the game has a stored sample or a synthetic answer.
        var refs: [ProvRef] = t.brief?.cards.compactMap(\.provenance) ?? []
        let opp = try game.opportunities(family: nil, limit: 100)
        refs += opp.items.flatMap(\.provenance)
        for r in refs {
            XCTAssertNoThrow(try demo.syntheticProvenance(r), r.queryString)
        }
        XCTAssertNotNil(game.provenance(.price(product: "rebar", source: "ime", ym: "1405/08")))
        XCTAssertNotNil(game.provenance(.codal(ticker: "فخوز", ym: "1405/08", product: "billet")))
        XCTAssertFalse(try game.quality().sources.isEmpty)
    }

    func testPlayTheDay() async throws {
        let demo = TestFiles.demoSource()
        let now = TestFiles.demoNow
        let t0 = try await demo.gameToday(since: nil).value
        XCTAssertEqual(LoopPlanner.steps(for: t0, now: now), [.brief, .quiz, .calls, .results])
        XCTAssertFalse(LoopPlanner.inProgress(t0, now: now))
        XCTAssertEqual(t0.profile.xp, 248)
        // Calls close at the end of Friday 1405/09/20, Tehran.
        XCTAssertEqual(t0.predictions?.targets.first?.closesAt, "2026-12-11T20:29:59Z")
        XCTAssertEqual(t0.predictions?.targets.first { $0.target == "usd_free" }?.closesAt, "2026-12-06T20:29:59Z")

        // Brief: +20 XP, streak 6 → 7 earns a freeze and the badge.
        let b = try await demo.gameBrief(day: t0.day)
        XCTAssertEqual(b.xp, 20)
        XCTAssertEqual(b.profile.streak, 7)
        XCTAssertEqual(b.profile.freezes, 2)
        XCTAssertEqual(b.badges.map(\.code), ["streak_7"])
        let again = try await demo.gameBrief(day: t0.day)
        XCTAssertEqual(again.xp, 0)

        // A locked target is refused before level 3.
        do {
            _ = try await demo.gamePredict(target: "hrc_ime", direction: "up", stake: 1)
            XCTFail("locked target accepted")
        } catch { XCTAssertEqual((error as? APIError)?.status, 422) }

        let game = try XCTUnwrap(demo.game)
        let qs = t0.quiz?.questions ?? []
        XCTAssertEqual(qs.count, 3)
        // Q1 right and fast, Q2 wrong, Q3 right after the time limit.
        let a1 = try await demo.gameAnswer(questionID: qs[0].id, choice: try XCTUnwrap(game.correctChoice(for: qs[0].id)), ms: 2_000)
        XCTAssertTrue(a1.correct)
        XCTAssertEqual(a1.speedBonus, 5)
        XCTAssertEqual(a1.xp, 15)
        XCTAssertGreaterThan(a1.skill?.delta ?? 0, 0)
        do {
            _ = try await demo.gameAnswer(questionID: qs[0].id, choice: "a", ms: 1_000)
            XCTFail("second answer accepted")
        } catch { XCTAssertEqual((error as? APIError)?.status, 409) }
        do {
            _ = try await demo.gameAnswer(questionID: qs[1].id, choice: "z", ms: 1_000)
            XCTFail("bad choice accepted")
        } catch { XCTAssertEqual((error as? APIError)?.status, 422) }
        do {
            _ = try await demo.gameAnswer(questionID: "nope", choice: "a", ms: 1_000)
            XCTFail("unknown question accepted")
        } catch { XCTAssertEqual((error as? APIError)?.status, 404) }

        let a2 = try await demo.gameAnswer(questionID: qs[1].id, choice: try XCTUnwrap(game.wrongChoice(for: qs[1].id)), ms: 6_000)
        XCTAssertFalse(a2.correct)
        XCTAssertEqual(a2.xp, 0)
        XCTAssertNotNil(a2.explanationFa)
        XCTAssertLessThan(a2.skill?.delta ?? 0, 0)
        let mid = try await demo.gameToday(since: nil).value
        XCTAssertTrue(LoopPlanner.inProgress(mid, now: now))

        let a3 = try await demo.gameAnswer(questionID: qs[2].id, choice: try XCTUnwrap(game.correctChoice(for: qs[2].id)), ms: 45_000)
        XCTAssertTrue(a3.correct)
        XCTAssertEqual(a3.speedBonus, 0)
        XCTAssertEqual(a3.xp, 30)
        // 248 + 20 + 15 + 30 = 313 → level 3, which unlocks hrc and concentrate.
        XCTAssertEqual(a3.levelUp?.level, 3)
        XCTAssertEqual(a3.profile.levelTitleFa, "معامله‌گر")
        XCTAssertEqual(a3.missions.first { $0.id == "quiz3" }?.done, true)

        // Calls: chips 4 (rebar holds 2); changing rebar's stake frees its chips.
        let p1 = try await demo.gamePredict(target: "hrc_ime", direction: "down", stake: 3)
        XCTAssertEqual(p1.chipsLeft, 1)
        XCTAssertEqual(p1.missions.first { $0.id == "call" }?.done, true)
        do {
            _ = try await demo.gamePredict(target: "billet_ime", direction: "up", stake: 2)
            XCTFail("over budget accepted")
        } catch { XCTAssertEqual((error as? APIError)?.status, 422) }
        let p2 = try await demo.gamePredict(target: "rebar_ime", direction: "flat", stake: 1)
        XCTAssertEqual(p2.chipsLeft, 2)
        XCTAssertEqual(p2.prediction.direction, "flat")

        let t1 = try await demo.gameToday(since: nil).value
        XCTAssertTrue(LoopPlanner.allDone(t1, now: now))
        XCTAssertEqual(t1.missionsBonus?.claimed, true)
        // 313 + 5 (new call) + 30 (all missions) = 348.
        XCTAssertEqual(t1.profile.xp, 348)
        XCTAssertEqual(t1.profile.playedToday, true)
        XCTAssertEqual(t1.league?.points, 140 + 100)

        let prof = try await demo.gameProfile().value
        XCTAssertEqual(prof.profile.xp, 348)
        XCTAssertEqual(prof.history.last?.day, "1405/09/15")
        XCTAssertEqual(prof.history.last?.xp, 100)
        XCTAssertTrue(prof.badges.first { $0.code == "streak_7" }?.isEarned ?? false)
        let week = try await demo.leaderboard(period: "week").value
        XCTAssertEqual(week.rows.first?.username, "demo")
        XCTAssertEqual(week.rows.first?.points, 240)
        let all = try await demo.leaderboard(period: "all").value
        XCTAssertEqual(all.rows.first { $0.isMe }?.points, 348)
    }

    func testBossAndPlacement() async throws {
        let demo = TestFiles.demoSource()
        let game = try XCTUnwrap(demo.game)
        let t0 = try await demo.gameToday(since: nil).value
        let boss = LoopPlanner.bossQuestions(t0)
        XCTAssertEqual(boss.count, 5)
        let first = try await demo.gameAnswer(questionID: boss[0].id, choice: try XCTUnwrap(game.correctChoice(for: boss[0].id)), ms: 1_000)
        // Boss: 2× (30 + 5).
        XCTAssertEqual(first.xp, 70)
        let afterFirst = try await demo.gameToday(since: nil).value
        XCTAssertEqual(LoopPlanner.bossQuestions(afterFirst).count, 4)
        for q in boss.dropFirst() {
            _ = try await demo.gameAnswer(questionID: q.id, choice: try XCTUnwrap(game.correctChoice(for: q.id)), ms: 3_000)
        }
        let t1 = try await demo.gameToday(since: nil).value
        XCTAssertEqual(t1.boss?.hp, 0)
        XCTAssertEqual(t1.boss?.done, true)
        XCTAssertTrue(LoopPlanner.bossQuestions(t1).isEmpty)
        // The daily round is untouched by the boss.
        XCTAssertEqual(LoopPlanner.unanswered(t1.quiz).count, 3)

        let fresh = TestFiles.demoSource()
        let g2 = try XCTUnwrap(fresh.game)
        g2.forcePlacement()
        let p = try await fresh.gameToday(since: nil).value
        XCTAssertTrue(LoopPlanner.isPlacement(p))
        XCTAssertEqual(Set(p.quiz?.questions.compactMap(\.skill) ?? []), Set(Fmt.skillAreas))
        for q in p.quiz?.questions ?? [] {
            _ = try await fresh.gameAnswer(questionID: q.id, choice: try XCTUnwrap(g2.correctChoice(for: q.id)), ms: 3_000)
        }
        let after = try await fresh.gameToday(since: nil).value
        XCTAssertEqual(after.profile.placementDone, true)
        XCTAssertEqual(after.quiz?.round, "daily")
        XCTAssertEqual(LoopPlanner.unanswered(after.quiz).count, 3)
    }

    func testListsAndSources() async throws {
        let demo = TestFiles.demoSource()
        let all = try await demo.opportunities(family: nil, limit: 20).value
        XCTAssertEqual(all.items.count, 7)
        let margins = try await demo.opportunities(family: "margin_swing", limit: 20).value
        XCTAssertEqual(margins.items.map(\.family), ["margin_swing", "margin_swing"])
        let three = try await demo.opportunities(family: nil, limit: 3).value
        XCTAssertEqual(three.items.count, 3)
        let quality = try await demo.quality().value
        XCTAssertEqual(quality.overall, "warn")

        // A stored sample, and a synthetic answer for a number game.json has no sample for.
        let stored = try await demo.provenance(.price(product: "rebar", source: "ime", ym: "1405/08")).value
        XCTAssertEqual(stored.evidence?.type, "ime_trades")
        let synthetic = try await demo.provenance(.price(product: "hrc", source: "ime", ym: "1405/08")).value
        XCTAssertNotNil(synthetic.value)
        let fx = try await demo.provenance(.fx("free", ym: "1405/08")).value
        XCTAssertEqual(fx.value, 2_987_000)
        do {
            _ = try await demo.provenance(ProvRef(["kind": "weather"])).value
            XCTFail("unknown kind accepted")
        } catch { XCTAssertEqual((error as? APIError)?.status, 404) }

        // Notifications newer than `since` only.
        let since = try await demo.gameToday(since: "2026-12-06T00:00:00Z").value
        XCTAssertEqual(since.notifications.map(\.kind), ["top_opportunity"])
    }
}
