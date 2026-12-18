import XCTest
@testable import IronChain

/// The rules the app applies on the phone (docs/api-contract.md, "Rules the app applies"), played
/// on real captured content (1405/09/16) and outcomes.
final class GameEngineTests: XCTestCase {
    let now = TestFiles.demoNow // 1405/09/16 12:30 Tehran
    let day = "1405/09/16"
    let week = "1405/09/14"

    private func player(xp: Int = 0, placement: Bool = true) -> GameState {
        var g = GameState()
        g.xp = xp
        g.placementDone = placement
        return g
    }

    /// The right option, found by grading each option on a throwaway engine.
    private func right(_ q: Question) -> String {
        for o in q.options {
            var e = GameEngine()
            if let out = try? e.submit(q, round: .daily, roundIDs: [q.id], day: day, week: week, choice: o.key,
                                       timing: AnswerTiming(elapsed: 1, limit: 30), now: now), out.reveal.correct {
                return o.key
            }
        }
        return ""
    }

    private func wrong(_ q: Question) -> String {
        let r = right(q)
        return q.options.first { $0.key != r }?.key ?? ""
    }

    private func timing(_ s: Double, _ q: Question, relaxed: Bool = false) -> AnswerTiming {
        AnswerTiming(elapsed: s, limit: q.timeLimitS, relaxed: relaxed)
    }

    // MARK: - Daily pick

    func testDailyPickFollowsLevelWeakestSkillAndMissedConcepts() throws {
        let c = try TestFiles.content()
        let skills = ["prices": SkillState(rating: 1100), "ratios": SkillState(rating: 1050), "margins": SkillState(rating: 1020),
                      "companies": SkillState(rating: 900), "fx": SkillState(rating: 1010)]

        // Level 1: difficulty 1 only; the weakest skill (companies) gets two of the three.
        let l1 = GameEngine.chooseDaily(pool: c.pool, day: day, level: 1, skills: skills, missed: [:], answered: [])
        XCTAssertEqual(l1.count, 3)
        XCTAssertTrue(l1.allSatisfy { $0.level == 1 })
        XCTAssertEqual(l1.filter { $0.skill == "companies" }.count, 2)
        XCTAssertEqual(l1.filter { $0.skill == "fx" }.count, 1)
        XCTAssertEqual(Set(l1.compactMap(\.concept)).count, 3, "no concept twice")
        // Deterministic: a relaunch picks the same three.
        XCTAssertEqual(GameEngine.chooseDaily(pool: c.pool, day: day, level: 1, skills: skills, missed: [:], answered: []).map(\.id),
                       l1.map(\.id))

        // Level 3: up to difficulty 2.
        let l3 = GameEngine.chooseDaily(pool: c.pool, day: day, level: 3, skills: skills, missed: [:], answered: [])
        XCTAssertTrue(l3.allSatisfy { $0.level <= 2 })
        XCTAssertTrue(l3.contains { $0.level == 2 })
        // Level 5: everything unlocked.
        let l5 = GameEngine.chooseDaily(pool: c.pool, day: day, level: 5, skills: skills, missed: [:], answered: [])
        XCTAssertTrue(l5.contains { $0.level == 3 })

        // A missed concept that is due comes back (the same concept with today's data).
        let due = ["ratios.ratio_vs_mean.rebar": MissedConcept(concept: "ratios.ratio_vs_mean.rebar", skill: "ratios",
                                                               missedDay: "1405/09/14", dueDay: day, times: 1)]
        let withDue = GameEngine.chooseDaily(pool: c.pool, day: day, level: 1, skills: skills, missed: due, answered: [])
        XCTAssertTrue(withDue.contains { $0.concept == "ratios.ratio_vs_mean.rebar" })
        // A due concept without a question today falls back to its family (skill.template).
        let family = ["ratios.ratio_vs_mean.pipe": MissedConcept(concept: "ratios.ratio_vs_mean.pipe", skill: "ratios",
                                                                 missedDay: "1405/09/14", dueDay: day, times: 1)]
        let fallback = GameEngine.chooseDaily(pool: c.pool, day: day, level: 1, skills: skills, missed: family, answered: [])
        XCTAssertTrue(fallback.contains { ($0.concept ?? "").hasPrefix("ratios.ratio_vs_mean.") })
        // Not due yet: not brought forward (ratios is not weak here).
        var later = due
        later["ratios.ratio_vs_mean.rebar"]?.dueDay = "1405/09/17"
        let notDue = GameEngine.chooseDaily(pool: c.pool, day: day, level: 1, skills: skills, missed: later, answered: [])
        XCTAssertFalse(notDue.contains { $0.skill == "ratios" })
        // Answered questions are never picked again.
        let again = GameEngine.chooseDaily(pool: c.pool, day: day, level: 1, skills: skills, missed: [:], answered: Set(l1.map(\.id)))
        XCTAssertTrue(Set(again.map(\.id)).isDisjoint(with: l1.map(\.id)))
    }

