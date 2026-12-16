# The fill checker: `marina-check`

What the checker reads, what it reports and what its stamp means. The cell grammar and the stamp's exact formula are
in [docs/SCHEMA.md](SCHEMA.md#direct-fill-log-reading-gate); how an engine's export is read is in
[docs/ADAPTERS.md](ADAPTERS.md). 中文：[CHECKER.zh-CN.md](CHECKER.zh-CN.md).

## Commands

```bash
python -m marina_rules.check fills.csv [--strict] [--no-tick] [--band-tolerance-pct X] [--assume-seasoned] [--assume-not-st] [--rows] [--top-codes N]
python -m marina_rules.check --list-scopes

# an engine's own trade export: adapt it and check it in one go (or write the adapted rows with `marina-rules adapt`)
marina-check trades.csv --format rqalpha --bars daily.csv --bars-format tushare \
             --listing stock_basic.csv --listing-format tushare --st st_status.csv --st-format generic
marina-rules adapt --list-formats
```

The checks are China A-share only. A fill is checked against the rules of its own trade date: a buy not above
limit-up, a sell not below limit-down, a price on the tick recorded for that day, a fee not below the statutory floor.

## Engine exports

`--format` reads the trades of RQAlpha (`trades.csv` of `--report`), vn.py (`TradeData` rows),
backtrader (the `Transactions` analyzer), 掘金 gm (execution reports) or — `generic`, the default — any table with
common column names, with `--map field=column`, `--side-values`, `--side-from-sign` and `--date-format` for the rest.
What an engine does not export is joined from a data vendor's tables: `--bars` (previous close, day high / low and,
for baostock, ST) in the layout of Tushare `daily`, baostock or RQData; `--listing` (listing dates); `--st` (one row
per security and day on which it was ST, e.g. Tushare `stock_st`). Each format is a declared reading of named columns
and states what that reading rests on (`--list-formats`); JoinQuant, the RiceQuant platform, PTrade and QMT have no
format because their exports could not be read from a primary source, Qlib because it writes no fill log and trades
at adjusted prices. No row is dropped and nothing is guessed: a cell that cannot be read is passed through as written, so
the checker refuses the row; two columns, or the fills and a joined table, that give one field different values are
refused the same way (`--map field=COLUMN` says which column a field is). The adapter's report (`adapter` in the
output) counts such cells and rows by reason and lists the columns it did not use. The previous close
is taken only from a column the vendor documents as the day's limit reference — never computed — and the bars must be
unadjusted. The example uses `st_status.csv` with explicit `code,date,st` rows (`true` or `false`). Tushare `stock_st` instead lists positive ST membership. A security absent from an ST table stays unknown; it is never assigned `st=false`. Without ST information a main-board, ChiNext or STAR row is `SCOPE_UNDETERMINED`; `--assume-not-st`
treats such rows as not ST (a relaxation: no stamp, `assumed_not_st` counts them, and an ST stock is then checked
against the wider ordinary band). An adapted run never stamps. After writing and rereading the output, a stamp
commits to that written file.

## Stamps

