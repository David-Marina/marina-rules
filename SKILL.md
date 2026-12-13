---
name: marina-rules
description: Look up point-in-time exchange trading rules (price limits, fees, ticks, sessions, margins) with citations before running or trusting a backtest. Use when writing a backtest, simulating fills, computing limit prices or statutory fees, or checking a fill log — China A-shares, China futures (CFFEX, SHFE, INE, CZCE, GFEX), Hong Kong and US equities — or when a result must be reproducible against a cited rule set. 中文：回测前查 A 股涨跌停（涨停板、跌停板、涨跌幅限制）、印花税、过户费、佣金、最小报价单位、交易时段、T+1，期货保证金和手续费的历史规则与出处。
---

# Using Marina rules in a backtest or agent

Marina is a dataset of *when* a trading rule took effect and *where* it was published. It is not a
backtest engine and knows nothing about any particular security's history. The correct path is short
and the order matters.

Install: `pip install marina-rules` (Python ≥ 3.9; the rules ship in the package and the code, marina-rules-core, comes
with it as a dependency; no network at run time). Covered:
China A-shares, CFFEX / SHFE / INE / CZCE / GFEX futures, Hong Kong and US equities. Not covered: DCE, crypto, and
anything that is data rather than a rule — prices, ST or suspension lists, constituents, trading calendars.

From an MCP client instead of Python: `pip install "marina-rules[mcp]"` and run `marina-rules-mcp` (stdio; `marina-rules mcp` is the same server). Its tools
(`resolve`, `limit_price`, `statutory_fees`, `coverage`, `list_scopes`, `list_rules`, `check_fills`, `citation`) give
the answers of the functions below as JSON with `citation`; a lookup that would raise comes back as a tool error.
The path and the stopping rules here apply unchanged.

## The path

```
1. Fix market, scope, rules, [start, end)     what are you about to simulate?
2. coverage(...)                               can Marina answer for the whole window?
3. Supply the context the scope requires       ST status? listing-day index? issue regime?
4. rule_at / limit_price per fill              never a default, never "today's" value
5. citation() into the result                  so anyone can re-run against the same bytes
6. On KeyError / MarketRequired / RuleConflict / partial: STOP   report what is missing; do not substitute
```

Cost an A-share trade as stamp duty + transfer fee (statutory, on the investor) + commission (the brokerage
contract; use the cap where recorded). `statutory_fee_floor` supplies only the turnover-based stamp duty and
transfer fee. `handling_fee_each_side` (经手费) and `regulatory_fee_each_side` (证管费) are available as separate
rules, normally inside the commission: add them separately **only when the caller's commission is quoted net
of them (规费另收)**. The 2002 commission cap includes these fees and makes them its floor (A shares; convertible
commission caps are separate records). Never add them to an all-in commission.

These two rules record auction trades on SSE / SZSE in A shares, convertible bonds, listed funds, REITs and
B shares, and the handling fee of BSE shares (`bse_stock`, or `stock` with market `BJSE`); every record is
`single-source`. Bond ETFs and money-market ETFs have handling-fee records of their own (waived, `0`): ask under
`etf_bond` / `etf_money` with the fund type known — the `etf` rate is the fund rate and does not answer for them.
`0` is a sourced waiver or exemption, never the cost of a trade. Not recorded: the regulatory fee on BSE trades
(known gap G-0532 — do not substitute the SSE / SZSE 0.02‰), BSE convertible bonds, block trades and
fixed-income-platform terms. A missing record or a known gap is not a free
trade and not the fund rate.

SZSE A shares until 2015-08-01: the handling record is the **exchange's portion** (0.122‰ before 2012-06-01, then
0.087‰ and 0.0696‰) and the 0.0255‰ transfer-fee record runs beside it (0.122‰ + 0.0255‰ is the 0.1475‰ the old
fee table printed). That transfer fee was CSDC's share, collected from the member with the handling fee: with an
all-in commission it is already inside the commission — do not add it on top, although `statutory_fee_floor`
counts it.

The regulatory fee changed retroactively: 0.02‰ for stocks and exempt for bonds from 2012-01-01, published
2012-07-13. A lookup without `as_of` returns the legal rate; an `as_of` before 2012-07-13 returns
`NOT_YET_PUBLISHED`. For the cash cleared on a trade from 2012-01-01 to 2012-08-31 use the predecessor rate (stock
0.04‰, convertible 0.01‰; stated for the SSE, inferred for the SZSE) and say that a refund was announced.

SSE convertibles: the handling rate was 0.001‰ from 2010-12-01 through 2022-07-31 and is 0.04‰ from 2022-08-01,
**40 times the earlier rate**. A backtest using one constant across that boundary is wrong on one side. The
value does not carry the CNY 100 per-trade cap of 2018-08-01..2022-08-01; apply it when costing a single trade
above CNY 100 million. The waiver for every participant (recorded as 0) ends at 2009-12-01 and is followed by the
gap G-0526 to 2010-12-01. SZSE convertibles: 0.04‰ from 2006-12-30 (G-0527 before it), read from sampled fee
tables, which show the standard rate only — a temporary waiver by notice is not excluded.

