"""The game's content: each day's brief, questions and prediction targets, and outcomes.

The server keeps nothing about a player. Everything a player does (answers, XP, streak,
calls, badges) stays in the app on the phone, which grades answers and resolves calls itself
by the rules in ``docs/api-contract.md`` («Game»). Here the material is generated from the
data alone, deterministically for a day and the data as of it; Tehran time decides the day
and a week runs Saturday–Friday (``core.clock``).

Modules:
- ``rules``: skill areas, round sizes, prediction targets, notification thresholds.
- ``market``: the data as of a day; ``templates``: question templates per skill area.
- ``quiz``: the day's pool, the week's placement and boss sets.
- ``brief``: the day's cards. ``predict``: targets and outcomes. ``notify``: data-driven
  notifications.
- ``content``: the two endpoints (``api.routes_game``), with an in-process cache.
"""
