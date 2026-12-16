"""examples/markets.py: futures, Hong Kong and US questions. The expected numbers below are written by hand from the
quoted source text of the records named (quoted in the comments), not copied from the script's output."""
import importlib.util
import os
from decimal import Decimal

import marina_rules as mr

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _mod():
    spec = importlib.util.spec_from_file_location("markets_example", os.path.join(ROOT, "examples", "markets.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _by_label():
    return {c["label"]: c for c in _mod().cases()}


def _quoted(record_id, *phrases):
    """Each phrase appears in a quote of the record: the expected value below rests on that text."""
    rec = {r.id: r for r in mr.records()}[record_id]
    text = " ".join(s["quote"] for s in rec.sources)
    for p in phrases:
        assert p in text, (record_id, p)


D = Decimal


def test_shfe_copper_band_changed_and_ends_in_a_known_gap():
    c = _by_label()
    a = c["Copper: limit prices on a previous settlement of 10000"]
    # 2024-05-07: "LOWER_VALUE":"0.07" … "UPPER_VALUE":"0.07"; 2025-01-27: "涨跌停板幅度调整为10%"
    _quoted("cn.futures.price_limit_pct_of_prev_settlement.shfe_cu.2024-05-07", '"UPPER_VALUE":"0.07"')
    _quoted("cn.futures.price_limit_pct_of_prev_settlement.shfe_cu.2025-01-27", "涨跌停板幅度调整为10%")
    assert a["constant"] == (0.07, D("10700"), D("9300"))
    assert a["marina"] == (0.10, D("11000"), D("9000"))
    assert a["record_id"] == "cn.futures.price_limit_pct_of_prev_settlement.shfe_cu.2025-01-27"
    b = c["Copper: limit prices after the last recorded band"]
    assert b["status"] == "OUT_OF_COVERAGE" and b["marina"] is None and "G-0036" in b["known_gap_ids"]
    assert b["marina_text"].startswith("REFUSED OUT_OF_COVERAGE")


def test_contract_dependent_fee_needs_the_contract():
    c = _by_label()
    # "氧化铝期货的交易手续费调整为成交金额的万分之一"; "AO2509 合约交易手续费调整为成交金额的万分之三"
    _quoted("cn.futures.trans_fee_rate.shfe_ao.other_contracts.2025-05-26", "成交金额的万分之一")
    _quoted("cn.futures.trans_fee_rate.shfe_ao.ao2509.2025-05-26", "AO2509 合约交易手续费调整为成交金额的万分之三")
    a = c["Alumina: exchange fee on a turnover of 1000000, contract ao2509"]
    assert a["constant"] == (0.0001, D("100"))
    assert a["marina"] == (0.0003, D("300"))
    b = c["Alumina: the same fee asked without a contract"]
    assert b["status"] == "MISSING_CONTEXT" and b["marina"] is None
    assert "missing context: contract" in b["marina_text"] and b["marina_text"].startswith("REFUSED")


def test_hong_kong_no_daily_limit_auction_band_and_price_table():
    c = _by_label()
    # "securities listed on the Exchange are not [subject to trading bands]"
    _quoted("hk.price_limit_pct.hk_stock.2010-01-01", "while securities listed on the Exchange are not")
    a = c["A stock: daily price limit"]
    assert a["marina"] == ("unlimited",) and a["constant"] == (0.10,)
    # "Stage 1 Upper and Lower Price Limits are ± 15% from previous closing price"
    _quoted("hk.opening_auction_limit_pct.hk_stock.2020-10-19", "± 15% from previous closing price")
    b = c["A stock: order price band in the first stage of the pre-opening auction, previous close 20.00"]
    assert b["constant"] == ("unlimited",)
    assert b["marina"] == (0.15, D("23"), D("17"))
    r = c["A stock: the same band asked for 2019"]
    assert r["status"] == "OUT_OF_COVERAGE" and "G-HK-0005" in r["known_gap_ids"] and r["marina"] is None
    # until 2025-08-04 "Over 10.00 to 20.00 0.020"; from 2025-08-04 (and 2026-08-03) "Over 10.00 to 20.00 _____ 0.010"
    _quoted("hk.tick_size_table.hk_stock.2010-01-01", "Over 10.00 to 20.00 0.020")
    _quoted("hk.tick_size_table.hk_stock.2026-08-03", "Over 10.00 to 20.00 _____ 0.010")
    t = c["A stock: price step at a price of 15.00"]
    assert t["constant"] == (0.01,) and t["marina"] == (0.02,)


def test_us_luld_by_tier_time_and_date_and_hours_by_listing_exchange():
    c = _by_label()
    # "Tier 1 … more than $3.00 shall be 5%"; "Tier 2 … more than $3.00 shall be 10%"; before 2020-02-24 "applying
    # double the Percentage Parameters … between 3:35 p.m. and 4:00 p.m."; Amendment 18 eliminates it for Tier 2 > $3.
    _quoted("us.luld_band.us_stock.2014-02-24", "Reference Price more than $3.00 shall be 10%",
            "applying double the Percentage Parameters between 9:30 a.m. and 9:45 a.m., and between 3:35 p.m. and 4:00 p.m.")
    _quoted("us.luld_band.us_stock.2020-02-24", "between 3:35 - 4:00 p.m. for Tier 2 NMS stocks with a reference price above $3.00")
    old = c["A Tier 2 stock listed on Nasdaq: LULD band at 15:50, reference price 40.00"]
    new = c["The same stock and time in 2025"]
    assert old["constant"] == new["constant"] == (0.05, D("42"), D("38"))
    assert old["marina"] == (D("0.2"), D("48"), D("32"))
    assert new["marina"] == (D("0.1"), D("44"), D("36"))
    # Nasdaq: "pre-market trading in all NMS securities at 4:00 A.M." … "until 8:00 P.M."
    _quoted("us.extended_hours.us_stock.xnas.2013-03-18", "pre-market trading in all NMS securities at 4:00 A.M.")
    nasdaq = c["A stock listed on Nasdaq: extended trading hours"]
    assert nasdaq["marina"] == (["04:00", "09:30"], ["16:00", "20:00"])
    nyse = c["A stock listed on NYSE: extended trading hours"]
    assert nyse["status"] == "OUT_OF_COVERAGE" and nyse["marina"] is None and "G-US-0008" in nyse["known_gap_ids"]


def test_every_market_has_a_refusal_and_every_answer_names_its_record():
    cs = _mod().cases()
    assert {c["market"] for c in cs if c["status"] != "DETERMINED"} == {c["market"] for c in cs}
    for c in cs:
        if c["status"] == "DETERMINED":
            assert c["record_id"] and c["record_id"] in c["marina_text"]
        else:
            assert c["marina_text"].startswith("REFUSED " + c["status"])


def test_rows_are_labelled_invented_and_the_script_runs(capsys):
    mod = _mod()
    assert "INVENTED" in mod.__doc__ and all(set(r) >= {"market", "case", "label", "date"} for r in mod.INVENTED)
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert "INVENTED" in out and mr.citation() in out
    assert "A-share" not in out          # the script checks no fills and says nothing about the checker
