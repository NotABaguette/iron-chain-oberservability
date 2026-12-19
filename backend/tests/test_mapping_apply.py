import argparse
from pathlib import Path

from sqlalchemy import select

from orechain.collectors import ime
from orechain.mapping import apply
from orechain.models import ImeTrade, MappingRule, Product

FIX = Path(__file__).parent / "fixtures" / "ime"


def _pid(s, code):
    return s.scalar(select(Product.id).where(Product.code == code))


def _load(s):
    rows = ime.decode_response((FIX / "steel_chain_1405_09.json").read_bytes())
    ime.upsert_trades(s, rows, rules=[])
    s.query(MappingRule).delete()  # test against explicit rules, not the seed file
    s.flush()


def test_apply_ime_maps_and_reapplies(seeded_session):
    s = seeded_session
    _load(s)
    billet, rebar = _pid(s, "billet"), _pid(s, "rebar")
    s.add_all([
        MappingRule(source="ime", category="1-1-1", product_id=billet, priority=0),
        MappingRule(source="ime", category="1-1-1", pattern=r"150\*150\)?\s*5SP",
                    product_id=billet, is_benchmark=True, priority=10),
    ])
    s.flush()
    st = apply.apply_ime(s)
    assert st["total"] == 13 and st["mapped"] == 3 and st["benchmark"] == 3
    assert st["changed"] == 3
    assert apply.apply_ime(s)["changed"] == 0  # idempotent

    # rule edits take effect
    s.add(MappingRule(source="ime", category="1-1-6", product_id=rebar, priority=0))
    s.flush()
    st = apply.apply_ime(s)
    assert st["mapped"] == 5 and st["changed"] == 2

    top = apply.unmapped_ime(s, 3)
    assert len(top) == 3 and all(t["rows"] >= 1 for t in top)
    assert {"goods_name", "category", "rows", "qty", "last_jdate"} <= set(top[0])


def test_non_rial_never_mapped(seeded_session):
    s = seeded_session
    _load(s)
    s.add(MappingRule(source="ime", category="1-1-*", product_id=_pid(s, "billet")))
    s.flush()
    from orechain.mapping.rules import load_rules
    rules = load_rules(s, "ime")
    assert apply.map_ime_row(rules, "x", "1-1-1", "ریال")[0] is not None
    assert apply.map_ime_row(rules, "x", "1-1-1", "دلار") == (None, False)


def test_seed_rules_map_fixture(seeded_session):
    """The shipped seeds/mapping_ime.yaml maps every fixture trade to the expected product."""
    s = seeded_session
    rows = ime.decode_response((FIX / "steel_chain_1405_09.json").read_bytes())
    ime.upsert_trades(s, rows, rules=[])
    apply.apply_ime(s)
    got = {t.report_pk: (t.product_id, t.is_benchmark) for t in s.scalars(select(ImeTrade))}
    code = {p.id: p.code for p in s.scalars(select(Product))}
    by_pk = {pk: (code.get(pid), b) for pk, (pid, b) in got.items()}
    assert by_pk[693351] == ("billet", True)       # bloom 150x150 5SP, cash
    assert by_pk[693357] == ("billet", False)      # the same bloom sold forward
    assert by_pk[694056] == ("rebar", True)        # rebar 14-20 A3, forward
    assert by_pk[694052] == ("rebar", False)       # medium rebar without grade
    assert by_pk[694068] == ("hrc", False)         # plain «ورق گرم» from Kavian: not Mobarakeh
    assert by_pk[692986] == ("concentrate", True)
    assert by_pk[692974] == ("pellet", True)
    assert by_pk[693109] == ("dri", True)
    assert all(c is not None for c, _ in by_pk.values())
    # the collector maps with the same fields (producer, contract type, hall)
    s.query(ImeTrade).delete()
    from orechain.mapping.rules import load_rules
    ime.upsert_trades(s, rows, rules=load_rules(s, "ime"))
    again = {t.report_pk: (code.get(t.product_id), t.is_benchmark)
             for t in s.scalars(select(ImeTrade))}
    assert again == by_pk


def test_run_codal_missing_is_reported(monkeypatch, capsys):
    import importlib

    real = importlib.import_module

    def fake(name, *a, **k):
        if name == "orechain.parsers.codal.resolve":
            err = ModuleNotFoundError("no")
            err.name = name
            raise err
        return real(name, *a, **k)

    monkeypatch.setattr(apply.importlib, "import_module", fake)
    assert apply.run(argparse.Namespace(source="codal")) == 2
    assert "not available" in capsys.readouterr().err
