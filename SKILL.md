---
name: marina-rules
description: Look up point-in-time exchange trading rules (price limits, fees, ticks, sessions, margins) with citations before running or trusting a backtest. Use when writing a backtest, simulating fills, computing limit prices or statutory fees, or checking a fill log — China A-shares, China futures (CFFEX, SHFE, INE, CZCE, GFEX), Hong Kong and US equities — or when a result must be reproducible against a cited rule set. 中文：回测前查 A 股涨跌停（涨停板、跌停板、涨跌幅限制）、印花税、过户费、佣金、最小报价单位、交易时段、T+1，期货保证金和手续费的历史规则与出处。
---

# Using Marina rules in a backtest or agent

Marina is a dataset of *when* a trading rule took effect and *where* it was published. It is not a backtest engine
and knows nothing about any particular security's history. Covered: China A-shares, CFFEX / SHFE / INE / CZCE / GFEX
futures, Hong Kong and US equities. Not covered: DCE, crypto, and anything that is data rather than a rule — prices,
ST or suspension lists, constituents, trading calendars. It never generates signals, chooses parameters, judges
strategies or touches market data.

Install: `pip install marina-rules` (Python ≥ 3.9; no network at run time). MCP: `pip install "marina-rules[mcp]"`,
run `marina-rules-mcp` (stdio; tools `resolve`, `limit_price`, `statutory_fees`, `coverage`, `list_scopes`,
`list_rules`, `check_fills`, `citation`); a lookup that would raise is a tool error; the same rules apply.

## The path

```
1. Fix market, scope, rules, [start, end)     what are you about to simulate?
2. coverage(...)                               can Marina answer for the whole window?
3. Supply the context the scope requires       ST status? listing-day index? issue regime?
4. rule_at / limit_price per fill              never a default, never "today's" value
5. citation() into the result                  so anyone can re-run against the same bytes
6. On KeyError / MarketRequired / RuleConflict / partial: STOP   report what is missing; do not substitute
```

## 0. Names first

```python
import marina_rules as mr
mr.scopes()                         # scope → description, requires   ("hk" / "us" for those registries)
mr.rules_for("cffex_if", "CCFX")    # rule names this scope has, each with its [from, to) intervals
```

A rule is answered only under its recorded name, for a registered scope; do not guess a name from another market
(futures carry `price_limit_pct_of_prev_settlement`; no futures, Hong Kong or US scope has `tick_size`). A refusal
lists what the scope has (`alternatives`): ask again under a listed name only if it is the quantity you need. A-share
board scopes (`main_board`, `chinext`, `st_main` …) carry the price limit only; fees, sessions and holding period are
under scope `stock`. Markets are ISO 10383 codes (`XSHG`, `XSHE`, `BJSE`, `XHKG`, `XNYS`, `XNAS`, `CCFX`, `XSGE`,
`XINE`, `XZCE`, `GFEX`), never `SSE` / `SZSE`; dates `YYYY-MM-DD`. Shell: `marina-rules scopes`.

## 1–2. Pre-flight the window

```python
cov = mr.coverage(market="XSHE", scope="chinext", rules=["price_limit_pct"],
                  start="2019-01-01", end="2026-10-19")
assert cov["status"] == "complete", cov          # else 'partial' (gaps listed) or 'unsupported': stop
cov["required_context"]   # e.g. ['board', 'st_status', 'listing_day_index']
```

`complete` covers *these rules, this scope, this interval* only; ask for fees too if you need them.
`cov["excludes"]`: scopes never to select together for one security and day.

## 3. Context is yours to supply; Marina will not infer it

| you don't know… | then you cannot select… | because |
|---|---|---|
| whether the stock was ST **on that date** | `main_board` vs `st_main` | the bands differ (10% vs 5% before 2026-07-06) |
| trading-day index since listing | `chinext` vs `ipo_first5_chinext` | first 5 days are unlimited |
| approval vs registration IPO | `ipo_day1_main` vs `ipo_first5_main` in Feb–Apr 2023 | different regimes coexisted |

Using "today's" ST list for history is the most common error (it kept the maintainers' own dataset wrong for two
years). Without point-in-time ST status, say so and exclude ST-ambiguous securities; never assume non-ST.

## 4. Query per fill

```python
from marina_rules.contract import resolve
d = resolve("price_limit_pct", "2024-06-14", "st_main", "XSHE",
            context={"board": "main_board", "st_status": True}, min_verification="single-source")
d["status"]   # DETERMINED | MISSING_CONTEXT | OUT_OF_COVERAGE | MARKET_REQUIRED | CONFLICT | UNVERIFIED | NOT_YET_PUBLISHED | UNKNOWN_PUBLICATION | BEYOND_TRACKING
d["result"]   # only on DETERMINED: {value, effective_from, effective_to, published_at, unit}
d["reason"]   # one sentence for the log
up, dn = mr.limit_price(prev_close, scope, date, market)   # exchange rounding; None = no limit
```

