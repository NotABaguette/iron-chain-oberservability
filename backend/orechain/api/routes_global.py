"""Global market series endpoints.

Read (any logged-in user): ``GET /api/global/series``, ``GET /api/global/series/{code}``.
Admin (role ``editor``): ``POST /api/admin/global/import`` (dry run, then apply),
``POST /api/admin/global/manual``, ``GET /api/admin/global/template``,
``GET /api/admin/global/imports``, ``GET /api/admin/global/revisions``,
``POST /api/admin/global/revisions/{id}/accept`` and ``/reject``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.api import routes_admin
from orechain.api.deps import (CurrentUser, bad, current_user, get_db, record_write,
                               require_editor, v_day, v_enum)
from orechain.globaldata import PRESETS, GlobalImportError, iso_utc
from orechain.globaldata import importer
from orechain.globaldata import read as g_read
from orechain.globaldata.reader import MAX_BYTES
from orechain.globaldata.template import global_template
from orechain.models import MktImport

router = APIRouter(dependencies=[Depends(current_user)])
admin = APIRouter(prefix="/admin/global", dependencies=[Depends(require_editor)])

TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}


def _flag(value: str | bool | None, name: str, default: bool) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    v = str(value).strip().lower()
    if v in TRUE:
        return True
    if v in FALSE:
        return False
    raise bad(f"{name} باید true یا false باشد.")


def _err(exc: GlobalImportError) -> HTTPException:
    return HTTPException(exc.status, exc.message_fa)


async def _read(upload: UploadFile | None) -> bytes | None:
    if upload is None:
        return None
    data = await upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise bad(f"حجم فایل بیش از {MAX_BYTES // (1024 * 1024)} مگابایت است.", 400)
    return data


# --- read ------------------------------------------------------------------------------

@router.get("/global/series")
def get_series_list(db: Session = Depends(get_db)) -> list[dict]:
    return g_read.series_list(db)


@router.get("/global/series/{code}")
def get_series(code: str, instrument: int | None = None,
               frm: str | None = Query(None, alias="from"), to: str | None = None,
               db: Session = Depends(get_db)) -> dict:
    f = v_day(frm, "از تاریخ (from)") if frm else None
    t = v_day(to, "تا تاریخ (to)") if to else None
    try:
        return g_read.series_detail(db, code, instrument, f, t)
    except g_read.NotFound as exc:
        raise HTTPException(404, str(exc)) from None


# --- admin -----------------------------------------------------------------------------

@admin.post("/import")
async def post_import(file: UploadFile = File(...), preset: str = Form(...),
                      dry_run: str | None = Form(None), date_order: str | None = Form(None),
                      note: str | None = Form(None), db: Session = Depends(get_db),
                      user: CurrentUser = Depends(require_editor)) -> dict:
    p = v_enum(preset, PRESETS, "قالب (preset)")
    dry = _flag(dry_run, "dry_run", True)
    content = await _read(file)
    name = (file.filename or "upload").strip()[:255]
    try:
        out = importer.import_file(db, content, name, p, user.username, dry_run=dry,
                                   date_order=(date_order or None), note=note)
    except GlobalImportError as exc:
        db.rollback()
        raise _err(exc) from None
    if dry:
        db.rollback()
        return out
    record_write(db, user, "global.import",
                 f"{name} ({p}): {out['inserted']} new, {out['revised']} revised, "
                 f"{out['unchanged']} unchanged, {out['rejected']} rejected; import "
                 f"{out['import_id']}")
    return out


@admin.post("/manual")
async def post_manual(instrument_id: int = Form(...), date: str = Form(...),
                      value: str = Form(...), note: str | None = Form(None),
                      evidence: UploadFile | None = File(None),
                      dry_run: str | None = Form(None), db: Session = Depends(get_db),
                      user: CurrentUser = Depends(require_editor)) -> dict:
    day = v_day(date, "تاریخ")
    dry = _flag(dry_run, "dry_run", False)
    data = await _read(evidence)
    try:
        out = importer.manual_entry(db, instrument_id, day, value, note,
                                    evidence.filename if evidence else None, data,
                                    user.username, dry_run=dry)
    except GlobalImportError as exc:
        db.rollback()
        raise _err(exc) from None
    if dry:
        db.rollback()
        return out
    record_write(db, user, "global.manual",
                 f"instrument {instrument_id} {day} = {value}; import {out['import_id']}")
    return out


@admin.get("/template")
def get_template(db: Session = Depends(get_db)):
    return routes_admin._xlsx(global_template(db), "global-prices-template.xlsx")


@admin.get("/imports")
def get_imports(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(MktImport).order_by(MktImport.imported_at.desc(),
                                                 MktImport.id.desc()).limit(500))
    return [{"id": i.id, "kind": i.kind, "file_name": i.file_name, "sha256": i.sha256,
             "preset": i.preset, "provider": i.provider, "imported_by": i.imported_by,
             "imported_at": iso_utc(i.imported_at), "rows": i.rows, "inserted": i.inserted,
             "unchanged": i.unchanged, "revised": i.revised, "rejected": i.rejected,
             "skipped": i.skipped, "status": i.status, "source_url": i.source_url,
             "evidence_file": {"name": i.evidence_name, "sha256": i.evidence_sha256}
             if i.evidence_sha256 else None} for i in rows]


@admin.get("/revisions")
def get_revisions(status: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    st = v_enum(status, importer.REVISION_FILTERS, "وضعیت (status)", "pending")
    return importer.list_revisions(db, st)


def _decide(db: Session, user: CurrentUser, rev_id: int, accept: bool) -> dict:
    try:
        out = importer.decide_revision(db, rev_id, accept, user.username)
    except GlobalImportError as exc:
        db.rollback()
        raise _err(exc) from None
    record_write(db, user, "global.revision." + ("accept" if accept else "reject"),
                 f"revision {rev_id}: {out['series']} {out['instrument']['symbol']} "
                 f"{out['date']} {out['old_value']} -> {out['new_value']}")
    return out


@admin.post("/revisions/{rev_id}/accept")
def accept_revision(rev_id: int, db: Session = Depends(get_db),
                    user: CurrentUser = Depends(require_editor)) -> dict:
    return _decide(db, user, rev_id, True)


@admin.post("/revisions/{rev_id}/reject")
def reject_revision(rev_id: int, db: Session = Depends(get_db),
                    user: CurrentUser = Depends(require_editor)) -> dict:
    return _decide(db, user, rev_id, False)
