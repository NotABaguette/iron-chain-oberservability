"""The day's questions: the pool, the week's placement set and the week's boss.

Pure functions of the market data as of a day (``market.snapshot``) and that day; nothing
about a player goes in. The app picks its daily three from the pool and grades locally, so
each question carries its ``answer``.

- ``pool``: up to 3 questions per skill area and difficulty that the day's data supports,
  spread over the area's templates of that difficulty (round robin), each about a different
  subject.
- ``placement``: one question per skill area, difficulty 1 and 2 alternating (prices 1,
  ratios 2, margins 1, companies 2, fx 1; the other difficulty when the first has no data),
  from the data as of the week's Saturday, so it is the same all week.
- ``boss``: 5 difficulty-3 questions for the week, from the data as of its Saturday: one per
  area that has one, then more from the areas that do; no question chart.

Each generator is seeded with ``sha256(kind | day-or-week | area | difficulty | template |
try)``. ``concept`` (``skill.template`` plus ``.subject`` unless the subject is the answer)
does not depend on the day, so the app can bring a missed concept back with new data.
"""
from __future__ import annotations

import hashlib
import random

from orechain.game import rules, templates

# templates whose subject is the correct answer ("which one…"): never in ``concept``
SUBJECT_IS_ANSWER = frozenset({"moved_most", "nearest_band", "top_spread", "volume_leader"})


def seeded(*parts: object) -> random.Random:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()
    return random.Random(int(h[:16], 16))


ID_PREFIX = {"pool": "q", "placement": "p", "boss": "b"}


def question_id(kind: str, period: str, spec: dict) -> str:
    h = hashlib.sha256(f"{kind}|{period}|{spec['template']}|{spec['difficulty']}|"
                       f"{spec['subject']}".encode()).hexdigest()
    return f"{ID_PREFIX[kind]}{h[:19]}"


def concept(spec: dict) -> str:
    c = f"{spec['skill']}.{spec['template']}"
    if spec["subject"] and spec["template"] not in SUBJECT_IS_ANSWER:
        c += f".{spec['subject']}"
    return c


def question(kind: str, period: str, spec: dict, chart: bool = True) -> dict:
    """The contract's Question (``answer`` included; additive ``opportunity_id``)."""
    d = spec["difficulty"]
    return {"id": question_id(kind, period, spec), "skill": spec["skill"], "difficulty": d,
            "template": spec["template"], "concept": concept(spec),
            "prompt_fa": spec["prompt_fa"], "options": spec["options"],
            "time_limit_s": rules.TIME_LIMIT_S[d], "chart": spec["chart"] if chart else None,
            "answer": {"choice": spec["correct"], "explanation_fa": spec["explanation_fa"],
                       "chart": spec["reveal_chart"], "provenance": spec["provenance"]},
            "opportunity_id": spec["opportunity_id"]}


def _variants(mk: dict, entry, kind: str, period: str, seen: set, want: int) -> list[dict]:
    """Up to ``want`` specs of one template, each about a subject not in ``seen``."""
    name, area, d, fn = entry
    out: list[dict] = []
    for attempt in range(rules.POOL_TRIES):
        if len(out) >= want:
            break
        rng = seeded(kind, period, area, d, name, attempt)
        avoid = {s for t, s in seen if t == name}
        spec = fn(mk, rng, d, {"avoid_subjects": avoid})
        if spec is not None and (spec["template"], spec["subject"]) not in seen:
            seen.add((spec["template"], spec["subject"]))
            out.append(spec)
    return out


def _round_robin(mk: dict, entries: list, kind: str, period: str, seen: set,
                 want: int) -> list[dict]:
    """``want`` specs spread over ``entries``: one per template in turn, then more."""
    queues = [_variants(mk, e, kind, period, seen, want) for e in entries]
    out: list[dict] = []
    while len(out) < want and any(queues):
        for q in queues:
            if q and len(out) < want:
                out.append(q.pop(0))
    return out


def pool(mk: dict, day: str) -> list[dict]:
    seen: set = set()
    out = []
    for area in rules.AREAS:
        for d in (1, 2, 3):
            entries = templates.templates_for(area, d, d)
            for spec in _round_robin(mk, entries, "pool", day, seen,
                                     rules.POOL_PER_AREA_DIFFICULTY):
                out.append(question("pool", day, spec))
    return out


def placement(mk: dict, week: str) -> list[dict]:
    seen: set = set()
    out = []
    for i, area in enumerate(rules.AREAS):
        first = 1 if i % 2 == 0 else 2
        for d in (first, 3 - first):
            specs = _round_robin(mk, templates.templates_for(area, d, d), "placement", week,
                                 seen, 1)
            if specs:
                out.append(question("placement", week, specs[0]))
                break
    return out


def boss(mk: dict, week: str) -> list[dict]:
    seen: set = set()
    per_area = {area: _round_robin(mk, templates.templates_for(area, 3, 3), "boss", week,
                                   seen, rules.BOSS_QUESTIONS) for area in rules.AREAS}
    picked: list[dict] = []
    while len(picked) < rules.BOSS_QUESTIONS and any(per_area.values()):
        for area in rules.AREAS:
            if per_area[area] and len(picked) < rules.BOSS_QUESTIONS:
                picked.append(per_area[area].pop(0))
    return [question("boss", week, s, chart=False) for s in picked]
