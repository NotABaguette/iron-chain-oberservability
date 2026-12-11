"""``POST /mcp``: the MCP server over HTTP (Streamable HTTP, JSON responses only).

- Auth: ``Authorization: Bearer <token>`` from the ``api_token`` table (``orechain token
  add``); session cookies are not accepted here. Missing, unknown or revoked tokens and
  inactive users get 401 with ``WWW-Authenticate: Bearer``. With ``ORECHAIN_DEV_NO_AUTH``
  (loopback only) requests act as the dev editor, like the rest of the app.
- An ``Origin`` header whose host is neither the request's ``Host`` nor a loopback name
  gets 403 (DNS-rebinding protection).
- A request gets 200 with one JSON-RPC response; a notification gets 202 with no body;
  a body that is not JSON gets 400 with a JSON-RPC parse error.
- No server-sent events and no sessions: ``GET``/``DELETE /mcp`` answer 405, and
  ``Mcp-Session-Id`` is neither sent nor required. ``MCP-Protocol-Version`` is ignored.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from orechain.api.deps import DEV_USERNAME, CurrentUser, get_db, is_loopback
from orechain.mcp import protocol
from orechain.mcp.tokens import verify_token

router = APIRouter()

AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}


async def raw_body(request: Request) -> bytes:
    return await request.body()


def _hostname(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return urlsplit(value if "//" in value else "//" + value).hostname
    except ValueError:
        return None


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is None:
        return
    host = _hostname(origin)
    if host and (is_loopback(host) or host == _hostname(request.headers.get("host"))):
        return
    raise HTTPException(403, "درخواست از این مبدأ (Origin) پذیرفته نمی‌شود.")


def token_user(request: Request, db: Session) -> CurrentUser:
    if getattr(request.app.state, "dev_no_auth", False):
        return CurrentUser(None, DEV_USERNAME, "editor")
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "توکن API لازم است (Authorization: Bearer <token>).",
                            headers=AUTH_HEADERS)
    user = verify_token(db, token)
    if user is None:
        raise HTTPException(401, "توکن API معتبر نیست، باطل شده یا کاربر آن غیرفعال است.",
                            headers=AUTH_HEADERS)
    return user


def _json(obj: Any, status: int) -> Response:
    return Response(protocol.encode(protocol.jsonable(obj)), status_code=status,
                    media_type="application/json")


@router.post("/mcp", summary="MCP server (JSON-RPC 2.0, bearer token)")
def mcp_post(request: Request, body: bytes = Depends(raw_body),
             db: Session = Depends(get_db)) -> Response:
    check_origin(request)
    user = token_user(request, db)
    try:
        message = json.loads(body)
    except ValueError as exc:  # includes JSONDecodeError and UnicodeDecodeError
        return _json(protocol.parse_error(type(exc).__name__), 400)
    response = protocol.handle_parsed(message, user)
    if response is None:
        return Response(status_code=202)
    return _json(response, 200)


@router.api_route("/mcp", methods=["GET", "DELETE"], include_in_schema=False)
def mcp_not_allowed() -> JSONResponse:
    return JSONResponse({"detail": "این روش درخواست برای این مسیر مجاز نیست."},
                        status_code=405, headers={"Allow": "POST"})
