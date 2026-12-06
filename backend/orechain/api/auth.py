"""Session login/logout/me with a simple in-memory throttle on failed logins.

Throttle: after ``MAX_FAILURES`` failed attempts for one username within
``WINDOW_SECONDS``, further attempts for that username get 429 until the window passes.
"""
from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.api.deps import CurrentUser, current_user, get_db
from orechain.core.security import hash_password, verify_password
from orechain.models import User

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60

router = APIRouter()


class Throttle:
    def __init__(self, max_failures: int = MAX_FAILURES, window: float = WINDOW_SECONDS):
        self.max, self.window = max_failures, window
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        items = [t for t in self._fails.get(key, []) if now - t < self.window]
        if items:
            self._fails[key] = items
        else:
            self._fails.pop(key, None)
        return items

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key, time.monotonic())) >= self.max

    def fail(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._fails[key] = [*self._recent(key, now), now]

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._fails.clear()
            else:
                self._fails.pop(key, None)


THROTTLE = Throttle()
_DUMMY_HASH: str | None = None


def _dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("not-a-real-password")
    return _DUMMY_HASH


class LoginBody(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(body: LoginBody, request: Request, db: Session = Depends(get_db)) -> dict:
    key = body.username.strip().lower()
    if THROTTLE.blocked(key):
        raise HTTPException(429, "تلاش‌های ناموفق زیاد بود؛ چند دقیقه بعد دوباره امتحان کنید.")
    user = db.scalar(select(User).where(User.username == body.username.strip()))
    ok = verify_password(body.password, user.password_hash if user else _dummy_hash())
    if not user or not ok:
        THROTTLE.fail(key)
        raise HTTPException(401, "نام کاربری یا گذرواژه نادرست است.")
    if not user.active:
        raise HTTPException(403, "این حساب کاربری غیرفعال است.")
    THROTTLE.clear(key)
    request.session.clear()
    request.session["uid"] = user.id
    return {"username": user.username, "role": user.role}


@router.post("/logout")
def logout(request: Request, user: CurrentUser = Depends(current_user)) -> dict:
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)) -> dict:
    return {"username": user.username, "role": user.role}
