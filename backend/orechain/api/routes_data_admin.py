"""Data admin (role ``editor``): sources, backup + reset, re-collect, own files.

``GET /api/admin/data/sources``, ``PUT /api/admin/data/sources/{source}`` (``{auto}``),
``POST /api/admin/data/reset`` (``{source, confirm}``), ``POST /api/admin/data/recollect``
(``{source, from?}``), ``GET /api/admin/data/jobs``, ``POST /api/admin/data/jobs/{id}/cancel``,
``GET /api/admin/data/template?source=fx|codal``,
``POST /api/admin/data/import?source=ime|fx|codal&dry_run=true`` (multipart ``file``),
``GET /api/admin/data/imports``. The work itself lives in ``orechain.dataadmin``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from orechain.api.deps import CurrentUser, get_db, record_write, require_editor
from orechain.api.routes_global import _flag, _read
from orechain.api.templates import XLSX_TYPE
from orechain.dataadmin import (IMPORT_SOURCES, NAMES_FA, SOURCES, DataAdminError, inventory,
                                jobs, switches)

router = APIRouter(prefix="/admin/data", dependencies=[Depends(require_editor)])


def _err(exc: DataAdminError) -> HTTPException:
    return HTTPException(exc.status, exc.message_fa)


def _source(source: str, allowed: tuple[str, ...], what: str) -> str:
    s = (source or "").strip().lower()
    if s not in allowed:
        raise HTTPException(422 if what != "path" else 404,
                            f"منبع «{source}» شناخته نشد؛ مقدارهای مجاز: {', '.join(allowed)}.")
    return s


@router.get("/sources")
def get_sources(db: Session = Depends(get_db)) -> list[dict]:
    return inventory.sources(db)


class AutoBody(BaseModel):
    auto: bool


@router.put("/sources/{source}")
def put_source(source: str, body: AutoBody, db: Session = Depends(get_db),
               user: CurrentUser = Depends(require_editor)) -> dict:
    s = _source(source, SOURCES, "path")
    try:
        switches.set_auto(s, body.auto)
    except DataAdminError as exc:
        raise _err(exc) from None
    record_write(db, user, "data.auto", f"{s} auto={'on' if body.auto else 'off'}")
    return inventory.source_row(db, s)


class ResetBody(BaseModel):
    source: str
    confirm: str | None = None


@router.post("/reset")
def post_reset(body: ResetBody, user: CurrentUser = Depends(require_editor)) -> dict:
    from orechain.dataadmin import reset as reset_mod
    try:
        return reset_mod.reset((body.source or "").strip().lower(), body.confirm, user.username)
    except DataAdminError as exc:
        raise _err(exc) from None


class RecollectBody(BaseModel):
    source: str
    from_: str | None = Field(None, alias="from")


@router.post("/recollect")
def post_recollect(body: RecollectBody, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(require_editor)) -> dict:
    try:
        job = jobs.queue((body.source or "").strip().lower(), body.from_, user.username)
    except DataAdminError as exc:
        raise _err(exc) from None
    record_write(db, user, "data.recollect", f"{job['id']} source={job['source']} "
                                             f"from={job['from'] or '-'}")
    return job


@router.get("/jobs")
def get_jobs() -> list[dict]:
    return jobs.list_jobs()


@router.post("/jobs/{job_id}/cancel")
def post_cancel(job_id: str, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_editor)) -> dict:
    try:
        job = jobs.cancel(job_id, user.username)
    except DataAdminError as exc:
        raise _err(exc) from None
    record_write(db, user, "data.recollect.cancel", f"{job_id} status={job['status']}")
    return job


@router.get("/template")
def get_template(source: str = Query(...), db: Session = Depends(get_db)) -> Response:
    from orechain.dataadmin.templates import template
    try:
        content, name = template(db, _source(source, IMPORT_SOURCES, "query"))
    except DataAdminError as exc:
        raise _err(exc) from None
    return Response(content, media_type=XLSX_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/import")
async def post_import(source: str = Query(...), dry_run: str | None = Query(None),
                      file: UploadFile = File(...),
                      user: CurrentUser = Depends(require_editor)) -> dict:
    from orechain.dataadmin.imports import import_file
    s = _source(source, IMPORT_SOURCES, "query")
    dry = _flag(dry_run, "dry_run", True)
    content = await _read(file)
    try:   # parsing a large file must not block the event loop
        return await run_in_threadpool(import_file, s, content or b"",
                                       (file.filename or "upload").strip(), user.username,
                                       dry_run=dry)
    except DataAdminError as exc:
        raise _err(exc) from None


@router.get("/imports")
def get_imports(source: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    from orechain.dataadmin.imports import list_imports
    s = _source(source, IMPORT_SOURCES, "query") if source else None
    return list_imports(db, s)


__all__ = ["router", "NAMES_FA"]
