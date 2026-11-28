"""Announced overnight launch, publication boundaries and temporary snapshot expiry."""
import pytest

import marina_rules as mr
from marina_rules.contract import resolve


SCOPES = ("us_stock", "us_etf")
DAY_EXTENDED = {"pre_market": ["04:00", "09:30"], "post_market": ["16:00", "20:00"]}


@pytest.mark.parametrize("scope", SCOPES)
def test_xnas_execution_hours_cutover(scope):
    assert mr.rule_at("extended_hours", "2026-12-05", scope, "XNAS") == DAY_EXTENDED
    for date in ("2026-12-06", "2026-12-07"):
        assert mr.rule_at("extended_hours", date, scope, "XNAS") == {
            **DAY_EXTENDED, "overnight": ["21:00", "03:55"],
            "overnight_start_weekdays": ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday"]}


@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("market", ("XNYS", "XNAS", "XNYS+XNAS"))
@pytest.mark.parametrize("date", ("2026-12-06", "2027-02-09"))
def test_overnight_overlay_value(scope, market, date):
    decision = resolve("luld_band_overnight", date, scope, market)
    assert decision["status"] == "DETERMINED"
    assert decision["result"]["value"] == {
        "hours": ["21:00", "04:00"],
        "start_weekdays": ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday"],
        "phase": 1,
        "static": True,
        "pct": 0.2,
        "reference_prices": {
            "closing_price": "primary_listing_market_official_close",
            "consolidated_price": "consolidated_last_round_lot_sale",
            "consolidated_snapshot_et": "19:30",
            "corporate_action_adjusted": True,
            "lower_reference": "min_of_two",
            "upper_reference": "max_of_two",
        },
        "minimum_width_by_closing_price": [
            {"lt": 1.0, "min_abs_width": 1.0},
            {"ge": 1.0, "min_abs_width": 3.0},
        ],
        "leverage_multiplier_applies_to": ["pct", "min_abs_width"],
        "lower_price_floor": 0.0,
        "automatic_trading_pause": False,
    }
    record = mr.record_at("luld_band_overnight", date, scope, market)
    assert record.unit == "USD" and record.verification == "single-source"


@pytest.mark.parametrize("scope,gap_id", (("us_stock", "G-US-0016"), ("us_etf", "G-US-0017")))
@pytest.mark.parametrize("market", ("XNYS", "XNAS", "XNYS+XNAS"))
def test_overnight_overlay_boundaries(scope, gap_id, market):
    before = resolve("luld_band_overnight", "2026-12-05", scope, market)
    assert before["status"] == "OUT_OF_COVERAGE" and before["known_gap_ids"] == []
    with pytest.raises(KeyError):
        mr.record_at("luld_band_overnight", "2026-12-05", scope, market)
    expired = resolve("luld_band_overnight", "2027-02-10", scope, market)
    assert expired["status"] == "OUT_OF_COVERAGE" and expired["known_gap_ids"] == [gap_id]


@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("market", ("XNYS", "XNAS"))
def test_daytime_luld_is_unchanged(scope, market):
    assert mr.rule_at("luld_band", "2026-12-07", scope, market) == mr.rule_at(
        "luld_band", "2026-12-01", scope, market)
    assert mr.record_at("luld_band", "2026-12-07", scope, market).effective_from == "2020-02-24"


@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("rule,published,eve", (
    ("extended_hours", "2026-11-06", "2026-11-05"),
    ("luld_band_overnight", "2026-11-10", "2026-11-09"),
))
def test_publication_not_recording_controls_as_of(scope, rule, published, eve):
    for as_of in ("2026-11-01", eve):
        assert resolve(rule, "2026-12-06", scope, "XNAS", as_of=as_of)["status"] == "NOT_YET_PUBLISHED"
    # Both are knowable on publication, before recorded_at 2026-11-28.
    for as_of in (published, "2026-11-28"):
        decision = resolve(rule, "2026-12-06", scope, "XNAS", as_of=as_of)
        assert decision["status"] == "DETERMINED"
        assert decision["result"]["value"] == mr.rule_at(rule, "2026-12-06", scope, "XNAS")


@pytest.mark.parametrize("scope,gap_id", (("us_stock", "G-US-0008"), ("us_etf", "G-US-0009")))
def test_xnys_extended_hours_remain_a_gap(scope, gap_id):
    for date in ("2026-12-05", "2026-12-06", "2026-12-07"):
        decision = resolve("extended_hours", date, scope, "XNYS")
        assert decision["status"] == "OUT_OF_COVERAGE" and decision["known_gap_ids"] == [gap_id]
