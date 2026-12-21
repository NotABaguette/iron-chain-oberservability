"""Command line: ``python -m orechain <command>`` (run from ``backend/``).

Implemented here: ``db init``, ``db seed [--force]``, ``user add``, ``user list``,
``user passwd <name>`` (set a new password when nobody can log in), ``token add <username>
--name LABEL``, ``token list``, ``token revoke <id>`` (API tokens for ``POST /mcp``).

Delegated commands import their module lazily, so the CLI works before those
modules exist. Each target is a function ``run(args: argparse.Namespace) -> int | None``
(return a non-zero int to signal failure):

    collect fx [--full]                                -> orechain.collectors.fx_tgju:run
        args.full: bool
    collect ime --from J --to J [--cats 1,49,97] [--force]
                                                       -> orechain.collectors.ime:run
        args.date_from, args.date_to: Jalali day strings "1405/08/01" (Latin digits)
        args.cats: list[str] | None, args.force: bool (re-fetch windows already ok)
    collect codal [--ticker T] [--max-pages N] [--since YM]
                                                       -> orechain.collectors.codal_search:run
        args.ticker: str | None, args.max_pages: int | None, args.since: "1404/01" | None
    collect global [--source worldbank|fred|ecb] [--full]
                                                       -> orechain.globaldata.collectors:run
        args.source: str | None (None = all three), args.full: bool
    parse codal [--ticker T] [--reparse]               -> orechain.parsers.codal:run
        args.ticker: str | None, args.reparse: bool
    map [--source ime|codal]                           -> orechain.mapping.apply:run
        args.source: "ime" | "codal" | None (None = all)
    audit [--source ime|codal|fx] [--refetch N]        -> orechain.audit:run
        args.source: "ime" | "codal" | "fx" | None (None = all), args.refetch: int (0 = no network)
    scheduler [--once] [--job NAME] [--status]         -> orechain.scheduler:run
        args.once: bool, args.job: "fx" | "ime" | "codal" | "map" | "audit" | "global" | None,
        args.status: bool
    serve [--host H] [--port P] [--reload]             -> orechain.api.app:run
        args.host, args.port: default from settings; args.reload: bool
    mcp [--user NAME]                                  -> orechain.mcp.stdio:run
        args.user: str | None (None = first active editor, else first active user)
"""
from __future__ import annotations

import argparse
import getpass
import importlib
import sys
from collections.abc import Callable
from datetime import UTC, datetime

from orechain.core.textnorm import to_latin_digits


def _utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


# --- delegated commands ----------------------------------------------------

def delegate(module: str, func: str = "run") -> Callable[[argparse.Namespace], int | None]:
    def handler(args: argparse.Namespace) -> int | None:
        try:
            mod = importlib.import_module(module)
        except ModuleNotFoundError as exc:
            # Only treat it as "not written yet" if the target module itself is missing.
            if exc.name and (module == exc.name or module.startswith(exc.name + ".")):
                print(f"not implemented yet: {module}:{func}", file=sys.stderr)
                return 2
            raise
        target = getattr(mod, func, None)
        if target is None:
            print(f"not implemented yet: {module}:{func}", file=sys.stderr)
            return 2
        return target(args)
    return handler


# --- db --------------------------------------------------------------------

def alembic_config():
    from alembic.config import Config

    from orechain.core.config import BACKEND_DIR, get_settings
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["database_url"] = get_settings().database_url
    return cfg


def cmd_db_init(args: argparse.Namespace) -> int:
    from alembic import command
    command.upgrade(alembic_config(), "head")
    print("database at head")
    return 0


