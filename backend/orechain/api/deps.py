"""Request dependencies: DB session, current user, role checks, input validators, audit."""
from __future__ import annotations

import ipaddress
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.db import get_sessionmaker
from orechain.core.jalali import format_ym, parse_jdate, parse_ym
from orechain.metrics.common import invalidate_cache
from orechain.models import AuditLog, Product, User

DEV_USERNAME = "dev"


@dataclass(frozen=True)
class CurrentUser:
    id: int | None
    username: str
    role: str


def is_loopback(host: str | None) -> bool:
    if not host:
        return False
    h = host.strip().strip("[]").lower()
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def get_db() -> Iterator[Session]:
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def current_user(request: Request, db: Session = Depends(get_db)) -> CurrentUser:
    if getattr(request.app.state, "dev_no_auth", False):
        return CurrentUser(None, DEV_USERNAME, "editor")
    uid = request.session.get("uid")
    if not uid:
        raise HTTPException(401, "ابتدا وارد شوید.")
    user = db.get(User, uid)
    if user is None or not user.active:
        request.session.clear()
        raise HTTPException(401, "نشست شما معتبر نیست؛ دوباره وارد شوید.")
    return CurrentUser(user.id, user.username, user.role)


def require_editor(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if user.role != "editor":
        raise HTTPException(403, "این بخش فقط برای کاربران ویرایشگر است.")
    return user


def record_write(db: Session, user: CurrentUser, action: str, detail: str | None = None) -> None:
    """Add an audit row, commit, and drop cached metrics."""
    db.add(AuditLog(username=user.username, action=action, detail=detail,
                    at=datetime.now(UTC)))
    db.commit()
    invalidate_cache()


# --- validators (Persian messages) ---------------------------------------------------

def bad(detail: str, status: int = 422) -> HTTPException:
    return HTTPException(status, detail)


def v_ym(value: str | None, name: str = "ماه", required: bool = False) -> str | None:
    if value is None or str(value).strip() == "":
        if required:
            raise bad(f"{name} لازم است (مثلاً 1405/08).")
        return None
    try:
        return format_ym(*parse_ym(value))
    except ValueError:
        raise bad(f"{name} نامعتبر است: «{value}» (قالب درست: 1405/08).") from None


def v_day(value: str | None, name: str = "تاریخ") -> str:
    try:
        d = parse_jdate(str(value))
    except (ValueError, TypeError):
        raise bad(f"{name} نامعتبر است: «{value}» (قالب درست: 1405/08/30).") from None
    return f"{d.year:04d}/{d.month:02d}/{d.day:02d}"


def v_enum(value: str | None, allowed: tuple[str, ...], name: str, default: str | None = None
           ) -> str:
    if value is None or value == "":
        if default is not None:
            return default
        raise bad(f"{name} لازم است؛ مقدارهای مجاز: {', '.join(allowed)}.")
    if value not in allowed:
        raise bad(f"{name} نامعتبر است: «{value}»؛ مقدارهای مجاز: {', '.join(allowed)}.")
    return value


def product_codes(db: Session) -> list[str]:
    return list(db.scalars(select(Product.code).order_by(Product.sort_order, Product.id)))


def v_product(db: Session, code: str | None, name: str = "محصول") -> str:
    if not code:
        raise bad(f"{name} لازم است.")
    if code not in product_codes(db):
        raise bad(f"کد {name} نامعتبر است: «{code}».")
    return code


def v_products(db: Session, csv: str | None) -> tuple[str, ...]:
    if not csv:
        return ()
    codes = product_codes(db)
    out = []
    for c in csv.split(","):
        c = c.strip()
        if not c:
            continue
        if c not in codes:
            raise bad(f"کد محصول نامعتبر است: «{c}».")
        if c not in out:
            out.append(c)
    return tuple(out)


def product_id(db: Session, code: str) -> int:
    pid = db.scalar(select(Product.id).where(Product.code == code))
    if pid is None:
        raise bad(f"کد محصول نامعتبر است: «{code}».")
    return pid
