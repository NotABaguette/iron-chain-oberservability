"""Fixed IME benchmark specs: rule field conditions and the shipped seeds/mapping_ime.yaml.

Names, producers and contract types below are real IME values (1386-1405/09), including
the trades that used to move benchmark prices by their mix rather than by the market.
"""
import re
import shutil

import pytest
from sqlalchemy import select

from orechain.core.config import ROOT_DIR
from orechain.mapping.apply import map_ime_row
from orechain.mapping.rules import (Rule, compile_pattern, compose_pattern, load_rules, match,
                                    split_pattern, validate_pattern)
from orechain.models import MappingRule, Product
from orechain.seeding import SeedError, load_seeds

CASH, CASH_M, FWD, FWD_M, CREDIT = "نقدی", "نقدی (مچینگ)", "سلف", "سلف (مچینگ)", "نسیه"
IMIDRO = "سازمان توسعه و نوسازی معادن و صنایع معدنی ایران"
MAHAN = "توسعه فرآوری صنایع و معادن ماهان سیرجان"
ESFAHAN = "ذوب آهن اصفهان"
MOBARAKEH = "فولاد مبارکه اصفهان"


# --- the rule engine's field conditions ------------------------------------------------

def test_pattern_fields_round_trip():
    stored = compose_pattern("^ورق گرم$", producer="^(?!فولاد اکسین)",
                             contract="^(نقدی|سلف)( \\(مچینگ\\))?$")
    assert stored == "^ورق گرم$;producer=^(?!فولاد اکسین);contract=^(نقدی|سلف)( \\(مچینگ\\))?$"
    assert split_pattern(stored) == ("^ورق گرم$", {"producer": "^(?!فولاد اکسین)",
                                                   "contract": "^(نقدی|سلف)( \\(مچینگ\\))?$"})
    # a field-only rule (no name regex), and plain patterns stay as they were
    assert compose_pattern(None, contract="^نقدی") == ";contract=^نقدی"
    assert split_pattern(";contract=^نقدی") == (None, {"contract": "^نقدی"})
    assert split_pattern("150\\*150 5SP ") == ("150\\*150 5SP ", {})
    assert compose_pattern("x") == "x" and compose_pattern() is None
    assert split_pattern(None) == (None, {})


def test_validate_pattern():
    validate_pattern("^a;producer=b;talar=c")
    with pytest.raises(re.error):
        validate_pattern("^a;contract=(")
    with pytest.raises(ValueError):
        validate_pattern("a;contract=x;contract=y")


def test_field_conditions_must_all_hold():
    rule = Rule(id=1, product_id=7, category="1-1-1", pattern=compile_pattern("5SP"),
                is_benchmark=True, priority=100, producer=compile_pattern("^فولاد"),
                contract=compile_pattern("^نقدی"), talar=compile_pattern("صنعتی"))
    rules = [rule]
    kw = dict(name="شمش بلوم (150*150)5SP", category="1-1-1", producer="فولاد خوزستان",
              contract_type="نقدی", talar="تالار صنعتی و معدنی")
    assert match(rules, **kw) == (7, True, None)
    assert match(rules, **{**kw, "contract_type": "سلف"}) is None
    assert match(rules, **{**kw, "producer": "ذوب آهن اصفهان"}) is None
    assert match(rules, **{**kw, "talar": "تالار حراج باز"}) is None
    # a row without the field never meets a rule that sets it
    assert match(rules, **{**kw, "producer": None}) is None
    # producer/contract/hall are normalised like names (Arabic ي, half-spaces)
    assert match(rules, **{**kw, "producer": "فولاد\u200cخوزستان", "contract_type": "نقدي"}) \
        == (7, True, None)
    # rules without fields ignore them (Codal and older IME rules)
    plain = [Rule(id=2, product_id=8, category="1-1-1")]
    assert match(plain, name="x", category="1-1-1") == (8, False, None)
    assert map_ime_row(plain, "x", "1-1-1", "ریال") == (8, False)


