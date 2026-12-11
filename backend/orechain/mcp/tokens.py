"""API tokens for ``POST /mcp``.

A token is ``"orc_" + secrets.token_urlsafe(32)``; it is shown once when created and only
its SHA-256 hex digest is stored (``api_token.token_hash``), so a lookup is by hash.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.api.deps import CurrentUser
from orechain.models import ApiToken, User

TOKEN_PREFIX = "orc_"
NAME_MAX = 64
TOUCH_INTERVAL = timedelta(minutes=1)  # last_used_at is written at most this often


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def create_token(session: Session, user: User, name: str) -> tuple[ApiToken, str]:
    """Add a token row for ``user`` (flushed, not committed); return it and the clear token."""
    name = (name or "").strip()
    if not name or len(name) > NAME_MAX:
        raise ValueError(f"token name must be 1-{NAME_MAX} characters")
    token = new_token()
    row = ApiToken(user_id=user.id, name=name, token_hash=hash_token(token),
                   created_at=datetime.now(UTC))
    session.add(row)
    session.flush()
    return row, token


def _aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; they are stored in UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def verify_token(session: Session, token: str | None, touch: bool = True) -> CurrentUser | None:
    """The token's active user, or None (unknown, revoked, or user missing/inactive).

    With ``touch``, ``last_used_at`` is updated (at most once per ``TOUCH_INTERVAL``) and
    committed.
    """
    if not token:
        return None
    row = session.scalar(select(ApiToken).where(ApiToken.token_hash == hash_token(token)))
    if row is None or row.revoked_at is not None:
        return None
    user = session.get(User, row.user_id)
    if user is None or not user.active:
        return None
    if touch:
        now = datetime.now(UTC)
        last = _aware(row.last_used_at)
        if last is None or now - last >= TOUCH_INTERVAL:
            row.last_used_at = now
            session.commit()
    return CurrentUser(user.id, user.username, user.role)
