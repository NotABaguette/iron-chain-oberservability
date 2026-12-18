"""Opportunities ("deals"): ``GET /api/opportunities`` (any logged-in user)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from orechain.api.deps import current_user, get_db, v_enum
from orechain.metrics import opportunities as m_opp

router = APIRouter(dependencies=[Depends(current_user)])


@router.get("/opportunities")
def opportunities(family: str | None = Query(None), limit: int | None = Query(None),
                  db: Session = Depends(get_db)) -> dict:
    fam = v_enum(family, m_opp.FAMILIES, "خانواده فرصت") if family else None
    n = m_opp.DEFAULT_LIMIT if limit is None else limit
    if not 1 <= n <= m_opp.MAX_LIMIT:
        raise HTTPException(422, f"limit باید بین ۱ و {m_opp.MAX_LIMIT} باشد.")
    return m_opp.opportunities(db, family=fam, limit=n)