    func testPicksStayFixedForTheDay() throws {
        let c = try TestFiles.content()
        var e = GameEngine(state: player())
        let v = e.prepare(c, boss: c.boss, now: now)
        XCTAssertEqual(v.roundKind, .daily)
        XCTAssertEqual(v.round.count, 3)
        // Answering one and relaunching (a new engine from the saved state) keeps the same three.
        _ = try e.submit(v.round[0], round: .daily, roundIDs: v.round.map(\.id), day: day, week: week,
                         choice: right(v.round[0]), timing: timing(3, v.round[0]), now: now)
        var relaunched = GameEngine(state: e.state)
        XCTAssertEqual(relaunched.prepare(c, boss: c.boss, now: now).round.map(\.id), v.round.map(\.id))
    }

    // MARK: - Answers

    func testPlacementComesFirstWithDoubleK() throws {
        let c = try TestFiles.content()
        var e = GameEngine(state: player(placement: false))
        let v = e.prepare(c, boss: c.boss, now: now)
        XCTAssertEqual(v.roundKind, .placement)
        XCTAssertEqual(v.round.map(\.id), c.placement.map(\.id))
        XCTAssertTrue(e.state.days[day]?.picked.isEmpty ?? false, "no daily pick before the placement is done")
        let ids = v.round.map(\.id)
        let first = try e.submit(v.round[0], round: .placement, roundIDs: ids, day: day, week: week,
                                 choice: right(v.round[0]), timing: timing(2, v.round[0]), now: now)
        // Difficulty 1, from 1000: expected 0.640, K 64 → +23.0.
        XCTAssertEqual(first.record.ratingAfter - first.record.ratingBefore, 64 * (1 - Elo.expected(player: 1000, question: 900)), accuracy: 1e-9)
        XCTAssertEqual(first.record.ratingAfter, 1023.03, accuracy: 0.01)
        for q in v.round.dropFirst() {
            _ = try e.submit(q, round: .placement, roundIDs: ids, day: day, week: week, choice: wrong(q), timing: timing(5, q), now: now)
        }
        XCTAssertTrue(e.state.placementDone)
        let after = e.prepare(c, boss: c.boss, now: now)
        XCTAssertEqual(after.roundKind, .daily)
        XCTAssertEqual(after.round.count, 3)
        XCTAssertEqual(e.state.badges["all_skills"] != nil, true, "the placement touches every skill")
    }

