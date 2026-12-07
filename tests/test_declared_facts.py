"""Security facts are provenance, distinct from verification of the rules or of a supplied security history."""
import datetime
import hashlib
import json

import pytest

import marina_rules as mr
import marina_rules_core as core
from marina_rules.check import check_rows, main
from marina_rules_core import mcp_server


IPO = dict(date="2024-06-03", code="603001", side="buy", price="15.00", prev_close="10.00",
           scope="ipo_first5_main", market="XSHG")
MAIN = dict(IPO, scope="main_board", price="10.00")


def hash_by_hand(rows, strict=False, day_range=False):
    # Independent of canonical_row/CANON_FIELDS: the documented CANON_VERSION 2 / 3 formula.
    header = (f"marina-check-canon/3 strict={int(strict)} day_range=1\n" if day_range
              else f"marina-check-canon/2 strict={int(strict)}\n")
    fields = ["date", "code", "side", "price", "prev_close", "scope", "market", "decimals", "fee", "turnover"]
    if day_range:
        fields += ["day_high", "day_low"]
    lines = [header]
    for row in rows:
        cells = [str(row.get(k, "")).strip() for k in fields]
        cells[0], cells[2], cells[5], cells[6] = cells[0][:10], cells[2].lower(), cells[5] or "stock", cells[6].upper()
        lines.append(json.dumps(cells, ensure_ascii=False, separators=(",", ":")) + "\n")
    log_hash = hashlib.sha256("".join(lines).encode()).hexdigest()
    return hashlib.sha256((mr.dataset_digest() + "\n" + log_hash).encode()).hexdigest()[:32]


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("day_range", [False, True])
def test_reproduction_and_supplied_context_keep_the_original_hash(strict, day_range):
    row = dict(IPO, **(dict(day_high="16.00", day_low="9.00") if day_range else {}))
    out = check_rows([row], strict=strict, per_row=True)
    suffix = f"@{mr.VERSION}:" + hash_by_hand([row], strict, day_range)
    assert out["clean"] and not out["relaxed"]
    assert out["stamp_kind"] == "as_declared" and out["rules_verified"] is False
    assert out["stamp"] == "rules-checked-as-declared" + suffix
    assert "rules-verified" not in out["stamp"]
    assert out["row_status"][0]["facts"] == {
        "board": "code", "listing_day_index": "declared", "issue_regime": "declared"}
    assert out["declared_facts"]["by_fact"] == {"issue_regime": 1, "listing_day_index": 1}
    assert out["declared_facts"]["by_scope"] == {"ipo_first5_main": 1}
    supplied = check_rows([dict(row, listing_day_index="3", issue_regime="registration")],
                          strict=strict, per_row=True)
    assert supplied["stamp"] == "rules-verified" + suffix
    assert supplied["stamp_kind"] == "verified" and supplied["rules_verified"] is True
    assert supplied["row_status"][0]["facts"] == {
        "board": "code", "listing_day_index": "supplied", "issue_regime": "supplied"}
    assert supplied["declared_facts"]["rows"] == 0


def test_main_board_needs_st_and_listing_context():
    out = check_rows([MAIN], per_row=True)
    assert out["stamp_kind"] == "as_declared"
    assert out["declared_facts"]["by_fact"] == {"listing_day_index": 1, "st_status": 1}
    assert "issue_regime" not in out["row_status"][0]["facts"]  # qualifier only
    supplied = check_rows([dict(MAIN, st="false", list_date="2001-01-01")], per_row=True)
    assert supplied["stamp_kind"] == "verified"
    assert supplied["row_status"][0]["facts"] == {
        "board": "code", "st_status": "supplied", "listing_day_index": "supplied"}


def test_uncertain_listing_bounds_are_declared_and_impossible_bounds_are_refused():
    # Six calendar days give 2..7: some, but not every index satisfies >=6.
    uncertain = check_rows([dict(MAIN, list_date="2024-05-28")], per_row=True)
    assert uncertain["stamp_kind"] == "as_declared"
    assert uncertain["row_status"][0]["facts"]["listing_day_index"] == "declared"
    # Three calendar days give 2..4: the existing conflict check proves >=6 impossible.
    conflict = check_rows([dict(MAIN, list_date="2024-05-31")], per_row=True)
    assert conflict["counts"] == {"SCOPE_CONTEXT_CONFLICT": 1}
    assert conflict["stamp_kind"] is None and conflict["declared_facts"]["rows"] == 0
    assert "facts" not in conflict["row_status"][0]


@pytest.mark.parametrize("listed,basis", [("2024-06-03", "supplied"), ("2024-06-01", "supplied"),
                                         ("2024-05-30", "supplied"), ("2024-05-29", "declared")])
