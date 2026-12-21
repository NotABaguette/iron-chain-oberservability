"""Automatic-collection switches in ``<data>/settings.json`` (no migration).

    {"auto": {"ime": true, "codal": false, "fx": true, "global": true}}

A source without an entry is on. ``manual`` is never collected (always off). The scheduler
reads the file before each run (``is_auto``), so a switch takes effect at the next slot
without a restart. ``ORECHAIN_SCHED_JOBS`` still decides which jobs exist at all.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from orechain.dataadmin import SOURCES, DataAdminError

log = logging.getLogger(__name__)
COLLECTED = ("ime", "codal", "fx", "global")


def settings_path(data_dir: Path | None = None) -> Path:
    if data_dir is None:
        from orechain.core.config import get_settings
        data_dir = get_settings().data_dir
    return Path(data_dir) / "settings.json"


def load(data_dir: Path | None = None) -> dict:
    p = settings_path(data_dir)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("unreadable %s (%s); every source counts as on", p, exc)
        return {}


def save(data: dict, data_dir: Path | None = None) -> None:
    p = settings_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, p)


def is_auto(source: str, data_dir: Path | None = None) -> bool:
    if source not in COLLECTED:
        return False
    value = (load(data_dir).get("auto") or {}).get(source, True)
    return bool(value)


def all_auto(data_dir: Path | None = None) -> dict[str, bool]:
    auto = load(data_dir).get("auto") or {}
    return {s: (bool(auto.get(s, True)) if s in COLLECTED else False) for s in SOURCES}


def set_auto(source: str, on: bool, data_dir: Path | None = None) -> bool:
    if source not in SOURCES:
        raise DataAdminError(f"منبع نامعتبر است: «{source}»؛ مقدارهای مجاز: "
                             f"{', '.join(SOURCES)}.", 404)
    if source not in COLLECTED:
        if on:
            raise DataAdminError("ورود دستی جمع‌آوری خودکار ندارد و روشن نمی‌شود.")
        return False
    data = load(data_dir)
    data.setdefault("auto", {})[source] = bool(on)
    save(data, data_dir)
    return bool(on)
