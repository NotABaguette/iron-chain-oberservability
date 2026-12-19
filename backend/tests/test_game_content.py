"""Game content: GET /api/game/content and /api/game/outcomes (stateless, read-only)."""
from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, timedelta

from game_world import (NOW, WEEK, add_daily, at_tehran, client, frozen, game_db,  # noqa: F401
                        player)
from sqlalchemy import delete, func, select
from test_api_auth import app_db, login  # noqa: F401  (fixture)

from orechain.core import clock
from orechain.core.jalali import format_jdate, to_gregorian
from orechain.game import content as game
from orechain.game import market, predict, rules, templates
from orechain.metrics import invalidate_cache
from orechain.metrics.common import month_grid, prev_ym
from orechain.models import Base, CollectorRun, FxRate, ImeTrade, Product

TOP = {"day", "week", "weekday", "generated_at", "data_as_of", "brief", "pool", "placement",
       "boss", "targets", "notifications", "stale_sources"}
QUESTION = {"id", "skill", "difficulty", "template", "concept", "prompt_fa", "options",
            "time_limit_s", "chart", "answer", "opportunity_id"}
TARGET = {"target", "name_fa", "horizon", "unit", "unlock_level", "flat_band_pct", "period",
          "base_period", "closes_at", "base_value", "spark"}


def get(c, path: str, status: int = 200) -> dict:
    r = c.get(path)
    assert r.status_code == status, (path, r.text)
    return r.json()


def without_time(body: dict) -> dict:
    return {k: v for k, v in body.items() if k != "generated_at"}


def all_questions(body: dict) -> list[dict]:
    return body["pool"] + body["placement"] + body["boss"]


def test_login_required_viewers_and_editors_alike(game_db):  # noqa: F811
    c = client()
    for path in ("/api/game/content", "/api/game/outcomes"):
        assert c.get(path).status_code == 401
    vi, ed = player("vi"), player("ed")
    a, b = get(vi, "/api/game/content"), get(ed, "/api/game/content")
    assert without_time(a) == without_time(b)  # nothing in it depends on who asks
    assert get(vi, "/api/game/outcomes") == get(ed, "/api/game/outcomes")


def test_no_player_state_on_the_server(game_db):  # noqa: F811
    tables = set(Base.metadata.tables)
    assert not {t for t in tables if t.startswith("game") or "predict" in t}
    paths = client().app.openapi()["paths"]
    game_routes = {p: sorted(ops) for p, ops in paths.items() if p.startswith("/api/game")}
    assert game_routes == {"/api/game/content": ["get"], "/api/game/outcomes": ["get"]}


def test_content_shape(game_db):  # noqa: F811
    b = get(player(), "/api/game/content")
    assert set(b) == TOP
    assert b["day"] == "1405/09/16" and b["week"] == WEEK and b["weekday"] == 2  # Monday
    assert b["generated_at"] == NOW
    assert b["data_as_of"] == {"ime": "1405/09/15", "fx": "1405/09/15", "codal": "1405/08"}
    assert b["stale_sources"] == []
    assert 5 <= len(b["brief"]["cards"]) <= 7
    assert {c["kind"] for c in b["brief"]["cards"]} <= {"mood", "mover", "opportunity", "fx",
                                                       "fact", "warning"}
    ids = [q["id"] for q in all_questions(b)]
    assert len(ids) == len(set(ids))
    assert {i[0] for i in ids} == {"q", "p", "b"}  # pool, placement, boss
    for q in all_questions(b):
        assert set(q) == QUESTION, q["template"]
        keys = [o["key"] for o in q["options"]]
        assert 3 <= len(keys) <= 4 and q["answer"]["choice"] in keys
        assert len({o["label_fa"] for o in q["options"]}) == len(keys)
        assert q["answer"]["explanation_fa"] and q["answer"]["provenance"]
        assert q["answer"]["chart"] is not None
        assert q["time_limit_s"] == rules.TIME_LIMIT_S[q["difficulty"]]
        assert q["concept"].startswith(f"{q['skill']}.{q['template']}")
        assert "2026" not in q["concept"] and "1405/09" not in q["concept"]
    per = Counter((q["skill"], q["difficulty"]) for q in b["pool"])
    assert max(per.values()) == rules.POOL_PER_AREA_DIFFICULTY
    assert {s for s, _ in per} == set(rules.AREAS) and {d for _, d in per} == {1, 2, 3}
    # spread over the templates: every template the world supports is in the pool
    assert {q["template"] for q in b["pool"]} == {t[0] for t in templates.TEMPLATES}
    # hrc_ime is thin in the world (trades in 3 of the last 8 weeks): not offered
    assert [t["target"] for t in b["targets"]] == ["billet_ime", "rebar_ime", "usd_free",
                                                    "concentrate_ime"]
    for t in b["targets"]:
        assert set(t) == TARGET
    billet = b["targets"][0]
    assert billet["period"] == "1405/09/21" and billet["base_period"] == WEEK
    assert billet["closes_at"] == "2026-12-11T20:29:59Z"  # Friday 23:59:59 Tehran
    assert billet["base_value"] > 0 and billet["flat_band_pct"] == 1.0
    usd = next(t for t in b["targets"] if t["target"] == "usd_free")
    assert usd["period"] == "1405/09/17" and usd["base_period"] == "1405/09/16"
    assert usd["flat_band_pct"] == 0.3 and usd["unit"] == "rial"


