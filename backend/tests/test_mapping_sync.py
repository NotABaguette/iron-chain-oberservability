"""``python -m orechain.mapping.sync``: an existing database's rules follow changed seeds."""
import shutil
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select

from orechain.collectors import ime
from orechain.core.config import ROOT_DIR
from orechain.mapping import apply, sync
from orechain.models import AuditLog, ImeTrade, MappingRule, Product
from orechain.seeding import load_seeds

FIX = Path(__file__).parent / "fixtures" / "ime" / "steel_chain_1405_09.json"

OLD = ("source: ime\nrules:\n"
       "  - {category: '1-1-1', pattern: '5SP', product: billet, is_benchmark: true,"
       " priority: 100}\n"
       "  - {category: '1-1-1', product: billet, priority: 50}\n")
NEW = ("source: ime\nrules:\n"
       "  - {category: '1-1-1', pattern: '5SP', contract: '^نقدی', product: billet,"
       " is_benchmark: true, priority: 100}\n"
       "  - {category: '1-1-1', product: billet, priority: 50, note: other billet}\n")


def _seeds(tmp_path, body):
    seeds = tmp_path / "seeds"
    if not seeds.exists():
        shutil.copytree(ROOT_DIR / "seeds", seeds,
                        ignore=shutil.ignore_patterns("mapping_*.yaml"))
    (seeds / "mapping_ime.yaml").write_text(body, encoding="utf-8")
    return seeds


def _bench(s):
    """report_pk -> is_benchmark for the three billet trades of the fixture."""
    rows = s.execute(select(ImeTrade.report_pk, ImeTrade.is_benchmark)
                     .where(ImeTrade.category == "1-1-1")).all()
    return dict(rows)


def _old_database(db_session, tmp_path):
    """A database seeded and mapped with OLD rules, plus one rule added in the app."""
    s = db_session
    seeds = _seeds(tmp_path, OLD)
    load_seeds(s, seeds)
    ime.upsert_trades(s, ime.decode_response(FIX.read_bytes()), rules=[])
    rebar = s.scalar(select(Product.id).where(Product.code == "rebar"))
    app_rule = MappingRule(source="ime", category="1-1-6", product_id=rebar, priority=5)
    s.add(app_rule)
    s.flush()
    s.add(AuditLog(username="u", action="mapping_rule.create", at=datetime.now(UTC),
                   detail=f"{app_rule.id} ime cat=1-1-6 pattern=None -> rebar; changed 2"))
    apply.apply_ime(s)
    s.commit()
    assert _bench(s) == {693351: True, 693358: True, 693357: True}  # forward lot included
    return seeds, app_rule.id


def test_seed_alone_leaves_the_old_rule_winning(db_session, tmp_path):
    s = db_session
    seeds, _ = _old_database(db_session, tmp_path)
    _seeds(tmp_path, NEW)
    load_seeds(s, seeds)  # inserts the new rule next to the old one
    apply.apply_ime(s)
    assert _bench(s)[693357] is True  # the older rule (lower id) still wins


def test_sync_makes_rules_equal_the_seeds(db_session, tmp_path):
    s = db_session
    seeds, app_id = _old_database(db_session, tmp_path)
    _seeds(tmp_path, NEW)
    before = s.scalar(select(func.count()).select_from(MappingRule))

    rep = sync.sync(s, "ime", seeds, dry_run=True)
    assert (rep["inserted"], rep["updated"], rep["deleted"], rep["unchanged"]) == (1, 1, 1, 0)
    assert len(rep["kept_app_rules"]) == 1 and rep["kept_app_rules"][0].startswith(f"#{app_id} ")
    assert rep["mapping"]["changed"] == 1
    assert s.scalar(select(func.count()).select_from(MappingRule)) == before  # nothing written
    assert _bench(s)[693357] is True

    rep = sync.sync(s, "ime", seeds)
    s.commit()
    rules = s.scalars(select(MappingRule).order_by(MappingRule.id)).all()
    assert [(r.category, r.pattern, r.priority, r.note) for r in rules] == [
        ("1-1-1", None, 50, "other billet"),          # kept its id, values from the YAML
        ("1-1-6", None, 5, None),                     # added in the app: kept
        ("1-1-1", "5SP;contract=^نقدی", 100, None),   # new spec inserted
    ]
    assert rules[1].id == app_id
    assert _bench(s) == {693351: True, 693358: True, 693357: False}
    assert rep["ties"] == 0

    again = sync.sync(s, "ime", seeds)
    assert (again["inserted"], again["updated"], again["deleted"]) == (0, 0, 0)
    assert again["mapping"]["changed"] == 0


