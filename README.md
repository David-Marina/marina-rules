# Marina — point-in-time trading rules (marina-rules)

> **中文简介** · A 股、期货、港股、美股**交易制度的历史数据**：涨跌停（涨跌幅限制）、印花税和过户费的历次调整、最小报价单位、交易时段、T+N（商品期货自 2024 年起，大商所未覆盖），每条都写明从哪天起生效、依据哪份官方文件。回测和 AI Agent 按成交日取当天的规则，查不到就报错、不猜。`pip install marina-rules` · 中文入门：[README.zh-CN.md](https://github.com/David-Marina/marina-rules/blob/main/README.zh-CN.md) · 每条规则一页的网页版：[david-marina.github.io/marina-rules](https://david-marina.github.io/marina-rules/)

**Auditable backtests: the exchange trading rules in force on each day, as data with sources.**

Price limits, fees, trading sessions, ticks, settlement — every record says *when* a rule took effect and *where* it was published. A backtest asks for the rule of each trade date instead of hard-coding today's; `marina-check` then verifies every fill against the rules of its day and, when nothing was relaxed and nothing was found, emits a stamp that anyone holding the same fill log, options, core version and rules version can recompute; `citation()` names the exact, byte-pinned rules a result ran under. What a stamp certifies is deliberately narrow: the fills respected these rules under the scopes checked. It says nothing about look-ahead in prices, survivorship or overfitting, and no stamp confirms a listing date, ST status or board history: Marina holds rules, not security histories.

A backtest that hard-codes today's rules gets earlier trades wrong. [`examples/hardcoded_vs_marina.py`](https://github.com/David-Marina/marina-rules/blob/main/examples/hardcoded_vs_marina.py) prints these five fills and a sixth (a convertible bond) side by side:

| fill | hard-coded with today's rule | rule of that day |
|---|---|---|
| ChiNext, 2020-08-21, previous close 10.00: limit-up / limit-down | 12.00 / 8.00 | 11.00 / 9.00 |
| ST main-board stock, 2024-06-14, previous close 10.00 | 11.00 / 9.00 | 10.50 / 9.50 |
| Main-board IPO in its first five days, 2024-01-30 | 11.00 / 9.00 | no limit |
| Sell 100,000 on SZSE, 2008-04-23: stamp duty + transfer fee | 51.00 | 302.55 |
| Sell 100,000 on 2023-08-25 | 51.00 | 101.00 |

```python
import marina_rules as mr                                # pip install marina-rules
mr.limit_price(10.00, "chinext", "2020-08-21", "XSHE")   # (11.0, 9.0): the 10% band of that day, not today's 20%
mr.rule_at("stamp_duty_sell", "2023-08-25")              # 0.001: halved to 0.0005 from 2023-08-28
```

It holds rules only: no prices, index constituents, ST or suspension lists, adjustment factors or trading calendars. Marina is to trading rules what the [tz database](https://www.iana.org/time-zones) is to time zones: small, boring, free, and meant to be the one copy everyone imports instead of the thousand copies everyone gets slightly wrong. Release notes: [CHANGELOG.md](https://github.com/David-Marina/marina-rules/blob/main/CHANGELOG.md).

## Why

Every backtest engine, every trading agent, and every research notebook re-implements the same handful of rules — "ChiNext limit is 20%" — and a large share of them get the *date* wrong (it was 10% before 2020-08-24), the *scope* wrong (main-board ST stocks were 5% until 2026-07-06), or the *rounding* wrong (SSE and SZSE round half up; BSE's rules state no rounding, and a price must stay inside the band, which means rounding toward the previous close; `round()` does neither). A shared, cited, versioned table fixes this the way tzdata fixed time zones: not by being authoritative, but by being **the same for everyone** and **traceable to the source**.

How often does it matter? On the sample counted by
[`examples/fixed_parameters.py`](https://github.com/David-Marina/marina-rules/blob/main/examples/fixed_parameters.py) —
two ChiNext stocks, 786 trading days before 2020-08-24 — 7 closes were at limit-up and 2 at limit-down under the 10%
band of the day; a band fixed at today's 20% sees all nine as ordinary prices. On costs: a backtest that uses today's stamp duty leaves
out 0.05% of the portfolio a year for each time the portfolio is sold in a year, from 2008-09-19 to 2023-08-28.

## Use

```bash
pip install marina-rules       # the rules, and (as a dependency) the code that reads them — nothing is fetched at run time
pip install -U marina-rules    # every week or so: newer rules; the code is upgraded only when they need it
pip install "marina-rules==2026.12.07" "marina-rules-core==1.1.0"   # an older dataset: pin the code with it
```

Marina is two packages, like the time-zone database and its readers: **`marina-rules`** holds the rules (date
versions, usually weekly) and depends on **`marina-rules-core`**, the code that reads them (semantic versions). You
import `marina_rules` either way; at import the code says which package to upgrade if it cannot read the data.
**Pinning only an older dataset is not enough:** pin both versions its citation names
([versions and upgrading](https://github.com/David-Marina/marina-rules/blob/main/docs/skill/upgrading.md)).

```python
mr.rule_at("price_limit_pct", "2020-08-21", "chinext", "XSHE")   # 0.10
mr.limit_price(10.00, "ipo_first5_main", "2024-01-30", "XSHG+XSHE")  # None — unlimited band
mr.rule_at("stamp_duty_sell", "2005-01-01")            # KeyError — no defaults, ever
mr.coverage("XSHE", "chinext", ["price_limit_pct"], "2019-01-01", "2026-10-19")   # pre-flight a backtest window
# {'status': 'complete', 'gaps': [], 'required_context': ['board', 'st_status', 'listing_day_index'], ...}
```

Python, the CLI and MCP read arguments the same strict way: dates `YYYY-MM-DD` (compact dates and date-like
objects are refused), ISO 10383 market codes, `buy` / `sell`, actual `bool` values for boolean arguments
([grammar and exit codes](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#query-argument-boundary-and-minimum-core-version)).
The data is plain YAML under [`data/`](https://github.com/David-Marina/marina-rules/tree/main/data/), readable from any language.

### Find out what can be asked

A rule is answered only under the name it is recorded with, for a scope that exists. Look the names up instead of
guessing them (`marina-rules` and `python -m marina_rules` are the same program):

```bash
marina-rules scopes                            # scope → description and required context; add hk or us
marina-rules rules cffex_if CCFX               # rule names of one scope, first / last date (--intervals for all)
marina-rules query price_limit_pct 2024-06-14 st_main XSHE --context board=main_board,st_status=true
marina-rules fees 86420 sell 2023-08-28 XSHG   # stamp duty + transfer fee: components, record ids, sum
marina-rules skill                             # the usage notes for agents (SKILL.md; mr.skill_text()); skill <topic>: its details
```

In Python: `mr.scopes()`, `mr.rules_for(scope, market)`. A refusal names what does exist (`alternatives`), never a
value: a similar name is a different rule. `coverage()` says whether every (rule, day) of a window can be answered —
`complete`, `partial` with the gaps, or `unsupported` — and what you must know about each security
(`required_context`): Marina never guesses a security's ST or listing history. Gaps carry `known_gap_ids` from each
market's [`known_gaps.yaml`](https://github.com/David-Marina/marina-rules/blob/main/data/cn/known_gaps.yaml), so
"unsupported" can be cited. Board scopes carry the price limit only; a stock's fees are under `stock`
([names and context](https://github.com/David-Marina/marina-rules/blob/main/docs/skill/names-and-context.md)). Marina
never gives a total trade cost, and a `0` is a sourced waiver
([fees](https://github.com/David-Marina/marina-rules/blob/main/docs/skill/fees.md)). Agents: read
[SKILL.md](https://github.com/David-Marina/marina-rules/blob/main/SKILL.md).

### Ask from an AI assistant: the MCP server

```bash
pip install "marina-rules[mcp]"   # adds the MCP Python SDK; the server needs Python 3.10+, the rest of the package 3.9+
marina-rules-mcp                  # the same server: marina-rules mcp, python -m marina_rules.mcp_server
```

```json
{"mcpServers": {"marina-rules": {"command": "marina-rules-mcp"}}}
```

The server runs locally over stdio ([MCP](https://modelcontextprotocol.io)); if the client starts outside the package's
environment, give the full path to `marina-rules-mcp`. Tools: `resolve` (one rule, one day, one scope — act only on
`DETERMINED`), `limit_price` (`unlimited: true` when no daily limit applied), `statutory_fees` (stamp duty and transfer
fee of an A-share stock fill; no commission), `coverage`, `list_scopes`, `list_rules`, `check_fills` (up to 500 fills
inline as JSON, not a file path) and `citation`. Every rule answer carries `citation`; refused arguments and questions
with no record in force are tool errors that say what is missing, and no value is filled in. SKILL.md is the resource
`marina-rules://skill`. The server is read-only and deterministic, uses no network and reads only the packaged dataset; board, ST status and
listing day are the caller's to supply.

Without MCP, one line in your project's `AGENTS.md` or `CLAUDE.md` is enough for a coding assistant:

```
Exchange trading rules (A-share price limits 涨跌停, stamp duty 印花税, fees, ticks, sessions, futures margins): use the
Python package marina-rules (pip install marina-rules); run `marina-rules skill` once for the usage notes; never
hard-code a rule value; act only on status DETERMINED.
```

<!-- mcp-name: io.github.David-Marina/marina-rules -->

### Cite it

Put `mr.citation()` in every result you publish; a result without it cannot be reproduced. [`CITATION.cff`](https://github.com/David-Marina/marina-rules/blob/main/CITATION.cff) names the project for a reference list.

```
rules: marina-rules@2026.12.14 sha256:f2b4568f41524166 code: marina-rules-core@1.2.0
```

`marina-rules@…` is the data version (`mr.VERSION`), `sha256:…` the first 16 hex of `mr.dataset_digest()` over the
rule files (the same digest means byte-identical rules), and `code: marina-rules-core@…` the code that read them
(`mr.__version__`). `marina-rules version` prints the same line.

### Which version to use

Data releases go out most Mondays. Old versions stay installable and are never deleted; a release that fixes wrong
answers says so at the top of its CHANGELOG entry, with what to re-run.

- **Research you will publish:** pin both versions the citation names and cite it.
- **Recent or current dates:** upgrade weekly and pass `require_tracked=True`, so a date after the last checked one is
  refused instead of answered with the last known rule.
- **After upgrading:** diff the two versions — see [Upgrading](#upgrading-diff_rules).

### Check a fill log

```bash
python -m marina_rules.check fills.csv [--strict] [--no-tick] [--band-tolerance-pct X] [--assume-seasoned] [--assume-not-st] [--rows]
marina-check trades.csv --format rqalpha --bars daily.csv --bars-format tushare \
             --listing stock_basic.csv --listing-format tushare --st st_status.csv --st-format generic
```

The checker tests China A-share fills against the rules of each fill's day: buys not above limit-up, sells not below
limit-down, prices on the tick, fees not below the statutory floor. `--format` reads the exports of RQAlpha, vn.py,
backtrader, 掘金 gm or any table, joining previous close, ST and listing dates from vendor tables; nothing is guessed.

A non-empty, clean, unrelaxed direct log gets a stamp: `rules-verified@…` only when every needed fact, scope and
single market was written in its rows; inference gets `rules-checked-as-inferred@…`, facts resting only on scope
names `rules-checked-as-declared@…`. All three concern the rows **as written**. A relaxed run (`--no-tick`, a
tolerance, `--assume-seasoned`, `--assume-not-st`, a `decimals` cell that is not the recorded tick), an adapted run
and an empty log get no stamp; exit 0 from a relaxed run is not a verification. Fees and ticks are checked only on
rows that carry what they need (`fee_check`, `tick_check`); Hong Kong and US rows are reported, not checked.
Findings, output, auditing the rules against your own bars:
[docs/CHECKER.md](https://github.com/David-Marina/marina-rules/blob/main/docs/CHECKER.md).

## Coverage

> **Status: 2026.12.14.** 2947<!-- docnum:records.all --> records — 1423<!-- docnum:records.all.verified --> `verified`, 1523<!-- docnum:records.all.single-source --> `single-source`, 1<!-- docnum:records.all.unverified --> `unverified` — each traced to primary sources with quotes and content hashes. **Maturity differs by market:** China A-share, CFFEX, SHFE and INE records are mostly `verified`; CZCE, GFEX, Hong Kong and US records are mostly `single-source` — a first pass, to be read as such ([what the levels mean](#verification-levels)). China A-shares from 2006-07-01; CFFEX from each product's listing (2010, 2013); SHFE, INE, CZCE and GFEX from 2024-01-01; Hong Kong and US stocks and ETFs from 2010. DCE, crypto and other markets are not covered. Treat the exchange's own notice as authoritative, always.

| Market | Records (`verified` / `single-source` / `unverified`) | Recorded | From |
|---|---|---|---|
| China A-share (XSHG, XSHE, BJSE) | 200<!-- docnum:records.equity --> (116<!-- docnum:records.equity.verified --> / 83<!-- docnum:records.equity.single-source --> / 1<!-- docnum:records.equity.unverified -->) | limits, fees, sessions, ticks, holding periods | 2006-07-01 |
| CFFEX index futures (CCFX) | 67<!-- docnum:records.index --> (62<!-- docnum:records.index.verified --> / 5<!-- docnum:records.index.single-source --> / 0<!-- docnum:records.index.unverified -->) | limits, fees, sessions, margin | listing (2010) |
| CFFEX bond futures (CCFX) | 61<!-- docnum:records.bond --> (53<!-- docnum:records.bond.verified --> / 8<!-- docnum:records.bond.single-source --> / 0<!-- docnum:records.bond.unverified -->) | limits, fees, sessions, margin | listing (2013) |
| SHFE (XSGE) | 1051<!-- docnum:records.XSGE --> (846<!-- docnum:records.XSGE.verified --> / 205<!-- docnum:records.XSGE.single-source --> / 0<!-- docnum:records.XSGE.unverified -->) | margin, limits, fees, sessions | 2024 |
| INE (XINE) | 281<!-- docnum:records.XINE --> (233<!-- docnum:records.XINE.verified --> / 48<!-- docnum:records.XINE.single-source --> / 0<!-- docnum:records.XINE.unverified -->) | margin, limits, fees, sessions | 2024 |
| CZCE (XZCE) | 876<!-- docnum:records.XZCE --> (27<!-- docnum:records.XZCE.verified --> / 849<!-- docnum:records.XZCE.single-source --> / 0<!-- docnum:records.XZCE.unverified -->) | margin, limits, fees (sessions: PF, PR) | 2024 |
| GFEX | 225<!-- docnum:records.GFEX --> (66<!-- docnum:records.GFEX.verified --> / 159<!-- docnum:records.GFEX.single-source --> / 0<!-- docnum:records.GFEX.unverified -->) | margin, limits, fees (no sessions yet) | 2024 |
| Hong Kong (XHKG) | 75<!-- docnum:records.XHKG --> (6<!-- docnum:records.XHKG.verified --> / 69<!-- docnum:records.XHKG.single-source --> / 0<!-- docnum:records.XHKG.unverified -->) | no daily limit; auction bands, fees, sessions, spreads, T+2 | 2010 |
| US equities (XNYS, XNAS) | 111<!-- docnum:records.us --> (14<!-- docnum:records.us.verified --> / 97<!-- docnum:records.us.single-source --> / 0<!-- docnum:records.us.unverified -->) | no limit record (known gap); LULD, fees, sessions, T+1 | 2010 |
| DCE (Dalian Commodity Exchange) | not covered | — | — |
| Crypto | not covered | — | — |

A missing rule raises `KeyError`, never a guess. Details:
[docs/COVERAGE.md](https://github.com/David-Marina/marina-rules/blob/main/docs/COVERAGE.md).

**Coverage statement (2026.12.14).** China A-shares from 2006-07-01: **162<!-- docnum:coverage.targets.2026-12-14 --> targets, 97.49%<!-- docnum:coverage.coverage_pct.2026-12-14 --> of target-days**
(838,743<!-- docnum:coverage.covered_days.2026-12-14 --> / 860,335<!-- docnum:coverage.target_days.2026-12-14 --> target-days to 2026-12-14; 150<!-- docnum:coverage.targets_complete.2026-12-14 --> targets complete; `python scripts/coverage_report.py`). Every gap that
remains is listed as `unresolved` in [`coverage/cn_targets.yaml`](https://github.com/David-Marina/marina-rules/blob/main/coverage/cn_targets.yaml) and counts as **not covered**
([the list](https://github.com/David-Marina/marina-rules/blob/main/docs/COVERAGE.md#china-a-share-gaps-that-remain)).
Coverage targets exist for China A-shares only; for the other markets the table and each market's `known_gaps.yaml`
are the statement.

**Tracked through.** Each market's sources were checked for rule changes up to a date
([per market](https://github.com/David-Marina/marina-rules/blob/main/docs/COVERAGE.md#tracked-through)); CFFEX, and
BJSE stamp duty and transfer fee, are not tracked.

## Scope — what Marina will and will not contain

**In:** rules that change *whether an order fills, at what price, or at what cost* — price limits, trading hours and auction windows, tick size and lot size, price cages, T+N settlement, statutory fees, exchange margin requirements. Trading calendars are not included: use [`exchange_calendars`](https://github.com/gerrymanoim/exchange_calendars).

**Out, permanently:** constituent lists, ST/suspension lists, borrow lists, prices, adjustment factors, anything with an owner or a license. Those are *data*; Marina holds *rules*. Code-allocation conventions are used only to refuse conflicting scopes and never upgrade a stamp ([registries](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#knowledge-registries-schema-13); [market selection](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#market-selection-and-decision-contract-v2)).

## What the dates mean (and don't)

Each record carries `effective_from` (when the rule applied), `published_at` (when the official notice was issued —
`null` when only later restatements were located) and `recorded_at` (when it entered Marina). **`recorded_at` is not
"known at"**: Marina was assembled after the fact. To avoid look-ahead on rule changes, pass `as_of`: only rules
published on or before that date answer; a later one is `NOT_YET_PUBLISHED` (never the older rule instead), an
unknown publication date `UNKNOWN_PUBLICATION`.

**An open end is not a forecast.** After a market's tracked-through date an answer is the last checked rule
**carried forward, not a finding**, flagged `CARRY_FORWARD_BEYOND_TRACKED` / `CARRY_FORWARD_UNTRACKED`;
`require_tracked=True` refuses it ([details](https://github.com/David-Marina/marina-rules/blob/main/docs/skill/dates-and-tracking.md)).

<!-- tracking-meaning -->
After tracked_through, every answering record is a carry-forward, including a closed record. On an untracked market or scope, open-ended answers remain flagged on every date; closed answers are also flagged after the data/VERSION release day. require_tracked refuses those carry-forwards.
<!-- /tracking-meaning -->

## One answer shape for every language: the decision contract

```bash
python -m marina_rules.contract --schema          # JSON Schema of the answer
python -m marina_rules.contract --capabilities    # what can be asked, generated from the data (add `hk` or `us`)
```

`resolve()` returns one dict with `status ∈ {DETERMINED, MISSING_CONTEXT, OUT_OF_COVERAGE, MARKET_REQUIRED, CONFLICT,
UNVERIFIED, NOT_YET_PUBLISHED, UNKNOWN_PUBLICATION, BEYOND_TRACKING}`, a `result` only when determined, record and
evidence refs, `known_gap_ids`, `tracking`, `warnings`, `alternatives`, the ruleset version and hash, and a `reason`
in plain words. It is the boundary other languages, agents and logs should see.

## Upgrading: `diff_rules`

`python -m marina_rules.diff <from> <to>` compares two tags of this repository or two data directories, classifies
each change (**correction**: Marina was wrong about the past; **regime_change**: the rule itself changed; and others)
and ends with the `(market, scope, rule, interval)` list you must re-run. Marina does not estimate P&L impact; that is
what the interval is for. How to fetch the old data and read the report:
[versions and upgrading](https://github.com/David-Marina/marina-rules/blob/main/docs/skill/upgrading.md).

## Conformance vectors — check *your* implementation, in any language

[`conformance/vectors/`](https://github.com/David-Marina/marina-rules/tree/main/conformance/) holds 684<!-- docnum:vectors --> input→expected pairs whose expected values come from
the exchange texts and hand arithmetic quoted in each vector's `oracle`, not from running Marina. Marina itself is
tested against them in CI: `python conformance/run.py`.

## Rule fact pages

**<https://david-marina.github.io/marina-rules/>**: one page per market family, scope and rule, with every record,
its sources, verbatim quotes and content hashes, and question pages in English and Chinese, generated from the data
(`scripts/build_site.py`). Its `llms.txt` lists every page as Markdown.

## Errata

When data contradicts a rule, so far the data has been wrong every time. [`errata/`](https://github.com/David-Marina/marina-rules/tree/main/errata/) records each case with a sample and a one-command detector you can run on your own bars. Contributions welcome under the same bar: sample + detector + the fact that settles it.

## Verification levels

Every record carries one of three levels, in the data, in the open:

| level | meaning |
|---|---|
| `verified` | ≥1 official primary source (exchange / ministry / depository) states this value and date, **or** ≥2 independent authoritative sources agree. Every source carries a verbatim `quote` and a content hash of the fetched document (text for HTML, bytes for PDF) — mandatory, enforced at load time |
| `single-source` | one source, or an official source where date or value had to be inferred |
| `unverified` | secondary sources only, or sources disagree (the disagreement is recorded in `notes`) |

`strict=True` in the API refuses `unverified` records. Release tags include all levels.

## Contributing

Yes, please — this only works as a commons. One record per pull request, with the primary source linked. See [CONTRIBUTING.md](https://github.com/David-Marina/marina-rules/blob/main/CONTRIBUTING.md) and [GOVERNANCE.md](https://github.com/David-Marina/marina-rules/blob/main/GOVERNANCE.md). Found a wrong rule, a missing one, or a rule an exchange has just changed? [Open an issue](https://github.com/David-Marina/marina-rules/issues/new/choose) — the forms ask for the official source and nothing else to look up.

## Acknowledgements

The China A-share timeline was cross-checked against the rule histories compiled in the MIT-licensed PyPI package [`data-backtest-live-common`](https://pypi.org/project/data-backtest-live-common/) (2026-09), whose anonymous author did careful work on the fee and limit chronology, and against [`exchange_calendars`](https://github.com/gerrymanoim/exchange_calendars) for calendar conventions. If you are the dbl_common maintainer: please open an issue; this table should have your name on it.

## License

Data (`data/`, `docs/`; in the `marina-rules` package): [CC0 1.0](https://github.com/David-Marina/marina-rules/blob/main/LICENSE-DATA) — no rights reserved.
Code (`src/`, `scripts/`, `tests/`; the `marina-rules-core` package and the module `marina_rules`): [MIT](https://github.com/David-Marina/marina-rules/blob/main/LICENSE).

## About the name

This project is named after my wife, Marina. This repository was published on **13 November 2026**, our wedding anniversary.

A rules table is an unglamorous thing: a few hundred lines of dates, percentages, and citations. But every one of those lines is a mistake that someone, somewhere, no longer has to make. If this table spares even a few people a wrong number, a bad trade, or a wasted week, then it has done what I hoped it would do on the day it was named — bring a little more good into the world, in her name.

It is free for everyone, forever. No rights reserved.

— David Li, 13 November 2026

---

**关于名字**

项目以我爱人 Marina 的名字命名。这个仓库发布于 **2026 年 11 月 13 日**，我们的结婚纪念日。

一张规则表是件很不起眼的东西：几百行日期、百分比和出处。但其中每一行，都是某个人在某个地方不必再犯的一个错误。如果这张表能让哪怕几个人少写错一个数字、少做错一笔交易、少白费一周时间，它就做到了命名那天我希望它做到的事——以她的名字，给这个世界多带来一点好。

它对所有人免费，永远如此。不保留任何权利。
