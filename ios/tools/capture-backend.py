#!/usr/bin/env python3
"""Captures real backend responses for the iPhone app's demo mode and its tests.

It runs the FastAPI backend of this checkout on a COPY of a data folder (the tracked data/ is never
opened for writing), with the clock frozen at --now, logs in as a throw-away viewer and saves:

  ios/IronChain/Resources/DemoData/game.json   demo mode's game and mobile endpoints, keyed by
      Endpoint.cacheKey ("/game/content?day=1405/09/16", "/game/outcomes", "/opportunities",
      "/quality") plus `_provenance` (canonical ProvRef query string → /api/provenance response),
      `_now` (the frozen clock; the demo clock starts there) and `_player` (a sample player in the
      app's own GameState format, with calls that resolve against the captured outcomes)
  ios/IronChain/Resources/DemoData/demo.json   (with --demo-json) the read endpoints of the other
      pages, under the keys of tools/gen-demo-data.mjs, so the whole demo shows one data snapshot;
      `me` and `admin_*` are kept from the existing file (no real user names in the app)
  ios/IronChainTests/Fixtures/backend/*.json   one response per shape for the decoding tests

Usage:
  python3 ios/tools/capture-backend.py --data /path/to/data --work /tmp/capture \\
      [--python backend/.venv/bin/python] [--now 2026-12-07T09:00:00Z] [--days 7] [--demo-json]
The server it starts is stopped by its PID when the capture ends (also on errors).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
DEMO_DIR = ROOT / "ios" / "IronChain" / "Resources" / "DemoData"
FIX_DIR = ROOT / "ios" / "IronChainTests" / "Fixtures" / "backend"
USER, PASSWORD = "capture-viewer", "capture-viewer-pass"


# --------------------------------------------------------------------------- Jalali dates

def g2j(gy: int, gm: int, gd: int):
    """Gregorian → Jalali (the 33-year arithmetic rule, exact for 1300–1500)."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + g_d_m[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        return jy, 1 + days // 31, 1 + days % 31
    return jy, 7 + (days - 186) // 30, 1 + (days - 186) % 30