def test_placement_and_boss(game_db):  # noqa: F811
    b = get(player(), "/api/game/content")
    pl = b["placement"]
    assert [q["skill"] for q in pl] == list(rules.AREAS)
    assert [q["difficulty"] for q in pl] == [1, 2, 1, 2, 1]
    boss = b["boss"]
    assert len(boss) == rules.BOSS_QUESTIONS
    assert {q["skill"] for q in boss} == set(rules.AREAS)
    assert all(q["difficulty"] == 3 and q["chart"] is None for q in boss)


def test_deterministic_for_a_day_and_its_data(game_db, frozen):  # noqa: F811
    c = player()
    first = get(c, "/api/game/content")
    game.clear()
    invalidate_cache()
    again = get(c, "/api/game/content")
    assert without_time(again) == without_time(first)
    frozen(at_tehran("1405/09/16", 23, 50))  # later the same day, nothing new: the same
    late = get(c, "/api/game/content")
    assert without_time(late) == without_time(first)
    other = get(c, "/api/game/content?day=1405/09/15")
    assert {q["id"] for q in other["pool"]}.isdisjoint({q["id"] for q in first["pool"]})
    # concepts do not depend on the day
    assert {q["concept"] for q in other["pool"]} & {q["concept"] for q in first["pool"]}


def test_day_parameter(game_db):  # noqa: F811
    c = player()
    assert get(c, "/api/game/content?day=1405/09/16")["day"] == "1405/09/16"
    past = get(c, "/api/game/content?day=1405/09/03")
    assert past["day"] == "1405/09/03" and past["week"] == "1405/08/30"
    assert past["data_as_of"]["ime"] <= "1405/09/03" and past["data_as_of"]["fx"] <= "1405/09/03"
    assert past["targets"][0]["period"] == "1405/09/07"
    get(c, "/api/game/content?day=" + clock.add_days("1405/09/16", -30))
    for bad in ("1405/09/17", clock.add_days("1405/09/16", -31), "1405/13/01", "x"):
        r = c.get(f"/api/game/content?day={bad}")
        assert r.status_code == 422, bad
        assert isinstance(r.json()["detail"], (str, list))


def test_placement_and_boss_stay_the_same_all_week(game_db, frozen):  # noqa: F811
    c = player()
    week = "1405/09/07"  # Saturday 2026-11-28; IME trades arrive every day of it
    seen = []
    for i in range(7):
        day = clock.add_days(week, i)
        frozen(at_tehran(day, 21))
        b = get(c, "/api/game/content")
        assert b["day"] == day and b["week"] == week and b["weekday"] == i
        seen.append((b["placement"], b["boss"], b["data_as_of"]["ime"]))
    assert all(p == seen[0][0] and bo == seen[0][1] for p, bo, _ in seen)
    assert len(seen[0][0]) == 5 and len(seen[0][1]) == 5
    assert len({ime for _, _, ime in seen}) > 1  # while the data moved on during the week


