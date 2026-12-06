import shutil

import pytest
from sqlalchemy import func, select

from orechain.core.config import ROOT_DIR
from orechain.models import (ChainLink, Company, EnergyTariff, MappingRule, OfficialRatio,
                             Product)
from orechain.seeding import SeedError, load_seeds

CONTRACT_CODES = ["ore", "concentrate", "pellet", "dri", "hbi", "scrap", "billet", "slab", "rebar",
                  "beam", "sections", "wire_rod", "hrc", "crc", "galvanized", "pipe"]


def _count(s, model):
    return s.scalar(select(func.count()).select_from(model))


def test_project_seeds(seeded_session):
    s = seeded_session
    codes = s.scalars(select(Product.code).order_by(Product.sort_order)).all()
    assert codes == CONTRACT_CODES
    assert s.scalar(select(Product.name_fa).where(Product.code == "billet")) == "شمش (بیلت/بلوم)"
    assert _count(s, Company) == 9
    assert _count(s, ChainLink) == 11
    link = s.scalar(select(ChainLink).where(ChainLink.code == "dri_to_billet"))
    assert sorted((i.product.code, i.tons_per_ton) for i in link.inputs) == [("dri", 1.02),
                                                                             ("scrap", 0.15)]
    assert link.elec_kwh == 650 and "بازبینی" in link.note
    assert _count(s, EnergyTariff) == 5
    ratios = s.scalars(select(OfficialRatio)).all()
    assert len(ratios) == 7
    old_conc = [r for r in ratios if r.product.code == "concentrate" and r.ref_product.code == "rebar"]
    assert (old_conc[0].to_jyear, old_conc[0].to_jmonth) == (1405, 4)


def test_idempotent_and_preserves_edits(seeded_session):
    s = seeded_session
    counts = {m: _count(s, m) for m in (Product, Company, ChainLink, EnergyTariff, OfficialRatio)}
    link = s.scalar(select(ChainLink).where(ChainLink.code == "pellet_to_dri"))
    link.gas_m3 = 280.0
    s.commit()

    stats = load_seeds(s, ROOT_DIR / "seeds")
    s.commit()
    assert stats["product"] == {"kept": 16}
    assert {m: _count(s, m) for m in counts} == counts
    assert s.scalar(select(ChainLink.gas_m3).where(ChainLink.code == "pellet_to_dri")) == 280.0

    load_seeds(s, ROOT_DIR / "seeds", force=True)
    s.commit()
    s.expire_all()
    assert s.scalar(select(ChainLink.gas_m3).where(ChainLink.code == "pellet_to_dri")) == 300.0
    link = s.scalar(select(ChainLink).where(ChainLink.code == "dri_to_billet"))
    assert len(link.inputs) == 2


def _seeds_without_mapping(tmp_path):
    """Copy of the project's seeds without its real mapping_*.yaml (contents change over time)."""
    seeds = tmp_path / "seeds"
    shutil.copytree(ROOT_DIR / "seeds", seeds, ignore=shutil.ignore_patterns("mapping_*.yaml"))
    assert not list(seeds.glob("mapping_*.yaml"))
    return seeds


def test_mapping_files(db_session, tmp_path):
    seeds = _seeds_without_mapping(tmp_path)
    (seeds / "mapping_test.yaml").write_text(
        "source: ime\n"
        "rules:\n"
        "  - {category: '1-1-*', pattern: 'شمش|بلوم', product: billet, is_benchmark: true,"
        " priority: 100, note: test}\n"
        "  - {source: codal, company: فخوز, pattern: اسلب, product: slab, market: domestic}\n",
        encoding="utf-8")
    load_seeds(db_session, seeds)
    load_seeds(db_session, seeds)
    rules = db_session.scalars(select(MappingRule).order_by(MappingRule.id)).all()
    assert len(rules) == 2
    assert (rules[0].source, rules[0].category, rules[0].is_benchmark, rules[0].priority) == \
        ("ime", "1-1-*", True, 100)
    assert rules[1].company.ticker == "فخوز" and rules[1].market == "domestic"


def test_mapping_unknown_product(db_session, tmp_path):
    seeds = _seeds_without_mapping(tmp_path)
    (seeds / "mapping_bad.yaml").write_text(
        "source: ime\nrules:\n  - {pattern: x, product: nope}\n", encoding="utf-8")
    with pytest.raises(SeedError):
        load_seeds(db_session, seeds)