def test_rules_load_fields_from_the_stored_pattern(db_session):
    s = db_session
    p = Product(code="t", name_fa="t", stage="semi")
    s.add(p)
    s.flush()
    s.add(MappingRule(source="ime", category="1-1-1", pattern="5SP;contract=^نقدی",
                      product_id=p.id, is_benchmark=True, priority=1))
    s.flush()
    (rule,) = load_rules(s, "ime")
    assert rule.pattern.pattern == "5SP" and rule.contract.pattern == "^نقدی"
    assert rule.producer is None and rule.talar is None


# --- the shipped benchmark specs ----------------------------------------------------------

# (category, goods name, producer, contract type) -> (product, is_benchmark)
SPEC_CASES = [
    # iron ore: graded ore from the four high-grade sellers only. IMIDRO's stockpile lots
    # (one of them at 18M rial/t on 1405/07/12, a quarter of the day's median) are not.
    ("1-49-198", "سنگ آهن دانه بندی", MAHAN, CASH, ("ore", True)),
    ("1-49-198", "سنگ آهن دانه بندی", "معادن سنگ آهن فلات شرق", FWD, ("ore", True)),
    ("1-49-198", "سنگ آهن دانه بندی", IMIDRO, CASH, ("ore", False)),
    ("1-49-198", "سنگ آهن دانه بندی", "تماس", CASH, ("ore", False)),
    ("1-49-198", "سنگ آهن دانه بندی", MAHAN, CREDIT, ("ore", False)),
    ("1-49-489", "سنگ آهن کلوخه", MAHAN, CASH, ("ore", False)),
    # concentrate / pellet: any producer, cash or forward, never credit
    ("1-49-477", "کنسانتره سنگ آهن", "دلکن کاوان پاسارگاد", CASH, ("concentrate", True)),
    ("1-49-477", "کنسانتره سنگ آهن", "شرکت معدنی وصنعتی چادرملو", FWD_M, ("concentrate", True)),
    ("1-49-477", "کنسانتره سنگ آهن", "شرکت معدنی وصنعتی چادرملو", CREDIT, ("concentrate", False)),
    ("1-49-464", "گندله سنگ آهن", "شرکت معدنی وصنعتی چادرملو", FWD, ("pellet", True)),
    ("1-49-464", "گندله سنگ آهن", "شرکت معدنی وصنعتی چادرملو", CREDIT, ("pellet", False)),
    # sponge iron: DRI cash; briquettes listed under DRI belong to HBI
    ("1-97-452", "آهن اسفنجی", "احیا فولاد گهر زمین", CASH, ("dri", True)),
    ("1-97-452", "آهن اسفنجی", "احیا فولاد گهر زمین", FWD, ("dri", False)),
    ("1-97-452", "آهن اسفنجی بریکت", "صبا فولاد خلیج فارس", CASH, ("hbi", True)),
    ("1-97-452", "آهن اسفنجی بریکت", "صبا فولاد خلیج فارس", CREDIT, ("hbi", False)),
    ("1-97-2706", "آهن اسفنجی بریکت", "صبا فولاد خلیج فارس", FWD, ("hbi", True)),
    # billet: bloom 150x150 3SP/5SP, full length, cash (with its matching fills)
    ("1-1-1", "شمش بلوم (150*150)5SP", "صنایع فولاد مشیز بردسیر", CASH, ("billet", True)),
    ("1-1-1", "شمش بلوم (150*150)5SP", "شرکت معدنی وصنعتی چادرملو", CASH_M, ("billet", True)),
    ("1-1-1", "شمش بلوم (150*150)3SP", "فولاد خوزستان", CASH, ("billet", True)),
    ("1-1-1", "شمش فولادی 3SP-150*150", "فولاد خوزستان", CASH, ("billet", True)),
    ("1-1-1", "شمش بلوم (150*150)5SP", "شرکت معدنی وصنعتی چادرملو", FWD, ("billet", False)),
    ("1-1-1", "شمش بلوم (150*150)5SP", "فولاد خوزستان", CREDIT, ("billet", False)),
    ("1-1-1", "شمش بلوم طول کوتاه (5SP(150*150", "فولاد خوزستان", CASH, ("billet", False)),
    ("1-1-1", "شمش بلوم (150*150)4SP", "فولاد خوزستان", CASH, ("billet", False)),
    ("1-1-1", "شمش بلوم (150*150)1SP", "فولاد خوزستان", CASH, ("billet", False)),
    ("1-1-1", "شمش بلوم (150*150) RST34-2", "فولاد خوزستان", CASH, ("billet", False)),
    ("1-1-1", "شمش بلوم (125*125)5SP", "فولاد خوزستان", CASH, ("billet", False)),
    # slab: grade C, forward
    ("1-1-152", "تختال C", "فولاد خوزستان", FWD_M, ("slab", True)),
    ("1-1-152", "تختال C", "فولاد خوزستان", CASH, ("slab", False)),
    # rebar: A3, cash or forward, never credit
    ("1-1-6", "میلگرد 14تا20-A3", "تولیدی فولاد سپید فراب کویر", FWD, ("rebar", True)),
    ("1-1-6", "میلگرد 14تا20-A3", "تولیدی فولاد سپید فراب کویر", CREDIT, ("rebar", False)),
    ("1-1-6", "میلگرد متوسط 16، 18، 20", "صبا فولاد زاگرس", CASH, ("rebar", False)),
    ("1-1-8", "سبد میلگرد 14 تا 25 A3", "ذوب آهن اصفهان", CASH, ("rebar", True)),
    # beam: medium IPE from Esfahan Steel only
    ("1-1-2", "تیرآهن 14 تا 18", ESFAHAN, CASH, ("beam", True)),
    ("1-1-2", "تیرآهن 16", ESFAHAN, FWD, ("beam", True)),
    ("1-1-2", "تیرآهن 14 تا 18", "مجتمع فولاد ظفر بناب", CASH, ("beam", False)),
    ("1-1-2", "تیرآهن 14 بال پهن", ESFAHAN, CASH, ("beam", False)),
    ("1-1-2", "تیرآهن 16 بال شیب دار", ESFAHAN, CASH, ("beam", False)),
    ("1-1-2", "تیرآهن 14 تا 18", ESFAHAN, CREDIT, ("beam", False)),
    # sections: cash and credit, not forward
    ("1-1-99", "نبشی 5", "فولاد الماس یزد", CREDIT, ("sections", True)),
    ("1-1-78", "ناودانی 12", "صنایع فولاد کبکان", CASH, ("sections", True)),
    ("1-1-99", "نبشی 5", "نورد فولاد خاوران", FWD, ("sections", False)),
    # HRC: Mobarakeh Steel's standard coil only (its monthly HR lot, B/C before 1399, its
    # plain «ورق گرم» lots); other mills, Oxin plate, off-grade and thickness lots are not
    ("1-1-9", "ورق گرم HR", MOBARAKEH, FWD, ("hrc", True)),
    ("1-1-9", "ورق گرم HR", MOBARAKEH, FWD_M, ("hrc", True)),
    ("1-1-9", "ورق گرم B", MOBARAKEH, FWD, ("hrc", True)),
    ("1-1-9", "ورق گرم C", MOBARAKEH, CASH, ("hrc", True)),
    ("1-1-9", "ورق گرم", MOBARAKEH, CASH, ("hrc", True)),
    ("1-1-9", "ورق گرم", "فولاد کاویان", CASH, ("hrc", False)),
    ("1-1-9", "ورق گرم B", "مجتمع فولاد گیلان", CASH, ("hrc", False)),
    ("1-1-9", "ورق گرم", "فولاد اکسین خوزستان", CASH, ("hrc", False)),
    ("1-1-9", "ورق خارج از گونه BJ", MOBARAKEH, CASH, ("hrc", False)),
    ("1-1-9", "ورق گرم 8 تا 12.49", MOBARAKEH, CASH, ("hrc", False)),
    ("1-1-9", "ورق گرم HR", MOBARAKEH, CREDIT, ("hrc", False)),
    ("1-1-2580", "ورق گرم نوردکاران", MOBARAKEH, FWD, ("hrc", False)),
    # CRC / galvanized: the standard grade names
    ("1-1-10", "ورق سرد B", "فولاد مبارکه اصفهان", CASH, ("crc", True)),
    ("1-1-10", "ورق سرد 0/5 تا 2", "فولاد مبارکه اصفهان", CASH, ("crc", False)),
    ("1-1-17", "ورق گالوانیزه G", "فولاد مبارکه اصفهان", FWD, ("galvanized", True)),
    ("1-1-17", "ورق گالوانیزه G", "فولاد مبارکه اصفهان", CREDIT, ("galvanized", False)),
    # wire rod
    ("1-1-147", "میلگرد کلاف 5.5-3sp", "فولاد خوزستان", CASH, ("wire_rod", True)),
    ("1-1-147", "میلگرد کلاف 6.5-SAE1008", "فولاد خوزستان", CASH, ("wire_rod", False)),
]