def test_thin_week_targets_are_not_offered(game_db):  # noqa: F811
    s = game_db
    c = player()
    mk = market.snapshot(s, date(2026, 12, 7))
    assert predict.weeks_with_trades(mk, "billet", "1405/09/16") == 8
    assert predict.weeks_with_trades(mk, "hrc", "1405/09/16") == 3
    names = [t["target"] for t in get(c, "/api/game/content")["targets"]]
    assert "hrc_ime" not in names and "billet_ime" in names
    # outcomes still cover it, so calls made while it was offered can be resolved
    assert any(t["target"] == "hrc_ime" and t["values"]
               for t in get(c, "/api/game/outcomes")["targets"])
    # two more weeks with trades: 5 of 8, still thin; a third: 6 of 8, offered
    for monday in (date(2026, 10, 12), date(2026, 10, 19)):
        add_daily(s, "hrc", monday, qty=1000)
    s.commit()
    invalidate_cache()
    assert "hrc_ime" not in [t["target"] for t in get(c, "/api/game/content")["targets"]]
    add_daily(s, "hrc", date(2026, 10, 26), qty=1000)
    s.commit()
    invalidate_cache()
    hrc = next(t for t in get(c, "/api/game/content")["targets"] if t["target"] == "hrc_ime")
    assert hrc["unlock_level"] == 3 and hrc["period"] == "1405/09/21"
    assert rules.WEEKLY_TARGET_MIN_WEEKS == 6 and rules.WEEKLY_TARGET_LOOKBACK == 8


def test_base_value_is_null_until_the_weeks_first_trade(game_db, frozen):  # noqa: F811
    c = player()
    frozen(at_tehran("1405/09/21", 10))  # Saturday 2026-12-12: no trades after 2026-12-06
    t = next(x for x in get(c, "/api/game/content")["targets"] if x["target"] == "billet_ime")
    assert t["base_period"] == "1405/09/21" and t["base_value"] is None
    # the spark ends with the base week; the point before it is last week's average
    assert t["spark"]["x"][-2:] == ["1405/09/14", "1405/09/21"]
    assert t["spark"]["data"][-1] is None and t["spark"]["data"][-2] > 0


# --- the stored answer matches the data (recomputed via /api/provenance) -------------

def prov(c, ref: dict, **extra) -> dict | None:
    r = c.get("/api/provenance", params={**ref, **extra})
    if r.status_code == 404:
        return None
    assert r.status_code == 200, (ref, r.text)
    return r.json()


def three_way(value: float, band: float) -> str:
    return "a" if value > band else "c" if value < -band else "b"


def expected_choice(c, q: dict) -> str | None:
    """The correct key recomputed from the provenance endpoint (``None``: not checked)."""
    refs = q["answer"]["provenance"]
    t = q["template"]
    if t in ("price_direction", "fx_month"):
        now, before = prov(c, refs[0])["value"], prov(c, refs[1])["value"]
        return three_way((now / before - 1) * 100, 2.0)
    if t == "sold_vs_ime":
        rate = prov(c, refs[0], market="domestic")["value"]
        ime = prov(c, refs[1])["value"]
        return three_way((rate / ime - 1) * 100, 2.0)
    if t == "spread_sign":
        doc = prov(c, refs[0], metric="spread")
        pout = next(x["value"] for x in doc["components"] if x["role"] == "output")
        return three_way(doc["value"] / pout * 100, 2.0)
    if t == "ratio_vs_mean":
        ref = refs[0]
        m = ref["ym"]
        vals = [d["value"] for k in month_grid(prev_ym(m, 24), prev_ym(m))
                if (d := prov(c, {**ref, "ym": k})) is not None]
        assert len(vals) >= 12
        return three_way((prov(c, ref)["value"] / (sum(vals) / len(vals)) - 1) * 100, 3.0)
    return None


def test_answers_match_the_data(game_db):  # noqa: F811
    c = player("ed")
    b = get(c, "/api/game/content")
    checked = Counter()
    for q in all_questions(b):
        want = expected_choice(c, q)
        if want is not None:
            assert q["answer"]["choice"] == want, (q["template"], q["prompt_fa"])
            checked[q["template"]] += 1
    assert set(checked) == {"price_direction", "fx_month", "sold_vs_ime", "spread_sign",
                            "ratio_vs_mean"}, checked


def test_question_charts_do_not_give_the_answer_away(game_db):  # noqa: F811
    b = get(player(), "/api/game/content")
    for q in all_questions(b):
        asked = max(r["ym"] for r in q["answer"]["provenance"] if "ym" in r)
        if q["chart"] is not None:
            assert q["chart"]["x"][-1] < asked, q["template"]  # stops before the month asked
            assert q["chart"] != q["answer"]["chart"]
        if q["template"] in ("moved_most", "top_spread", "volume_leader", "nearest_band"):
            # "which one" questions: the concept does not name the answer
            assert q["concept"] == f"{q['skill']}.{q['template']}"