def test_first_five_days_require_every_possible_index_to_fit(listed, basis):
    out = check_rows([dict(IPO, list_date=listed, issue_regime="registration")], per_row=True)
    assert out["clean"]
    assert out["row_status"][0]["facts"]["listing_day_index"] == basis
    assert out["stamp_kind"] == ("verified" if basis == "supplied" else "as_declared")


def test_listing_cell_takes_precedence_over_list_date():
    # 90 calendar days after listing, a stock suspended inside its first days can still be on day 3: the cell is the
    # caller's statement (supplied), the list_date heuristic does not overrule it
    out = check_rows([dict(IPO, list_date="2024-03-05", listing_day_index="3", issue_regime="registration")],
                     per_row=True)
    assert out["stamp_kind"] == "verified"
    assert out["row_status"][0]["facts"]["listing_day_index"] == "supplied"


@pytest.mark.parametrize("listed,index", [("2024-06-03", "3"), ("2024-06-01", "5"), ("2024-06-01", "0")])
def test_listing_cell_the_calendar_rules_out_is_row_invalid(listed, index):
    out = check_rows([dict(IPO, list_date=listed, listing_day_index=index, issue_regime="registration")],
                     per_row=True)
    assert out["stamp"] is None and out["stamp_kind"] is None
    assert out["counts"].get("ROW_INVALID") == 1
    assert "facts" not in out["row_status"][0]


@pytest.mark.parametrize("listed,basis", [("2024-04-04", "declared"), ("2024-04-03", "supplied")])
def test_sixty_day_margin_is_exclusive(listed, basis):
    out = check_rows([dict(MAIN, list_date=listed, st="false")], per_row=True)
    assert out["row_status"][0]["facts"]["listing_day_index"] == basis
    assert out["stamp_kind"] == ("verified" if basis == "supplied" else "as_declared")


def test_adapter_st_and_listing_tables_are_supplied():
    from marina_rules.adapt import adapt_rows
    fill = dict(MAIN, scope="", quantity="100")
    rows, _ = adapt_rows([fill], "generic",
                        listing=[dict(code="603001", list_date="2001-01-01")],
                        st=[dict(code="603001", date="2024-06-03", st="false")])
    out = check_rows(rows, per_row=True)
    assert out["stamp_kind"] == "verified", out["findings"]
    assert out["row_status"][0]["facts"] == {
        "board": "code", "st_status": "supplied", "listing_day_index": "supplied"}


@pytest.mark.parametrize("code,board_basis", [("603001", "code"), ("unrecognised", "invalid"), ("999999", "supplied")])
def test_derived_scope_has_no_declared_facts(code, board_basis):
    out = check_rows([dict(MAIN, code=code, scope="", board="main_board", st="false", listing_day_index="20")],
                     per_row=True)
    if board_basis == "invalid":
        assert out["counts"] == {"ROW_INVALID": 1} and out["stamp"] is None
        assert out["findings"][0]["unread"][0]["reason"] == "bad_code"
        return
    assert out["stamp_kind"] == "verified" and out["row_status"][0]["scope_derived"]
    assert out["row_status"][0]["facts"] == {
        "board": board_basis, "st_status": "supplied", "listing_day_index": "supplied"}


@pytest.mark.parametrize("options,cells,assumed", [
    ({"assume_seasoned": True}, {"st": "false"}, {"listing_day_index"}),
    ({"assume_not_st": True}, {"listing_day_index": "20"}, {"st_status"}),
    ({"assume_seasoned": True, "assume_not_st": True}, {"board": "main_board"},
     {"listing_day_index", "st_status"}),
])
def test_derived_assumptions_are_not_supplied_or_declared(options, cells, assumed):
    out = check_rows([dict(MAIN, scope="", **cells)], per_row=True, **options)
    assert out["clean"] and out["relaxed"] and out["stamp"] is None and out["stamp_kind"] is None
    assert out["declared_facts"]["rows"] == 0
    assert {k for k, v in out["row_status"][0]["facts"].items() if v == "assumed"} == assumed


def test_stock_fee_scope_has_no_assertions_and_keeps_missing_band_finding():
    # There is no fee-only checker mode: stock fees run, but the absent band remains RULE_MISSING.
    out = check_rows([dict(MAIN, scope="stock", side="sell", fee="5.10", turnover="10000")], per_row=True)
    assert out["counts"] == {"RULE_MISSING": 1}
    assert out["fee_check"]["rows_checked"] == 1
    assert out["declared_facts"]["rows"] == 0 and out["declared_facts"]["by_fact"] == {}
    assert "facts" not in out["row_status"][0]
    assert out["stamp"] is None and out["stamp_kind"] is None