@pytest.fixture
def ime_rules(seeded_session):
    s = seeded_session
    code = {p.id: p.code for p in s.scalars(select(Product))}
    return load_rules(s, "ime"), code


@pytest.mark.parametrize("category,name,producer,contract,expected", SPEC_CASES)
def test_shipped_benchmark_specs(ime_rules, category, name, producer, contract, expected):
    rules, code = ime_rules
    pid, bench = map_ime_row(rules, name, category, "ریال", producer, contract,
                             "تالار صنعتی و معدنی")
    assert (code.get(pid), bench) == expected


def test_benchmark_needs_the_fields(ime_rules):
    """A trade without producer or contract type can only be non-benchmark."""
    rules, code = ime_rules
    for category, name, producer, contract, (product, _) in SPEC_CASES:
        pid, bench = map_ime_row(rules, name, category, "ریال")
        assert (code.get(pid), bench) == (product, False), (category, name)


def test_every_benchmark_rule_sets_a_contract(seeded_session):
    """Credit trades never enter a benchmark except where the spec says so (sections)."""
    rules = seeded_session.scalars(select(MappingRule).where(
        MappingRule.source == "ime", MappingRule.is_benchmark.is_(True))).all()
    assert rules
    for r in rules:
        _, fields = split_pattern(r.pattern)
        assert "contract" in fields, r.pattern
        credit_ok = re.search(fields["contract"], "نسیه") is not None
        assert credit_ok == (r.category in ("1-1-78", "1-1-99")), r.pattern