    func testScoringSpeedBonusTimeoutAndRelaxedMode() throws {
        let c = try TestFiles.content()
        var e = GameEngine(state: player())
        let v = e.prepare(c, boss: c.boss, now: now)
        let ids = v.round.map(\.id)
        let q1 = v.round[0], q2 = v.round[1], q3 = v.round[2]
        XCTAssertNil(e.reveal(q1), "nothing about the answer before the player answers")

        // Right in 2 s of 30: 10 × 1 + ceil(5 × 28 ÷ 30) = 15.
        let a1 = try e.submit(q1, round: .daily, roundIDs: ids, day: day, week: week, choice: right(q1),
                              timing: AnswerTiming(elapsed: 2, limit: 30), now: now)
        XCTAssertTrue(a1.reveal.correct)
        XCTAssertEqual(a1.record.speedBonus, 5)
        XCTAssertEqual(a1.record.xp, 15)
        XCTAssertEqual(e.reveal(q1)?.correctChoice, right(q1))
        XCTAssertThrowsError(try e.submit(q1, round: .daily, roundIDs: ids, day: day, week: week, choice: right(q1),
                                          timing: timing(1, q1), now: now)) { XCTAssertEqual($0 as? GameError, .alreadyAnswered) }
        XCTAssertThrowsError(try e.submit(q2, round: .daily, roundIDs: ids, day: day, week: week, choice: "z",
                                          timing: timing(1, q2), now: now)) { XCTAssertEqual($0 as? GameError, .invalidChoice) }
        let outsider = try XCTUnwrap(c.pool.first { !ids.contains($0.id) })
        XCTAssertThrowsError(try e.submit(outsider, round: .daily, roundIDs: ids, day: day, week: week, choice: "a",
                                          timing: timing(1, outsider), now: now)) { XCTAssertEqual($0 as? GameError, .notInRound) }

        // The time ran out: wrong, no XP, and the concept comes back in two days.
        let a2 = try e.submit(q2, round: .daily, roundIDs: ids, day: day, week: week, choice: nil,
                              timing: timing(31, q2), now: now)
        XCTAssertFalse(a2.reveal.correct)
        XCTAssertNil(a2.reveal.choice)
        XCTAssertEqual(a2.record.xp, 0)
        XCTAssertFalse(a2.record.inTime)
        XCTAssertLessThan(a2.record.ratingAfter, a2.record.ratingBefore)
        let concept = try XCTUnwrap(q2.concept)
        XCTAssertEqual(e.state.missed[concept]?.dueDay, "1405/09/18")

        // Right but after the limit: correct for the rating, 0 XP, not in time.
        let late = try e.submit(q3, round: .daily, roundIDs: ids, day: day, week: week, choice: right(q3),
                                timing: AnswerTiming(elapsed: 40, limit: q3.timeLimitS), now: now)
        XCTAssertTrue(late.reveal.correct)
        XCTAssertEqual(late.record.xp, 0)
        XCTAssertFalse(late.record.inTime)
        XCTAssertGreaterThan(late.record.ratingAfter, late.record.ratingBefore)
        XCTAssertFalse(e.state.days[day]?.perfect ?? true)
        XCTAssertEqual(e.missions(day: day).first { $0.id == "quiz3" }?.done, true)

        // Relaxed mode: no time-out and no speed bonus.
        var r = GameEngine(state: player())
        let rv = r.prepare(c, boss: c.boss, now: now)
        let ra = try r.submit(rv.round[0], round: .daily, roundIDs: rv.round.map(\.id), day: day, week: week,
                              choice: right(rv.round[0]), timing: AnswerTiming(elapsed: 500, limit: 30, relaxed: true), now: now)
        XCTAssertTrue(ra.record.inTime)
        XCTAssertEqual(ra.record.speedBonus, 0)
        XCTAssertEqual(ra.record.xp, 10 * rv.round[0].level)
    }