For convertible bonds, listed funds and REITs, stamp duty and the trading transfer fee are recorded as `0` = not
levied on that instrument. Commission caps exist only where an official text states them (convertibles: SSE
through 2021-12-30, i.e. `effective_to` 2021-12-31; SZSE cap through 2014-08-24); other dates are
`OUT_OF_COVERAGE`, which does not mean "no commission". Never present a total cost from Marina alone.
China fee lookups need no listing-day or fund-type context. `convertible_day1` maps to `convertible`, and fund /
REIT member scopes map to their families, but the handling and regulatory fees still return `OUT_OF_COVERAGE` for those absent
fund / REIT records. Supplied context must agree with the asked scope. Ask stock fees under `stock`, not a board scope.

## 0. Names first: ask for what exists

```python
mr.scopes()                         # scope → description, requires   ("hk" / "us" for those registries)
mr.rules_for("cffex_if", "CCFX")    # rule names this scope has, each with its [from, to) intervals
```

A rule is answered only under its recorded name, for a registered scope. Do not guess a name from another market:
stocks and funds carry `price_limit_pct` (fraction of the previous close), futures carry
`price_limit_pct_of_prev_settlement`; Hong Kong has `tick_size_table`, the US `min_quote_increment`, and neither has
`tick_size` (nor does any futures scope — the A-share tick never answers for them). When a lookup refuses, the
`KeyError` message and the decision's `alternatives` list what the scope does have. That is a pointer, not an answer:
ask again under the listed name if — and only if — it is the quantity you need; "not covered" is the right answer
only after that check. The same listing from a shell: `marina-rules rules <scope> [market]`, `marina-rules scopes`.

Three main-board scopes for days the ordinary band does not describe: `resumed_listing_day1_main` (暂停上市后恢复上市首日),
`relisted_day1_main` (退市后重新上市首日) and `s_unreformed_main` (ordinary trading days of an unreformed "S" share).
Supply `listing_event` (`resumed_listing` / `relisting`) with `event_day_index: 1` (1 = the trading day of the
resumption or relisting itself, not a count since the original listing; give both keys or neither), or
`share_reform_completed: false`.

- **What is recorded** (everything else is `OUT_OF_COVERAGE`, mostly as declared gaps): resumed listing `unlimited` on
  both exchanges 2006-07-01 to 2023-04-10; relisting `unlimited` on SSE from 2013-01-01 and on SZSE from 2026-07-06;
  S shares 5% on SZSE 2007-01-08 to 2022-03-25. SSE S shares and SZSE relisting before 2026 are gaps, not the ordinary
  band. `unlimited` is what the rule text says for such a day; it is never inferred from a price.
- **What Marina cannot see.** No code says that a stock is an S share or that a day is a relisting day: a row named
  `main_board` is checked against the ordinary band, and nothing flags it unless the row carries the cell. When the
  row's own cells state event day 1 or `share_reform_completed: false`, a scope that does not assert that fact is
  refused (`SCOPE_CONTEXT_CONFLICT` in the checker, a `context_conflicts` entry from `resolve` for price limits); with
  no scope, nothing is derived. An unreformed share that is also ST: `st_main` with the cell is refused, not guessed —
  name `s_unreformed_main` where it has a record, or leave the cell out to have the ST band checked.
