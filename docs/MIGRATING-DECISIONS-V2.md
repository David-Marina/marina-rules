# Moving from decision contract 1 to 2

For programs that read Marina's answers and were written against `marina-rules-core` 1.1.0 or earlier
(`contract_version: "1"`). From core 1.2.0 every decision says `contract_version: "2"`. Definitions:
[SCHEMA.md, "Market selection and decision contract v2"](SCHEMA.md#market-selection-and-decision-contract-v2);
what else changed in that release: the CHANGELOG entry of marina-rules-core 1.2.0.

**In short.** A question that names one exchange is read as before. A question that names several exchanges, or none,
is now asked of *each* of them and answered only if they agree. Three things your program may not expect follow:

1. `record_id` can be `null` on a `DETERMINED` decision; the ids are then in `record_ids`.
2. There is a new status, `MARKET_REQUIRED`, and in Python a new exception, `MarketRequired`. It is a `LookupError`
   but **not** a `KeyError`: `except KeyError` does not catch it.
3. `OUT_OF_COVERAGE` can be returned because *one* of the exchanges has no record; `reason_code` says so.

The smallest change that keeps the old reading for a single security is to pass its exchange: `XSHG`, `XSHE` or `BJSE`.

The old answers below were produced with data 2026.12.07 and core 1.1.0. The new ones are checked against this
version by `tests/test_migration_doc.py`. Each block shows the fields that matter, not the whole decision.

## 1. One record answers for every exchange: nothing changes

Question: `stamp_duty_sell` for `stock` on 2024-06-03, no market. Contract 1 and contract 2 both answer:

```json
{"query": ["stamp_duty_sell", "2024-06-03", "stock", null],
 "expect": {"status": "DETERMINED", "record_id": "cn.fee.stamp_duty_sell.2023-08-28", "value": 0.0005}}
```

## 2. Several records give the same answer: `record_id` is null

Question: `min_holding_days` for `stock` on 2024-06-03, no market. Contract 1 answered with the first record it found,
`cn.settle.a_share.1995-01-01`. Contract 2:

```json
{"query": ["min_holding_days", "2024-06-03", "stock", null],
 "expect": {"status": "DETERMINED", "record_id": null,
            "record_ids": ["cn.settle.a_share.1995-01-01", "cn.settle.bse.2021-11-15"],
            "value": 1, "effective_from": "2021-11-15"}}
```

The value is the same. `effective_from` is the start of the period in which all of them agree, not of one record.
`record_ids` is there only when several records answer, so read both fields:

```python
ids = d.get("record_ids") or [d["record_id"]]
```

## 3. The exchanges differ: `MARKET_REQUIRED`

Question: `handling_fee_each_side` for `stock` on 2024-06-03, no market. Contract 1 answered 0.0000341, the rate of
Shanghai and Shenzhen, also for a Beijing stock. Contract 2 gives no value and lists each exchange's:

```json
{"query": ["handling_fee_each_side", "2024-06-03", "stock", null],
 "expect": {"status": "MARKET_REQUIRED", "record_id": null,
            "market_values": {"BJSE": {"value": 0.000125, "unit": null},
                              "XSHE": {"value": 3.41e-05, "unit": null},
                              "XSHG": {"value": 3.41e-05, "unit": null}}}}
```

Do not pick one of the values: ask again with the security's exchange. Results computed under contract 1 without a
market need a re-run where the exchanges differ.

## 4. One exchange has no record: `MISSING_EXCHANGE`

Question: `commission_cap` for `stock` on 2024-06-03, no market. Contract 1 answered 0.003 from a record for Shanghai
and Shenzhen. Contract 2:

```json
{"query": ["commission_cap", "2024-06-03", "stock", null],
 "expect": {"status": "OUT_OF_COVERAGE", "record_id": null, "reason_code": "MISSING_EXCHANGE",
            "missing_markets": ["BJSE"], "answered_markets": ["XSHE", "XSHG"]}}
```

Asked with `XSHG+XSHE`, or with either one, it answers 0.003. For a Beijing stock Marina has no answer; that is not
"no cap".

## Reading it in Python

```python
from marina_rules.contract import resolve

def ask(rule, date, scope, market, **context):
    d = resolve(rule, date, scope, market, context or None)
    if d["status"] == "DETERMINED":
        return d["result"]["value"], d.get("record_ids") or [d["record_id"]]
    if d["status"] == "MARKET_REQUIRED":
        raise LookupError(f"name one exchange: {sorted(d['market_values'])}")
    if d.get("reason_code") == "MISSING_EXCHANGE":
        raise LookupError(f"no record for {d['missing_markets']}; recorded for {d['answered_markets']}")
    raise LookupError(f"{d['status']}: {d['reason']}")
```

The direct functions (`rule_at`, `record_at`, `tick_size`, `limit_price`, the statutory fees) raise instead:

```python
import marina_rules as mr

try:
    rate = mr.rule_at("handling_fee_each_side", "2024-06-03", "stock")
except mr.MarketRequired as exc:      # exchanges differ; exc.values holds each one's answer
    rate = None
except KeyError as exc:               # no record; reason_code / missing_markets / answered_markets on the exception
    rate = None
```

## On the command line

```bash
marina-rules query handling_fee_each_side 2024-06-03 stock
marina-rules query handling_fee_each_side 2024-06-03 stock XSHG
```

Both print a decision and exit 0: read `status`, not the exit code. The subcommand `fees` without a market answers the
same way, with status `MARKET_REQUIRED`, where the exchanges' fees differ.

## Over MCP

The tool `resolve` returns the same decision object, with the same fields as above. `limit_price` and `statutory_fees`
return a tool error instead, whose text begins with `MARKET_REQUIRED` and holds each exchange's values. An assistant should ask the user for the exchange, or take it
from the security's listing, and call again with `market`.

## Programs that validate the decision

`docs/decision.schema.json` has a new `$id` ending in `/contract/v2`, `contract_version` is the constant `"2"`, and
`record_ids`, `reason_code`, `market_values`, `missing_markets` and `answered_markets` are allowed. A validator holding
the contract 1 schema rejects every decision of core 1.2.0: replace the schema, then handle the new status.
