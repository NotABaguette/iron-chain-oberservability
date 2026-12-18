"""Game content (any logged-in user, viewers included). Read-only: the player's answers,
calls, XP and badges stay on the phone, and these requests carry nothing about the player.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from orechain.api.deps import current_user, get_db, v_day
from orechain.game import content as game

router = APIRouter(prefix="/game", dependencies=[Depends(current_user)])


@router.get("/content")
def content(day: str | None = Query(None), since: str | None = Query(None),
            db: Session = Depends(get_db)) -> dict:
    d = v_day(day, "روز") if day else None
    return game.content(db, d, game.parse_since(since))


@router.get("/outcomes")
def outcomes(start: str | None = Query(None, alias="from"),
             db: Session = Depends(get_db)) -> dict:
    d = v_day(start, "تاریخ from") if start else None
    return game.outcomes(db, d)