- **Not covered at all, and the ordinary band will flag real fills on such days:** the first day after a follow-on
  offering (增发上市, in the exchanges' lists until 2023 on SSE and 2011 on SZSE), the resumption day after a share
  reform, share-exchange mergers, ordinary 复牌, ChiNext and STAR. There is no scope for them: treat a finding on such
  a day as unexplained, not as a breach.
- **ST on an event day:** the lists do not single out stocks under risk warning, and no text read says which
  prevails. Say so when the stock was ST.
- **`list_date`:** vendors often reset it to the relisting date. Under `relisted_day1_main` that is harmless; under
  an IPO scope it would make a relisting look like a new listing.
- A named scope without these cells is checked as declared; agreeing cells are supplied facts — stated by the log, not
  confirmed by Marina.

See [scope intervals and gaps](docs/SCHEMA.md#main-board-listing-events-and-unreformed-s-shares).

A-share board scopes (`main_board`, `chinext`, `star`, `st_main`, the listing-window and delisting scopes …) carry
the price limit only. Stamp duty, transfer fee, commission cap, sessions and holding period of an A-share stock are
recorded under scope `stock`; ask for them there (`mr.rules_for("stock")`, `marina-rules fees …`).

Markets are ISO 10383 codes (`XSHG`, `XSHE`, `BJSE`, `XHKG`, `XNYS`, `XNAS`, `CCFX`, `XSGE`, `XINE`, `XZCE`, `GFEX`),
not exchange abbreviations: `SZSE` or `SSE` is refused, and the refusal lists the codes the scope is recorded on
(`alternatives.markets`).

Query dates (`date`, `trade_date`, `as_of`, `start`, `end`) use the complete fill-date grammar:
`YYYY-MM-DD`, optionally followed by `T` or one space and valid `HH:MM[:SS[.f{1,6}]]`, then optionally
exactly `+08:00`, `+0800` or `+08`. Outer ASCII spaces/tabs are trimmed. Python `date` and `datetime`
(including subclasses) are accepted: naive datetimes use their date; aware query datetimes must already have an offset of exactly +08:00 and use their own date.
Only stdlib `datetime.timezone` and `zoneinfo.ZoneInfo` tzinfo objects are read; other tzinfo types are refused.
Fill-log datetimes still convert to UTC+8.
Junk tails, invalid times, foreign text offsets (including `Z`), compact dates and arbitrary date-like objects
are refused with `ValueError` naming the argument, reason and bounded raw value. No tail is ignored.

Choose the intended calendar date explicitly before querying. Compact vendor dates and arbitrary date-like
objects such as `numpy.datetime64` are refused; no string coercion supplies a query date.

Python, CLI and MCP share argument readers. Side is ASCII case-insensitive `buy` / `sell` (never `short`).
Price / previous close: finite `(0, 10000000]`; turnover: finite `[0, 1000000000000000]`. Numeric text is unsigned
plain decimal, at most 16 integer digits for amount/turnover (12 for prices) and 8 fractional digits, without exponent, separators or leading zeros.
Python boolean options must be `bool`; bool is not a number. Market syntax permits ASCII letters joined by `+`,
without empty or repeated members; selection follows decision contract v2.

String subclasses are accepted through base string methods. Numeric Integral/Real registrations are
accepted through their conversion protocol; `numpy.bool_` is not a Python boolean argument.
`round_half_up` accepts finite x in [-1e15, 1e15] and integer decimals in -12..12.
`scopes` and `capabilities` accept case-insensitive dataset registry prefixes and refuse unknown ones.
Empty or whitespace-only market strings are always refused. Only optional/nullable market arguments accept None/null or omission; required markets refuse them. Python coverage explicitly permits None (as before); MCP coverage requires a market.

Valued CLI options accept space or `=` (`--as-of DATE`, `--as-of=DATE`); boolean switches take no value.
CLI context boolean text is exactly lowercase `true` / `false`; Python and MCP context values must be actual `bool`.
Integer context values must be Python/MCP `numbers.Integral` excluding bool, or CLI ASCII `-?[0-9]+`,
with at most 4096 significant decimal digits (sign and leading zeros excluded). Values outside registered bounds
retain their scope semantics. Enum context values must exactly match registered strings, including case.
Python `None` / JSON `null` means an absent context key, before type checking; CLI empty text is not null. Unknown options, extra arguments and malformed/missing values exit 2,
with stderr and no answer. Query / fees exit 0 for every structured decision: read `status`. Metadata/listing
commands, adapt and diff exit 0 on success; check exits 0 clean, 1 findings, 2 input error. MCP exits 0 on normal
shutdown, 2 for bad arguments or missing SDK. Console scripts and `python -m …` exit 1 with Python's normal traceback on incompatible data/core versions.
Non-repeatable options cannot be supplied twice (including mixed space/equals spellings). Adapter `--ignore COLUMN` is repeatable, and `--map` is repeatable for different fields. Repeating a field within or across mappings, or repeating buy/sell within `--side-values`, is a usage error (exit 2).
`--context` takes one comma-separated list; keys cannot contain whitespace. Day indexes use ASCII `-?[0-9]+` with at most 4096 significant digits; valid integers retain the scope's existing range semantics.
Unknown context keys are refused by Python, CLI and MCP; the error names the closest known keys.
This core requires datasets with schema 1.3 or later (currently supported: 1.3). Older schemas raise `IncompatibleData` at import and tell the caller to run `pip install -U marina-rules`.

`data/MIN_CODE_VERSION` (strict ASCII `X.Y.Z` integers, no leading zeros, exactly one final newline) is shipped with the data and checked at import by both packages;
it must equal the dependency and MCP-extra lower bounds. Upgrade the core when `IncompatibleData` asks for it.
Malformed versions are refused; a missing file explicitly means no minimum declared by legacy data. Imports always raise `IncompatibleData` (`ImportError`) on incompatibility; console scripts and `python -m …` exit 1 with Python's normal traceback ending in IncompatibleData and the upgrade instruction. This file is
outside the rule digest. Use `import marina_rules` for protection even with an already-published older core;
that older core cannot protect a direct `import marina_rules_core` retroactively.

## 1–2. Pre-flight the window, don't discover gaps mid-run

```python
import marina_rules as mr

cov = mr.coverage(market="XSHE", scope="chinext", rules=["price_limit_pct"],
                  start="2019-01-01", end="2026-10-19")
assert cov["status"] == "complete", cov          # 'partial' lists gaps/conflicts; 'unsupported' = not covered
cov["required_context"]   # e.g. ['board', 'st_status', 'listing_day_index']
cov["verification"]       # weakest level among the records you will rely on
```

`complete` is a statement about *these rules, this scope, this interval* and nothing else. If you
also need fees, ask for them: `rules=["price_limit_pct", "stamp_duty_sell", "transfer_fee_each_side"]`.

## 3. Context is yours to supply; Marina will not infer it

`required_context` tells you what you must already know about each security on each day to pick the
scope legitimately. Typical mistakes this prevents:

| you don't know… | then you cannot select… | because |
|---|---|---|
| whether the stock was ST **on that date** | `main_board` vs `st_main` | the bands differ (10% vs 5% before 2026-07-06) |
| trading-day index since listing | `chinext` vs `ipo_first5_chinext` | first 5 days are unlimited |
| approval vs registration IPO | `ipo_day1_main` vs `ipo_first5_main` in Feb–Apr 2023 | different regimes coexisted |

Using "today's" ST list for history is the single most common error; it is how the maintainers'
own dataset was wrong for two years. If you lack point-in-time ST status, say so in the result and
exclude ST-ambiguous securities rather than assuming non-ST.

Scopes that must not both be selected for one security/day are listed in `cov["excludes"]`.

## 4. Query per fill — through the contract if you are not Python, or want one shape

```python
from marina_rules.contract import resolve
d = resolve("price_limit_pct", "2024-06-14", "st_main", "XSHE",
            context={"board": "main_board", "st_status": True}, min_verification="single-source")
d["status"]   # DETERMINED | MISSING_CONTEXT | OUT_OF_COVERAGE | MARKET_REQUIRED | CONFLICT | UNVERIFIED | NOT_YET_PUBLISHED | UNKNOWN_PUBLICATION | BEYOND_TRACKING
d["result"]   # only on DETERMINED: {value, effective_from, effective_to, published_at, unit}
d["reason"]   # one sentence you can put in a log verbatim
```

`python -m marina_rules.contract --schema` prints the JSON Schema; `--capabilities` prints what can be
asked at all (rules × scopes × markets, context vocabulary, known gaps). It is large (about 190 KB): an agent
meeting Marina for the first time should start with `marina-rules scopes` and `marina-rules rules <scope> [market]`
and open capabilities for the detail it then needs. The contract never raises for data reasons; anything but
`DETERMINED` is a stop, and `MISSING_CONTEXT` also catches context that **contradicts** the scope
(`st_status=True` with scope `main_board`; `board=star` with `main_board`; `listing_day_index=1` with
`main_board` after 2023-04-10; `listing_day_index=1` with `convertible`). A key passed as `null` counts as
missing. Each scope's constraints are data (`asserts` in `data/cn/scopes.yaml`, mirrored in capabilities.json).
SHFE exchange fees (market `XSGE`, speculative only) come per product either as a rate (`trans_fee_rate`, a fraction of
turnover) or per lot (`trans_fee_per_lot`, `unit: CNY`); closing a same-day position uses `close_today_fee_rate` /
`close_today_fee_per_lot` instead of the opening fee — capabilities.json says which rule a scope has. Where one product's
contracts are priced apart (gold and silver throughout) the answer is `OUT_OF_COVERAGE` with a known gap: do not
substitute the most common contract's fee.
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
`{max_multiple, reference}`: reject a price ≥ N × reference or ≤ reference / N (equality rejected). US equities (markets
`XNYS` / `XNAS`, scopes `us_stock` / `us_etf`) likewise live in `data/us/`, listed by `--capabilities us`
(capabilities-us.json); there `price_limit_pct` is a known gap, not `unlimited`. `session_schedule` and
`extended_hours` are per exchange: pass the security's primary listing exchange (`XNYS` or `XNAS`), never
`XNYS+XNAS`; `luld_band` is a tier map, and the security's LULD tier (and a leveraged ETP's ratio) is yours to supply;
`single_stock_pause_pct` is a group map, and whether the security is an S&P 500 / Russell 1000 constituent or a
designated ETP is yours to determine. `cat_fee_per_share` / `cat_historical_assessment_per_share` are USD per executed
equivalent share, charged to each side's CAT Executing Broker, not a customer rate. `short_sale_price_test` is `'none'`
(a string: no price test) before 2011-02-28 and the Rule 201 mapping from it; `pattern_day_trader_min_equity` is an
account rule for margin accounts, and from 2026-06-04 it is a known gap (brokers switch to intraday margin one by one
until 2027-10-20) — do not assume either regime.

## 4b. Or the in-process API — and let it raise

```python
up, dn = mr.limit_price(prev_close, scope, date, market)   # exchange half-up rounding
stamp = mr.rule_at("stamp_duty_sell", date)                 # fraction of sell turnover
```

- `KeyError`: no rule in force → the window is not covered; do not fall back to another date or scope.
  `limit_price` raises it too when the band is recorded but the tick to round it at is not (funds and B shares
  before 2006-07-01); only an A-share stock before 2006-07-01 is rounded at 0.01 (known gap G-0005).
- `RuleConflict`: multiple records in force → dataset error; report the record ids, do not pick one.
- `limit_price(...) is None`: band is *unlimited* — this is an answer, distinct from "unknown".
- `MarketRequired`: the selected exchanges give different values or complete limit-price pairs. Name one
  exchange with `market=`. None asks every scope exchange open on the date; a joint market asks its members.
- A missing minimum-band record raises `KeyError` when the floor could change the rounded result. If floor on and floor off give the same endpoints, `limit_price` returns that result. The descriptor `min_tick_band` always needs a record.
- `strict=True` excludes `unverified` records. It still admits `single-source`; decide your own bar.

Statutory fees of an A-share stock fill: `mr.statutory_fee_floor(turnover, side, date, market)` returns stamp duty of
that side plus the transfer fee, in CNY; `mr.statutory_fee_components(...)` gives each amount with its record id. Use
them instead of adding the rates yourself (0.0005 + 0.00001 is 0.00051, and the transfer fee was charged on par value
on the SSE before 2015-08-01 — the function leaves that component out and says so). Commission is not included.

## 4c. Avoiding look-ahead on rule changes: `as_of`

```python
mr.rule_at("price_limit_pct", "2026-07-06", "st_main", "XSHG+XSHE", as_of="2026-04-24")   # 0.1 (published 2026-04-24)
mr.rule_at("price_limit_pct", "2026-07-06", "st_main", "XSHG+XSHE", as_of="2026-04-23")   # NotYetPublished
mr.coverage("XSHE", "chinext", ["price_limit_pct"], "2020-01-01", "2021-01-01", as_of="2020-01-01")["not_yet_published"]
```

`as_of` = "only rules officially published on or before this date". `NotYetPublished` / `NOT_YET_PUBLISHED`: the rule in
force was not public yet — Marina does **not** hand you the older rule; decide yourself. `PublicationUnknown` /
`UNKNOWN_PUBLICATION`: the record's publication date was never located (`published_at: null`) — unknown, stop and report.
Without `as_of` nothing changes.

## 4d. Futures fees that differ by contract: pass the contract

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

## 4e. Dates after the tracked date: `tracking`

Every `resolve()` answer carries `tracking: {tracked_through, beyond}`: the last date for which the official sources of
the market were checked for rule changes, and whether `trade_date` is after it (both `null`: the market is not tracked).
When `tracking.beyond` is true, or `warnings` holds `CARRY_FORWARD_BEYOND_TRACKED` / `CARRY_FORWARD_UNTRACKED`, the value
comes from a record carried forward past what was checked — the exchange may have changed the rule since.
Do one of two things, never neither:

- tell the user, with the answer: "carried forward beyond `<tracked_through>` (not tracked: say so); not checked against
  later notices"; or
- opt in to refusal — `resolve(..., require_tracked=True)` answers `BEYOND_TRACKING` (a stop, like any non-DETERMINED
  status), `rule_at` / `record_at(..., require_tracked=True)` raise `BeyondTracking` (a `KeyError`),
  `coverage(..., require_tracked=True)` turns the `beyond_tracking` ranges into `partial`.

A record answering a date on or before `tracked_through` is never flagged. After it every answer is, also from a record
with an end date (`effective_to` set): the end is announced, not yet checked. Tracking dates per market are in capabilities
(`tracking`) and `mr.tracking_registry()`. On an untracked market or scope, open-ended answers remain flagged
on every date; closed answers are also flagged after the release day in `data/VERSION`.

## 5. Cite the bytes you ran against

```python
result["rules_citation"] = mr.citation(short=False)
# 'rules: marina-rules@<data version> sha256:<64 hex> code: marina-rules-core@<code version>'
```

A result without this line cannot be reproduced. The hash is over the data files only. The rules
(`marina-rules`, date versions, `mr.VERSION`) and the code that read them (`marina-rules-core`,
semantic versions, `mr.__version__`) are separate packages; the line names both. A result meant to be
reproduced pins both versions it ran under.

## 6. Stopping correctly

When the path cannot continue, the right output is a precise statement of what is missing — not a
number. Templates:

- "Coverage for `st_main` / `price_limit_pct` is `partial`: gap 2005-01-01→2008-09-19. Narrow the window or add the record."
- "Scope `chinext` requires `st_status`; the input has no point-in-time ST column. Excluded 197 securities flagged ST today; results for them are not computed."
- "Coverage for `main_board` / `session_schedule` on XSHG in 2024 is `unsupported` with `MISSING_EXCHANGE`; ask for the stock family or stop. REIT price limits on XSHG in 2024 are `complete`."
- "Scope `unicorn` raises `ValueError` (unknown scope). Choose a name from the registry before querying; nothing was substituted."
- "`price_limit_pct` is not a rule of `cffex_if`; the scope's daily limit is `price_limit_pct_of_prev_settlement` (0.10 of the previous settlement price on 2024-06-03). Answered under that name." — or, if that is not the quantity asked for: "not covered; nothing substituted."
- "`session_schedule` / `shfe_cu` on 2026-12-17 is `BEYOND_TRACKING`: SHFE sources were checked only through 2026-12-11. Not answered."

`cov["known_gap_ids"]` is the difference between *we know we don't cover this* (cite the `G-xxxx`, its
`severity` says how wrong a substitute would be) and *nobody has looked* (no id). Both stop the run;
only the first can be reported precisely. The registry is `data/cn/known_gaps.yaml`.

