"""Session login/logout/me, password change, with a simple in-memory throttle on failures.

Throttle: after ``MAX_FAILURES`` failed attempts for one username within
``WINDOW_SECONDS``, further attempts for that username get 429 until the window passes.
Wrong current passwords on ``POST /api/me/password`` count separately (key ``pw:<name>``).
"""
from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.api.deps import CurrentUser, current_user, get_db, record_write
from orechain.core.security import MIN_PASSWORD, hash_password, verify_password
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


class PasswordBody(BaseModel):
    current: str
    new: str


@router.post("/me/password")
def change_password(body: PasswordBody, db: Session = Depends(get_db),
                    user: CurrentUser = Depends(current_user)) -> dict:
    """Change the logged-in user's own password. Other sessions of the user stay valid."""
    if user.id is None:
        raise HTTPException(400, "در حالت توسعه (بدون ورود) گذرواژه‌ای برای تغییر وجود ندارد.")
    key = f"pw:{user.username.lower()}"
    if THROTTLE.blocked(key):
        raise HTTPException(429, "تلاش‌های ناموفق زیاد بود؛ چند دقیقه بعد دوباره امتحان کنید.")
    row = db.get(User, user.id)
    if row is None or not verify_password(body.current, row.password_hash):
        THROTTLE.fail(key)
        raise HTTPException(403, "گذرواژهٔ فعلی نادرست است.")
    if len(body.new) < MIN_PASSWORD:
        raise HTTPException(422, f"گذرواژهٔ تازه باید دست‌کم {MIN_PASSWORD} نویسه باشد.")
    THROTTLE.clear(key)
    row.password_hash = hash_password(body.new)
    record_write(db, user, "user.password", f"{user.username} changed own password")
    return {"ok": True}