    func testPerfectRoundMissionsAndBonus() throws {
        let c = try TestFiles.content()
        var e = GameEngine(state: player())
        let v = e.prepare(c, boss: c.boss, now: now)
        XCTAssertEqual(v.steps, [.brief, .quiz, .calls, .results])
        XCTAssertFalse(v.inProgress)

        let brief = e.finishBrief(day: day, week: week, now: now)
        XCTAssertEqual(brief.xp, 20)
        XCTAssertEqual(e.finishBrief(day: day, week: week, now: now).xp, 0, "once a day")
        XCTAssertEqual(e.dayView(c, boss: c.boss, now: now).steps, [.quiz, .calls, .results])

        var badges: [String] = []
        for q in v.round {
            let out = try e.submit(q, round: .daily, roundIDs: v.round.map(\.id), day: day, week: week, choice: right(q),
                                   timing: timing(1, q), now: now)
            badges += out.progress.badges.map(\.code)
        }
        XCTAssertEqual(badges, ["perfect_round"])
        XCTAssertTrue(e.state.days[day]?.perfect ?? false)
        XCTAssertEqual(e.state.records.perfectRounds, 1)
        XCTAssertEqual(e.dayView(c, boss: c.boss, now: now).steps, [.calls, .results])

        let call = try e.placeCall(c.targets[0], week: week, day: day, direction: "up", stake: 2, now: now)
        XCTAssertEqual(call.progress.badges.map(\.code), ["first_call"])
        XCTAssertEqual(call.progress.bonusXP, 30, "all three missions")
        XCTAssertEqual(call.progress.xp, 5 + 30)
        XCTAssertTrue(e.dayView(c, boss: c.boss, now: now).allDone)
        XCTAssertEqual(e.state.xp, 20 + 3 * 15 + 5 + 30)
        XCTAssertEqual(e.state.days[day]?.xp, e.state.xp)
        XCTAssertEqual(e.state.weekPoints[week], e.state.xp)
        XCTAssertEqual(e.state.records.bestDayXP, e.state.xp)
    }

    func testBossDoubleXPAndHP() throws {
        let c = try TestFiles.content()
        var e = GameEngine(state: player())
        _ = e.prepare(c, boss: c.boss, now: now)
        let boss = try XCTUnwrap(e.dayView(c, boss: c.boss, now: now).boss)
        XCTAssertEqual(boss.hp, 5)
        let ids = boss.questions.map(\.id)
        // 2 × (10 × 3 + ceil(5 × 59 ÷ 60)) = 70.
        let first = try e.submit(boss.questions[0], round: .boss, roundIDs: ids, day: day, week: week,
                                 choice: right(boss.questions[0]), timing: AnswerTiming(elapsed: 1, limit: 60), now: now)
        XCTAssertEqual(first.record.xp, 70)
        XCTAssertEqual(first.bossHP, 4)
        let wrongOne = try e.submit(boss.questions[1], round: .boss, roundIDs: ids, day: day, week: week,
                                    choice: wrong(boss.questions[1]), timing: timing(5, boss.questions[1]), now: now)
        XCTAssertEqual(wrongOne.bossHP, 4, "hp = boss questions not yet answered correctly")
        for q in boss.questions.dropFirst(2) {
            _ = try e.submit(q, round: .boss, roundIDs: ids, day: day, week: week, choice: right(q), timing: timing(5, q), now: now)
        }
        let after = try XCTUnwrap(e.dayView(c, boss: c.boss, now: now).boss)
        XCTAssertEqual(after.hp, 1)
        XCTAssertTrue(after.done)
        XCTAssertFalse(after.beaten)
        XCTAssertTrue(after.remaining.isEmpty)
        XCTAssertNil(e.state.badges["boss_slayer"])
        XCTAssertEqual(e.state.days[day]?.roundAnswered, 0, "the boss does not count for the quiz3 mission")

        var clean = GameEngine(state: player())
        _ = clean.prepare(c, boss: c.boss, now: now)
        for q in c.boss {
            _ = try clean.submit(q, round: .boss, roundIDs: ids, day: day, week: week, choice: right(q), timing: timing(5, q), now: now)
        }
        XCTAssertNotNil(clean.state.badges["boss_slayer"])
        XCTAssertEqual(clean.state.records.bossesBeaten, 1)
        XCTAssertTrue(clean.state.bosses[week]?.beaten ?? false)
    }

    // MARK: - Streak