def test_relaxed_and_failing_runs_still_report_declared_facts():
    for row, options in [(IPO, {"tick": False}), (dict(IPO, price="15.001"), {})]:
        out = check_rows([row], **options)
        assert out["stamp"] is None and out["stamp_kind"] is None and not out["rules_verified"]
        assert out["declared_facts"]["rows"] == 1
    assert "stamp_withheld" in check_rows([IPO], tick=False)
    assert "stamp_withheld" not in check_rows([dict(IPO, price="15.001")])


@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_log_counts_only_declared_rows(reverse):
    rows = [IPO, dict(IPO, listing_day_index="3", issue_regime="registration")]
    if reverse:
        rows.reverse()
    out = check_rows(rows)
    assert out["stamp_kind"] == "as_declared" and not out["rules_verified"]
    assert out["declared_facts"]["rows"] == 1
    assert out["declared_facts"]["row_indexes"] == ([2] if reverse else [1])


def test_declared_counts_are_rows_and_indexes_stop_at_twenty():
    out = check_rows([IPO] * 23, per_row=True)
    assert out["declared_facts"]["rows"] == 23
    assert out["declared_facts"]["row_indexes"] == list(range(1, 21))
    assert out["declared_facts"]["by_fact"] == {"issue_regime": 23, "listing_day_index": 23}
    assert list(out["declared_facts"]["by_fact"]) == sorted(out["declared_facts"]["by_fact"])
    assert len(out["row_status"]) == 23


@pytest.mark.parametrize("cells", [dict(price="nan"), dict(list_date="2001-01-01"), dict(board="star"),
                                  dict(market="XHKG"), dict(scope="", st="false")])
def test_refused_rows_have_no_fact_basis(cells):
    out = check_rows([dict(IPO, **cells)], per_row=True)
    assert out["findings"] and out["stamp_kind"] is None
    assert out["declared_facts"]["rows"] == 0
    assert "facts" not in out["row_status"][0]


def test_rows_disagree_does_not_add_facts_for_the_refused_row():
    out = check_rows([IPO, dict(IPO, prev_close="9.00")], per_row=True)
    assert out["counts"] == {"ROWS_DISAGREE": 1}
    assert out["declared_facts"]["rows"] == 1 and out["declared_facts"]["row_indexes"] == [1]
    assert "facts" not in out["row_status"][1]


def test_date_and_unless_qualifiers_use_the_contract_rules():
    for date, regime in [("2023-04-09", "registration"), ("2023-04-10", "approval")]:
        out = check_rows([dict(MAIN, date=date, st="false", listing_day_index="3", issue_regime=regime)], per_row=True)
        assert out["stamp_kind"] == "verified"
        assert "issue_regime" not in out["row_status"][0]["facts"]
    out = check_rows([dict(MAIN, date="2023-04-10", st="false", listing_day_index="3")])
    assert out["counts"] == {"SCOPE_CONTEXT_CONFLICT": 1}


def test_inactive_asserted_keys_and_qualifier_only_keys_are_omitted(monkeypatch):
    # Synthetic registry entry covers the grammar without editing any dataset file.
    import marina_rules_core.check as checker
    original = checker.scopes
    registry = original()
    spec = dict(registry["main_board"], asserts={
        "board": [{"eq": "main_board", "to": "2024-06-03"}],
        "st_status": {"eq": False, "from": "2024-06-03", "when": {"issue_regime": "approval"}},
        "listing_day_index": {"min": 6, "unless": {"issue_regime": "approval"}},
    })
    monkeypatch.setattr(checker, "scopes", lambda prefix="cn": {**registry, "main_board": spec}
                        if prefix == "cn" else original(prefix))
    out = checker.check_rows([dict(MAIN, issue_regime="approval")], per_row=True)
    assert out["row_status"][0]["facts"] == {"st_status": "declared"}
    assert out["declared_facts"]["by_fact"] == {"st_status": 1}


def test_delisting_context_and_non_stock_board_basis():
    out = check_rows([dict(MAIN, scope="delisting", delisting_day_index="3")], per_row=True)
    assert out["stamp_kind"] == "verified"
    assert out["row_status"][0]["facts"] == {"board": "code", "delisting_day_index": "supplied"}
    out = check_rows([dict(MAIN, code="900901", scope="b_share", st="false")], per_row=True)
    assert out["row_status"][0]["facts"] == {"board": "code", "st_status": "supplied"}
    assert out["stamp_kind"] == "verified"


def test_mcp_limit_price_marks_caller_chosen_scope_and_python_api_stays_tuple():
    out = mcp_server.run_tool("limit_price", dict(prev_close=10, scope="main_board", date="2024-06-03", market="XSHG"))
    assert out["scope_basis"] == "declared"
    assert out["scope_note"] == ("The scope was chosen by the caller; Marina did not check that the security belonged "
                                  "to it on that date.")
    assert mr.limit_price(10, "main_board", "2024-06-03", "XSHG") == (11.0, 9.0)


