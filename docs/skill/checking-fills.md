# Checking a finished fill log

A topic of the Marina usage notes for assistants ([SKILL.md](https://raw.githubusercontent.com/David-Marina/marina-rules/main/SKILL.md)).
The full checker reference (findings, output fields, exit codes) is
[docs/CHECKER.md](https://github.com/David-Marina/marina-rules/blob/main/docs/CHECKER.md); the cell grammar and the
stamp formula are in [docs/SCHEMA.md](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#direct-fill-log-reading-gate);
how engine exports and joined tables are read is in [docs/ADAPTERS.md](https://github.com/David-Marina/marina-rules/blob/main/docs/ADAPTERS.md).

```bash
python -m marina_rules.check fills.csv --strict      # [--no-tick] [--band-tolerance-pct X] [--rows] | --list-scopes
```

China A-share fills only: a Hong Kong or US row is reported as `MARKET_UNSUPPORTED` and not checked.

## Direct input

The direct Python, CSV and MCP checker uses the strict cell grammar.
Use complete valid dates, plain non-negative decimal text within the documented ranges, six ASCII code digits
(with MIC exchange affixes; aliases require an adapter), `buy`/`sell`, and `true`/`false`; only ASCII space/tab padding is stripped.
Do not repair an unread cell by guessing. `ROW_INVALID.unread` identifies each refused cell, and `unread_cells`
counts affected rows by reason. Any unread cell withholds every stamp. Zero fills returns `NO_FILLS`,
`clean: false`, and no stamp (CLI exit 1); malformed CSV/encoding/duplicate headers are file errors (exit 2).
Adapters keep their existing lenient input conventions; direct checking does not inherit them.
`row_error` is a known column: nonempty text refuses the row, including after `adapt -o` and rereading.

## What the stamps say

A non-empty direct log with no findings, unread cells or relaxing options gets the weakest basis among its checked rows (`rows_by_basis`). `verified` / `rules-verified@<data version>+core<core version>:<hash32>` means every fact needed by the checked rules was written in a row cell, with an explicit scope and single MIC, and agreed with that scope. `as_inferred` / `rules-checked-as-inferred@…` means a scope, listing-day index (including the 60-day `list_date` margin), board or exchange came from inference or code-allocation conventions. `as_declared` / `rules-checked-as-declared@…` means at least one fact rests only on naming a scope; it takes precedence over inference. Only `verified` sets `rules_verified: true`.

All three stamps concern the rows **as written**. They do not confirm that a listing date, ST status, board or code is true of the real security. They say nothing about look-ahead bias, survivorship, capacity or statistical validity, or checks that `fee_check` / `tick_check` mark as not performed. Read `declared_facts` and `--rows` fact bases (`supplied`, `code`, `list_date`, `declared`, `assumed`) to see which facts Marina did not read directly from the log. An unwritten scope or absent/joint market also requires inference. `supplied` means consistent with the row's scope, never independently confirmed.

The fingerprint (v4) commits to the complete canonical table, including every context cell and every unknown column,
row order, checking options, core version, data version and full dataset digest. The complete SHA-256 is
`stamp_sha256`; the string contains its first 32 hexadecimal characters. Reproduce it with the same input, options,
core and data. Display options `per_row` and `top_codes` do not affect the stamp; all options remain in the report.

Adapters convert and never stamp: `--format` and Python `adapt_rows` / `adapt_files` return adapted provenance and `stamp: null`. Write with `marina-rules adapt <source.csv> -o FILE`, then check FILE to obtain a stamp about that written file. It does not vouch for the original export. The adapter report's `source_sha256` traces each input file, `columns_not_used` lists unused columns, and `conversions` counts transformations. Fees and turnover retain their signs and precision; `fee=-5` is refused, not repaired. Unknown columns need no `x_` prefix; `columns_not_interpreted` lists them and their raw text is fingerprinted. Near-miss known names (such as `fees` or `prev-close`) are refused; existing known-header case/padding aliases remain accepted.

## What refuses a row or withholds the stamp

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

## Procedure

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