## When Marina is upgraded

```bash
python -m marina_rules.diff <old> <new>   # git tags of this repository, or directories holding the data
```

The rules are the `marina-rules` package (`pip install -U marina-rules`, usually weekly); the code is
`marina-rules-core`, upgraded with them only when they need it. `mr.DATA_DIR` is the installed data
directory. Keep the old one (or fetch it with `pip download "marina-rules==<old version>" --no-deps`
and unpack `marina_rules/data` from the wheel) to diff against.

Read the `kind` of each change for its record or registry explanation; use `rerun_intervals` for the
actual changed-answer dates. `rerun_all_dates` names only entry-level registry effects that cannot
be bounded by dates. `tracking_changes` separately lists warning/refusal changes and never requests
a rule-value re-run. Its `cause` is `tracking_entry` for entry changes or `release_date` for release-day
changes affecting untracked closed records, including when tracking files are unchanged.
Release-date attribution holds tracking fixed to the new version on both sides and changes only
the release day, retaining only dates where the two actual versions also differ. This excludes
release effects canceled by tracking edits. Tracking-entry attribution is the actual changed-date set minus those release-date
dates. The two causes have disjoint intervals whose union is the actual changed-date set; empty
causes are omitted.
Its `intervals` is exact and `from`/`to` is the envelope. `intervals: null` with null
endpoints and a `note` means a required release date is unknown, so closed-record dates cannot be bounded. Diagnostic-only gap edits
need no re-run. `schema_migration` reports newly introduced registry file kinds once while record
comparison remains complete. Existing scope files still compare their shared legacy constraints
across schema upgrades. `release_date: {from, to}` exposes unknown dates as null. `--scope X` follows each rule's declared lookup, price, candidate and statutory-transfer routes in
both versions, only within X's own markets. Routes select stored scopes in one hop, as product queries
do. `scope_filter.expanded` is `{rule: [storage scopes]}`; it lists only targets different from X and
omits rules with no such targets. With `--rule`, it lists only that rule. Global registry changes are
retained only for rules queried in X's markets; each market gets one requested-scope target in
`rerun_all_dates`, rather than one target per storage route. `scope_filter.notes` identifies versions
with no routing declaration, which contribute only the literal requested scope.
Keep both citations (old and new) in the re-run report.