    func testStreakFreezesAndBadges() throws {
        var e = GameEngine()
        var d = "1405/09/01"
        for _ in 0..<7 {
            _ = e.finishBrief(day: d, week: GameDay.weekStart(d), now: now)
            d = GameDay.add(d, 1)
        }
        XCTAssertEqual(e.state.streak, 7)
        XCTAssertEqual(e.state.freezes, 1, "every 7th day earns a freeze")
        XCTAssertNotNil(e.state.badges["streak_7"])
        // One missed day uses the freeze.
        let skip = GameDay.add(d, 1)
        let status = e.streakStatus(today: skip)
        XCTAssertEqual(status.freezesNeeded, 1)
        XCTAssertFalse(status.broken)
        _ = e.finishBrief(day: skip, week: GameDay.weekStart(skip), now: now)
        XCTAssertEqual(e.state.streak, 8)
        XCTAssertEqual(e.state.freezes, 0)
        // Two missed days without a freeze end it; the best streak is kept.
        let far = GameDay.add(skip, 3)
        let broken = e.streakStatus(today: far)
        XCTAssertTrue(broken.broken)
        XCTAssertEqual(broken.lastRun, 8)
        XCTAssertEqual(broken.current, 0)
        _ = e.finishBrief(day: far, week: GameDay.weekStart(far), now: now)
        XCTAssertEqual(e.state.streak, 1)
        XCTAssertEqual(e.state.bestStreak, 8)
        XCTAssertEqual(e.streakStatus(today: far).playedToday, true)
        // At most two freezes.
        var f = GameEngine()
        var x = "1405/07/01"
        for _ in 0..<21 {
            _ = f.finishBrief(day: x, week: GameDay.weekStart(x), now: now)
            x = GameDay.add(x, 1)
        }
        XCTAssertEqual(f.state.freezes, 2)
        // The clock going back does not change the streak.
        _ = f.finishBrief(day: "1405/06/01", week: "1405/05/29", now: now)
        XCTAssertEqual(f.state.streak, 21)
    }

    // MARK: - Calls

    func testCallsChipsLocksAndClosing() throws {
        let c = try TestFiles.content()
        let billet = c.targets[0], rebar = c.targets[1], usd = c.targets[2]
        let hrc = try XCTUnwrap(c.targets.first { $0.target == "hrc_ime" })
        var e = GameEngine(state: player())
        XCTAssertThrowsError(try e.placeCall(hrc, week: week, day: day, direction: "up", stake: 1, now: now)) {
            XCTAssertEqual($0 as? GameError, .locked(3))
        }
        XCTAssertThrowsError(try e.placeCall(billet, week: week, day: day, direction: "sideways", stake: 1, now: now)) {
            XCTAssertEqual($0 as? GameError, .badDirection)
        }
        XCTAssertThrowsError(try e.placeCall(billet, week: week, day: day, direction: "up", stake: 4, now: now)) {
            XCTAssertEqual($0 as? GameError, .badStake)
        }
        let afterClose = try XCTUnwrap(ISOTime.parse("2026-12-07T20:30:00Z"))
        XCTAssertThrowsError(try e.placeCall(usd, week: week, day: day, direction: "up", stake: 1, now: afterClose)) {
            XCTAssertEqual($0 as? GameError, .closed)
        }

        let first = try e.placeCall(billet, week: week, day: day, direction: "up", stake: 3, now: now)
        XCTAssertEqual(first.progress.xp, 5)
        XCTAssertEqual(first.call.id, "billet_ime:1405/09/21")
        XCTAssertEqual(first.call.flatBandPct, 1)
        XCTAssertEqual(first.call.closesAt, "2026-12-11T20:29:59Z")
        _ = try e.placeCall(rebar, week: week, day: day, direction: "flat", stake: 3, now: now)
        XCTAssertEqual(e.chipsLeft(week: week), 0)
        XCTAssertThrowsError(try e.placeCall(usd, week: week, day: day, direction: "down", stake: 1, now: now)) {
            XCTAssertEqual($0 as? GameError, .notEnoughChips(0))
        }
        // Changing a call re-stakes it (no XP for a change).
        let change = try e.placeCall(rebar, week: week, day: day, direction: "down", stake: 1, now: now)
        XCTAssertEqual(change.progress.xp, 0)
        XCTAssertEqual(change.call.direction, "down")
        XCTAssertEqual(e.chipsLeft(week: week), 2)
        _ = try e.placeCall(usd, week: week, day: day, direction: "down", stake: 2, now: now)
        XCTAssertEqual(e.chipsLeft(week: week), 0)
        XCTAssertEqual(e.chipsLeft(week: "1405/09/21"), 6, "a new week, new chips")
        XCTAssertEqual(e.state.calls.count, 3)
        let view = e.dayView(c, boss: c.boss, now: now)
        XCTAssertEqual(view.targets.filter(\.locked).map(\.target.target), ["hrc_ime", "concentrate_ime"])
        XCTAssertEqual(view.targets.first { $0.target.target == "rebar_ime" }?.mine?.stake, 1)
        XCTAssertEqual(view.openCalls.count, 3)
    }

