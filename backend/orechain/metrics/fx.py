"""Free-market USD vs NIMA series (``GET /api/fx``)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from orechain.metrics.common import cached, fx_frame, fx_monthly, grid_for, num


@cached
def fx_series(session: Session, grain: str, frm: str | None, to: str | None) -> dict:
    if grain == "month":
        free, nima = fx_monthly(session, "free"), fx_monthly(session, "nima")
        x = grid_for(list(free) + list(nima), frm, to)
    else:
        f, n = fx_frame(session, "free"), fx_frame(session, "nima")
        free = dict(zip(f["jdate"], f["close"].astype(float))) if not f.empty else {}
        nima = dict(zip(n["jdate"], n["close"].astype(float))) if not n.empty else {}
        x = sorted(d for d in set(free) | set(nima)
                   if (not frm or d[:7] >= frm) and (not to or d[:7] <= to))
    fr = [num(free.get(k), 0) for k in x]
    ni = [num(nima.get(k), 0) for k in x]
    gap = [num((a / b - 1) * 100, 2) if a is not None and b else None for a, b in zip(fr, ni)]
    return {"x": x, "series": [
        {"key": "free", "name_fa": "دلار آزاد", "data": fr},
        {"key": "nima", "name_fa": "دلار نیما", "data": ni},
        {"key": "gap_pct", "name_fa": "فاصله آزاد و نیما (٪)", "data": gap},
    ]}
