# Publication dates (`as_of`) and dates after the tracked date (`tracking`)

A topic of the Marina usage notes for assistants ([SKILL.md](https://raw.githubusercontent.com/David-Marina/marina-rules/main/SKILL.md)).
Exact semantics: [docs/SCHEMA.md, "as_of"](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#as_of--as-officially-published-on-2026102607)
and ["Tracking registry"](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#tracking-registry-dataprefixtrackingyaml).

## The three dates of a record

Each record carries three dates: `effective_from` (when the rule applied), `published_at` (when the
official notice was issued — `null` when only later restatements were located), and `recorded_at`
(when the record entered Marina). **`recorded_at` is not "known at".** Marina was assembled after the
fact; it does not by itself let you prove that a backtest avoided look-ahead on rule changes. If that
matters, pass `as_of`.

## Avoiding look-ahead on rule changes: `as_of`

```python
mr.rule_at("price_limit_pct", "2026-07-06", "st_main", "XSHG+XSHE", as_of="2026-04-24")   # 0.1 (published 2026-04-24)
mr.rule_at("price_limit_pct", "2026-07-06", "st_main", "XSHG+XSHE", as_of="2026-04-23")   # NotYetPublished
mr.rule_at("price_limit_pct", "2024-06-14", "st_main", "XSHG+XSHE", as_of="2024-06-14")   # PublicationUnknown
mr.coverage("XSHE", "chinext", ["price_limit_pct"], "2020-01-01", "2021-01-01", as_of="2020-01-01")["not_yet_published"]
```

`as_of` = "only rules officially published on or before this date". `NotYetPublished` / `NOT_YET_PUBLISHED`: the rule in
force was not public yet — Marina does **not** hand you the older rule; decide yourself. `PublicationUnknown` /
`UNKNOWN_PUBLICATION`: the record's publication date was never located (`published_at: null`) — unknown, stop and report.
Without `as_of` nothing changes. CLI: `--as-of YYYY-MM-DD`.

## Dates after the tracked date: `tracking`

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

A refusal reported to the user: "`session_schedule` / `shfe_cu` on 2026-12-24 is `BEYOND_TRACKING`: SHFE sources were
checked only through 2026-12-18. Not answered."

A record answering a date on or before `tracked_through` is never flagged. After it every answer is, also from a record
with an end date (`effective_to` set): the end is announced, not yet checked. Tracking dates per market are in capabilities
(`tracking`) and `mr.tracking_registry()`. On an untracked market or scope, open-ended answers remain flagged
on every date; closed answers are also flagged after the release day in `data/VERSION`.

```python
mr.tracked_through("XSGE")                                                          # last checked date from the output
from datetime import date, timedelta
last_checked = mr.tracked_through("XSGE", "shfe_cu")
after_tracking = (date.fromisoformat(last_checked) + timedelta(days=1)).isoformat()
resolve("session_schedule", after_tracking, "shfe_cu", "XSGE")["warnings"]             # ['CARRY_FORWARD_BEYOND_TRACKED']
resolve("session_schedule", after_tracking, "shfe_cu", "XSGE", require_tracked=True)["status"]  # 'BEYOND_TRACKING'
mr.rule_at("session_schedule", after_tracking, "shfe_cu", "XSGE", require_tracked=True)  # raises BeyondTracking (a KeyError)
```

`mr.tracked_through(market, scope=None)` gives the last date for which the maintainer checked the official sources
of that market for changes (`None` = not wholly tracked). `mr.tracked_scopes(market)` returns the scope → date map for
scope-level tracking (empty if none), including BJSE’s tracked stock scopes even though `mr.tracked_through("BJSE")` is
None; the checker lists them under `tracking.tracked_scopes` (its `tracking.tracked_through` stays `None` for such a
market). `coverage()` reports `tracking` and the `beyond_tracking` ranges (`partial` only with `require_tracked=True`);
`marina-check` counts the rows dated beyond it (not findings; the stamp is unchanged). CLI: `--require-tracked`. The
registry is not part of the dataset digest: moving a tracking date forward with no rule change does not change the
citation. Tracking follows each answering record’s storage scope and selected exchange. A query spanning tracked and
untracked exchanges keeps both facts; it does not default to mainland tracking.

Per market: the tracked-through table in
[docs/COVERAGE.md](https://github.com/David-Marina/marina-rules/blob/main/docs/COVERAGE.md#tracked-through).
