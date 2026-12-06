"""Synthetic data builders shared by the metrics and API tests (no tests in this module).

``build_world(session)`` adds, on top of the seeded reference data:
- free USD: 1405/07 days at 1,000,000 and 1405/08 days at 2,000,000 / 2,200,000 (mean 2.1M);
  NIMA 1,500,000 in 1405/08;
- IME benchmark trades for 1405/07 and 1405/08 (billet, rebar, pellet, dri, slab, hrc),
  plus rows that must be ignored (zero qty, NULL price, non-benchmark, USD);
- Codal rows for Khuzestan (real Aban 1405 billet figures) and a second company;
- Codal energy for Khuzestan in 1405/08.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import select

from orechain.core.jalali import to_gregorian
from orechain.models import (CodalLetter, Company, CompanyEnergyMonth, CompanyMonth, FxRate,
                             ImeTrade, Product)

FKHZ_DOM_QTY, FKHZ_DOM_AMT = 126_117, 103_592_820
FKHZ_EXP_QTY, FKHZ_EXP_AMT = 17_145, 12_915_645


def pid(s, code: str) -> int:
    return s.scalar(select(Product.id).where(Product.code == code))


def cid(s, ticker: str) -> int:
    return s.scalar(select(Company.id).where(Company.ticker == ticker))


def add_fx(s, jday: str, close: float, kind: str = "free") -> None:
    y, m = int(jday[:4]), int(jday[5:7])
    s.add(FxRate(gdate=to_gregorian(jday), kind=kind, jdate=jday, jyear=y, jmonth=m,
                 close=close, open=close, high=close, low=close))


_pk = [1000]


def add_trade(s, code: str | None, jday: str, price: float | None, qty: float | None,
              bench: bool = True, currency: str = "ریال") -> None:
    _pk[0] += 1
    y, m = int(jday[:4]), int(jday[5:7])
    s.add(ImeTrade(report_pk=_pk[0], gdate=to_gregorian(jday), jdate=jday, jyear=y, jmonth=m,
                   goods_name=f"g-{code}", product_id=pid(s, code) if code else None,
                   is_benchmark=bench, price_avg=price, qty=qty, currency=currency,
                   contract_type="نقدی"))


def add_cm(s, ticker, code, raw, market, ym_, prod=None, qty=None, amount=None, letter=None):
    y, m = int(ym_[:4]), int(ym_[5:7])
    rate = amount * 1e6 / qty if amount and qty else None
    s.add(CompanyMonth(company_id=cid(s, ticker), product_id=pid(s, code) if code else None,
                       raw_name=raw, market=market, jyear=y, jmonth=m, prod_qty=prod,
                       sales_qty=qty, sales_amount=amount, rate=rate, letter_id=letter))


def add_energy(s, ticker, carrier, unit, ym_, qty, amount):
    y, m = int(ym_[:4]), int(ym_[5:7])
    s.add(CompanyEnergyMonth(company_id=cid(s, ticker), carrier=carrier, raw_name=carrier,
                             unit=unit, jyear=y, jmonth=m, qty=qty, amount=amount,
                             rate=amount * 1e6 / qty))


def build_world(s) -> None:
    for d, c in (("1405/07/05", 1_000_000), ("1405/07/20", 1_000_000),
                 ("1405/08/05", 2_000_000), ("1405/08/20", 2_200_000)):
        add_fx(s, d, c)
    add_fx(s, "1405/08/10", 1_500_000, "nima")
    # IME, 1405/07
    add_trade(s, "billet", "1405/07/10", 700_000_000, 1000)
    add_trade(s, "rebar", "1405/07/10", 800_000_000, 100)
    add_trade(s, "pellet", "1405/07/10", 150_000_000, 100)
    # IME, 1405/08: billet weighted = (800M*1000 + 900M*3000)/4000 = 875M
    add_trade(s, "billet", "1405/08/10", 800_000_000, 1000)
    add_trade(s, "billet", "1405/08/12", 900_000_000, 3000)
    add_trade(s, "billet", "1405/08/12", 5_000_000_000, 0)           # zero qty: ignored
    add_trade(s, "billet", "1405/08/12", None, 500)                  # no price: ignored
    add_trade(s, "billet", "1405/08/12", 9_000_000_000, 500, bench=False)  # not benchmark
    add_trade(s, "billet", "1405/08/12", 9_000_000_000, 500, currency="دلار")  # USD trade
    add_trade(s, "rebar", "1405/08/10", 1_000_000_000, 100)
    add_trade(s, "pellet", "1405/08/10", 200_000_000, 100)
    add_trade(s, "dri", "1405/08/10", 500_000_000, 100)
    add_trade(s, "slab", "1405/08/10", 950_000_000, 100)
    add_trade(s, "hrc", "1405/08/10", 1_200_000_000, 100)
    # Codal letters + rows
    fkhz, foolad = cid(s, "فخوز"), cid(s, "فولاد")
    s.add(CodalLetter(tracing_no=1643680, company_id=fkhz, title="t", period_end="1405/08/30",
                      jyear=1405, jmonth=8, period_months=1, publish_dt="1405/09/04 13:38:49",
                      url="https://www.codal.ir/x", parse_status="parsed"))
    s.flush()
    add_cm(s, "فخوز", "billet", "بلوم ، بیلت", "domestic", "1405/08", prod=176_818,
           qty=FKHZ_DOM_QTY, amount=FKHZ_DOM_AMT, letter=1643680)
    add_cm(s, "فخوز", "billet", "بلوم ، بیلت", "export", "1405/08", prod=None,
           qty=FKHZ_EXP_QTY, amount=FKHZ_EXP_AMT, letter=1643680)
    add_cm(s, "فخوز", "slab", "اسلب", "domestic", "1405/08", prod=119_599, qty=128_938,
           amount=120_821_891, letter=1643680)
    add_cm(s, "فخوز", "dri", "آهن اسفنجی", "domestic", "1405/08", prod=267_863, qty=0, amount=0)
    add_cm(s, "فخوز", "pellet", "گندله", "domestic", "1405/08", prod=260_280, qty=0, amount=0)
    add_cm(s, "فخوز", "billet", "بلوم ، بیلت", "domestic", "1405/07", prod=86_342, qty=88_555,
           amount=64_049_396)
    # second company: production repeated on the export row (must be counted once)
    add_cm(s, "فولاد", "billet", "شمش", "domestic", "1405/08", prod=1000, qty=500, amount=400_000)
    add_cm(s, "فولاد", "billet", "شمش", "export", "1405/08", prod=1000, qty=300, amount=300_000)
    # Khuzestan energy 1405/08 (Codal: elec MWh, gas m³; amounts million rial)
    add_energy(s, "فخوز", "elec", "مگاوات ساعت", "1405/08", 412_434, 12_647_618)
    add_energy(s, "فخوز", "gas", "مترمکعب", "1405/08", 98_568_288, 24_083_079)
    s.add(CompanyEnergyMonth(company_id=fkhz, carrier="water", raw_name="آب", unit="مترمکعب",
                             jyear=1405, jmonth=8, qty=4_031_983, amount=1_280_776))
    s.flush()
    s.commit()


TODAY = date(2026, 12, 6)  # 1405/09/15
