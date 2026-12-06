from orechain.mapping.rules import load_rules, match
from orechain.models import Company, MappingRule, Product


def _pid(session, code):
    return session.query(Product.id).filter_by(code=code).scalar()


def test_rule_engine(seeded_session):
    s = seeded_session
    billet, slab, rebar = _pid(s, "billet"), _pid(s, "slab"), _pid(s, "rebar")
    fkhz = s.query(Company).filter_by(ticker="فخوز").one()
    # Start from an empty rule table: the project's seeds/mapping_*.yaml hold real rules
    # whose number and priorities change over time; this test checks the engine only.
    s.query(MappingRule).delete()
    s.flush()
    assert load_rules(s, "ime") == [] and load_rules(s, "codal") == []
    s.add_all([
        MappingRule(source="ime", category="1-1-*", pattern=r"شمش|بلوم", product_id=billet,
                    is_benchmark=False, priority=10),
        MappingRule(source="ime", category="1-1-*", pattern=r"بلوم\s*150", product_id=billet,
                    is_benchmark=True, priority=50),
        MappingRule(source="ime", category="1-1-7", pattern=None, product_id=slab, priority=5),
        MappingRule(source="ime", category=None, pattern="میلگرد", product_id=rebar, priority=1),
        MappingRule(source="codal", company_id=fkhz.id, pattern="اسلب", product_id=slab,
                    market="domestic", priority=1),
        MappingRule(source="codal", pattern="اسلب", product_id=billet, priority=0),
    ])
    s.flush()

    ime = load_rules(s, "ime")
    assert [r.priority for r in ime] == [50, 10, 5, 1]
    # higher priority benchmark rule wins; Arabic ي and Persian digits normalised
    assert match(ime, name="بلوم ۱۵۰ 5SP", category="1-1-6") == (billet, True, None)
    assert match(ime, name="شمش فولادي", category="1-1-6") == (billet, False, None)
    # exact category
    assert match(ime, name="اسلب", category="1-1-7") == (slab, False, None)
    assert match(ime, name="اسلب", category="1-1-70") is None
    # prefix must match; no-category rule applies anywhere
    assert match(ime, name="شمش", category="2-1-1") is None
    assert match(ime, name="ميلگرد A3", category="9") == (rebar, False, None)
    # category rules need a category
    assert match(ime, name="شمش") is None

    codal = load_rules(s, "codal")
    assert match(codal, name="اسلب", company_id=fkhz.id) == (slab, False, "domestic")
    assert match(codal, name="اسلب", company_id=fkhz.id + 999) == (billet, False, None)
    assert match(codal, name="بیلت") is None