    /// Calls resolve from the captured outcomes once both periods are final.
    func testResolveCallsAgainstRealOutcomes() throws {
        let o = try TestFiles.outcomes()
        func call(_ target: String, _ period: String, _ base: String, _ dir: String, _ stake: Int, horizon: String = "week") -> CallRecord {
            CallRecord(id: target + ":" + period, target: target, nameFa: target, horizon: horizon, unit: nil,
                       flatBandPct: horizon == "day" ? 0.3 : 1, period: period, basePeriod: base, week: GameDay.weekStart(base),
                       closesAt: nil, direction: dir, stake: stake, baseValueAtCall: nil, madeAt: "2026-11-22T05:00:00Z",
                       updatedAt: "2026-11-22T05:00:00Z")
        }
        var g = player()
        for c in [call("billet_ime", "1405/09/07", "1405/08/30", "up", 2),       // +10.97% → won
                  call("rebar_ime", "1405/09/07", "1405/08/30", "flat", 1),       // +6.00% → lost
                  call("usd_free", "1405/09/12", "1405/09/11", "down", 1, horizon: "day"), // −0.32% → won
                  call("usd_free", "1405/09/13", "1405/09/12", "up", 1, horizon: "day"),   // no data, a later day is final → void
                  call("billet_ime", "1405/09/21", "1405/09/14", "up", 2),       // this week: stays open
                  call("concentrate_ime", "1405/09/14", "1405/09/07", "up", 1)]  // period not final yet: stays open
        { g.calls[c.id] = c }
        var e = GameEngine(state: g)
        let r = e.resolveCalls(o, today: day, week: week, now: now)
        XCTAssertEqual(r.resolved.map(\.id), ["billet_ime:1405/09/07", "rebar_ime:1405/09/07", "usd_free:1405/09/12", "usd_free:1405/09/13"])
        let b = try XCTUnwrap(e.state.calls["billet_ime:1405/09/07"])
        XCTAssertEqual(b.status, "won")
        XCTAssertEqual(b.changePct ?? 0, (1_021_446_006 / 920_472_575 - 1) * 100, accuracy: 1e-9)
        XCTAssertEqual(b.actualDirection, "up")
        XCTAssertEqual(b.points, 20)
        XCTAssertEqual(b.xp, 20)
        let rb = try XCTUnwrap(e.state.calls["rebar_ime:1405/09/07"])
        XCTAssertEqual(rb.status, "lost")
        XCTAssertEqual(rb.points, -5)
        XCTAssertEqual(rb.xp, 0)
        let u = try XCTUnwrap(e.state.calls["usd_free:1405/09/12"])
        XCTAssertEqual(u.status, "won")
        XCTAssertEqual(u.actualDirection, "down")
        XCTAssertEqual(u.changePct ?? 0, -0.322, accuracy: 0.001)
        XCTAssertEqual(e.state.calls["usd_free:1405/09/13"]?.status, "void")
        XCTAssertEqual(e.state.calls["billet_ime:1405/09/21"]?.status, "open")
        XCTAssertEqual(e.state.calls["concentrate_ime:1405/09/14"]?.status, "open")
        // XP only goes up: +20 +10; points −5 for the lost call.
        XCTAssertEqual(r.progress.xp, 30)
        XCTAssertEqual(e.state.xp, 30)
        XCTAssertEqual(e.state.weekPoints["1405/08/30"], 20 - 5, "the billet win and the rebar loss of that week")
        // Void returns the stake: chips of 1405/09/07 count only the resolved usd call.
        XCTAssertEqual(e.chipsUsed(week: "1405/09/07"), 1 + 1, "the open concentrate call and the won usd call")
        // A second pass changes nothing.
        XCTAssertTrue(e.resolveCalls(o, today: day, week: week, now: now).resolved.isEmpty)

        let f = e.forecast
        XCTAssertEqual(f.won, 2)
        XCTAssertEqual(f.lost, 1)
        XCTAssertEqual(f.void, 1)
        XCTAssertEqual(f.open, 2)
        XCTAssertEqual(f.hitRate ?? 0, 2.0 / 3, accuracy: 1e-9)
        XCTAssertEqual(f.baselineHitRate, 0, "\"always flat\" was wrong on all three")
        XCTAssertEqual(f.beatsBaseline, true)
        XCTAssertEqual(f.bestRun, 1)

        // The app's recap card shows the latest result until the brief is seen.
        let recap = try XCTUnwrap(e.recapCard(today: day))
        XCTAssertEqual(recap.kind, "recap")
        XCTAssertEqual(recap.extra?["call_id"]?.string, "usd_free:1405/09/13")
        XCTAssertEqual(recap.tone, "neutral")
        let c = try TestFiles.content()
        XCTAssertEqual(e.dayView(c, boss: [], now: now).cards.first?.kind, "recap")
        _ = e.finishBrief(day: day, week: week, now: now)
        XCTAssertEqual(e.recapCard(today: day)?.extra?["call_id"]?.string, "usd_free:1405/09/12", "then the next one")
    }