def test_sync_after_db_seed_deletes_the_stale_rule(db_session, tmp_path):
    s = db_session
    seeds, _ = _old_database(db_session, tmp_path)
    _seeds(tmp_path, NEW)
    load_seeds(s, seeds)
    rep = sync.sync(s, "ime", seeds)
    assert (rep["inserted"], rep["deleted"]) == (0, 1)
    assert _bench(s)[693357] is False


def test_ties_are_reported(db_session, tmp_path):
    s = db_session
    seeds, _ = _old_database(db_session, tmp_path)
    _seeds(tmp_path, OLD + "  - {category: '1-1-1', pattern: 'بلوم', product: slab,"
                           " priority: 100}\n")
    rep = sync.sync(s, "ime", seeds)
    assert rep["ties"] >= 1 and "priority 100" in rep["tie_examples"][0]


def test_cli_dry_run(db_engine, tmp_path, capsys):
    from orechain.core.db import session_scope
    with session_scope() as s:
        seeds, _ = _old_database(s, tmp_path)
    _seeds(tmp_path, NEW)
    assert sync.main(["--source", "ime", "--seeds-dir", str(seeds), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "would change rules: 1 inserted, 1 updated, 1 deleted" in out
    assert "(added in the app)" in out
    with session_scope() as s:
        assert _bench(s)[693357] is True


def test_project_seeds_sync_cleanly(seeded_session):
    """A fresh install already equals the seeds: nothing to change (setup runs it every time)."""
    rep = sync.sync(seeded_session, "ime", ROOT_DIR / "seeds")
    assert (rep["inserted"], rep["updated"], rep["deleted"]) == (0, 0, 0)
    assert rep["mapping"]["total"] == 0 and rep["mapping"]["changed"] == 0
    assert rep["labels_updated"] == [] and rep["labels_kept"] == []


def test_spec_labels_follow_the_seeds_unless_edited(seeded_session):
    s = seeded_session
    prod = {p.code: p for p in s.scalars(select(Product))}
    want = {c: prod[c].benchmark_spec for c in ("billet", "slab", "rebar", "hrc")}
    prod["billet"].benchmark_spec = "بلوم 150×150 5SP"   # the label shipped before
    prod["hrc"].benchmark_spec = "ورق گرم"               # the label shipped before
    prod["slab"].benchmark_spec = None                   # never set
    prod["rebar"].benchmark_spec = "میلگرد ۱۴ تا ۲۰ ما"   # changed by hand
    s.commit()

    rep = sync.sync(s, "ime", ROOT_DIR / "seeds", dry_run=True)
    assert len(rep["labels_updated"]) == 3
    s.expire_all()
    assert prod["billet"].benchmark_spec == "بلوم 150×150 5SP"  # dry run wrote nothing

    rep = sync.sync(s, "ime", ROOT_DIR / "seeds")
    s.commit()
    assert sorted(x.split(":")[0] for x in rep["labels_updated"]) == ["billet", "hrc", "slab"]
    assert [x.split(":")[0] for x in rep["labels_kept"]] == ["rebar"]
    assert prod["billet"].benchmark_spec == want["billet"] == "بلوم 150×150 3SP/5SP، نقدی"
    assert prod["hrc"].benchmark_spec == want["hrc"] == "ورق گرم فولاد مبارکه"
    assert prod["slab"].benchmark_spec == want["slab"]
    assert prod["rebar"].benchmark_spec == "میلگرد ۱۴ تا ۲۰ ما"
    assert sync.sync(s, "ime", ROOT_DIR / "seeds")["labels_updated"] == []


def test_setup_scripts_sync_after_seed():
    commands = {
        "scripts/linux/setup.sh": ('"$VENV_PY" -m orechain db seed',
                                   '"$VENV_PY" -m orechain.mapping.sync --source ime'),
        "scripts/setup.ps1": ("@('-m', 'orechain', 'db', 'seed')",
                              "@('-m', 'orechain.mapping.sync', '--source', 'ime')"),
    }
    for script, (seed, step) in commands.items():
        text = (ROOT_DIR / script).read_text(encoding="utf-8")
        assert 0 < text.index(seed) < text.index(step), script
