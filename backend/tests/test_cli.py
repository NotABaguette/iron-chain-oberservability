from orechain.cli import build_parser, main


def test_parser_commands():
    p = build_parser()
    a = p.parse_args(["collect", "ime", "--from", "۱۴۰۵/۰۸/۰۱", "--to", "1405/8/14", "--cats", "1,49"])
    assert (a.date_from, a.date_to, a.cats) == ("1405/08/01", "1405/08/14", ["1", "49"])
    a = p.parse_args(["collect", "codal", "--ticker", "فخوز", "--since", "1404/1"])
    assert (a.ticker, a.since, a.max_pages) == ("فخوز", "1404/01", None)
    a = p.parse_args(["serve", "--port", "9000"])
    assert a.port == 9000 and a.reload is False


def test_missing_module_reports_not_implemented(capsys, monkeypatch):
    import importlib.util
    if importlib.util.find_spec("orechain.scheduler") is None:
        assert main(["scheduler"]) == 2
        assert "not implemented yet" in capsys.readouterr().err


def test_user_add_and_list(db_engine, monkeypatch, capsys):
    from sqlalchemy import select

    from orechain.core.db import session_scope
    from orechain.core.security import verify_password
    from orechain.models import User
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "s3cret")
    assert main(["user", "add", "ali", "--role", "editor"]) == 0
    assert main(["user", "add", "ali"]) == 1  # duplicate
    with session_scope() as s:
        u = s.scalar(select(User).where(User.username == "ali"))
        assert u.role == "editor" and verify_password("s3cret", u.password_hash)
    capsys.readouterr()
    assert main(["user", "list"]) == 0
    assert "ali\teditor\tactive" in capsys.readouterr().out


def test_parser_audit():
    import pytest
    p = build_parser()
    a = p.parse_args(["audit"])
    assert (a.source, a.refetch) == (None, 5)
    a = p.parse_args(["audit", "--source", "fx", "--refetch", "0"])
    assert (a.source, a.refetch) == ("fx", 0)
    with pytest.raises(SystemExit):
        p.parse_args(["audit", "--source", "bazaar"])
