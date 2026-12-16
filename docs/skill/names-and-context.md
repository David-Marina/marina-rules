# Naming scopes and rules, and the context you supply

A topic of the Marina usage notes for assistants ([SKILL.md](https://raw.githubusercontent.com/David-Marina/marina-rules/main/SKILL.md)).
Argument grammar in full (dates, numbers, sides, markets, CLI options, exit codes):
[docs/SCHEMA.md, "Query argument boundary"](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#query-argument-boundary-and-minimum-core-version).

## Ask for what exists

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

Report it like this: "`price_limit_pct` is not a rule of `cffex_if`; the scope's daily limit is
`price_limit_pct_of_prev_settlement` (0.10 of the previous settlement price on 2024-06-03). Answered under that name."
— or, if that is not the quantity asked for: "not covered; nothing substituted."

A-share board scopes (`main_board`, `chinext`, `star`, `st_main`, the listing-window and delisting scopes …) carry
the price limit only. Stamp duty, transfer fee, commission cap, sessions and holding period of an A-share stock are
recorded under scope `stock`; ask for them there (`mr.rules_for("stock")`, `marina-rules fees …`).

`python -m marina_rules.contract --capabilities` prints what can be asked at all (rules × scopes × markets, context
vocabulary, known gaps). It is large (about 190 KB): start with `marina-rules scopes` and
`marina-rules rules <scope> [market]` and open capabilities for the detail you then need.

## The in-process API raises

```python
up, dn = mr.limit_price(prev_close, scope, date, market)   # exchange rounding
stamp = mr.rule_at("stamp_duty_sell", date)                 # fraction of sell turnover
```

- `KeyError`: no rule in force → the window is not covered; do not fall back to another date or scope.
  `limit_price` raises it too when the band is recorded but the tick to round it at is not (funds and B shares
  before 2006-07-01); only an A-share stock before 2006-07-01 is rounded at 0.01 (known gap G-0005).
- `RuleConflict`: multiple records in force → dataset error; report the record ids, do not pick one.
- `limit_price(...) is None`: band is *unlimited* — this is an answer, distinct from "unknown".
- `MarketRequired`: the selected exchanges give different values or complete limit-price pairs (see the markets topic).
- A missing minimum-band record raises `KeyError` when the floor could change the rounded result. If floor on and floor off give the same endpoints, `limit_price` returns that result. The descriptor `min_tick_band` always needs a record.
- `strict=True` excludes `unverified` records. It still admits `single-source`; decide your own bar.

## Context that contradicts the scope

The contract never raises for data reasons; anything but `DETERMINED` is a stop, and `MISSING_CONTEXT` also catches
context that **contradicts** the scope (`st_status=True` with scope `main_board`; `board=star` with `main_board`;
`listing_day_index=1` with `main_board` after 2023-04-10; `listing_day_index=1` with `convertible`). A key passed as
`null` counts as missing. Each scope's constraints are data (`asserts` in `data/cn/scopes.yaml`, mirrored in
capabilities.json). Scopes that must not both be selected for one security/day are listed in `cov["excludes"]`.

Registry declarations live in `data/markets.yaml`, `data/cn/code_allocation.yaml`,
`data/cn/rules.yaml`, and each registry's `scopes.yaml`. Unknown registry prefixes
and context keys are errors; use the closest-name suggestions. Code allocations
are conventions used only to refuse conflicting scopes, including inferred scopes;
never cite a prefix convention as verified evidence.

## Context values

Choose the intended calendar date explicitly before querying. Compact vendor dates and arbitrary date-like
objects such as `numpy.datetime64` are refused; no string coercion supplies a query date.

CLI context boolean text is exactly lowercase `true` / `false`; Python and MCP context values must be actual `bool`.
Integer context values must be Python/MCP `numbers.Integral` excluding bool, or CLI ASCII `-?[0-9]+`,
with at most 4096 significant decimal digits (sign and leading zeros excluded). Values outside registered bounds
retain their scope semantics. Enum context values must exactly match registered strings, including case.
Python `None` / JSON `null` means an absent context key, before type checking; CLI empty text is not null.
`--context` takes one comma-separated list; keys cannot contain whitespace.
Unknown context keys are refused by Python, CLI and MCP; the error names the closest known keys.

## Main-board listing events and unreformed S shares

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

Scope intervals and gaps: [docs/SCHEMA.md](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#main-board-listing-events-and-unreformed-s-shares).