A non-empty, clean, unrelaxed direct log gets one of three stamps, by the weakest basis among its rows:
`rules-verified@…` (every needed fact, an explicit scope and a single MIC written in the row and agreeing with the
scope), `rules-checked-as-inferred@…` (a scope, listing-day index, board or exchange came from inference) or
`rules-checked-as-declared@…` (a fact rests only on naming a scope). The full statement of what each stamp promises,
and does not, is [What the stamp promises](SCHEMA.md#what-the-stamp-promises); the fingerprint is
[Fingerprint v4](SCHEMA.md#fingerprint-v4).

**What a stamp never rests on.** A `rules-verified@…` stamp never rests on a declared fact; a `rules-checked-as-declared@…` stamp does, and says so. A `decimals` cell is accepted only when it equals the tick recorded for that scope, date and market; any other value is your own price grid — the row is still checked on it, but the run is relaxed and unstamped (`decimals_override` counts such rows). Fees are checked only on rows that give both `fee` and `turnover`, and the price grid only where a tick is recorded for the row: `fee_check` and `tick_check` report how many rows were and were not checked, and a stamp says nothing about the fees or the grid of the rest. Where no tick is recorded, the limit prices of an A-share stock are rounded at 0.01 (dates before 2006-07-01, known gap G-0005); a fund or B-share row is `RULE_MISSING` instead, because Marina has no grid to round its limits at. A cell the checker reads that is present but unreadable is `ROW_INVALID`, never skipped — also when the log comes through `--format`, where two columns or two tables that give one field different values are refused the same way (`row_error`) instead of being settled; column names are read in any case and without surrounding white space, and columns that are not read are listed (`columns_not_read`; for a `--format` run, `adapter.columns_not_used`). Applicable scope assertions are reported per key as `code`, `list_date`, `supplied`, `declared`, or (in relaxed derivation) `assumed` in `row_status.facts` with `--rows`; `declared_facts` always counts rows and facts that rest only on the scope name. Supply context columns, `list_date`, or `--st` / `--listing` tables through `marina-rules adapt` to check agreement: `supplied` means stated by the log and consistent with the scope, not confirmed by Marina. A `listing_day_index` cell is taken over the `list_date` heuristics (a stock suspended inside its first trading days) but must be possible on the calendar (day 1 on the listing date, at most d + 1 trading days d calendar days later), else the row is `ROW_INVALID`; `list_date` alone supports "past the IPO window" only beyond 60 calendar days, which a suspension that long inside the first days would defeat. `--strict` selects rule verification levels and is unrelated to these fact bases. The fee floor is that of A-share stocks: the fee of a fund, convertible bond or B-share row is not checked. Not checked at all: whether `turnover` equals price × quantity.

**What the stamp does not mean:** it says nothing about look-ahead bias, survivorship, capacity, or statistical validity. It says only that the fills respected the rules in this dataset under the scopes checked; `rules-checked-as-declared@…` is not verification of the security’s classification. No stamp confirms a listing date, ST status or board history: Marina holds rules, not security histories, and `rules-verified@…` means only that the log's own context agrees with its scopes. Name it accordingly.

## Findings

`ROW_INVALID` (missing date, code or side; price / prev_close not a finite number greater than 0 — also for unlimited scopes; a `fee`, `turnover`, `decimals`, `list_date` or context cell that is present but cannot be read, e.g. `nan`; a date that is not `YYYY-MM-DD`; or two cells of the row that state different things — `st` and `st_status`, a `market` or `board` that is not the stock code's, a trade before its `list_date`), `SCOPE_CONTEXT_CONFLICT` (the row names a scope that the row itself contradicts — scope `main_board` with `st` true, or an IPO-window scope of the main board on a ChiNext code — as `resolve()` refuses such context), `ROWS_DISAGREE` (two rows of one code on one day with different previous closes, scopes or markets), `PRICE_OFF_TICK` (price not a multiple of the instrument family's `tick_size` that day, exact decimal comparison), `LIMIT_BUY_ABOVE_UP`, `LIMIT_SELL_BELOW_DOWN`, `PRICE_OUTSIDE_BAND`, `FEE_BELOW_STATUTORY`, `RULE_MISSING`, `MARKET_REQUIRED`, `MARKET_UNSUPPORTED` (the checks are China A-share only: a Hong Kong or US row — market `XHKG`, `XNYS`, `XNAS` or scope `hk_stock` / `hk_etf` / `us_stock` / `us_etf` — is reported, not checked), `SCOPE_UNDETERMINED`, `PRICE_OUTSIDE_DAY_RANGE`, `DAY_RANGE_INVALID`.

**`prev_close` must be on the same price basis as `price`** — both unadjusted, as traded. On an ex-rights / ex-dividend day it is the exchange's ex-rights reference price, never a back- or forward-adjusted close. A log that mixes bases is off by a constant factor per stock. The output's `hints` name such codes (a hint, not a finding): either ≥ 3 rows of one code beyond the band by ≥ 5 % of the limit, or ≥ 20 rows on one side whose median excess is ≥ 1.5 % — in both cases with price / prev_close ratios within a factor 1.5 of each other. Slippage of a few tenths of a percent never reaches either threshold; a single bad row never fires.

**Day range (optional `day_high`, `day_low`, same basis as `price`).** When both are given, the fill must lie within the day's range, else `PRICE_OUTSIDE_DAY_RANGE` (with `day_high`, `day_low`, `excess`, `excess_pct`). This is a data-consistency check, not an exchange rule: it catches a price-basis mismatch that never leaves a wide (20 %) band, and these rows feed the hints too. A finding says the fill price and the day's range disagree; it cannot say which of the two is wrong.

## Scope of a row

`--list-scopes` prints every A-share scope the checker accepts, from the registry. Instead of a `scope` you may leave the cell empty and give context columns named like the registry keys — `board`, `st` (or `st_status`), `listing_day_index`, and `issue_regime` / `delisting_day_index` where they matter; the scope is then chosen from the registry's own asserts (`marina_rules.equity.pick_scope`) and a row that fits no scope, or several, gets `SCOPE_UNDETERMINED` (never a guess). Without a `board` cell the board comes from `marina_rules.equity.board_for_code(code)` — a convenience based on the exchanges' code-allocation conventions for A-share stocks, read from the sourced `data/cn/code_allocation.yaml` registry, which is part of the dataset digest. This convention is not a verified per-security fact. Inferred stock scopes with a known non-stock code allocation are refused as `SCOPE_CONTEXT_CONFLICT`; allocation conventions never upgrade a verification stamp.

No listing-day index? Give `list_date` instead: Marina has no trading calendar, so it does not count trading days; a trade more than 60 calendar days after `list_date` is treated as past every listing window (the registry's windows end within 5 trading days, and 60 days exceeds that even across a three-week market closure), a trade on `list_date` itself is listing day 1, and any other trade inside those 60 days has no index — a scope that depends on it stays `SCOPE_UNDETERMINED` unless `listing_day_index` is given. A stock suspended for weeks within its first five trading days needs `listing_day_index`. Or pass `--assume-seasoned`: rows with neither are treated as past the listing window — a relaxation, so no stamp; `assumed_seasoned` counts the rows whose scope depended on it and `row_status` marks them.

## Model-price logs

Backtest fills are quote ± slippage, not exchange prices. `--no-tick` skips `PRICE_OFF_TICK`; `--band-tolerance-pct X` lets a fill outside the band (or the day range) by at most X % of the violated bound pass, counted in `within_tolerance`. Any relaxation (`--no-tick`, a tolerance, `--assume-seasoned`, `--assume-not-st`, or a `decimals` cell that is not the recorded tick) makes the run *relaxed*: `options` records what was used and **no stamp is issued** (`stamp_withheld` says why) — a stamp only ever certifies a run with nothing relaxed. (`--strict` is a different thing: it makes the checks use only records that are not `unverified`; runs with and without it can both be stamped, with different stamps.) The tolerance also absorbs small price-basis errors (rows of an affected stock that exceed a limit by less than the tolerance), so read a relaxed run together with `hints` and `summary.by_code`.

## Direct input

CSV is comma-delimited UTF-8 (BOM allowed). Parsed cells trim only ASCII space/tab;
non-ASCII digits, malformed dates/times, numeric signs/exponents/separators, and boolean `1` / `yes` are refused.
Use `true` / `false`, `buy` / `sell`, six ASCII code digits (MIC exchange affixes allowed; aliases require an adapter), and plain
non-negative decimal text within the [cell grammar and ranges](SCHEMA.md#direct-fill-log-reading-gate).
`list_date` accepts only a complete `YYYY-MM-DD` or `YYYYMMDD`. Aware Python datetimes convert to UTC+8.
Any unread cell produces `ROW_INVALID` with `unread` details and contributes to `unread_cells`; **no stamp is issued**.
Extra/short CSV rows and interpreted cells over 4096 characters are row failures; malformed CSV, duplicate headers,
NUL bytes anywhere in a CSV file and invalid UTF-8 are file errors. Empty input returns `NO_FILLS`, `clean: false`, no stamp, and exit 1, equally in
Python, CLI and MCP. Do not repair an unread cell by guessing. Direct checks refuse adapter aliases (including `is_st`,
`ipo_date`, `trade_date`, `ts_code`): use the canonical column or `adapt` / `--format`.

Python row mappings have no row-width concept: `None` is an empty cell, consistent with JSON null and missing pandas cells.
Read a CSV file with its structural checks intact:

```python
from marina_rules.check import check_rows
from marina_rules.read import read_csv_table

path = "examples/fills_ok.csv"
report = check_rows(read_csv_table(path))
assert report["clean"]
```

`list(csv.DictReader(f))` has already lost the row widths. Adapters leave code-inferred board/market cells empty and
preserve complete trade times in UTC+8.

## Exit codes and the output

**Exit codes:** 0 = no findings under the options used (`clean`; in a relaxed run this is not a verification), 1 = findings, 2 = usage error (bad option, unreadable file). Scripts should read `relaxed`, `within_tolerance`, `assumed_seasoned`, `assumed_not_st` and `decimals_override` from the JSON, not just the exit code.

**Reading the output.** `counts` counts findings: an out-of-band buy above limit-up is both `LIMIT_BUY_ABOVE_UP` and `PRICE_OUTSIDE_BAND` (the `LIMIT_*` rows are a subset). `rows_with_findings` counts rows; `summary` breaks rows, rows with findings and findings down by scope, year and side, lists the top 20 codes (`--top-codes N`) by rows with findings with their median excess (`by_code`), and buckets tolerated excesses (`within_tolerance_excess`: ≤0.1 %, ≤0.25 %, ≤0.5 %, ≤1 %, >1 %). Band findings carry `limit_up`, `limit_down`, `violated_limit`, `excess` and `excess_pct` as numbers. `--rows` adds `row_status`, one entry per input row in order (`row`, `scope`, `status`: ok / within_tolerance / findings + `checks`), to join back to the log, and lists every row index in `hints` (otherwise the first 20 plus the total).

```json
{"options": {"strict": false, "tick": false, "band_tolerance_pct": 0.5, "per_row": true, "assume_seasoned": false, "top_codes": 20, "assume_not_st": false},
 "relaxed": true, "clean": false, "rules_verified": false, "stamp": null,
 "rows_with_findings": 1, "within_tolerance": 1, "assumed_seasoned": 0, "assumed_not_st": 0,
 "row_status": [{"row": 1, "scope": "chinext", "status": "within_tolerance",
                 "within_tolerance": [{"check": "PRICE_OUTSIDE_BAND", "limit_up": 12.0, "limit_down": 8.0,
                                       "violated_limit": "limit_up", "excess": 0.04, "excess_pct": 0.333333}]},
                {"row": 2, "scope": "main_board", "status": "findings", "checks": ["LIMIT_BUY_ABOVE_UP", "PRICE_OUTSIDE_BAND"]}]}
```

The checker counts the rows dated after the last tracked date of their market (`tracking`); these are not findings
and do not change the stamp.

## Audit the rules against your own data

```bash
python scripts/audit_bars.py /path/to/daily_bars --complete-from-listing
```

A price-limit rule is falsifiable: after it takes effect, no close may move beyond the band. This script counts violations per rule. A violation means the rule is wrong or your data is — either way you want to know. Marina was first audited this way against 9.1 million A-share bars; see [`docs/audit-2026-10-24.md`](audit-2026-10-24.md). The primary-source audit that followed, and the four corrections it produced, is in [`docs/sources-audit-2026-10-24.md`](sources-audit-2026-10-24.md).