    func testCallsVoidWhenOverdueAndFiveInARow() throws {
        var g = player()
        for i in 0..<5 {
            let base = GameDay.add("1405/08/02", 7 * i), period = GameDay.add(base, 7)
            g.calls["billet_ime:" + period] = CallRecord(id: "billet_ime:" + period, target: "billet_ime", nameFa: "شمش",
                                                         horizon: "week", unit: nil, flatBandPct: 1, period: period,
                                                         basePeriod: base, week: base, closesAt: nil, direction: "up", stake: 1,
                                                         baseValueAtCall: nil, madeAt: "2026-10-01T00:00:00Z", updatedAt: "2026-10-01T00:00:00Z")
        }
        let rising: [OutcomeValue] = (0..<6).map { OutcomeValue(period: GameDay.add("1405/08/02", 7 * $0), value: 100 + 10 * Double($0), n: 5, final: true) }
        let o = GameOutcomes(from: "1405/06/01", targets: [OutcomeSeries(target: "billet_ime", horizon: "week", unit: nil, values: rising)])
        var e = GameEngine(state: g)
        let r = e.resolveCalls(o, today: day, week: week, now: now)
        XCTAssertEqual(r.resolved.filter { $0.status == "won" }.count, 5)
        XCTAssertEqual(r.progress.badges.map(\.code), ["calls_5_in_row"])

        // No data at all, two weeks after the period ended → void.
        var v = player()
        v.calls["hrc_ime:1405/08/16"] = CallRecord(id: "hrc_ime:1405/08/16", target: "hrc_ime", nameFa: "ورق", horizon: "week", unit: nil,
                                                   flatBandPct: 1, period: "1405/08/16", basePeriod: "1405/08/09", week: "1405/08/09",
                                                   closesAt: nil, direction: "up", stake: 2, baseValueAtCall: nil,
                                                   madeAt: "2026-10-01T00:00:00Z", updatedAt: "2026-10-01T00:00:00Z")
        var ve = GameEngine(state: v)
        let empty = GameOutcomes(from: "1405/06/01", targets: [OutcomeSeries(target: "hrc_ime", horizon: "week", unit: nil, values: [])])
        XCTAssertTrue(ve.resolveCalls(empty, today: "1405/09/01", week: "1405/08/30", now: now).resolved.isEmpty, "not yet overdue")
        XCTAssertEqual(ve.resolveCalls(empty, today: "1405/09/10", week: "1405/09/07", now: now).resolved.map(\.status), ["void"])
        // Outcomes that start after the call's base period cannot resolve it.
        var w = GameEngine(state: g)
        let late = GameOutcomes(from: "1405/09/01", targets: o.targets)
        XCTAssertTrue(w.resolveCalls(late, today: day, week: week, now: now).resolved.isEmpty)
    }