def j2g(jy: int, jm: int, jd: int):
    """Jalali → Gregorian."""
    jy += 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd + \
        ((jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186)
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    months = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 12 and gd > months[gm]:
        gd -= months[gm]
        gm += 1
    return gy, gm + 1, gd


def jday(s: str) -> int:
    """Jalali "1405/09/16" → a day number (proleptic Gregorian ordinal)."""
    from datetime import date
    y, m, d = (int(p) for p in s.split("/"))
    return date(*j2g(y, m, d)).toordinal()


def jstr(n: int) -> str:
    from datetime import date
    g = date.fromordinal(n)
    y, m, d = g2j(g.year, g.month, g.day)
    return f"{y:04d}/{m:02d}/{d:02d}"



# --------------------------------------------------------------------------- the demo player

def weekday(s: str) -> int:
    """0 = Saturday … 6 = Friday (the contract's weekday)."""
    from datetime import date
    return (date.fromordinal(jday(s)).weekday() + 2) % 7


def week_start(s: str) -> str:
    return jstr(jday(s) - weekday(s))


def tehran_iso(day: str, hh: int = 0, mm: int = 0, ss: int = 0) -> str:
    """A Tehran wall-clock time on a Jalali day, as UTC ISO (Tehran is UTC+03:30, no DST)."""
    from datetime import date, datetime, timedelta
    g = date.fromordinal(jday(day))
    t = datetime(g.year, g.month, g.day, hh, mm, ss) - timedelta(hours=3, minutes=30)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def player_seed(today: dict, outcomes: dict, opp: dict) -> dict:
    """A player mid-way through the week: level 2, a 6-day streak, two calls that won and one that
    lost against the captured outcomes (they resolve when the demo loads), one open call this week,
    and a missed concept due today. Keys are the app's GameState fields (camelCase)."""
    day0 = today["day"]
    names = {t["target"]: t for t in today.get("targets", [])}
    series = {s["target"]: s for s in outcomes.get("targets", [])}

    def finals(target: str) -> list:
        return [v for v in series.get(target, {}).get("values", []) if v.get("final") and v.get("value")]

    calls = {}

    def call(target: str, period: str, base: str, direction: str, stake: int, made: str, status: str = "open"):
        t = names.get(target, {})
        horizon = t.get("horizon") or ("day" if target == "usd_free" else "week")
        end = jstr(jday(base) + (1 if horizon == "day" else 7))
        cid = target + ":" + period
        calls[cid] = {
            "id": cid, "target": target, "nameFa": t.get("name_fa", target), "horizon": horizon, "unit": t.get("unit"),
            "flatBandPct": t.get("flat_band_pct") or (0.3 if horizon == "day" else 1.0), "period": period,
            "basePeriod": base, "week": week_start(base), "closesAt": tehran_iso(jstr(jday(end) - 1), 23, 59, 59),
            "direction": direction, "stake": stake, "baseValueAtCall": None, "madeAt": made, "updatedAt": made, "status": status,
        }

    weekly = [v["period"] for v in finals("billet_ime")]
    if len(weekly) >= 2:
        p, b = weekly[-1], weekly[-2]
        call("billet_ime", p, b, "up", 2, tehran_iso(jstr(jday(b) + 1), 9, 12))
        call("rebar_ime", p, b, "flat", 1, tehran_iso(jstr(jday(b) + 1), 9, 14))
    fx = [v["period"] for v in finals("usd_free")]
    pairs = [(fx[i - 1], fx[i]) for i in range(1, len(fx)) if jday(fx[i]) - jday(fx[i - 1]) == 1]
    if pairs:
        b, p = pairs[-1]
        call("usd_free", p, b, "down", 1, tehran_iso(b, 10, 5))
    open_t = names.get("rebar_ime")
    if open_t:
        call("rebar_ime", open_t["period"], open_t["base_period"], "up", 2, tehran_iso(jstr(jday(day0) - 1), 19, 40))

    days = {}
    played = [jstr(jday(day0) - i) for i in range(6, 0, -1)]
    xps = [38, 45, 30, 52, 41, 42]
    for d, xp in zip(played, xps):
        days[d] = {"day": d, "briefDone": True, "picked": [], "roundAnswered": 3, "callMade": d == played[-1],
                   "bonusClaimed": d == played[-1], "xp": xp, "correct": 2, "perfect": False}

    pool = today.get("pool", [])
    missed = {}
    q = next((q for q in pool if q.get("difficulty") == 1 and q.get("skill") == "ratios" and q.get("concept")), None)
    if q:
        missed[q["concept"]] = {"concept": q["concept"], "skill": "ratios", "missedDay": jstr(jday(day0) - 2),
                                "dueDay": day0, "times": 1}

    ratings = {"prices": 1046.0, "ratios": 968.0, "margins": 1012.0, "companies": 981.0, "fx": 1003.0}
    answered = {"prices": 7, "ratios": 6, "margins": 5, "companies": 5, "fx": 4}
    correct = {"prices": 5, "ratios": 3, "margins": 4, "companies": 3, "fx": 3}
    history = []
    for i, d in enumerate(played):
        for area, r in ratings.items():
            history.append({"day": d, "area": area, "rating": round(r - (len(played) - 1 - i) * (3 if r > 1000 else -2), 1)})

    first_made = min((c["madeAt"] for c in calls.values()), default=tehran_iso(played[0], 9))
    return {
        "xp": 248, "streak": 6, "bestStreak": 9, "freezes": 1, "lastPlayedDay": played[-1], "placementDone": True,
        "skills": {a: {"rating": ratings[a], "answered": answered[a], "correct": correct[a]} for a in ratings},
        "answers": {}, "missed": missed, "days": days, "bosses": {}, "calls": calls,
        "badges": {"first_call": first_made, "streak_7": tehran_iso(jstr(jday(day0) - 20), 9, 30)},
        "opportunitiesOpened": [i["id"] for i in opp.get("items", [])[:2]], "recapShown": [], "skillHistory": history,
        "weekPoints": {week_start(jstr(jday(day0) - 14)): 120, week_start(jstr(jday(day0) - 7)): 96, week_start(day0): 42},
        "records": {"bestStreak": 9, "perfectRounds": 2, "bossesBeaten": 0, "bestCallRun": 1, "currentCallRun": 0,
                    "bestDayXP": 62},
        "createdAt": tehran_iso(jstr(jday(day0) - 25), 8, 0), "updatedAt": tehran_iso(played[-1], 21, 10),
    }


# --------------------------------------------------------------------------- HTTP client

class Client:
    def __init__(self, base: str):
        self.base = base
        self.cookie: str | None = None

    def call(self, method: str, path: str, query: dict | None = None, body: dict | None = None):
        q = {k: v for k, v in (query or {}).items() if v not in (None, "")}
        url = self.base + "/api" + path + ("?" + urllib.parse.urlencode(sorted(q.items())) if q else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.cookie:
            req.add_header("Cookie", self.cookie)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                status, raw, headers = r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            status, raw, headers = e.code, e.read(), e.headers
        for c in headers.get_all("Set-Cookie") or []:
            self.cookie = c.split(";", 1)[0]
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            payload = raw.decode("utf-8", "replace")
        return status, payload

    def get(self, path: str, **query):
        status, payload = self.call("GET", path, query)
        if status != 200:
            raise RuntimeError(f"GET {path} {query} → {status}: {payload}")
        return payload


def cache_key(path: str, query: dict | None = None) -> str:
    """Endpoint.cacheKey in the app: path + sorted raw k=v pairs (empty values dropped)."""
    q = {k: str(v) for k, v in (query or {}).items() if v not in (None, "")}
    return path + ("?" + "&".join(f"{k}={q[k]}" for k in sorted(q)) if q else "")


def ref_key(ref: dict) -> str:
    """ProvRef.queryString in the app: keys sorted, null/empty values dropped."""
    def text(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)
    f = {k: text(v) for k, v in ref.items() if v not in (None, "")}
    return "&".join(f"{k}={f[k]}" for k in sorted(f))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --------------------------------------------------------------------------- capture

def walk_refs(obj, out: list):
    """Every ProvRef-shaped object (a dict with `kind` and a provenance-ish parent key)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("provenance", "ref") and isinstance(v, dict) and "kind" in v:
                out.append(v)
            elif k == "provenance" and isinstance(v, list):
                out.extend(x for x in v if isinstance(x, dict) and "kind" in x)
            walk_refs(v, out)
    elif isinstance(obj, list):
        for x in obj:
            walk_refs(x, out)


def write(path: Path, obj, indent=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":"))
    print("wrote", path.relative_to(ROOT), path.stat().st_size, "bytes")


def capture(c: Client, args) -> None:
    game: dict = {"_about": "Real backend responses (data snapshot, clock " + args.now + "), captured by "
                            "ios/tools/capture-backend.py; keyed by the app's Endpoint.cacheKey."}
    fixtures: dict = {}

    meta = c.get("/meta")
    today = c.get("/game/content")
    day0 = today["day"]
    days = [jstr(jday(day0) - i) for i in range(args.days)][::-1]
    contents = {}
    for d in days:
        contents[d] = c.get("/game/content", day=d)
        game[cache_key("/game/content", {"day": d})] = contents[d]
    game[cache_key("/game/content")] = today
    print("content days:", days, "pool sizes:", [len(contents[d]["pool"]) for d in days])

    outcomes = c.get("/game/outcomes")
    game[cache_key("/game/outcomes")] = outcomes
    first = days[0]
    o2 = c.get("/game/outcomes", **{"from": jstr(jday(first) - 7 * 26)})
    game[cache_key("/game/outcomes", {"from": jstr(jday(first) - 7 * 26)})] = o2

    opp = c.get("/opportunities", limit=100)
    game[cache_key("/opportunities")] = opp
    quality = c.get("/quality")
    game[cache_key("/quality")] = quality

    # Provenance: every reference the game and the deals show, plus one per evidence type.
    refs: list = []
    walk_refs(list(contents.values()) + [opp], refs)
    last_ym = meta["months"]["max"]
    samples = {
        "price": {"kind": "price", "product": "rebar", "source": "ime", "ym": prev_ym(last_ym)},
        "price_day": {"kind": "price", "product": "billet", "source": "ime", "day": today["data_as_of"].get("ime") or day0},
        "codal": {"kind": "codal", "ticker": "فخوز", "ym": today["data_as_of"].get("codal") or prev_ym(last_ym), "product": "billet"},
        "fx": {"kind": "fx", "fx": "free", "day": today["data_as_of"].get("fx") or day0},
        "fx_month": {"kind": "fx", "fx": "free", "ym": prev_ym(last_ym)},
        "ratio": {"kind": "ratio", "product": "rebar", "ref": "codal_domestic", "source": "ime", "ym": prev_ym(last_ym)},
        "margin": {"kind": "margin", "link": "dri_to_billet", "method": "norm", "source": "ime", "ym": prev_ym(last_ym)},
        "manual_bazaar": {"kind": "price", "product": "rebar", "source": "bazaar", "ym": prev_ym(last_ym)},
        "manual_global": {"kind": "price", "product": "billet", "source": "global", "ym": prev_ym(last_ym)},
    }
    refs.extend(samples.values())
    prov: dict = {}
    by_type: dict = {}
    for r in refs:
        k = ref_key(r)
        if k in prov:
            continue
        status, p = c.call("GET", "/provenance", {kk: vv for kk, vv in r.items() if vv not in (None, "")})
        if status == 200:
            prov[k] = p
            t = (p.get("evidence") or {}).get("type") or "none"
            by_type.setdefault(t + ":" + p.get("kind", ""), p)
        elif status == 404:
            fixtures.setdefault("error_404_provenance", p)
        else:
            print("provenance", k, "→", status, p, file=sys.stderr)
    game["_provenance"] = prov
    game["_now"] = args.now
    game["_player"] = player_seed(today, outcomes, opp)
    print("provenance:", len(prov), "values; evidence types:", sorted(by_type))

    # Errors with the server's own wording.
    future = jstr(jday(day0) + 3)
    st, e422 = c.call("GET", "/game/content", {"day": future})
    if st == 422:
        fixtures["error_422_game_day"] = e422
    st, e422v = c.call("GET", "/opportunities", {"limit": "0"})
    if st == 422:
        fixtures["error_422_validation"] = e422v

    write(DEMO_DIR / "game.json", game)

    # Fixtures: one per shape, plus a tolerant variant with values the app does not know yet.
    fixtures["game_content"] = today
    sat = next((contents[d] for d in days if contents[d].get("weekday") == 0), None)
    if sat:
        fixtures["game_content_saturday"] = sat
    fixtures["game_outcomes"] = outcomes
    fixtures["opportunities"] = opp
    fixtures["quality"] = quality
    pick = {
        "provenance_price": "ime_trades:price",
        "provenance_codal": "codal_letter:codal",
        "provenance_fx": "fx_days:fx",
        "provenance_manual": "manual:price",
        "provenance_ratio": "computed:ratio",
        "provenance_margin": "computed:margin",
    }
    for name, t in pick.items():
        if t in by_type:
            fixtures[name] = by_type[t]
        else:
            print("no provenance sample for", t, file=sys.stderr)
    fixtures["game_content_tolerant"] = tolerant(today)
    q2 = copy.deepcopy(quality)
    q2["audit"] = None
    q2["overall"] = "degraded"
    if q2.get("sources"):
        q2["sources"][0].setdefault("issues", []).append({"level": "critical", "code": "new_code", "message_fa": "کد تازه", "detail": None})
    fixtures["quality_no_audit"] = q2
    for name, obj in fixtures.items():
        write(FIX_DIR / (name + ".json"), obj, indent=1)

    if args.demo_json:
        capture_demo_json(c, meta)


def prev_ym(ym: str) -> str:
    y, m = (int(p) for p in ym.split("/"))
    y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return f"{y:04d}/{m:02d}"


def tolerant(content: dict) -> dict:
    """The real content with additions a newer server might send."""
    t = copy.deepcopy(content)
    t["extra_section"] = {"anything": 1}
    cards = t["brief"]["cards"]
    if len(cards) > 1:
        cards[1]["kind"] = "heatmap"
        cards[1]["tone"] = "sparkle"
    cards.append({"id": 77, "kind": "poll", "title_fa": "نظرسنجی", "line_fa": None, "value": None, "unit": "lots",
                  "change_pct": None, "tone": "neutral", "spark": None, "extra": {"new_field": [1, 2]},
                  "provenance": None, "opportunity_id": None, "future_field": True})
    if t["pool"]:
        t["pool"][0]["skill"] = "weather"
        t["pool"][0]["difficulty"] = 4
        t["pool"].append({"id": "q_bad", "prompt_fa": "بدون گزینه", "options": "not-a-list"})
    if t["targets"]:
        t["targets"][0]["horizon"] = "month"
    t["notifications"].append({"id": 9, "kind": "streak_reminder", "title_fa": "یادآوری", "body_fa": None, "at": None})
    t["boss"] = []
    return t


def capture_demo_json(c: Client, meta: dict) -> None:
    """Regenerates demo.json from the backend under gen-demo-data.mjs's keys."""
    old = json.load(open(DEMO_DIR / "demo.json", encoding="utf-8"))
    files: dict = {"meta": meta, "me": old.get("me", {"username": "demo", "role": "editor"})}
    products = ",".join(p["code"] for p in meta["products"])
    mx = meta["months"]["max"]
    year_back = f"{int(mx[:4]) - 1:04d}{mx[4:]}"
    sources = ["ime", "codal", "bazaar", "global"]
    refs = ["codal_domestic", "codal_export", "codal_blend", "ime_billet"]
    for s in sources:
        for r in refs:
            for m in ["norm", "actual"]:
                for u in ["rial", "usd"]:
                    files[f"overview_{s}_{r}_{m}_{u}"] = c.get("/overview", source=s, ref=r, method=m, unit=u)
    for s in sources:
        for u in ["rial", "usd"]:
            files[f"prices_{s}_{u}_month"] = c.get("/series/prices", products=products, source=s, unit=u, grain="month")
            files[f"prices_{s}_{u}_day"] = c.get("/series/prices", products=products, source=s, unit=u, grain="day", **{"from": year_back})
    files["fx_month"] = c.get("/fx", grain="month")
    files["fx_day"] = c.get("/fx", grain="day", **{"from": year_back})
    for s in sources:
        for r in refs:
            files[f"ratios_ref_{s}_{r}"] = c.get("/ratios/ref", source=s, ref=r)
    for s in sources:
        for m in ["norm", "actual"]:
            for u in ["rial", "usd"]:
                files[f"margins_{s}_{m}_{u}"] = c.get("/margins", source=s, method=m, unit=u)
    for p in meta["products"]:
        files["balance_" + p["code"]] = c.get("/balance", product=p["code"])
    files["codal_billet"] = c.get("/codal/billet")
    for i, co in enumerate(meta.get("companies", [])):
        files[f"codal_company_{i}"] = c.get("/codal/company", ticker=co["ticker"])
    files["codal_letters"] = c.get("/codal/letters")
    for k, v in old.items():
        if k.startswith("admin_"):
            files[k] = v
    write(DEMO_DIR / "demo.json", files)
    print("demo.json:", len(files), "responses")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(ROOT / "data"), help="data folder to copy (never written)")
    ap.add_argument("--work", required=True, help="scratch folder for the copy and the server log")
    ap.add_argument("--python", default=str(BACKEND / ".venv" / "bin" / "python"), help="the backend's Python")
    ap.add_argument("--now", default="2026-12-07T09:00:00Z", help="frozen server clock (ORECHAIN_NOW)")
    ap.add_argument("--days", type=int, default=7, help="content days to capture, ending today")
    ap.add_argument("--demo-json", action="store_true", help="also regenerate demo.json from the backend")
    args = ap.parse_args()

    work = Path(args.work).resolve()
    data = work / "data"
    if data.exists():
        shutil.rmtree(data)
    work.mkdir(parents=True, exist_ok=True)
    shutil.copytree(args.data, data)
    env = {k: v for k, v in os.environ.items() if not k.startswith("ORECHAIN_")}
    env.update(ORECHAIN_DATA_DIR=str(data), ORECHAIN_NOW=args.now, PYTHONPATH=str(BACKEND),
               ORECHAIN_SESSION_SECRET="capture-only-secret")

    add = subprocess.run([args.python, "-m", "orechain", "user", "add", USER, "--role", "viewer"], cwd=BACKEND, env=env,
                         input=f"{PASSWORD}\n{PASSWORD}\n", text=True, capture_output=True, start_new_session=True)
    if add.returncode != 0 and "exists" not in add.stderr:
        print(add.stdout, add.stderr, file=sys.stderr)
        return 1

    port = free_port()
    log = open(work / "server.log", "w")
    proc = subprocess.Popen([args.python, "-m", "orechain", "serve", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    print("server pid", proc.pid, "port", port)
    try:
        c = Client(f"http://127.0.0.1:{port}")
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError("server exited; see " + str(work / "server.log"))
            try:
                st, _ = c.call("GET", "/me")
                if st in (200, 401):
                    break
            except (urllib.error.URLError, ConnectionError, OSError):
                pass
            time.sleep(0.5)
        st, me = c.call("POST", "/login", body={"username": USER, "password": PASSWORD})
        if st != 200:
            raise RuntimeError(f"login failed: {st} {me}")
        capture(c, args)
    finally:
        if proc.poll() is None:
            os.kill(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.kill(proc.pid, signal.SIGKILL)
                proc.wait()
        log.close()
        print("server", proc.pid, "stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
