"""The numbers the server needs to generate game content (skill areas, round sizes, targets).

Scoring (XP, levels, ratings, streaks, chips, badges) is the app's: see the rules at the end
of «Game» in ``docs/api-contract.md``.
"""
from __future__ import annotations

AREAS = ("prices", "ratios", "margins", "companies", "fx")
AREA_FA = {"prices": "قیمت‌ها", "ratios": "نسبت‌ها", "margins": "حاشیه سود",
           "companies": "شرکت‌ها", "fx": "دلار"}

TIME_LIMIT_S = {1: 30, 2: 45, 3: 60}

# --- content -----------------------------------------------------------------------
POOL_PER_AREA_DIFFICULTY = 3   # questions per (skill area, difficulty) in the day's pool
POOL_TRIES = 6                 # generator tries per template for a new subject
BOSS_QUESTIONS = 5
MAX_DAYS_BACK = 30             # /content: how far back a missed day can be fetched
OUTCOMES_DEFAULT_WEEKS = 12    # /outcomes: default ``from``
OUTCOMES_MAX_DAYS = 366        # /outcomes: at most a year back

# --- prediction targets ------------------------------------------------------------
FLAT_BAND_PCT = {"week": 1.0, "day": 0.3}
TARGETS = {
    "billet_ime": {"name_fa": "شمش (بورس کالا)", "horizon": "week", "product": "billet",
                   "unlock_level": 1},
    "rebar_ime": {"name_fa": "میلگرد (بورس کالا)", "horizon": "week", "product": "rebar",
                  "unlock_level": 1},
    "usd_free": {"name_fa": "دلار آزاد", "horizon": "day", "fx": "free", "unlock_level": 1},
    "hrc_ime": {"name_fa": "ورق گرم (بورس کالا)", "horizon": "week", "product": "hrc",
                "unlock_level": 3},
    "concentrate_ime": {"name_fa": "کنسانتره (بورس کالا)", "horizon": "week",
                        "product": "concentrate", "unlock_level": 3},
}

# a week target is offered only when its weekly series is dense enough to call: IME benchmark
# trades in at least WEEKLY_TARGET_MIN_WEEKS of the WEEKLY_TARGET_LOOKBACK complete weeks before
# the current one (a thin series, e.g. a single-producer HRC, would mostly void calls)
WEEKLY_TARGET_LOOKBACK = 8
WEEKLY_TARGET_MIN_WEEKS = 6

# --- notifications -----------------------------------------------------------------
TOP_OPPORTUNITY_SCORE = 80
TOP_OPPORTUNITY_DAYS = 3       # an item that first reached the score in the last 3 days
