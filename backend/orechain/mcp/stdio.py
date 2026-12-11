"""``python -m orechain mcp [--user NAME]``: the MCP server over stdio.

Newline-delimited JSON-RPC: one UTF-8 JSON object per line on stdin, one response per line
on stdout, until EOF. Only JSON-RPC goes to stdout (``sys.stdout`` is pointed at stderr
while serving); logs and messages go to stderr.

The server acts as ``--user NAME`` (must exist and be active), else the first active
editor, else the first active user; with none it exits with status 1. Every tool is
read-only either way.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from orechain.api.deps import CurrentUser
from orechain.core.config import get_settings
from orechain.core.db import session_scope
from orechain.mcp import protocol
from orechain.models import User


class StartupError(Exception):
    pass


def check_database() -> None:
    """Refuse to start on a missing SQLite file (connecting would create an empty one)."""
    url = make_url(get_settings().database_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        if not os.path.isfile(url.database):
            raise StartupError(f"database file not found: {os.path.abspath(url.database)} "
                               f"(set ORECHAIN_DATA_DIR, or run: python -m orechain db init)")


def resolve_user(session: Session, username: str | None) -> CurrentUser:
    if username:
        user = session.scalar(select(User).where(User.username == username))
        if user is None:
            raise StartupError(f"user not found: {username}")
        if not user.active:
            raise StartupError(f"user is inactive: {username}")
    else:
        active = select(User).where(User.active.is_(True)).order_by(User.id)
        user = (session.scalar(active.where(User.role == "editor"))
                or session.scalar(active))
        if user is None:
            raise StartupError("no active user; create one with: "
                               "python -m orechain user add <name> --role editor")
    return CurrentUser(user.id, user.username, user.role)


def serve(stdin: BinaryIO, stdout: BinaryIO, user: CurrentUser) -> None:
    """Answer messages from ``stdin`` until EOF; flush after every response."""
    for raw in iter(stdin.readline, b""):
        line = raw.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError as exc:  # includes JSONDecodeError and UnicodeDecodeError
            response = protocol.parse_error(type(exc).__name__)
        else:
            response = protocol.handle_parsed(message, user)
        if response is not None:
            stdout.write(protocol.encode(protocol.jsonable(response)).encode("utf-8") + b"\n")
            stdout.flush()


def run(args: argparse.Namespace) -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        check_database()
        with session_scope() as s:
            user = resolve_user(s, getattr(args, "user", None))
    except StartupError as exc:
        print(f"orechain mcp: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        reason = str(getattr(exc, "orig", None) or type(exc).__name__)
        print(f"orechain mcp: cannot read the users table ({reason}); is the database "
              f"initialised (python -m orechain db init)?", file=sys.stderr)
        return 1
    print(f"orechain mcp: serving on stdio as {user.username} ({user.role})", file=sys.stderr)
    sys.stdout.flush()
    out, saved = sys.stdout.buffer, sys.stdout
    sys.stdout = sys.stderr  # a stray print must not corrupt the protocol stream
    try:
        serve(sys.stdin.buffer, out, user)
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    finally:
        sys.stdout = saved
    return 0
