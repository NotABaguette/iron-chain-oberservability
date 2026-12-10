"""Session login, roles, throttle and the dev-no-auth switch (temporary database)."""
from __future__ import annotations

import argparse

import pytest
from fastapi.testclient import TestClient
from test_metrics_fixtures import build_world

from orechain.api import auth
from orechain.api.app import DevNoAuthRefused, create_app, run
from orechain.core import config
from orechain.core.security import hash_password
from orechain.metrics import invalidate_cache
from orechain.models import User

PW = "correct-horse-1"


def make_users(s) -> None:
    s.add_all([User(username="ed", password_hash=hash_password(PW), role="editor", active=True),
               User(username="vi", password_hash=hash_password(PW), role="viewer", active=True),
               User(username="off", password_hash=hash_password(PW), role="editor",
                    active=False)])
    s.commit()


@pytest.fixture
def app_db(seeded_session):
    invalidate_cache()
    auth.THROTTLE.clear()
    build_world(seeded_session)
    make_users(seeded_session)
    yield seeded_session
    invalidate_cache()
    auth.THROTTLE.clear()


def client(dev: bool = False) -> TestClient:
    return TestClient(create_app(dev_no_auth=dev, host="127.0.0.1"))


def login(c: TestClient, user: str, pw: str = PW):
    return c.post("/api/login", json={"username": user, "password": pw})


def test_401_without_session(app_db):
    c = client()
    for path in ("/api/me", "/api/meta", "/api/overview", "/api/admin/tariffs",
                 "/api/series/prices"):
        r = c.get(path)
        assert r.status_code == 401, path
        assert isinstance(r.json()["detail"], str)
    assert c.post("/api/logout").status_code == 401


def test_login_me_logout(app_db):
    c = client()
    r = login(c, "ed")
    assert r.status_code == 200 and r.json() == {"username": "ed", "role": "editor"}
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert c.get("/api/me").json() == {"username": "ed", "role": "editor"}
    assert c.post("/api/logout").json() == {"ok": True}
    assert c.get("/api/me").status_code == 401


def test_bad_password_and_inactive(app_db):
    c = client()
    assert login(c, "ed", "wrong").status_code == 401
    assert login(c, "nobody", "wrong").status_code == 401
    r = login(c, "off")
    assert r.status_code == 403 and "غیرفعال" in r.json()["detail"]


def test_deactivated_user_session_ends(app_db):
    c = client()
    login(c, "vi")
    u = app_db.query(User).filter_by(username="vi").one()
    u.active = False
    app_db.commit()
    assert c.get("/api/me").status_code == 401


def test_throttle(app_db):
    c = client()
    for _ in range(auth.MAX_FAILURES):
        assert login(c, "ed", "nope").status_code == 401
    assert login(c, "ed").status_code == 429  # even the right password is held back
    assert login(c, "vi").status_code == 200  # other usernames unaffected


def test_viewer_gets_403_on_admin(app_db):
    c = client()
    login(c, "vi")
    assert c.get("/api/overview").status_code == 200
    for method, path in (("get", "/api/admin/tariffs"), ("get", "/api/admin/users"),
                         ("post", "/api/admin/tariffs"), ("delete", "/api/admin/prices/1")):
        r = getattr(c, method)(path) if method != "post" else c.post(path, json={})
        assert r.status_code == 403, path


def test_dev_no_auth_on_loopback(app_db):
    c = client(dev=True)
    assert c.get("/api/me").json() == {"username": "dev", "role": "editor"}
    assert c.get("/api/admin/tariffs").status_code == 200


def test_dev_no_auth_refused_off_loopback(app_db, monkeypatch):
    with pytest.raises(DevNoAuthRefused):
        create_app(dev_no_auth=True, host="0.0.0.0")
    create_app(dev_no_auth=False, host="0.0.0.0")  # fine without the flag
    monkeypatch.setenv("ORECHAIN_DEV_NO_AUTH", "1")
    config.reset_settings()
    rc = run(argparse.Namespace(host="192.168.1.10", port=8999, reload=False))
    assert rc == 2


@pytest.mark.parametrize("value,secure", [(None, False), ("0", False), ("1", True),
                                          ("true", True)])
def test_cookie_secure_setting(app_db, monkeypatch, value, secure):
    if value is None:
        monkeypatch.delenv("ORECHAIN_COOKIE_SECURE", raising=False)
    else:
        monkeypatch.setenv("ORECHAIN_COOKIE_SECURE", value)
    config.reset_settings()
    try:
        assert config.get_settings().cookie_secure is secure
        c = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"),
                       base_url="https://testserver")
        r = login(c, "ed")
        assert r.status_code == 200
        cookie = r.headers["set-cookie"].lower()
        assert "orechain_session=" in cookie and "httponly" in cookie
        assert ("; secure" in cookie) is secure
    finally:
        monkeypatch.delenv("ORECHAIN_COOKIE_SECURE", raising=False)
        config.reset_settings()