def cmd_db_seed(args: argparse.Namespace) -> int:
    from pathlib import Path

    from orechain.core.db import session_scope
    from orechain.seeding import load_seeds
    with session_scope() as s:
        stats = load_seeds(s, Path(args.seeds_dir) if args.seeds_dir else None, force=args.force)
    for table, counts in stats.items():
        print(f"{table}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


# --- users -----------------------------------------------------------------

def cmd_user_add(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from orechain.core.db import session_scope
    from orechain.core.security import hash_password
    from orechain.models import AuditLog, User

    password = getpass.getpass("Password: ")
    if not password or password != getpass.getpass("Repeat password: "):
        print("passwords empty or do not match", file=sys.stderr)
        return 1
    with session_scope() as s:
        if s.scalar(select(User).where(User.username == args.username)):
            print(f"user exists: {args.username}", file=sys.stderr)
            return 1
        s.add(User(username=args.username, password_hash=hash_password(password),
                   role=args.role, active=True))
        s.add(AuditLog(username="cli", action="user.add",
                       detail=f"{args.username} role={args.role}", at=datetime.now(UTC)))
    print(f"added {args.username} ({args.role})")
    return 0


def cmd_user_list(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from orechain.core.db import session_scope
    from orechain.models import User
    with session_scope() as s:
        for u in s.scalars(select(User).order_by(User.username)):
            print(f"{u.username}\t{u.role}\t{'active' if u.active else 'inactive'}")
    return 0


def cmd_user_passwd(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from orechain.core.db import session_scope
    from orechain.core.security import MIN_PASSWORD, hash_password
    from orechain.models import AuditLog, User

    with session_scope() as s:
        if s.scalar(select(User.id).where(User.username == args.username)) is None:
            print(f"no such user: {args.username}", file=sys.stderr)
            return 1
    password = getpass.getpass("New password: ")
    if password != getpass.getpass("Repeat new password: "):
        print("passwords do not match; nothing changed", file=sys.stderr)
        return 1
    if len(password) < MIN_PASSWORD:
        print(f"password must be at least {MIN_PASSWORD} characters; nothing changed",
              file=sys.stderr)
        return 1
    with session_scope() as s:
        u = s.scalar(select(User).where(User.username == args.username))
        u.password_hash = hash_password(password)
        active = u.active
        s.add(AuditLog(username="cli", action="user.passwd", detail=f"{args.username}",
                       at=datetime.now(UTC)))
    print(f"password changed for {args.username}")
    if not active:
        print("note: this user is inactive; an editor can re-activate it under Admin > Users",
              file=sys.stderr)
    return 0


# --- API tokens ------------------------------------------------------------

def cmd_token_add(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from orechain.core.db import session_scope
    from orechain.mcp.tokens import NAME_MAX, create_token
    from orechain.models import AuditLog, User

    name = args.name.strip()
    if not name or len(name) > NAME_MAX:
        print(f"token name must be 1-{NAME_MAX} characters", file=sys.stderr)
        return 1
    with session_scope() as s:
        user = s.scalar(select(User).where(User.username == args.username))
        if user is None:
            print(f"no such user: {args.username}", file=sys.stderr)
            return 1
        if not user.active:
            print(f"user is inactive: {args.username}", file=sys.stderr)
            return 1
        row, token = create_token(s, user, name)
        token_id = row.id
        s.add(AuditLog(username="cli", action="token.add",
                       detail=f"{user.username} id={token_id} name={name}", at=datetime.now(UTC)))
    print(f"token {token_id} for {args.username} ({name}):")
    print(token)
    print("Copy it now: it is shown only this once and cannot be shown again.")
    print("Claude Code, for example (replace <your-host>):")
    print(f"  claude mcp add --transport http orechain https://<your-host>/mcp "
          f'--header "Authorization: Bearer {token}"')
    return 0


def _when(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M UTC") if value else "-"


def cmd_token_list(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from orechain.core.db import session_scope
    from orechain.models import ApiToken, User
    with session_scope() as s:
        rows = s.execute(select(ApiToken, User.username)
                         .join(User, User.id == ApiToken.user_id).order_by(ApiToken.id)).all()
        print("id\tuser\tname\tcreated\tlast used\trevoked")
        for t, username in rows:
            print(f"{t.id}\t{username}\t{t.name}\t{_when(t.created_at)}\t"
                  f"{_when(t.last_used_at)}\t{_when(t.revoked_at)}")
    return 0


def cmd_token_revoke(args: argparse.Namespace) -> int:
    from orechain.core.db import session_scope
    from orechain.models import ApiToken, AuditLog
    with session_scope() as s:
        t = s.get(ApiToken, args.token_id)
        if t is None:
            print(f"no such token: {args.token_id}", file=sys.stderr)
            return 1
        if t.revoked_at is not None:
            print(f"token {t.id} was already revoked")
            return 0
        t.revoked_at = datetime.now(UTC)
        s.add(AuditLog(username="cli", action="token.revoke",
                       detail=f"id={t.id} name={t.name}", at=datetime.now(UTC)))
    print(f"revoked token {args.token_id}")
    return 0


# --- parser ----------------------------------------------------------------

def _jalali_day(text: str) -> str:
    from orechain.core.jalali import format_jdate
    try:
        return format_jdate(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _ym(text: str) -> str:
    from orechain.core.jalali import format_ym, parse_ym
    try:
        return format_ym(*parse_ym(text))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _cats(text: str) -> list[str]:
    return [c.strip() for c in to_latin_digits(text).split(",") if c.strip()]


def _id(text: str) -> int:
    try:
        return int(to_latin_digits(text).strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an id: {text!r}") from None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m orechain",
                                description="Iron ore chain monitor")
    sub = p.add_subparsers(dest="command", required=True, metavar="<command>")

    db = sub.add_parser("db", help="database: init (migrate) / seed")
    dbs = db.add_subparsers(dest="db_command", required=True)
    dbs.add_parser("init", help="run migrations to head").set_defaults(func=cmd_db_init)
    seed = dbs.add_parser("seed", help="load seeds/*.yaml (inserts missing rows only)")
    seed.add_argument("--force", action="store_true", help="overwrite existing rows from YAML")
    seed.add_argument("--seeds-dir", help="seed folder (default: <root>/seeds)")
    seed.set_defaults(func=cmd_db_seed)

    user = sub.add_parser("user", help="manage users")
    us = user.add_subparsers(dest="user_command", required=True)
    add = us.add_parser("add", help="add a user (password asked interactively)")
    add.add_argument("username")
    add.add_argument("--role", choices=["viewer", "editor"], default="viewer")
    add.set_defaults(func=cmd_user_add)
    us.add_parser("list", help="list users").set_defaults(func=cmd_user_list)
    pw = us.add_parser("passwd", help="set a new password (asked twice; at least 8 characters)")
    pw.add_argument("username")
    pw.set_defaults(func=cmd_user_passwd)

    token = sub.add_parser("token", help="API tokens for the MCP endpoint (POST /mcp)")
    ts = token.add_subparsers(dest="token_command", required=True)
    tadd = ts.add_parser("add", help="create a token for a user (shown once)")
    tadd.add_argument("username")
    tadd.add_argument("--name", required=True, help="label, e.g. the machine it is for")
    tadd.set_defaults(func=cmd_token_add)
    ts.add_parser("list", help="list tokens (the tokens themselves are never shown)"
                  ).set_defaults(func=cmd_token_list)
    trev = ts.add_parser("revoke", help="revoke a token")
    trev.add_argument("token_id", metavar="id", type=_id, help="token id from `token list`")
    trev.set_defaults(func=cmd_token_revoke)

    collect = sub.add_parser("collect", help="fetch data from a source")
    cs = collect.add_subparsers(dest="collect_command", required=True)
    fx = cs.add_parser("fx", help="free-market USD and NIMA from TGJU")
    fx.add_argument("--full", action="store_true", help="fetch full history")
    fx.set_defaults(func=delegate("orechain.collectors.fx_tgju"))
    ime = cs.add_parser("ime", help="IME trades")
    ime.add_argument("--from", dest="date_from", required=True, type=_jalali_day,
                     help="Jalali start date, e.g. 1405/08/01")
    ime.add_argument("--to", dest="date_to", required=True, type=_jalali_day,
                     help="Jalali end date")
    ime.add_argument("--cats", type=_cats, help="category IDs, comma separated")
    ime.add_argument("--force", action="store_true",
                     help="re-fetch windows that were already collected successfully")
    ime.set_defaults(func=delegate("orechain.collectors.ime"))
    codal = cs.add_parser("codal", help="Codal monthly-report search")
    codal.add_argument("--ticker")
    codal.add_argument("--max-pages", type=int)
    codal.add_argument("--since", type=_ym, help="Jalali month, e.g. 1404/01")
    codal.set_defaults(func=delegate("orechain.collectors.codal_search"))
    glob = cs.add_parser("global", help="free global sources: World Bank Pink Sheet, FRED, ECB")
    glob.add_argument("--source", choices=["worldbank", "fred", "ecb"],
                      help="only this source (default: all three)")
    glob.add_argument("--full", action="store_true",
                      help="fetch the whole history instead of the last two months")
    glob.set_defaults(func=delegate("orechain.globaldata.collectors"))

    parse = sub.add_parser("parse", help="parse fetched raw documents")
    ps = parse.add_subparsers(dest="parse_command", required=True)
    pc = ps.add_parser("codal", help="parse Codal monthly reports")
    pc.add_argument("--ticker")
    pc.add_argument("--reparse", action="store_true")
    pc.set_defaults(func=delegate("orechain.parsers.codal"))

    mp = sub.add_parser("map", help="apply mapping rules to source rows")
    mp.add_argument("--source", choices=["ime", "codal"])
    mp.set_defaults(func=delegate("orechain.mapping.apply"))

    au = sub.add_parser("audit", help="check stored data against its sources (writes audit/latest.json)")
    au.add_argument("--source", choices=["ime", "codal", "fx"], help="audit only this source")
    au.add_argument("--refetch", type=int, default=5, metavar="N",
                    help="re-fetch up to N recent IME windows and 30 days of TGJU (0 = no network)")
    au.set_defaults(func=delegate("orechain.audit"))

    sch = sub.add_parser("scheduler", help="run the collection scheduler (long-running)")
    sch.add_argument("--once", action="store_true", help="run every enabled job once and exit")
    sch.add_argument("--job", choices=["fx", "ime", "codal", "map", "audit", "global"],
                     help="run only this job, once, and exit")
    sch.add_argument("--status", action="store_true",
                     help="print last run and next slot per job, run nothing")
    sch.set_defaults(func=delegate("orechain.scheduler"))

    from orechain.core.config import get_settings
    st = get_settings()
    serve = sub.add_parser("serve", help="run the web server")
    serve.add_argument("--host", default=st.host)
    serve.add_argument("--port", type=int, default=st.port)
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(func=delegate("orechain.api.app"))

    mcp = sub.add_parser("mcp", help="run the read-only MCP server on stdio (for Claude)")
    mcp.add_argument("--user", help="act as this user (default: the first active editor)")
    mcp.set_defaults(func=delegate("orechain.mcp.stdio"))
    return p


def main(argv: list[str] | None = None) -> int:
    _utf8_console()
    args = build_parser().parse_args(argv)
    result = args.func(args)
    return int(result or 0)