## Verify a finished fill log

The direct Python, CSV and MCP checker uses the [strict cell grammar](docs/SCHEMA.md#direct-fill-log-reading-gate).
Use complete valid dates, plain non-negative decimal text within the documented ranges, six ASCII code digits
(with MIC exchange affixes; aliases require an adapter), `buy`/`sell`, and `true`/`false`; only ASCII space/tab padding is stripped.
Do not repair an unread cell by guessing. `ROW_INVALID.unread` identifies each refused cell, and `unread_cells`
counts affected rows by reason. Any unread cell withholds every stamp. Zero fills returns `NO_FILLS`,
`clean: false`, and no stamp (CLI exit 1); malformed CSV/encoding/duplicate headers are file errors (exit 2).
Adapters keep their existing lenient input conventions; direct checking does not inherit them.

```bash
python -m marina_rules.check fills.csv --strict      # [--no-tick] [--band-tolerance-pct X] [--rows] | --list-scopes
```

A non-empty direct log with no findings, unread cells or relaxing options gets the weakest basis among its checked rows (`rows_by_basis`). `verified` / `rules-verified@<data version>+core<core version>:<hash32>` means every fact needed by the checked rules was written in a row cell, with an explicit scope and single MIC, and agreed with that scope. `as_inferred` / `rules-checked-as-inferred@…` means a scope, listing-day index (including the 60-day `list_date` margin), board or exchange came from inference or code-allocation conventions. `as_declared` / `rules-checked-as-declared@…` means at least one fact rests only on naming a scope; it takes precedence over inference. Only `verified` sets `rules_verified: true`.

All three stamps concern the rows **as written**. They do not confirm that a listing date, ST status, board or code is true of the real security. They say nothing about look-ahead bias, survivorship, capacity or statistical validity, or checks that `fee_check` / `tick_check` mark as not performed. Read `declared_facts` and `--rows` fact bases (`supplied`, `code`, `list_date`, `declared`, `assumed`) to see which facts Marina did not read directly from the log. An unwritten scope or absent/joint market also requires inference. `supplied` means consistent with the row's scope, never independently confirmed.

V4 commits to the complete canonical table, including every context cell and every unknown column, row order, checking options, core version, data version and full dataset digest. The complete SHA-256 is `stamp_sha256`; the string contains its first 32 hexadecimal characters. Every old stamp changes. Reproduce it with the same input, options, core and data; see [Standard fill log v1](docs/SCHEMA.md#standard-fill-log-v1).
Display options `per_row` and `top_codes` do not affect the stamp; all options remain in the report.
`row_error` is a known column: nonempty text refuses the row, including after `adapt -o` and rereading.


Adapters convert and never stamp: `--format` and Python `adapt_rows` / `adapt_files` return adapted provenance and `stamp: null`. Write with `marina-rules adapt <source.csv> -o FILE`, then check FILE to obtain a stamp about that written file. It does not vouch for the original export. The adapter report's `source_sha256` traces each input file, `columns_not_used` lists unused columns, and `conversions` counts transformations. Fees and turnover retain their signs and precision; `fee=-5` is refused, not repaired. Unknown columns need no `x_` prefix; `columns_not_interpreted` lists them and their raw text is fingerprinted. Near-miss known names (such as `fees` or `prev-close`) are refused; existing known-header case/padding aliases remain accepted.
China A-share fills only: a Hong Kong or US row is reported as `MARKET_UNSUPPORTED` and not checked.
A stamp never rests on your own standard or on unreadable input: a `decimals` cell that is not the recorded tick
makes the run relaxed (no stamp; `decimals_override`); a `scope` cell contradicted by the row's own `st` / `board` /
listing cells or by its stock code is `SCOPE_CONTEXT_CONFLICT`; two cells of a row that state different things
(`st` and `st_status`, a `market` that is not the code's), and a `fee`, `turnover` or `list_date` that is present
but unreadable (`nan`), are `ROW_INVALID`; rows of one code on one day with different previous closes are
`ROWS_DISAGREE`. Fees are checked only where both `fee` and `turnover` are given, the price grid only where a tick
is recorded — read `fee_check` and `tick_check` and do not report "fees verified" or "ticks verified" for rows
they count as not checked. `columns_not_read` lists the input columns that were ignored. The fee floor is that of A-share stocks only;
fund, convertible-bond and B-share rows are never fee-checked. A row the adapter could not read as one statement
(two columns or two tables that disagree, a turnover that is not price × quantity) carries a `row_error` and is
`ROW_INVALID`; `--map field=COLUMN` says which of two columns a field is. An asserted fact absent from both context
and code is marked `declared`: supply `st`, `list_date`, `listing_day_index`, `issue_regime` or other relevant
context to check agreement with the scope.

- `prev_close` must be on the same basis as `price`: unadjusted; on an ex-rights day the exchange's ex-rights
  reference price. Never an adjusted close. `hints` in the output names codes whose rows look off by a constant factor.
  Optional `day_high` / `day_low` (same basis as `price`) add `PRICE_OUTSIDE_DAY_RANGE` — a data-consistency check,
  not an exchange rule — which catches a mismatch that stays inside a wide band.
- Scope: `--list-scopes` lists every accepted scope. Or leave `scope` empty and give `board`, `st`,
  `listing_day_index` (+ `issue_regime` / `delisting_day_index` where relevant); the scope is chosen from the
  registry's asserts (`marina_rules.equity.pick_scope`), and a row that fits none or several is `SCOPE_UNDETERMINED`.
  `board_for_code` fills a missing board from the code prefix (A-share stocks only; a convenience, not a record).
  No listing index: `list_date` (past every listing window when > 60 calendar days earlier; inside 60 days it stays
  undetermined), or `--assume-seasoned` (a relaxation; `assumed_seasoned` counts the rows that relied on it).
  No ST cell: the scope stays undetermined unless you pass `--assume-not-st` (a relaxation; `assumed_not_st`) —
  never fill in `st=false` yourself for rows you have no ST history for.
- An engine's own export (RQAlpha, vn.py, backtrader, 掘金, or any table): do not rewrite it by hand. Pass
  `--format NAME` and, for the previous close / ST / listing dates the engine did not export, `--bars FILE
  --bars-format NAME`, `--st FILE`, `--listing FILE` (`marina-rules adapt --list-formats` lists the layouts and what
  each reading rests on; `marina-rules adapt` writes the adapted rows). Read `adapter` in the output: it counts the
  cells that could not be read and the fills that found no bar. A fill without a previous close is `ROW_INVALID`,
  not a pass. Bars must be unadjusted; never compute a previous close from other columns.
- Model prices (quote ± slippage): `--no-tick`, `--band-tolerance-pct X`. A relaxed run never gets a stamp; say
  which options you used. The tolerance also hides small price-basis errors: read `hints` and `summary.by_code` too.
  `counts` counts findings (`LIMIT_*` ⊂ `PRICE_OUTSIDE_BAND`); `rows_with_findings`, `summary` (by scope / year /
  side / code) and `--rows` (`row_status`, one per input row) count rows.
- Exit 0 = no findings under the options used, 1 = findings, 2 = usage error. Read `relaxed`, `within_tolerance` and
  `assumed_seasoned` / `assumed_not_st` from the JSON; exit 0 from a relaxed run is not a verification.

## What this skill never does

Generate signals, choose parameters, judge strategies, or touch market data. Those belong to the
engine and the researcher. Marina only answers "what rule, since when, says who" — and declines
when it cannot.


Registry declarations live in `data/markets.yaml`, `data/cn/code_allocation.yaml`,
`data/cn/rules.yaml`, and each registry's `scopes.yaml`. Unknown registry prefixes
and context keys are errors; use the closest-name suggestions. Code allocations
are conventions used only to refuse conflicting scopes, including inferred scopes;
never cite a prefix convention as verified evidence.


### Market selection (decision contract 2)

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
[SCHEMA](docs/SCHEMA.md#market-selection-and-decision-contract-v2).

Joined tables (bars, listing, ST) sort their rows into three kinds. A completely empty row, or a row whose
code is empty (blanks only) or names a security these stock tables do not cover (a ticker of ASCII letters and
digits, in parts joined by single hyphens, joined by one dot to an affix of ASCII letters that is not a spelling of
XSHG, XSHE or BJSE, such as `00700.HK`, `HK.00700`, `AAPL.O`, `IF2406.CCFX`, `CI005001.WI`,
`AAPL240621C00190000.US`, `IO2406-C-3600.CCFX`), is skipped and counted in `rows_skipped` (`empty_row` for a row
whose every cell is empty, `code_not_read` for the others, a row of blank cells included; with source row numbers).
A ticker that could be a damaged mainland code is not skipped: with hyphens disregarded, one run of six or more
digits and otherwise only letters, where the letters are none (`600000.XX`, `6000000.HK`, `HK.600000`,
`600-000.HK`), one letter (`600000A.X`, `A600000.X`, `600000-A.HK`), a mainland exchange spelling before or after
the digits (`SH600000.X`, `X.SH600000`, `600000SH.X`), or such a spelling and one more letter (`SH600000A.X`,
`SHA600000.X`); two letters that are not such a spelling (`CI005001.WI`) or two runs of digits are skipped. A
ticker of that kind, and any other code that cannot be read as a security (`60000X.SH`, a code carrying U+001C, a six-digit code with an exchange
the adapter does not know), refuses the whole table, naming the row and the cell as written. In bars and listing tables, a row whose code is readable but whose day (`trade_date`,
`list_date`) is not leaves that code unsettled: `codes_unsettled` lists it, keyed by the six-digit code whatever
the exchange, the table supplies no fact for that code, and the code's readable rows are still compared with the
fills' own values. An ST table has no unsettled state: a non-empty row whose code (foreign tickers included), date
or status cannot be read refuses the table. Joined tables take no `row_error` column; a joined row with too many or
too few cells or an unnamed cell refuses the table, with its row number.

`row_error` is written by the program, not specified by the user: neither `--map row_error=...`,
`--map FIELD=row_error` nor `--ignore row_error` is allowed, including names with the same column signature.
Python mapping/ignore options follow the same validation before files are read; a mapping value must be a
non-empty column name; `ignore` is one column name, a list or tuple of names, or None, and any other value (a
number, bytes, a dict, a set) is a ValueError. When a file has rows with structural errors, `read_table` writes the
reader's reasons (`overflow_cell`, `short_row`, `unnamed_column`) into the row itself: after the source's own text
in its `row_error` column (the adapter writes that column out as `row_error`, whatever its source spelling), or in a
`row_error` key on every row when the source has none. A reason the cell already lists is not repeated. Copies of
the rows (plain dicts, JSON, a DataFrame) therefore keep the refusal. The adapter report counts what the source's
own `row_error` column held under `rows_refused.source_row_error`, (the text stays in the row's `row_error`), except a part, between `; ` separators, that is exactly one of the four reasons the reader writes itself (`overflow_cell`, `short_row`, `unnamed_column`, `duplicate_datetime_disagrees`): that part is counted under the reason's own key. `adapt_rows` applies the same row structure
to rows it is given, as `check_rows` does: a `csv.DictReader` passed as it is keeps its row widths, and in any
mapping a value under the key None (cells beyond the header) or under a column name that is empty after blanks are
removed refuses the row (`overflow_cell`, `unnamed_column`); None and an empty string there are no cell, nor is an
empty list under None. A mapping has no width: a None value is an empty cell, so neither entry sees
a short row of `list(csv.DictReader(f))`.

Only vn.py declares the case-insensitive enum spellings `Exchange.SSE`, `Exchange.SZSE`, and
`Exchange.BSE`. The `exchange_enum_prefix` conversion records their use (alongside `exchange_alias`).
Other dotted exchange cells, including `Exchange.XSHG`, remain unreadable; generic does not strip enum
prefixes. Code affixes such as `600000.SH` retain their separate, complete-match grammar.

Adapter trimming uses the Unicode White_Space property: U+0009–000D, U+0020, U+0085, U+00A0,
U+1680, U+2000–200A, U+2028–2029, U+202F, U+205F, U+3000. It excludes U+001C–001F.
A non-empty cell consisting entirely of those whitespace characters is preserved, not made absent.
Characters outside that set, U+FEFF included, are never removed from a cell: it is passed through as written for
the checker to refuse. A cell is matched against a declared spelling (side, yes/no, exchange, code affix) with
ASCII case folding only, and numbers are read in ASCII only: digits with an optional sign, decimal point and
exponent (`+100`, `.5`, `1e2`; not `1_000`, not full-width digits).
This applies to fills and all joined tables; direct checking keeps its stricter cell grammar.

If a listing code is readable but any of its listing dates is unreadable, no date is joined for that code,
regardless of row order; a `list_date` the fills give themselves is still compared with that code's readable
dates and the row is refused when it differs. `listing.rows_skipped` counts the row and `listing.codes_unsettled`
maps the code to its reason. Other codes still join normally. Bars follow the same rule (`bars.codes_unsettled`);
a fill of an unsettled code is counted in `fills_without_a_bar`, as is a fill whose bar has every value empty or
blanks only (a blank value is still written into a fill that lacks it, as it stands, and compared with a value the fill has, which then differs and the row is refused; either way a log with such a fill gets no stamp); `fills_with_a_bar` and `fills_without_a_bar` add up to the number of fills. Skipped rows add nothing to
`conversions`, `whitespace_trim` included.
Two readable bars for one security and day of the fills are a file error, even when they are identical or only one
of them has readable values; two different readable listing dates for one code of the fills are a file error too.
Rows of securities the fills do not name are not compared with each other. GB18030 input removes a leading U+FEFF just like UTF-8 BOM input.