# --- outcomes ------------------------------------------------------------------------

def ime_week(s, product: str, sat: date) -> tuple[float, int]:
    pid = s.scalar(select(Product.id).where(Product.code == product))
    rows = s.execute(select(ImeTrade.price_avg, ImeTrade.qty).where(
        ImeTrade.product_id == pid, ImeTrade.is_benchmark.is_(True),
        ImeTrade.gdate >= sat, ImeTrade.gdate <= sat + timedelta(days=6))).all()
    return sum(p * q for p, q in rows) / sum(q for _, q in rows), len(rows)


def test_outcomes(game_db):  # noqa: F811
    s = game_db
    c = player()
    o = get(c, "/api/game/outcomes")
    assert o["from"] == format_jdate(date(2026, 12, 7) - timedelta(weeks=12))
    by = {t["target"]: t for t in o["targets"]}
    assert list(by) == list(rules.TARGETS)
    billet = by["billet_ime"]
    assert billet["horizon"] == "week" and billet["unit"] == "rial_per_ton"
    periods = [v["period"] for v in billet["values"]]
    assert periods == sorted(periods) and WEEK in periods and "1405/09/07" in periods
    for v in billet["values"]:
        value, n = ime_week(s, "billet", to_gregorian(v["period"]))
        assert v["value"] == round(value) and v["n"] == n
    cur = billet["values"][-1]
    assert cur["period"] == WEEK and cur["final"] is False
    assert all(v["final"] for v in billet["values"][:-1])
    usd = by["usd_free"]["values"]
    assert usd[-1] == {"period": "1405/09/15", "value": usd[-1]["value"], "n": 1, "final": True}
    closes = dict(s.execute(select(FxRate.jdate, FxRate.close).where(FxRate.kind == "free"))
                  .all())
    assert all(v["value"] == round(closes[v["period"]]) for v in usd)
    # a range: from / at most a year back / not in the future
    part = get(c, "/api/game/outcomes?from=1405/09/10")
    assert part["targets"][0]["values"][0]["period"] == "1405/09/07"  # the week of «from»
    assert part["targets"][2]["values"][0]["period"] == "1405/09/10"
    for bad in ("1405/09/17", "1404/09/01", "nope"):
        assert c.get(f"/api/game/outcomes?from={bad}").status_code == 422, bad


def test_outcomes_final_across_the_tehran_week_boundary(game_db, frozen):  # noqa: F811
    c = player()

    def week_row(day: str, hh: int, mm: int) -> dict:
        frozen(at_tehran(day, hh, mm))
        o = get(c, "/api/game/outcomes?from=1405/09/07")
        return next(v for v in o["targets"][0]["values"] if v["period"] == "1405/09/07")

    assert week_row("1405/09/13", 23, 59)["final"] is False   # Friday night, Tehran
    assert week_row("1405/09/14", 0, 1)["final"] is True      # Saturday has begun
    # 20:31 UTC on Friday is already Saturday in Tehran (UTC+3:30)
    frozen("2026-12-04T20:31:00Z")
    o = get(c, "/api/game/outcomes?from=1405/09/07")
    assert o["targets"][0]["values"][0]["final"] is True
    frozen("2026-12-04T20:29:00Z")
    o = get(c, "/api/game/outcomes?from=1405/09/07")
    assert o["targets"][0]["values"][0]["final"] is False

    def usd_row(day: str, hh: int, mm: int) -> dict:
        frozen(at_tehran(day, hh, mm))
        o = get(c, "/api/game/outcomes?from=1405/09/10")
        return next(v for v in o["targets"][2]["values"] if v["period"] == "1405/09/12")

    assert usd_row("1405/09/12", 23, 59)["final"] is False
    assert usd_row("1405/09/13", 0, 0)["final"] is True


# --- notifications -----------------------------------------------------------------