**Act only on `DETERMINED`.** `MISSING_CONTEXT` also means context that contradicts the scope; `null` counts as
missing. `None` from `limit_price` is an answer, not "unknown". `strict=True` excludes `unverified` records but admits
`single-source`. For futures always pass `contract`. `mr.statutory_fee_floor(turnover, side, date,
market)` is stamp duty + transfer fee of an A-share stock fill, in CNY, without commission.

## 5. Cite the bytes you ran against

```python
result["rules_citation"] = mr.citation(short=False)
# 'rules: marina-rules@<data version> sha256:<64 hex> code: marina-rules-core@<code version>'
```

Without this line a result cannot be reproduced; pin both versions it names.

## 6. When to stop or ask the user

Stop or ask when any of these holds; the output is a precise statement of what is missing, not a number.

- **Any status but `DETERMINED`**, or `KeyError`, `RuleConflict` (dataset error: report the record ids, pick none),
  `MarketRequired` (ask which exchange), `ContractRequired`, `ValueError` (unknown scope, bad argument). Never fall
  back to another date, scope, market, contract or a default.
- **Coverage `partial` / `unsupported`:** narrow the window or report the gaps. A `known_gap_ids` entry (`G-xxxx`):
  *known not covered*; no id: *nobody has looked*. Both stop the run.
- **A fact Marina cannot supply:** point-in-time ST status, board, listing-day index, IPO regime, listing event,
  S-share status; a Hong Kong ETF's Part, CAS / VCM / short-sale designation; a US LULD tier, primary listing exchange
  or index membership; a futures contract. Ask; never assume.
- **`NOT_YET_PUBLISHED` (`as_of`):** Marina does not hand you the older rule; the user decides.
  `UNKNOWN_PUBLICATION`: report it.
- **Beyond the tracked date** (`tracking.beyond`, a `CARRY_FORWARD_*` warning): tell the user "carried forward beyond
  `<tracked_through>`; not checked against later notices", or pass `require_tracked=True`. Never neither.
- **Costs:** never give a total cost from Marina alone; commission is contractual, and an `OUT_OF_COVERAGE` cap is
  not "no commission". `0` is a sourced waiver, not a trade's cost; a missing record or known gap is not free. Add
  handling / regulatory fees only to a commission quoted net of them (规费另收). No SSE / SZSE regulatory fee for the
  BSE (G-0532). Dated traps (SSE convertibles 40× from 2022-08-01, the retroactive 2012 regulatory fee, SZSE before
  2015-08-01): read the fees topic.
- **Days without a scope** (first day after a follow-on offering, resumption after share reform, share-exchange
  mergers, ordinary 复牌): a limit finding is unexplained, not a breach. A code does not show an S share or a
  relisting day. US `price_limit_pct` is a known gap, not `unlimited`.
- **Fill-log stamps** concern the rows as written: none confirms a real listing date, ST status, board or code, nor
  says anything about look-ahead, survivorship, capacity or statistical validity; `rules-checked-as-declared@…` does
  not verify a classification. A relaxed run (`--no-tick`, a tolerance, `--assume-*`, a `decimals` override) has no
  stamp and its exit 0 verifies nothing: name the options. Rows `fee_check` / `tick_check` did not check are not
  "verified". Never write `st=false` yourself, repair an unread cell or derive a previous close from adjusted prices.
  Adapters never stamp; `NO_FILLS` is not a pass; Hong Kong and US rows are not checked.
- **After an upgrade:** re-run the intervals `diff` lists; keep both citations.

Templates:

- "Coverage for `st_main` / `price_limit_pct` is `partial`: gap 2005-01-01→2008-09-19. Narrow the window or add the record."
- "Scope `chinext` requires `st_status`; the input has no point-in-time ST column. Excluded 197 securities flagged ST today."
- "Coverage for `main_board` / `session_schedule` on XSHG in 2024 is `unsupported` with `MISSING_EXCHANGE`; ask for the stock family or stop. REIT price limits on XSHG in 2024 are `complete`."
- "Scope `unicorn` raises `ValueError` (unknown scope). Choose a name from the registry."

## Read on demand

Read a topic when the task reaches it: `marina-rules skill <topic>` or `mr.skill_text("<topic>")` (code 1.2.1 or later; no
network), over MCP the resource `marina-rules://skill/<topic>`, or `https://raw.githubusercontent.com/David-Marina/marina-rules/main/docs/skill/<topic>.md`:

- `names-and-context` — refused names, context values and conflicts, listing events, S shares, argument grammar
- `markets` — choosing a market; futures contracts and fees; Hong Kong and US rules
- `fees` — costing an A-share, convertible, fund or REIT trade
- `dates-and-tracking` — `as_of`, dates after the tracked date
- `checking-fills` — checking a fill log or an export; reading a stamp
- `upgrading` — pinning, upgrading, comparing versions