# --- the seeder ---------------------------------------------------------------------------

def _seeds(tmp_path, body):
    seeds = tmp_path / "seeds"
    shutil.copytree(ROOT_DIR / "seeds", seeds, ignore=shutil.ignore_patterns("mapping_*.yaml"))
    (seeds / "mapping_test.yaml").write_text(body, encoding="utf-8")
    return seeds


def test_seeder_folds_fields_into_the_pattern(db_session, tmp_path):
    seeds = _seeds(tmp_path,
                   "source: ime\n"
                   "contracts: {cash: &cash '^نقدی'}\n"
                   "rules:\n"
                   "  - {category: '1-1-1', pattern: '5SP', contract: *cash, product: billet,"
                   " is_benchmark: true, priority: 100}\n"
                   "  - {category: '1-1-2', producer: '^ذوب آهن', product: beam}\n")
    load_seeds(db_session, seeds)
    load_seeds(db_session, seeds)  # same key: kept, not duplicated
    rows = db_session.scalars(select(MappingRule).order_by(MappingRule.id)).all()
    assert [r.pattern for r in rows] == ["5SP;contract=^نقدی", ";producer=^ذوب آهن"]


def test_seeder_rejects_a_bad_field_regex(db_session, tmp_path):
    seeds = _seeds(tmp_path, "source: ime\nrules:\n"
                             "  - {category: '1-1-1', contract: '(', product: billet}\n")
    with pytest.raises(SeedError):
        load_seeds(db_session, seeds)