def test_top_opportunity_notifications(game_db, frozen):  # noqa: F811
    c = player()
    # 1405/08 is complete from 1405/09/01: its items first reach the top that day
    frozen(at_tehran("1405/09/02", 10))
    b = get(c, "/api/game/content")
    opp = [n for n in b["notifications"] if n["kind"] == "top_opportunity"]
    assert opp, b["notifications"]
    for n in opp:
        assert n["id"] == "opp-" + n["opportunity_id"] and n["source"] is None
        assert n["at"] == clock.iso(clock.day_start("1405/09/01"))
        assert n["title_fa"] and n["body_fa"]
    since = clock.iso(clock.day_start("1405/09/01") + timedelta(minutes=1))
    assert get(c, f"/api/game/content?since={since}")["notifications"] == []
    assert c.get("/api/game/content?since=yesterday").status_code == 422
    # a collector run that day: the notice is dated at the run (and the content is new)
    s = game_db
    run_end = clock.day_start("1405/09/02") + timedelta(hours=3)
    s.add(CollectorRun(collector="ime", status="ok", rows=1, started_at=run_end,
                       finished_at=run_end))
    s.commit()
    frozen(at_tehran("1405/09/03", 9))
    later = get(c, "/api/game/content")
    assert {n["id"] for n in later["notifications"] if n["kind"] == "top_opportunity"} == \
        {n["id"] for n in opp}
    frozen(at_tehran("1405/09/05", 10))  # more than 3 days on top: no longer news
    b = get(c, "/api/game/content")
    assert not [n for n in b["notifications"] if n["kind"] == "top_opportunity"]


def test_stale_data_gives_warnings_not_errors(game_db, frozen):  # noqa: F811
    c = player()
    frozen(at_tehran("1405/09/30", 10))  # IME and the dollar last on 1405/09/15
    b = get(c, "/api/game/content")
    assert set(b["stale_sources"]) == {"ime", "fx"}
    assert b["brief"]["cards"][0]["kind"] == "warning"
    warn = {n["source"]: n for n in b["notifications"] if n["kind"] == "data_warning"}
    assert set(warn) == {"ime", "fx"}
    assert warn["ime"]["id"] == "warn-ime-1405/09/15"
    assert warn["ime"]["at"] == clock.iso(clock.day_start("1405/09/23"))  # 7 days, then stale
    assert warn["fx"]["at"] == clock.iso(clock.day_start("1405/09/20"))   # 4 days
    assert get(c, "/api/game/outcomes")["targets"]


def test_new_collector_run_gives_new_content(game_db):  # noqa: F811
    s = game_db
    c = player()
    first = get(c, "/api/game/content")
    pid = s.scalar(select(Product.id).where(Product.code == "billet"))
    tpl = s.scalars(select(ImeTrade).where(ImeTrade.product_id == pid)
                    .order_by(ImeTrade.gdate.desc())).first()
    s.add(ImeTrade(**{col.name: getattr(tpl, col.name) for col in ImeTrade.__table__.columns
                      if col.name not in ("id", "report_pk", "gdate", "jdate")},
                   report_pk=tpl.report_pk + 10_000_000, gdate=date(2026, 12, 7),
                   jdate="1405/09/16"))
    s.add(CollectorRun(collector="ime", status="ok", rows=1,
                       started_at=datetime(2026, 12, 7, 8, 0, tzinfo=UTC),
                       finished_at=datetime(2026, 12, 7, 8, 30, tzinfo=UTC)))
    s.commit()  # no invalidate_cache(): a collector in another process does not call it
    again = get(c, "/api/game/content")
    assert again["data_as_of"]["ime"] == "1405/09/16" != first["data_as_of"]["ime"]
    assert again["targets"][0]["base_value"] != first["targets"][0]["base_value"]


def test_thin_and_empty_data(app_db, frozen):  # noqa: F811
    c = client()
    assert login(c, "vi").status_code == 200
    frozen("2026-12-07T09:00:00Z")
    b = get(c, "/api/game/content")
    assert set(b) == TOP and b["targets"]
    get(c, "/api/game/outcomes")
    s = app_db
    for model in (ImeTrade, FxRate):
        s.execute(delete(model))
    s.commit()
    invalidate_cache()
    b = get(c, "/api/game/content")
    assert b["data_as_of"]["ime"] is None and b["data_as_of"]["fx"] is None
    assert {"ime", "fx"} <= set(b["stale_sources"])
    assert all(t["base_value"] is None for t in b["targets"])
    assert not [q for q in all_questions(b) if q["skill"] == "fx"]
    o = get(c, "/api/game/outcomes")
    assert all(t["values"] == [] for t in o["targets"])
    assert s.scalar(select(func.count()).select_from(CollectorRun)) == 0