    // MARK: - Other badges and the profile

    func testDealHunterAndProfile() {
        var e = GameEngine(state: player(xp: 248))
        for id in ["a", "b", "b", "c", "d"] { _ = e.openedOpportunity(id, now: now) }
        XCTAssertNil(e.state.badges["deal_hunter"], "the same item twice counts once")
        XCTAssertEqual(e.openedOpportunity("e", now: now).badges.map(\.code), ["deal_hunter"])
        XCTAssertEqual(e.profile.level, 2)
        XCTAssertEqual(e.profile.remaining, 52)
        XCTAssertEqual(e.badgeList.first?.badge.code, "deal_hunter")
        XCTAssertEqual(e.badgeList.count, BadgeCatalog.all.count)
        XCTAssertEqual(Set(BadgeCatalog.all.map(\.code)), ["streak_7", "streak_30", "streak_100", "perfect_round", "calls_5_in_row",
                                                           "all_skills", "boss_slayer", "deal_hunter", "first_call"])
    }

    func testElo() {
        XCTAssertEqual(Elo.questionRating(difficulty: 1), 900)
        XCTAssertEqual(Elo.questionRating(difficulty: 2), 1100)
        XCTAssertEqual(Elo.questionRating(difficulty: 3), 1300)
        XCTAssertEqual(Elo.expected(player: 1000, question: 1000), 0.5)
        XCTAssertEqual(Elo.update(1000, difficulty: 2, correct: true, round: .daily) - 1000, 32 * (1 - Elo.expected(player: 1000, question: 1100)), accuracy: 1e-9)
        XCTAssertLessThan(Elo.update(1000, difficulty: 1, correct: false, round: .boss), 1000)
        XCTAssertEqual(Elo.k(round: .placement), 64)
        XCTAssertEqual(StableHash.of("1405/09/16|q1"), StableHash.of("1405/09/16|q1"))
        XCTAssertNotEqual(StableHash.of("a"), StableHash.of("b"))
    }

    /// The answer key is sealed: printing a question does not show it.
    func testSealedAnswerIsNotPrinted() throws {
        let q = try XCTUnwrap(try TestFiles.content().pool.first)
        let text = String(describing: q) + String(reflecting: q)
        XCTAssertFalse(text.contains("explanation"))
        XCTAssertFalse(text.contains("ورق سرد از"), "the explanation text is not printed")
        var dumped = ""
        dump(q, to: &dumped)
        XCTAssertFalse(dumped.contains("ورق سرد از"))
    }

    func testGameDays() {
        XCTAssertEqual(GameDay.add("1405/06/31", 1), "1405/07/01")
        XCTAssertEqual(GameDay.add("1405/08/30", 1), "1405/09/01")
        XCTAssertEqual(GameDay.distance("1405/09/14", "1405/09/21"), 7)
        XCTAssertEqual(GameDay.weekday("1405/09/14"), 0)
        XCTAssertEqual(GameDay.weekday("1405/09/20"), 6)
        XCTAssertEqual(GameDay.weekStart("1405/09/20"), "1405/09/14")
        XCTAssertEqual(GameDay.periodEnd("1405/09/14", horizon: "week"), "1405/09/21")
        XCTAssertEqual(GameDay.periodEnd("1405/09/16", horizon: "day"), "1405/09/17")
        XCTAssertEqual(GameDay.today(now), "1405/09/16")
        XCTAssertNil(GameDay.ordinal("bad"))
    }
}