def test_bjse_scope_tracking_is_exported_and_counts_by_scope():
    assert mr.tracked_scopes is core.tracked_scopes and "tracked_scopes" in core.__all__
    dates = mr.tracked_scopes("BJSE")
    assert dates and mr.tracked_through("BJSE") is None
    assert all(date == mr.tracked_through("BJSE", scope) for scope, date in dates.items())
    last = dates["bse"]                                   # whatever the registry says this week
    after = (datetime.date.fromisoformat(last) + datetime.timedelta(days=1)).isoformat()
    later = (datetime.date.fromisoformat(last) + datetime.timedelta(days=2)).isoformat()
    assert mr.tracked_scopes("UNKNOWN") == {} and mr.tracked_scopes("XSHG") == {}
    assert list(dates) == sorted(dates)
    rows = [dict(MAIN, code="830799", market="BJSE", scope="bse", date=last),
            dict(MAIN, code="830799", market="BJSE", scope="bse", date=after),
            dict(MAIN, code="830799", market="BJSE", scope="stock", date=later)]   # another day: one code, one scope a day
    out = check_rows(rows)
    assert out["tracking"]["tracked_through"] == {"BJSE": None}          # unchanged shape: str or None
    assert out["tracking"]["tracked_scopes"] == {"BJSE": dates}
    assert out["tracking"]["rows_beyond_tracked_through"] == 1 and out["tracking"]["rows_untracked"] == 1


def test_cli_strict_does_not_change_basis_or_exit_code(tmp_path, capsys):
    path = tmp_path / "fills.csv"
    path.write_text(",".join(IPO) + "\n" + ",".join(IPO.values()) + "\n", encoding="utf-8")
    assert main([str(path), "--strict", "--rows"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["stamp_kind"] == "as_declared" and out["declared_facts"]["rows"] == 1


def test_empty_log_still_has_declared_block():
    out = check_rows([])
    assert out["declared_facts"]["rows"] == 0 and out["declared_facts"]["row_indexes"] == []
    assert out["declared_facts"]["by_fact"] == out["declared_facts"]["by_scope"] == {}


def test_assumption_flags_do_not_turn_an_explicit_scope_into_supplied_facts():
    out = check_rows([MAIN], per_row=True, assume_seasoned=True, assume_not_st=True)
    assert out["relaxed"] and out["stamp"] is None and out["stamp_kind"] is None
    assert out["row_status"][0]["facts"] == {"board": "code", "st_status": "declared", "listing_day_index": "declared"}


def test_a_blank_context_cell_is_not_supplied():
    out = check_rows([dict(MAIN, st="", list_date="2001-01-01")], per_row=True)
    assert out["row_status"][0]["facts"]["st_status"] == "declared"
    assert out["stamp_kind"] == "as_declared"


@pytest.mark.parametrize("scope,code,cells", [
    ("chinext", "300750", dict(market="XSHE")), ("star", "688981", {}), ("st_main", "600000", dict(price="10.00")),
    ("bse", "830799", dict(market="BJSE"))])
def test_band_scopes_of_each_board_need_their_context(scope, code, cells):
    row = dict(MAIN, scope=scope, code=code, **cells)
    bare = check_rows([row], per_row=True)
    assert bare["stamp_kind"] == "as_declared" and bare["row_status"][0]["facts"]["board"] == "code"
    full = dict(row, st="true" if scope.startswith("st_") else "false", list_date="2001-01-01")
    out = check_rows([full], per_row=True)
    assert out["stamp_kind"] == "verified", out["row_status"]
    assert set(out["row_status"][0]["facts"].values()) <= {"code", "supplied"}


def test_listing_day_scope_on_its_listing_date():
    row = dict(IPO, scope="ipo_day1_main", date="2019-06-03", list_date="2019-06-03", price="10.00")
    out = check_rows([row], per_row=True)
    assert out["row_status"][0]["facts"] == {"board": "code", "listing_day_index": "supplied",
                                             "issue_regime": "declared"}
    assert out["stamp_kind"] == "as_declared"
    assert check_rows([dict(row, issue_regime="approval")])["stamp_kind"] == "verified"


def test_every_scope_with_a_price_band_asserts_something():
    # a scope with no asserts would be stamped verified on its name alone
    band_scopes = {r.scope for r in mr.records() if r.rule == "price_limit_pct" and r.scope in mr.scopes("cn")}
    assert band_scopes
    assert not sorted(s for s in band_scopes if not mr.scopes("cn")[s].get("asserts"))


def test_mcp_check_fills_carries_the_stamp_kind_and_declared_facts():
    out = mcp_server.check_fills([dict(IPO)])
    assert out["stamp_kind"] == "as_declared" and out["stamp"].startswith("rules-checked-as-declared@")
    assert out["declared_facts"]["by_fact"] == {"issue_regime": 1, "listing_day_index": 1}
