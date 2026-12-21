"""FastAPI application: ``create_app()`` factory and ``run(args)`` for ``python -m orechain serve``.

- Session cookie login (Starlette ``SessionMiddleware``; HTTP-only, SameSite=Lax; marked
  ``Secure`` when ``ORECHAIN_COOKIE_SECURE`` is on).
- ``ORECHAIN_DEV_NO_AUTH`` is honoured only when bound to a loopback host; requests
  then act as a built-in editor ``dev``. Set on a non-loopback host, the server refuses
  to start.
- ``POST /mcp``: read-only MCP server for Claude, bearer-token auth (``orechain.mcp.http``).
- Serves ``frontend/dist`` with a single-page-app fallback for non-``/api`` paths.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from orechain.api import auth, routes_admin, routes_data
from orechain.api import routes_data_admin, routes_game, routes_global, routes_opportunities
from orechain.api import routes_quality
from orechain.api.deps import is_loopback
from orechain.core.config import get_settings, reset_settings
from orechain.mcp import http as mcp_http

SESSION_MAX_AGE = 7 * 24 * 3600
NO_DIST_MESSAGE = ("The frontend has not been built. Run `npm install` and `npm run build` in "
                   "the frontend/ folder, then reload.\n"
                   "رابط کاربری ساخته نشده است؛ در پوشه frontend دستور npm run build را اجرا کنید.")


class DevNoAuthRefused(RuntimeError):
    pass


def dev_no_auth_message(host: str) -> str:
    return (f"Refusing to start: ORECHAIN_DEV_NO_AUTH is set but the server would bind to "
            f"{host!r}, which is not a loopback address. Unset ORECHAIN_DEV_NO_AUTH or bind to "
            f"127.0.0.1.")


def _validation_detail(exc: RequestValidationError) -> str:
    parts = []
    for e in exc.errors()[:5]:
        loc = ".".join(str(x) for x in e.get("loc", ()) if x not in ("body", "query", "path"))
        parts.append(f"{loc or 'ورودی'}: {e.get('msg', '')}")
    return "ورودی نامعتبر است — " + "؛ ".join(parts)


def create_app(dev_no_auth: bool | None = None, host: str | None = None,
               dist_dir: Path | None = None) -> FastAPI:
    settings = get_settings()
    host = host or settings.host
    flag = settings.dev_no_auth if dev_no_auth is None else dev_no_auth
    if flag and not is_loopback(host):
        raise DevNoAuthRefused(dev_no_auth_message(host))

    app = FastAPI(title="Iron ore chain monitor", docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    app.state.dev_no_auth = flag
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret,
                       session_cookie="orechain_session", max_age=SESSION_MAX_AGE,
                       same_site="lax", https_only=settings.cookie_secure)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": _validation_detail(exc)}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        detail = exc.detail
        if exc.status_code == 404 and detail == "Not Found":
            detail = "مسیر یافت نشد."
        elif exc.status_code == 405 and detail == "Method Not Allowed":
            detail = "این روش درخواست برای این مسیر مجاز نیست."
        return JSONResponse({"detail": detail}, status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    app.include_router(auth.router, prefix="/api")
    app.include_router(routes_data.router, prefix="/api")
    app.include_router(routes_admin.router, prefix="/api")
    app.include_router(routes_opportunities.router, prefix="/api")
    app.include_router(routes_quality.router, prefix="/api")
    app.include_router(routes_game.router, prefix="/api")
    app.include_router(routes_global.router, prefix="/api")
    app.include_router(routes_global.admin, prefix="/api")
    app.include_router(routes_data_admin.router, prefix="/api")
    app.include_router(mcp_http.router)  # before the SPA catch-all, which would answer GET /mcp

    dist = (dist_dir or settings.root_dir / "frontend" / "dist").resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        # /.well-known/* too: MCP clients look for OAuth metadata there after a 401 and must
        # get a 404, not the app's index.html (tokens are the only login for /mcp).
        if full_path in ("api", ".well-known") or full_path.startswith(("api/", ".well-known/")):
            return JSONResponse({"detail": "مسیر یافت نشد."}, status_code=404)
        index = dist / "index.html"
        if not index.is_file():
            return PlainTextResponse(NO_DIST_MESSAGE, status_code=503)
        if full_path:
            target = (dist / full_path).resolve()
            if target.is_file() and target.is_relative_to(dist):
                return FileResponse(target)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def run(args: argparse.Namespace) -> int:
    import uvicorn

    settings = get_settings()
    host = getattr(args, "host", None) or settings.host
    port = int(getattr(args, "port", None) or settings.port)
    if settings.dev_no_auth and not is_loopback(host):
        print(dev_no_auth_message(host), file=sys.stderr)
        return 2
    # The factory reads host from settings, so pass it through the environment
    # (this also works for the reloader's child process).
    os.environ["ORECHAIN_HOST"] = host
    reset_settings()
    if settings.dev_no_auth:
        print("WARNING: ORECHAIN_DEV_NO_AUTH is on - every request acts as editor 'dev' "
              f"(loopback host {host} only).", file=sys.stderr)
    backend = Path(__file__).resolve().parents[1]
    uvicorn.run("orechain.api.app:create_app", factory=True, host=host, port=port,
                reload=bool(getattr(args, "reload", False)),
                reload_dirs=[str(backend)] if getattr(args, "reload", False) else None)
    return 0
