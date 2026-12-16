# Market selection, futures, Hong Kong and US equities

A topic of the Marina usage notes for assistants ([SKILL.md](https://raw.githubusercontent.com/David-Marina/marina-rules/main/SKILL.md)).
Rule definitions per market are in [docs/SCHEMA.md](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md);
`python -m marina_rules.contract --capabilities hk` (or `us`) lists what each registry can answer.

## Market codes and market selection (decision contract 2)

Markets are ISO 10383 codes (`XSHG`, `XSHE`, `BJSE`, `XHKG`, `XNYS`, `XNAS`, `CCFX`, `XSGE`, `XINE`, `XZCE`, `GFEX`),
not exchange abbreviations: `SZSE` or `SSE` is refused, and the refusal lists the codes the scope is recorded on
(`alternatives.markets`).

One MIC asks about that exchange. A joint market asserts a common answer across
its exchanges; no market asserts it across the scope’s exchanges open on the query date.
An explicitly named unopened exchange gives OUT_OF_COVERAGE / EXCHANGE_NOT_OPEN.
A missing record gives OUT_OF_COVERAGE / MISSING_EXCHANGE, with sorted
missing_markets and answered_markets lists (no partial values). Different values give
MARKET_REQUIRED: specify one exchange to continue. CONFLICT is reserved for
multiple simultaneous records within one exchange. Agreeing separate records
return record_id null and sorted record_ids. Tracking follows the records'
storage scopes. Limits compare complete per-exchange calculations; fees compare
component rates and bases. The complete status list and fields are in
[SCHEMA](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#market-selection-and-decision-contract-v2).

In process, `MarketRequired` means the selected exchanges give different values or complete limit-price pairs. Name
one exchange with `market=`. None asks every scope exchange open on the date; a joint market asks its members.

## China futures: pass the contract

```python
mr.rule_at("trans_fee_per_lot", "2025-07-10", "shfe_au", "XSGE", contract="au2509")   # 20 (near-three-months tier)
mr.rule_at("trans_fee_per_lot", "2025-07-10", "shfe_au", "XSGE", contract="au2510")   # 10
mr.rule_at("trans_fee_per_lot", "2025-07-10", "shfe_au", "XSGE")                      # ContractRequired
resolve("trans_fee_per_lot", "2025-07-10", "shfe_au", "XSGE", {"contract": "au2510"})["result"]["value"]   # 10
```

Some exchange fees are set per contract (named contracts, month tiers that roll towards expiry). Those records carry a
`contracts` selector; without a contract Marina answers `ContractRequired` / `MISSING_CONTEXT` (`contract`) and never
picks a tier. Passing `contract` where nothing differs by contract is harmless, so for futures always pass it.
`coverage(..., contract="au2510")` checks one contract; without it the contract-dependent ranges are listed under
`contract_required`.

SHFE exchange fees (market `XSGE`, speculative only) come per product either as a rate (`trans_fee_rate`, a fraction of
turnover) or per lot (`trans_fee_per_lot`, `unit: CNY`); closing a same-day position uses `close_today_fee_rate` /
`close_today_fee_per_lot` instead of the opening fee — capabilities.json says which rule a scope has. Where one product's
contracts are priced apart (gold and silver throughout) the answer is `OUT_OF_COVERAGE` with a known gap: do not
substitute the most common contract's fee.

## Hong Kong (`XHKG`)

Hong Kong (market `XHKG`, scopes `hk_stock` / `hk_etf`) has its own registry and gaps in `data/hk/`; `coverage()` and
`resolve()` pick it from the market, and `--capabilities hk` (capabilities-hk.json) lists it. Its spread table is
`tick_size_table` (a list of price bands, not `tick_size`). For an ETF it needs context `spread_table` (`part_a` before
2020-06-01, `part_d` from it, under `hk_etf`; a Part B ETF is scope `hk_etf_part_b` with `part_b`): which Part the ETF
trades under is yours to supply, and only this rule asks for it. `closing_auction_limit_pct` and `vcm_trigger_pct` describe
CAS / VCM securities only, and whether a security is one is yours to supply. `opening_auction_limit_pct` (the
pre-opening ±15% band) starts 2020-10-19; before it is a known gap (the old session had no percentage band).
`investor_compensation_levy_each_side` is 0: the levy is suspended, a sourced fact, not a default. Hong Kong
`short_sale_price_test` is `{restriction, duration}` (`not_below_best_ask` for shares, `exempt` for ETFs; never
`'none'`), a different shape from the US one; it applies to designated securities only, and which ones are designated is
yours to supply. `order_spread_limit` (continuous trading only) is `{max_spreads, wider_pct, reference}`: the boundary is
the wider of `max_spreads` spreads (count them on the security's `tick_size_table`) and `wider_pct` of the reference price
(`null` = spreads only); never apply `max_spreads` alone once `wider_pct` is set. `order_price_multiple_limit` is
`{max_multiple, reference}`: reject a price ≥ N × reference or ≤ reference / N (equality rejected).

## US equities (`XNYS`, `XNAS`)

US equities (markets `XNYS` / `XNAS`, scopes `us_stock` / `us_etf`) likewise live in `data/us/`, listed by
`--capabilities us` (capabilities-us.json); there `price_limit_pct` is a known gap, not `unlimited`. `session_schedule`
and `extended_hours` are per exchange: pass the security's primary listing exchange (`XNYS` or `XNAS`), never
`XNYS+XNAS`; `luld_band` is a tier map, and the security's LULD tier (and a leveraged ETP's ratio) is yours to supply;
`single_stock_pause_pct` is a group map, and whether the security is an S&P 500 / Russell 1000 constituent or a
designated ETP is yours to determine. `cat_fee_per_share` / `cat_historical_assessment_per_share` are USD per executed
equivalent share, charged to each side's CAT Executing Broker, not a customer rate. `short_sale_price_test` is `'none'`
(a string: no price test) before 2011-02-28 and the Rule 201 mapping from it; `pattern_day_trader_min_equity` is an
account rule for margin accounts, and from 2026-06-04 it is a known gap (brokers switch to intraday margin one by one
until 2027-10-20) — do not assume either regime.

The fill checker covers China A-share fills only: a Hong Kong or US row is reported as `MARKET_UNSUPPORTED` and not
checked.
