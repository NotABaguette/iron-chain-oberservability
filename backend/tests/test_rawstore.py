from sqlalchemy import func, select

from orechain.core.rawstore import latest_raw, load_raw, save_raw
from orechain.models import RawDocument


def test_save_load_and_idempotent(db_session, tmp_settings):
    content = "سلام دنیا".encode("utf-8")
    doc = save_raw(db_session, "ime", "2026-01-01|1", content)
    assert doc.id is not None
    assert doc.size == len(content)
    assert (tmp_settings.raw_dir / doc.path).is_file()
    assert doc.path == f"ime/{doc.sha256[:2]}/{doc.sha256}.gz"
    assert load_raw(doc) == content

    again = save_raw(db_session, "ime", "2026-01-01|1", content)
    assert again.id == doc.id
    assert db_session.scalar(select(func.count()).select_from(RawDocument)) == 1


def test_latest_raw(db_session):
    first = save_raw(db_session, "codal", "123", b"v1")
    second = save_raw(db_session, "codal", "123", b"v2")
    save_raw(db_session, "codal", "other", b"v3")
    assert first.id != second.id
    latest = latest_raw(db_session, "codal", "123")
    assert latest.id == second.id
    assert load_raw(latest) == b"v2"
    assert latest_raw(db_session, "codal", "missing") is None
