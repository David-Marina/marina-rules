"""docs/MIGRATING-DECISIONS-V2.md: every example is what this version answers."""
import json
import re
from pathlib import Path

import pytest

import marina_rules as mr
from marina_rules import cli, mcp_server as ms
from marina_rules.contract import resolve

TEXT = (Path(__file__).parents[1] / "docs" / "MIGRATING-DECISIONS-V2.md").read_text(encoding="utf-8")
EXAMPLES = [json.loads(b) for b in re.findall(r"```json\n(.*?)```", TEXT, re.S)]
DIFFER = ("handling_fee_each_side", "2024-06-03", "stock")


def test_the_page_has_its_four_examples():
    assert [e["expect"]["status"] for e in EXAMPLES] == ["DETERMINED", "DETERMINED", "MARKET_REQUIRED", "OUT_OF_COVERAGE"]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e["query"][0])
def test_an_example_is_the_answer(example, capsys):
    query = example["query"]
    decision = resolve(*query)
    assert cli.main(["query"] + [q for q in query if q is not None]) == 0
    assert json.loads(capsys.readouterr().out) == json.loads(json.dumps(decision))
    shown = {**decision, **(decision["result"] or {})}
    assert {k: shown[k] for k in example["expect"]} == example["expect"]
    assert decision["contract_version"] == "2"


def test_record_ids_is_there_only_for_several_records():
    assert "record_ids" not in resolve(*EXAMPLES[0]["query"])


def test_the_single_exchange_answers_the_page_names():
    assert [resolve(*DIFFER, m)["result"]["value"] for m in ("XSHG", "XSHE", "BJSE")] == [3.41e-05, 3.41e-05, 0.000125]
    cap = ("commission_cap", "2024-06-03", "stock")
    assert [resolve(*cap, m)["result"]["value"] for m in ("XSHG+XSHE", "XSHG", "XSHE")] == [0.003] * 3
    assert resolve(*cap, "BJSE")["status"] == "OUT_OF_COVERAGE"


def test_the_python_snippets_run():
    blocks = re.findall(r"```python\n(.*?)```", TEXT, re.S)
    assert len(blocks) == 3
    for d, want in ((resolve(*EXAMPLES[0]["query"]), 1), (resolve(*EXAMPLES[1]["query"]), 2)):
        space = {"d": d}
        exec(blocks[0], space)
        assert len(space["ids"]) == want and None not in space["ids"]
    space = {}
    exec(blocks[1], space)
    ask = space["ask"]
    assert ask("min_holding_days", "2024-06-03", "stock", None) == (1, EXAMPLES[1]["expect"]["record_ids"])
    assert ask(*DIFFER, "BJSE")[0] == 0.000125
    with pytest.raises(LookupError, match=r"name one exchange: \['BJSE', 'XSHE', 'XSHG'\]"):
        ask(*DIFFER, None)
    with pytest.raises(LookupError, match=r"no record for \['BJSE'\]; recorded for \['XSHE', 'XSHG'\]"):
        ask("commission_cap", "2024-06-03", "stock", None)
    space = {}
    exec(blocks[2], space)
    assert space["rate"] is None


def test_market_required_is_not_a_key_error():
    assert issubclass(mr.MarketRequired, LookupError) and not issubclass(mr.MarketRequired, KeyError)


def test_mcp_tools_refuse_as_the_page_says():
    with pytest.raises(ms.ToolFailure, match="^MARKET_REQUIRED.*XSHE.*XSHG"):
        ms.run_tool("statutory_fees", {"turnover": 100000, "side": "buy", "date": "2012-06-01"})
    assert {k: v for k, v in ms.run_tool("resolve", dict(zip(("rule", "trade_date", "scope"), DIFFER))).items() if k == "status"} == {"status": "MARKET_REQUIRED"}
