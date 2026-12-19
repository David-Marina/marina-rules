# Data schema (dataset schema: 1.3; record formats: 1 / 1.1 / 1.2)

Each file under `data/<market>/` is a YAML document:

```yaml
schema: 1                    # required; bump only for breaking changes
market: XSHG+XSHE            # default market for records in this file (ISO 10383 MIC, '+' joins several)
asset_class: equity          # informational
records:
  - id: cn.limit.chinext.2020-08-24          # stable, unique across the whole dataset
    market: XSHE                              # optional; overrides the file default
    scope: chinext                            # which securities (vocabulary per market, see below)
    rule: price_limit_pct                     # rule name (vocabulary below)
    value: 0.20                               # number | "unlimited" | {up: x, down: y} | token
    effective_from: 2020-08-24                # inclusive
    effective_to: 2021-01-01                  # optional, exclusive
    verification: verified                    # verified | single-source | unverified
    sources:                                  # required unless unverified
      - {url: ..., publisher: ..., title: ..., date: YYYY-MM-DD, kind: official|secondary, quote: "...",
         content_sha256: <64 hex>, hash_kind: text|bytes}   # required unless the record is unverified
    notes: ""                                 # free text; record disagreements here
```

## Semantics

- Intervals are half-open `[effective_from, effective_to)`. A record with no `effective_to` is in force indefinitely.
- Lookup key is `(market, scope, rule)`. Within one key, intervals must not overlap; the record with the latest `effective_from ≤ date` wins.
- A lookup that finds no record **raises**. Consumers must not substitute defaults; the absence of a rule is information.
- `market` with `+` means the record applies identically to each listed MIC.

## Dataset version and format (`data/VERSION`, `data/SCHEMA`)

Two one-line text files describe the dataset as a whole. Neither is YAML, so neither enters `dataset_digest()`.

- `data/VERSION` — the dataset version, `YYYY.MM.DD` (`YYYY.MM.DD.N` for a further release on the same day). It is
  the version of the `marina-rules` package (`marina_rules.VERSION`) and the version a citation names
  (`rules: marina-rules@<VERSION> sha256:… code: marina-rules-core@…`).
- `data/SCHEMA` — the data format: the highest `schema:` of any data file (today `1.3`). The code (`marina-rules-core`)
  requires datasets with schema 1.3 or later (currently supported: 1.3); older schemas fail at import with
  `IncompatibleData` and `pip install -U marina-rules`. It declares accepted manifest schemas
  (`marina_rules.DATA_SCHEMAS`) separately from retained record-file formats 1 / 1.1 / 1.2, and the oldest dataset version it reads
  (`marina_rules.MIN_DATA_VERSION`); at import it refuses a dataset whose `SCHEMA` it does not read (upgrade the code)
  or whose `VERSION` is older than that minimum (upgrade the data), and the YAML loader refuses any single file with an
  unknown `schema:` the same way. A new schema value therefore ships together with a code release that reads it.

## Query argument boundary and minimum core version

`data/MIN_CODE_VERSION` is ASCII `X.Y.Z` integers without leading zeros and with exactly one final newline (LF, not CRLF). It is shipped in the data wheel,
and both the regular core dependency and the `mcp` extra dependency have this exact lower bound. Runtime guards
in `marina_rules` (data-owned, also works with older cores) and `marina_rules_core` refuse lower or malformed core
versions with `IncompatibleData` (`ImportError`). A missing file explicitly means legacy data declared no minimum.
It is metadata outside the YAML rule digest. An already-published old core has no guard when imported directly;
import `marina_rules` to use the data-owned guard. Python imports raise on incompatibility. Console scripts and `python -m …` exit 1 with Python's normal traceback ending in `IncompatibleData` and the upgrade instruction.

Public Python arguments, CLI values and MCP tools use `read.py`. Refused arguments raise `ValueError` naming the
argument, reason code and raw value (bounded to 64 characters); MCP retains its existing tool-error envelope.
Readers admit declared builtin types before conversion. Unsupported types produce `bad_type` and a qualified type
name without invoking caller display/comparison methods. Text includes `str` subclasses (including `numpy.str_`), extracted with `str.__str__`;
builtin numeric and date subclasses use base operations. Numeric values registered with `numbers.Integral`
use `operator.index`, and those registered with `numbers.Real` use `float`; this is how numpy scalars declare
their numeric protocol. A failed protocol conversion is `bad_number`. Boolean arguments require exact Python
`bool`, so `numpy.bool_` is refused. Arbitrary date-like objects, including `numpy.datetime64`, remain `bad_type`. Datetime timezone objects must be stdlib `timezone` or `zoneinfo.ZoneInfo`; arbitrary tzinfo
callbacks are refused. Internal reader AssertionError/RuntimeError exceptions propagate.

| Argument | Grammar |
|---|---|
| `date`, `trade_date`, `as_of`, `start`, `end` | Same as `read_trade_date`: calendar `YYYY-MM-DD`, optionally `T` or one space plus valid `HH:MM[:SS[.f{1,6}]]`, optionally exactly `+08:00` / `+0800` / `+08`; trim outer ASCII spaces/tabs. Python date/datetime subclasses use base fields; naive datetime takes its date, aware query datetime requires an offset of exactly +08:00 and uses its own date. No junk tail, invalid time, foreign text offset (including Z), compact form or implicit string coercion. Optional `as_of=None` means no publication cutoff. |
| `side` | ASCII case-insensitive `buy` / `sell`, canonical lower case; never `short`. |
| `price`, `prev_close` | Finite `(0, 10000000]`. |
| `turnover`, `amount` | Finite `[0, 1000000000000000]`, including zero. |
| `par_value` | Finite `(0, 10000000000000]`. |
| `round_half_up(x, decimals)` | Finite x with absolute value at most 1e15, negative allowed; integer decimals -12..12, excluding bool and 2.0. Historical arithmetic is unchanged. |
| Numeric text | Plain unsigned decimal: at most 16 integer digits for amount/turnover/x, 12 for other quantities, and 8 fractional digits; no exponent, separators, signs or leading zeros. Python int/float/Decimal use the quantity's range; bool is refused. |
| `decimals` | Integer 0..8; `None` only where the API explicitly defaults it. |
| `band_tolerance_pct` | Finite 0..10000000000000; text follows Numeric text above (trim outer ASCII spaces/tabs). Numeric int/float/Decimal objects are accepted by value, so float `-0.0` is zero; bool is refused. Zero is the unchanged default. |
| `top_codes` | Integer 0..99999; text matches `0` or `[1-9][0-9]{0,4}` after discarding outer ASCII spaces/tabs, as for cells and all text numeric options. Numeric int/float/Decimal objects are accepted by value only when integral; bool is refused. |
| Boolean options | Actual Python bool; CLI switches take no value. CLI context boolean text is exactly lowercase `true` / `false`; Python / MCP context values must be `bool`. Other values are parameter errors. |
| `market` | `read_market_text`: ASCII letter tokens joined by `+`, no empty or repeated token, canonical uppercase; selection semantics are defined by Market selection and decision contract v2 below. Only None/null or omission is unspecified for optional/nullable parameters. Empty or whitespace-only strings are always refused; required markets also refuse None/null. Python coverage accepts None and checks every exchange declared by its scope; MCP coverage requires a market. |
| `market_prefix` | `scopes` and `capabilities` share a reader: ASCII case-insensitive, canonical lower case, must name a dataset registry (currently cn/hk/us). Unknown prefixes are refused. Other market_prefix APIs retain their existing lookup behavior. |
| `scope`, `rule`, context | Existing lookup/refusal behavior retained; context mapping keys must be strings with no whitespace at Python, CLI and MCP entries. Unknown well-formed keys keep existing behavior. |

Valued CLI options accept `--name value` and `--name=value`; unknown options, extra positional arguments,
missing values, repeated non-repeatable options, malformed context assignments and values on boolean flags are input errors: exit 2, stderr only.
Query / fees return 0 for structured decisions, including not-determined decisions (inspect `status`);
rules / scopes / capabilities / schema / skill / version / adapt / diff return 0 on success.
Check returns 0 clean, 1 findings, 2 input error. MCP returns 0 on normal shutdown, 2 for usage/missing SDK.
JSON output uses finite numbers only. Query dates and fill `date` cells share the timestamp grammar; `list_date` additionally admits compact dates.
Non-repeatable options cannot be supplied twice (including mixed space/equals spellings). Adapter `--ignore COLUMN` is repeatable, and `--map` is repeatable for different fields. Repeating a field within or across mappings, or repeating buy/sell within `--side-values`, is a usage error (exit 2).
`--context` takes one comma-separated list; keys cannot contain whitespace. Day indexes use ASCII `-?[0-9]+` with at most 4096 significant digits; valid integers retain the scope's existing range semantics.
Unknown context keys are refused by Python, CLI and MCP; the error names the closest known keys.

## Source policy: archived copies of official pages

An official page that no longer exists on the live site may be cited through a **web.archive.org capture of that exact official URL** (the `…/web/<timestamp>id_/<original-url>` form, which serves the original bytes). Conditions:

- The capture's original URL must be on the issuer's own domain (e.g. sse.com.cn, szse.cn); captures of reprints do not count as official.
- `content_sha256` is computed on the archived copy, and `publisher` says it is an archive copy (e.g. 「上交所（收费页面，web.archive.org 存档）」).
- A record whose value or date rests on an archived copy is at most **`single-source`**, never `verified`: the archive is a third party holding the copy, and the page's own date stamp is not a filing's effective date.
- Prefer the live official text whenever it exists; an archived copy never overrides it.

## Rule vocabulary (v1)

| rule | value | meaning |
|---|---|---|
| `price_limit_pct` | fraction, `unlimited`, or `{up, down}` | daily band vs previous close |
| `limit_price_rounding` | `half_up_2dp` \| `toward_prev_close` | how the band is put on the tick grid: half up (SSE, SZSE: their rules say so), or toward the previous close — limit-up rounded down, limit-down rounded up (BSE: its rules give the formula and make any order beyond the band invalid, and say nothing about rounding; `single-source`). `limit_price()` refuses a scope with no such record in force. |
| `stamp_duty_sell` | fraction | tax on sell turnover |
| `transfer_fee_each_side` | fraction | depository fee per side |
| `handling_fee_each_side` | fraction | exchange handling fee per side of auction turnover; SSE / SZSE stocks, convertibles, funds, REITs, B shares and BSE shares; `0` = waived; details and exclusions below |
| `regulatory_fee_each_side` | fraction | securities trading regulatory fee collected for the CSRC per side of auction turnover; SSE / SZSE stocks, convertibles, funds, REITs and B shares; `0` = exempt; not recorded for the BSE; details below |
| `commission_cap` | fraction | statutory maximum brokerage rate |
| `commission_min_per_order_cny` | number | statutory minimum per order |

New rules are added by PR with a one-line definition appended to this table.

## Scope vocabulary · China A-share

See `data/cn/scopes.yaml` — the registry is authoritative and declares, per scope, what context the caller must supply (`requires`) and which scopes are mutually exclusive (`excludes`). Current (A-share): `stock` `bse_stock` `main_board` `chinext` `star` `bse` `st_main` `st_chinext` `st_star` `ipo_day1_main` `ipo_day1_bse` `ipo_first5_main` `ipo_first5_chinext` `ipo_first5_star` `b_share` `st_b_share` `etf` `etf_20pct` `convertible` `convertible_day1` `delisting` `delisting_day1` `delisting_chinext` `delisting_chinext_pre0824` `delisting_chinext_post0824` `delisting_star` `delisting_day1_star` `reits` `reits_day1` `st_bse` `delisting_bse` `delisting_day1_bse` `etf_bond` `etf_money` `etf_gold` `etf_commodity` `etf_crossborder` `star_growth_new` `star_growth_legacy` `resumed_listing_day1_main` `relisted_day1_main` `s_unreformed_main`. CFFEX index futures: `cffex_if` `cffex_ih` `cffex_ic` `cffex_im` `cffex_index_futures`. CFFEX treasury bond futures: `cffex_tf` `cffex_t` `cffex_ts` `cffex_tl`. SHFE futures: `shfe_cu` `shfe_al` `shfe_zn` `shfe_pb` `shfe_ni` `shfe_sn` `shfe_ao` `shfe_au` `shfe_ag` `shfe_rb` `shfe_wr` `shfe_hc` `shfe_ss` `shfe_fu` `shfe_bu` `shfe_ru` `shfe_sp` `shfe_br` `shfe_ad` `shfe_op`. INE futures: `ine_sc` `ine_lu` `ine_nr` `ine_bc` `ine_ec`. CZCE futures: `czce_ap` `czce_cf` `czce_cj` `czce_cy` `czce_pk` `czce_sr` `czce_oi` `czce_rm` `czce_ta` `czce_ma` `czce_sa` `czce_fg` `czce_ur` `czce_pf` `czce_px` `czce_sh` `czce_sf` `czce_sm` `czce_pr` `czce_pl` `czce_so` `czce_wh` `czce_rs` `czce_pm` `czce_ri` `czce_jr` `czce_lr` `czce_zc`. GFEX futures: `gfex_si` `gfex_lc` `gfex_ps` `gfex_pt` `gfex_pd`. Hong Kong (separate registry `data/hk/scopes.yaml`, market XHKG): `hk_stock` `hk_etf`. US equities (separate registry `data/us/scopes.yaml`, markets XNYS, XNAS): `us_stock` `us_etf`.

## Main-board listing events and unreformed S shares

| Context key | Type / vocabulary | Meaning |
|---|---|---|
| `listing_event` | `resumed_listing` \| `relisting` | A decision to resume listing after suspension of listing (暂停上市后恢复上市), or a relisting after delisting (退市后重新上市). Ordinary 复牌 after a trading halt is neither event. |
| `event_day_index` | integer ≥ 1 | Trading-day index since **that event**; 1 is the event day itself. Independent of `listing_day_index` since the original listing. |
| `share_reform_completed` | boolean | Whether share-structure reform has been completed. `false` identifies an unreformed S share; ST status is a separate fact. |

`resumed_listing_day1_main` and `relisted_day1_main` require `board: main_board`, the corresponding
`listing_event`, and `event_day_index: 1`. `s_unreformed_main` requires `board: main_board` and
`share_reform_completed: false`, for ordinary trading days. The three scopes exclude each other, ordinary/ST/IPO
main-board scopes and delisting-arrangement scopes. ChiNext, STAR, ordinary trading resumptions, share-reform
resumption days and share-exchange mergers are outside these records. A security's name or code is not evidence
of which event happened on a date.

The event bands are `unlimited`: resumed listing on both exchanges in `[2006-07-01, 2023-04-10)`, SSE relisting
from 2013-01-01, and SZSE relisting from 2026-07-06. The last is the first **obtained Trading Rules text** listing
relisting, not the start of the institution. Intermediate versions not read are named in record notes. SSE's 2023
list omits resumed listing; its catch-all case is not a blanket exemption. SZSE's 2023 text was not obtained:
2023-04-10 ends the last text read's applicability, and does not establish that the 2023 text deleted the case.
G-0518..G-0521 declare the intervals no text supports. The lists do not single out stocks under
risk warning (ST, *ST), and no text read says which prevails on such a day: the records are the lists as written, not
a finding about ST stocks. Whether a resumption of listing could still occur in the last years of the interval (the
suspension of listing was being abolished from 2020) is not recorded.

**Listed by the exchanges, not recorded and not declared as gaps** (there is no scope for them, so a `main_board` row
on such a day is checked against the ordinary band and a real fill can be flagged): the first day of shares from a
follow-on offering (增发上市: in the SSE list 2006-07-01 to 2023-04-10, in the SZSE list 2006-07-01 to 2011-02-28), and
days admitted under the lists' catch-all. Also outside: the resumption day after a share reform, and share-exchange
mergers.

SZSE's S-share band is 5% in `[2007-01-08, 2022-03-25)`, from 深证会〔2007〕1号. The end is the thirteenth repeal
catalogue's publication, the latest date by which the notice no longer applied, not a proven first date of loss of
applicability. G-0525 explicitly covers later queries; the ordinary band is not substituted. SSE has only a press
report and no retrieved rule text (G-0522); pre-2007-01-08 S-share rules are missing on both exchanges (G-0523,
G-0524). All 5<!-- docnum:records.events --> records are conservatively `single-source`; later versions/repeal notices from the same exchange
are not independent corroboration, and missing texts or the applicability boundary remain qualified.

`resolve()` checks required context and contradictions as usual (`MISSING_CONTEXT` with `context_conflicts` on
contradiction), and for price-limit rules it also refuses a scope that does not assert an event or reform fact the
context itself states (event day 1, or `share_reform_completed: false`), a value of the wrong type (`"false"`, `"1"`:
on the API a value is typed; numeric scalars registered with numbers.Integral/Real are accepted, and boolean arguments require exact Python bool) and one of `listing_event` / `event_day_index` without the
other. Fees, ticks and sessions do not depend on these facts and are answered as before. `rule_at()` and `limit_price()` retain their caller-selected-scope API. The checker and adapter read
the three new context columns. A named scope without its cells is checked **as declared**; agreeing cells are
`supplied` facts. If a row's own cells say event day 1 or `share_reform_completed: false`, a named scope that does
not assert that fact is `SCOPE_CONTEXT_CONFLICT` (this includes `st_main` with `share_reform_completed: false`: an
unreformed share under ST is refused, not guessed); an empty scope is `SCOPE_UNDETERMINED` with the supported scope
name to use; one of `listing_event` / `event_day_index` without the other is `ROW_INVALID`. Rows without those cells retain ordinary derivation. Marina cannot tell from a code that a stock is
an S share or that a day is a relisting day: a `main_board` row is checked against the ordinary band, and nothing
flags the special status unless the row carries the cell. Neither kind of stamp independently verifies a security
history.

## Id convention

`<market-prefix>.<family>.<scope>[.<qualifier>].<effective_from>` — e.g. `cn.limit.ipo_first5_main.main.2023-02-17`. Ids never change once released; a correction creates a new record and closes the old one with `effective_to`, or fixes the value in place only when the id's `effective_from` was itself the error (recorded in the changelog).

## Schema 1.1 (2026-10-25)

Additions, all backward compatible (loader accepts `schema: 1` and `1.1`):

| field | on | meaning |
|---|---|---|
| `published_at` | record | date the official notice was issued; `null` when only later restatements were found. Never later than `effective_from`. |
| `recorded_at` | record | date the record entered Marina. Not a proxy for "known at". |
| `data/<market>/scopes.yaml` | registry | per scope: `requires` (context the caller must hold to select it: `board`, `st_status`, `listing_day_index`, `issue_regime`), `excludes` (scopes that must not be co-selected), `asserts` (what the scope asserts about the supplied context — checked by `resolve()`; grammar in the file header) and `rule_asserts` (extra per-rule requirements). |

Semantics tightened in the same release:

- **Non-overlap is enforced at load.** Multiple records of one `(market, scope, rule)` in force on the same day make the dataset refuse to load. A superseded record must be closed with `effective_to`.
- **Market matching is subset-based.** A query for `XSHG+XSHE` is satisfied only by records covering both; an `XSHE`-only record never answers a both-boards question.
- **`record_at` raises `RuleConflict`** instead of silently preferring the newest record when more than one is in force.
- **Listing-window scopes are per board**: `ipo_day1_main`, `ipo_day1_bse`, `ipo_first5_main`, `ipo_first5_chinext`, `ipo_first5_star` (were `ipo_day1` / `ipo_first5`). Record ids changed accordingly; see the 2026.10.25 release notes.
- `coverage(market, scope, rules, start, end)` added; see README and SKILL.md.

## Schema 1.2 — contract selectors (2026.11.05)

Futures exchanges often price contracts of one product apart: named contracts (指定合约), month categories, tiers that
roll as expiry approaches. A record — or a known gap — may carry a **`contracts` selector**; it then covers only those
contracts of its scope's product. Without the field a record covers every contract, exactly as before.

```yaml
schema: 1.2            # required in any file that uses `contracts`; older readers refuse the file instead of misreading it
records:
- id: cn.futures.trans_fee_per_lot.shfe_au.near3_jun_dec.2025-05-16
  scope: shfe_au
  rule: trans_fee_per_lot
  contracts:
    any:                                  # covers a contract if ANY clause matches; `none: [...]` = if NO clause matches
    - months_to_delivery: {max: 2}        # keys inside one clause must all hold (AND)
    - delivery_month: {in: [6, 12]}
  value: 20
  unit: CNY
```

| clause key | operators | computed from |
|---|---|---|
| `code` | `in`, `not_in` | the contract code. In data always lower-case product + `YYMM` (`au2506`; a CZCE `SR605` is written `sr2605`). |
| `delivery_month` | `in`, `not_in` (1–12) | the code's delivery month |
| `months_to_delivery` | `min`, `max` (inclusive), `in` | (delivery year × 12 + delivery month) − (trade year × 12 + trade month): 0 in the delivery month |

Every feature is arithmetic on the code and the trade date, so Marina needs no contract calendar and the caller supplies
only the code. The scope must name one product (`<exchange>_<product>`, e.g. `shfe_au`) and every code in a selector
must be of that product.

- **Non-overlap still holds, per contract.** Multiple records of one `(market, scope, rule)` may share days only if both
  carry selectors and no contract is covered by both; loading checks this exactly (selector features change only at
  month boundaries, so one probe per month over every code with `months_to_delivery` 0–60, plus every named code). A
  record without a selector covers every contract and so cannot share a day with any other record of its key. A gap
  with a selector covers only those contracts (typically "every contract except the named ones" while a notice priced
  the named ones).
- **Lookup.** `record_at` / `rule_at` take `contract=` (keyword-only), `coverage` takes `contract=`, and `resolve` reads
  `context["contract"]`. The code may be given in either form and any case (`AU2606`, `SR605`); a three-digit CZCE code
  is read as the first year ending in that digit whose delivery month is not before the trade month. Its product must
  be the scope's (`ValueError` otherwise).
  - In force records carry selectors, no contract given → `ContractRequired` (a `KeyError`); `resolve` answers
    `MISSING_CONTEXT` with `missing_context: ["contract"]`. Marina never picks a tier.
  - Contract given → the one record covering it; none → `KeyError` / `OUT_OF_COVERAGE`, with any gap whose selector
    covers that contract in `known_gap_ids`.
  - A contract given where nothing differs by contract is ignored, so a caller may always pass it for futures.
  - `coverage` without a contract lists the contract-dependent ranges under `contract_required` and adds `contract` to
    `required_context` (status `partial`); with a contract it checks that contract, month by month. Neither key
    appears when no selector is involved.
  - A `DETERMINED` answer from a selector record carries `result.contracts` and lists `contract` in `required_context`.
- **Ids** add the tier as the qualifier: `cn.futures.<rule>.<scope>.<tier>.<effective_from>` (`near3_jun_dec`,
  `other_months`, `au2506`).
- **Release files**: the JSON dump carries `contracts` on every record (null when absent); the SQLite tables `records`
  and `known_gaps` have a `contracts_json` column; capabilities list `contract_keyed_scopes` per rule.

## Rule names (2026.10.25b)

| rule | value | basis |
|---|---|---|
| `price_limit_pct` | fraction, `{up, down}`, or `unlimited` | previous close |
| `price_limit_pct_of_issue_price` | `{up, down}` or `unlimited` | **issue price** (convertible-bond listing day). Distinct name on purpose: `limit_price(prev_close, …)` must not be used with it. |
| `min_holding_days` | integer | trading days a bought security must be held before it can be sold (A shares 1 = T+1 since 1995; B shares 1 since ≤2006-07-01; ordinary funds `etf`/`etf_20pct` 1 since 2006-07-01; same-day-rotation fund types 0 — see 2026.10.26.5). |
| `tick_size` | number + `unit` (CNY/USD/HKD) | minimum price increment per instrument family (`stock` / `bse_stock` / `etf` / `b_share` / `convertible`; `marina_rules.tick_family(scope, market)`). The fallback to family `stock` applies to mainland securities scopes only (scopes whose records are on XSHG / XSHE / BJSE): a futures, Hong Kong or US scope is its own family and has no `tick_size`, so the question is refused. `limit_price()` rounds at this tick; with none usable it raises `KeyError`, except for family `stock` on a date with no stock tick record at all (before 2006-07-01), which it rounds at 0.01 — known gap G-0005, the one value Marina substitutes |
| `limit_price_min_tick` | `true` \| `false` | exchange floors the band at ±1 tick when it would round to zero. **Per exchange**: XSHE `true` from 2011-02-28 (rules 3.3.16), XSHG `true` from 2023-04-10 (rules 3.3.17); `false` (rounding only — sourced from the complete rule text) XSHE 2006-07-01..2011-02-28, XSHG 2006-07-01..2023-04-10, BJSE from 2021-11-15 (2026.10.26.7). `false` explicitly means no floor; an absent record makes the calculation out of coverage. |
| `limit_price_min_tick` (scope-specific) | `{prev_close_lt \| prev_close_lte: x, band: b}` + `unit` | board-specific absolute band: when the previous close is below / at-or-below `x`, the limits are prev_close ± `b` regardless of rounding. Only the SSE delisting board uses it (scopes `delisting`, `delisting_day1`; 2013-01-01 `<0.05`, 2020-12-31 `≤0.05`, both ±¥0.01; repealed 2023-04-10). `limit_price()` looks up the requested scope first and falls back to scope `stock`. (2026.10.26.4) |
| `stamp_duty_sell` / `transfer_fee_each_side` / `commission_cap` / `commission_min_per_order_cny` | fraction / CNY | turnover / per order |

`limit_price()` composes the band, tick, rounding mode and minimum-band record separately on each selected exchange. An explicit `false` minimum-band record means rounding only. Without a record, `limit_price` answers only when applying the one-tick floor cannot change either rounded endpoint; otherwise it raises `KeyError` naming the rule and exchange. The standalone `min_tick_band` descriptor always needs a record. Equal complete `(up, down)` pairs give a common answer, while unequal pairs raise `MarketRequired`, including for an omitted market.

## 2026.10.26.5 — sessions, same-day fund types, pre-2022 convertibles

### Rule `session_schedule`

| rule | value | meaning |
|---|---|---|
| `session_schedule` | `{open_call: [start, end], continuous: [[start, end], …], close_call: [start, end] \| null}` | competitive-auction (竞价交易) windows of a trading day, local exchange time `HH:MM`, each window half-open `[start, end)`. `close_call: null` = no closing call auction (the last continuous window runs to the close and the close is computed otherwise). |

Recorded per exchange (`XSHG`, `XSHE` — never `XSHG+XSHE`, the two diverged 2006–2018) and per instrument family:
scope `stock` (all A/B shares) and scope `etf` (listed funds). Example (SZSE since 2006-07-01; SSE stocks since
2018-08-20; SSE funds since 2026-07-06):

```json
{"open_call": ["09:15","09:25"], "continuous": [["09:30","11:30"],["13:00","14:57"]], "close_call": ["14:57","15:00"]}
```

Not modelled: the 9:25–9:30 interval (orders accepted, not matched), cancel-ban windows, halt-resumption auctions,
block trades, after-hours fixed-price trading, BSE. Before 2006-07-01: G-0007 / G-0024.

Optional keys (2026.11.02, for products with a night session):

| key | value | meaning |
|---|---|---|
| `night` | `[start, end]` \| `null` | continuous-trading window of the **night session**, held on the evening of the previous working day and counted as part of this trading day. `end < start` means the window crosses midnight (`["21:00","01:00"]`). `null` = no night session. When it is not null, `open_call` is the call auction **before the night session**, and `continuous` lists the day-session windows. |
| `day_call` | `[start, end]` \| `null` | call auction before the **day session** of a product that has a night session. `null` = none. |

A missing key means the same as `null`, so the A-share and CFFEX records (which have neither key) are unchanged.
Example (SHFE copper and the other SHFE non-ferrous metals, from 2024-01-01):

```json
{"open_call": ["20:55","21:00"], "night": ["21:00","01:00"], "day_call": ["08:55","09:00"],
 "continuous": [["09:00","10:15"],["10:30","11:30"],["13:30","15:00"]], "close_call": null}
```

A product without a night session (SHFE wire rod) has `night: null` and `day_call: null`; its `open_call` is the call
auction before the day session:

```json
{"open_call": ["08:55","09:00"], "night": null, "day_call": null,
 "continuous": [["09:00","10:15"],["10:30","11:30"],["13:30","15:00"]], "close_call": null}
```

Optional keys (2026.11.02, US equities, where the opening and closing auctions are instantaneous crosses rather than
call windows):

| key | value | meaning |
|---|---|---|
| `open_cross` | `HH:MM` \| `null` | time of the opening single-price cross (auction) that starts the core session. With it, `open_call` is `null`: there is no separate call-auction session. |
| `close_cross` | `HH:MM` \| `null` | time of the closing single-price cross (auction) at the end of the core session; `close_call` is `null`. |

A missing key means the same as `null`; no earlier record has either key. Example (Nasdaq-listed stocks and ETFs on
XNAS, NYSE-listed stocks on XNYS, from the coverage floor 2010-01-01):

```json
{"open_call": null, "continuous": [["09:30","16:00"]], "close_call": null, "open_cross": "09:30", "close_cross": "16:00"}
```

### Same-day (T+0) fund scopes

Trading rules 3.1.5 enumerate fund types that may be sold the day they are bought. Each is its own scope,
`min_holding_days: 0` from the earliest date an official text lists it:

| scope | type | from |
|---|---|---|
| `etf_bond` | 债券交易型开放式（指数）基金 | 2015-01-19 (G-0019 before: 2013 switch not sourced) |
| `etf_money` | 交易型 / 上市交易的货币市场基金 | 2015-01-19 (G-0020) |
| `etf_gold` | 黄金交易型开放式基金 | 2015-01-19 (G-0021) |
| `etf_commodity` | 商品期货交易型开放式基金 | XSHE 2019-01-11 (single-source date), XSHG 2020-01-20; `1` from 2006-07-01 before that |
| `etf_crossborder` | 跨境 ETF / 跨境 LOF **whose constituents trade same-day** | 2015-01-19; `1` 2006-07-01..2015-01-19 |

Ordinary funds (`etf`, `etf_20pct`) are `min_holding_days: 1` from 2006-07-01 (G-0013 before). Price band, tick and
session for the new scopes are those of the fund family: `tick_size()` / `resolve("tick_size", …)` map them to `etf`;
query `price_limit_pct` and `session_schedule` under `etf`.

### Context keys

| key | values | required by |
|---|---|---|
| `fund_type` | `bond_etf` \| `money_market` \| `gold_etf` \| `commodity_futures_etf` \| `cross_border` \| `other` | the five T+0 fund scopes; also `min_holding_days` under `etf` / `etf_20pct` (a same-day type there is a context conflict, so a bond ETF cannot silently get T+1) |
| `underlying_t0` | `true` \| `false` | `etf_crossborder` (must be `true`): whether the tracked constituents / investment targets themselves trade same-day — the per-instrument condition in 3.1.5 |
| `spread_table` | `part_a` \| `part_b` \| `part_d` | Hong Kong (`data/hk/scopes.yaml`): which Part of the Second Schedule to the Rules of the Exchange the ETF traded under on that date. `tick_size_table` under `hk_etf` (`part_a` before 2020-06-01, `part_d` from it); `hk_etf_part_b` (must be `part_b`) |

### Rule-specific context in `resolve()`

Some rules depend on only part of a scope's context. `resolve()` asks for:

- `tick_size`, `session_schedule`: no context (instrument family only).
- `min_holding_days`: only `fund_type` / `underlying_t0` where the scope declares them (plus `fund_type` for `etf`/`etf_20pct`) — never `st_status`, `listing_day_index` or `fund_constituents`.
- Hong Kong `tick_size_table` under `hk_etf`: `spread_table` (the scope's `rule_asserts`), for this rule only; every other `hk_etf` rule asks for nothing. `hk_etf_part_b` asks for `spread_table` for every rule (it has only `tick_size_table` records).
- every other rule: the scope's full `requires`.

Whatever is asked for, every **supplied** key is checked against the scope's `asserts`; a contradiction (or a
required key passed as `null`) is `MISSING_CONTEXT`. Constraints may be date-dependent (`from`/`to`) — e.g.
`main_board` requires `listing_day_index ≥ 2`, and `≥ 6` from 2023-04-10 unless `issue_regime: approval`.

### `unlimited` for `price_limit_pct_of_issue_price`

`convertible_day1` may now carry `unlimited` (before 2022-08-01: no listing-day band). `convertible` is `unlimited`
2006-07-01..2022-08-01. Intraday halts (临时停牌) are never encoded as a band.

## China A-share investor suitability (2026.11.02)

Data file: `data/cn/equity_suitability.yaml`, market `XSHG`, id family `cn.suitability`.

| rule | value | meaning |
|---|---|---|
| `retail_risk_disclosure_required` | `true` \| `false` | whether an ordinary (non-professional) investor must have signed the exchange-prescribed, product-specific risk disclosure statement before the broker may accept the investor's subscription or trading orders in the scope's securities; `true` = such orders must be refused until it is signed. The loader refuses any value that is not a YAML boolean. |

Scopes (SSE STAR Market growth tier 科创成长层, from 2025-07-13; mutually exclusive):

| scope | securities | value from 2025-07-13 |
|---|---|---|
| `star_growth_new` | STAR shares / depositary receipts newly registered into the tier (in it from listing day; terminal label 成) | `true` (上证函〔2025〕2218号 item 1) |
| `star_growth_legacy` | STAR shares / depositary receipts listed before the notice and not yet profitable since listing, moved into the tier on 2025-07-13 (label 成1) | `false` — the notice's exemption, a sourced fact |

Both scopes require `board` (must be `star`) and the new context key below. Membership is the caller's per-security
fact: Marina stores no constituents and does not track exits from the tier. These are suitability-only scopes: band,
tick and session of a growth-tier stock are answered under `star` / `st_star` / `ipo_first5_star`, and the rule has no
record under those scopes (`OUT_OF_COVERAGE`, never a default). No record before 2025-07-13: the tier did not exist.
The STAR account threshold and the general STAR risk disclosure are not encoded.

| key | values | required by |
|---|---|---|
| `star_growth_tier` | `new` \| `legacy` | `star_growth_new` (asserts `new`), `star_growth_legacy` (asserts `legacy`): whether the security was in the growth tier on that date as a newly registered member or as an existing member moved in on 2025-07-13. A STAR stock outside the tier selects neither scope. |

## Rule names · CFFEX stock-index futures (2026.10.26.6)

Market `CCFX` (ISO 10383 MIC of the China Financial Futures Exchange). Scopes `cffex_if` `cffex_ih` `cffex_ic` `cffex_im`
(per product, from the contract code) and `cffex_index_futures` (fees that do not distinguish products) — see `data/cn/scopes.yaml`.
Data file: `data/cn/index_futures_margin_fee.yaml`.

| rule | value | basis |
|---|---|---|
| `margin_ratio` | fraction | exchange trading margin as a fraction of contract value, **non-hedge (speculative) positions**; hedge-position margin is not recorded. Exchange minimum — brokers add their own markup. |
| `trans_fee_rate` | fraction | exchange trading fee on turnover for opening and for closing positions opened on an earlier day. Per-order declaration fees are not included. |
| `close_today_fee_rate` | fraction | exchange trading fee on turnover for closing a position opened the same trading day (平今仓). Replaces `trans_fee_rate` for those fills. |
| `delivery_fee_rate` | fraction | exchange fee on delivery (final cash settlement) amount. CFFEX settlement-parameter XML field `JG_TRANSFEE_RATE` — **not** the close-today fee. |

Sources for these rules are CFFEX notices (`/cn/jystz/`, HTML, `hash_kind: text`) and the daily settlement-parameter XML
(`/sj/jscs/YYYYMM/DD/index.xml`, `hash_kind: bytes`; `quote` = the contract code and XML elements carrying the value, joined by ` … `).
Conditional effective dates in holiday notices ("first trading day after … without a one-sided market") are fixed from the XML of that day and say so in `notes`.

## Rule names · CFFEX stock-index futures trading (2026.11.02)

Data file: `data/cn/index_futures_trading.yaml`. Market `CCFX`; product scopes
`cffex_if`, `cffex_ih`, `cffex_ic`, `cffex_im`.

| rule | value | meaning |
|---|---|---|
| `price_limit_pct_of_prev_settlement` | fraction, e.g. `0.1` | ordinary-day symmetric maximum price band relative to the **previous trading day's settlement price**. Like `price_limit_pct_of_issue_price`, its basis differs from previous close, so `limit_price(prev_close, …)` must not be used with it. |
| `session_schedule` | `{open_call, continuous, close_call}` | regular planned auction and continuous-trading windows in Beijing time, using the existing schedule shape; `close_call: null` means no closing call auction. Actual circuit-breaker halts and reopening auctions are not encoded. |
| `min_holding_days` | integer | in futures scopes, `0` means a position opened today may be closed today, not zero fees or unlimited opening. All 4<!-- docnum:records.index_holding --> records are `single-source` inferences; their listing-day starts are not directly verified and `published_at` is null. |

Special-day price bands and early closes are described in notes, not encoded in separate scopes;
ordinary-day values must not be applied to listing-day or last-trading-day exceptions.
The 2016-01-01..2016-01-08 (exclusive) `0.07` is the daily maximum; it does not model the 5% stage
restriction or circuit breakers. The rules took effect on 2016-01-01; the first trading day was 2016-01-04.

## Rule names · CFFEX treasury bond futures (2026.11.02)

Data file: `data/cn/bond_futures.yaml`. Market `CCFX`; scopes `cffex_tf` (5-year, listed
2013-09-06), `cffex_t` (10-year, listed 2015-03-20), `cffex_ts` (2-year, listed 2018-08-17),
and `cffex_tl` (30-year, listed 2023-04-21).

| rule | value | meaning |
|---|---|---|
| `trans_fee_per_lot` | number, `unit: CNY` | Exchange trading fee in CNY per lot for opening or closing a position opened on an earlier trading day; excludes declaration fees and broker commissions. |
| `delivery_fee_per_lot` | number, `unit: CNY` | Exchange physical-delivery fee in CNY per lot, including dated concessions subject to eligibility exceptions in notes. |

Close-today fee exemptions are described only in notes. The 2025 and 2026 delivery-fee
halving does **not** apply to exchange-designated high-frequency traders, who still pay
5 CNY per lot; record values represent ordinary participants.
Existing `price_limit_pct_of_prev_settlement`, `session_schedule`, `min_holding_days` and
`margin_ratio` definitions apply. Margins are exchange-applied base non-hedge margins;
delivery-month increases and special-day exceptions are described in notes. Same-day
round trips remain `single-source` inferences, so a `verified` threshold returns `UNVERIFIED`.

TF has no product-level price-band or margin record during **[2015-03-16, 2015-09-12)**:
TF1512 and later use 1.2%, while TF1506/TF1509 retain the old 1.5% ordinary band and
base-margin regime until expiry. The 2015-03-10 notice and 20150316 settlement CSV support
the margin split; the 2015 contract rules arts. 21 and 26 support the price-band split.
Art. 9 sets the last trading day to the expiry month's second Friday: TF1509 expires
2015-09-11. New product-level records begin 2015-09-12; `known_gaps.yaml` declares both
omissions, and queries within the interval raise `KeyError` (`OUT_OF_COVERAGE` in `resolve()`).

## Rule names · SHFE commodity futures (2026.11.02)

Data file: `data/cn/shfe_futures.yaml`. Market `XSGE` (ISO 10383 MIC of the Shanghai Futures Exchange), asset class
`commodity_futures`; one scope per product (21<!-- docnum:products.XSGE -->), read from the contract code. Non-ferrous metals: `shfe_cu` (copper),
`shfe_al` (aluminium), `shfe_zn` (zinc), `shfe_pb` (lead), `shfe_ni` (nickel), `shfe_sn` (tin), `shfe_ao` (alumina),
`shfe_ad` (cast aluminium alloy). Precious metals: `shfe_au` (gold), `shfe_ag` (silver). Ferrous metals: `shfe_rb` (rebar),
`shfe_wr` (wire rod), `shfe_hc` (hot-rolled coil), `shfe_ss` (stainless steel). Energy and chemicals: `shfe_fu` (fuel oil),
`shfe_bu` (bitumen), `shfe_ru` (natural rubber), `shfe_sp` (pulp), `shfe_br` (butadiene rubber), `shfe_op` (offset printing
paper), `shfe_cm` (corrugated base paper). **Coverage starts 2024-01-01**: earlier queries find no record (`KeyError`, `OUT_OF_COVERAGE`). Products listed
later are covered from their listing day — cast aluminium alloy **2025-06-10**, offset printing paper **2025-09-10**, corrugated base paper **2026-12-18**
(6<!-- docnum:records.cm --> records written on 2026-12-01 from the listing notice, before the listing: `single-source`. The margin, the
trading fee and the band were then seen in the exchange's daily files of 2026-12-18 and 2026-12-21; the close-today fee, the
sessions and the holding period have no field there and still rest on the notice; each record's notes say which) — and
queries before it also find no record. The margin and band records in force on 2024-01-01 start at the real change dates
(margin 2023-10-09 / band 2023-10-10, also natural rubber and pulp; alumina, fuel oil, bitumen and butadiene rubber
2023-12-28 / 2023-12-29; wire rod 2023-07-19 / 2023-07-20), not at the floor. `session_schedule` and `min_holding_days`
records start at the floor itself (2024-01-01; AD, OP and CM at the listing day), not at the date the value took effect.

Existing definitions apply: `margin_ratio` (here the **speculative**, 一般持仓 position margin), `price_limit_pct_of_prev_settlement`,
`session_schedule` (with the optional `night` and `day_call` keys above) and `min_holding_days`.

- **General months.** SHFE sets margin and band per contract. The product-level value is the one for general contract
  months: the **minimum** over the product's contracts, leaving out for `margin_ratio` the two nearest expiries and
  contracts that hit a limit that day, for the band one-sided-market contracts and listing-day contracts. Not encoded
  (described in `notes`): the temporary raise on a one-sided-market day, the raises as delivery approaches, and the
  listing-day band. The listing-day double band (交易管理办法 art. 37) is never recorded: a new product's first record is
  its ordinary band from the listing day (cast aluminium alloy 7% on 2025-06-10, offset printing paper 6% on 2025-09-10,
  although that day's file shows 14% / 12%). Contracts can keep the double band for a long time while they have not traded
  (wire rod, bitumen, offset printing paper and others); each is left out from its first appearance until its first
  ordinary band, and the double band is cross-checked against that contract's speculative margin minus two percentage
  points.
- **Night sessions.** Gold and silver 21:00–02:30; rebar, hot-rolled coil, fuel oil, bitumen, natural rubber, pulp,
  butadiene rubber and offset printing paper 21:00–23:00; stainless steel, cast aluminium alloy and the other non-ferrous
  metals 21:00–01:00; each with `open_call` 20:55–21:00 and `day_call` 08:55–09:00. Wire rod has no night session
  (`night: null`, `day_call: null`, `open_call` 08:55–09:00). Cast aluminium alloy and offset printing paper had only a day
  session on their listing day (call 08:55–09:00); the records give the regular schedule and the notes say so.
- **Effective dates.** A margin takes effect on the first trading day whose settlement-parameter file shows the new value
  (notices say "自 X 收盘结算时起"); a band on the first trading day it applies to, which is one trading day later. The
  night session belongs to the next trading day. Conditional dates in holiday notices ("第一个未出现单边市的交易日") are
  fixed from the files, and the notes say so.
- **Sources.** SHFE notices (`/publicnotice/notice/YYYYMM/tYYYYMMDD_N.html`, `hash_kind: text`), the daily settlement-parameter
  file (`/data/tradedata/future/dailydata/jsYYYYMMDD.dat`, margin) and the daily trade-argument file
  (`/data/busiparamdata/future/ContractDailyTradeArgumentYYYYMMDD.dat`, band), both `hash_kind: bytes` (hash of the `.dat`
  bytes). For a `.dat` file, `quote` is the `"FIELD":value` fragments of one contract's row, joined by ` … `.
- **Gaps.** Wherever general months carry two values at once, no single product-level value exists and no record is
  made. `known_gaps.yaml` declares all 95 (G-0031..G-0125); queries inside them raise `KeyError` (`OUT_OF_COVERAGE` in
  `resolve()`). The band gap usually runs one trading day after the margin gap; because the two nearest expiries are left
  out of the margin sample, the two ends can differ by more.
  - Non-ferrous (G-0031..G-0072): in 2026 SHFE set levels for contracts already listed (已上市合约) apart from new listings
    (CU/AL/ZN/PB/AO 2703 on, NI/SN 2704 on). Margin has no record for [2026-03-17, 2026-04-29), [2026-05-06, 2026-09-29)
    and [2026-10-08, open) (NI/SN from 2026-04-16), the band one trading day later in each case; the holiday windows in
    between were uniform and are recorded.
  - Rebar 2024 (G-0083, G-0086, G-0087): the 2024-07-29 notice gave RB2410 a special margin (8%) from 2024-07-31 and set
    separate bands for RB2408/RB2409/RB2410 from 2024-08-01; margin [2024-07-31, 2024-08-16), band [2024-08-01,
    2024-09-30) and, after the uniform National Day window, again [2024-10-09, 2024-10-16).
  - Silver 2025-12 (G-0077, G-0080): AG2602 raised on its own from 2025-12-12; margin [2025-12-12, 2025-12-16), band
    [2025-12-15, 2025-12-31). These ends come from the contract leaving the sample, not from a new notice.
  - Gold and silver after New Year 2026 (G-0073, G-0075, G-0078, G-0081): the named near months kept the holiday levels
    while the other contracts were restored (margin from 2026-01-05, band from 2026-01-06, to the end of January / early
    February).
  - 2026 old vs new contracts in the precious and ferrous metals (G-0074, G-0076, G-0079, G-0082, G-0084, G-0085,
    G-0088..G-0101): gold and silver from 2026-05-18 / 05-19 (gold uniform again from 2026-07-02 / 07-03, silver open);
    rebar, wire rod, hot-rolled coil and stainless steel from 2026-03-17 / 03-18, uniform for the Labour Day window, then
    split again until rebar and hot-rolled coil 2026-05-19 / 05-20, stainless steel 2026-07-02 / 07-03, wire rod
    2026-09-29 / 09-30.
  - Fuel oil and bitumen (G-0102..G-0108): March 2026 notices set different levels for FU2604–2608 and FU2609–2703 (margin
    [2026-03-04, 2026-03-10), band [2026-03-05, 2026-03-11)); the 2026-06-23 notice lowered FU2608 on but not FU2607, band
    [2026-06-26, 2026-07-01); named FU contracts raised again, band from 2026-09-15 (open), margin [2026-10-12, 2026-11-02);
    named BU contracts raised from
    2026-10-12 (margin) / 2026-10-13 (band), open. Where a gap ends because the special contract left the sample, the next
    record is `single-source`.
  - 2026 old vs new contracts in natural rubber, pulp, cast aluminium alloy and offset printing paper (G-0109..G-0125):
    RU, SP and OP margin [2026-04-16, 2026-04-29) and [2026-05-06, 2026-07-10), RU and SP bands one trading day later (OP
    band only [2026-06-04, 2026-07-13), because its new contracts kept the listing-day double band until then); AD margin
    [2026-03-17, 2026-04-29), [2026-05-06, 2026-09-29) and [2026-10-08, open), band [2026-03-19, 2026-04-30), [2026-05-07,
    2026-09-30) and [2026-10-09, open).
- **Fees** are recorded so far for the non-ferrous and precious metals only (next subsection); the other SHFE products
  have no fee record and no fee gap yet.
- `session_schedule` and `min_holding_days` are `single-source` (undated trading-hours page; same-day round trip inferred
  from close-today fee notices and, for the products added after the non-ferrous metals, the risk-control rules' matching
  exception for closing same-day new positions), so a `verified` threshold returns `UNVERIFIED`. A few margin / band records with no
  located notice (value and date from the daily files only) are also `single-source`. The fuel-oil margin from 2026-11-03
  (0.16) is daily-file only as well: that day's notice raised only the two nearest expiries, which the sample leaves out.
  The bitumen margin from 2026-11-17 (0.12) is the same case: the split of gap G-0107 ended when the two raised contracts
  (BU2612, BU2701) became the two nearest expiries; no notice states the general-month value.

### SHFE exchange fees (2026.11.02, first batch)

Scopes `shfe_cu` `shfe_al` `shfe_zn` `shfe_pb` `shfe_ni` `shfe_sn` `shfe_ao` `shfe_ad` `shfe_au` `shfe_ag`, from
2024-01-01 (cast aluminium alloy from its listing day 2025-06-10). Only the exchange fee for **speculative / general
positions** is recorded: hedge-position fees, declaration fees (申报费) and broker commissions are not included. An open
end (`effective_to: null`) means no later change was found by the market’s `tracked_through` date, not a forecast.

| rule | value | meaning |
|---|---|---|
| `trans_fee_rate` | fraction | As for CFFEX: exchange trading fee on turnover for opening, and for closing a position opened on an earlier trading day. |
| `trans_fee_per_lot` | number, `unit: CNY` | As for CFFEX treasury bond futures: the same fee in CNY per lot. |
| `close_today_fee_rate` | fraction | As for CFFEX: exchange trading fee on turnover for closing a position opened the same trading day; replaces `trans_fee_rate` for those fills. |
| `close_today_fee_per_lot` | number, `unit: CNY` | Exchange trading fee in CNY per lot for closing a position opened on the same trading day; replaces trans_fee_per_lot for those fills and excludes declaration fees and broker commissions. |

Each product charges each fee in one form (rate or per lot) throughout the window; the other form has no record and no
gap. Loading refuses a `trans_fee_rate` or `close_today_fee_rate` outside [0, 0.01), and a `trans_fee_per_lot` or
`close_today_fee_per_lot` without `unit: CNY` or below 0 (CFFEX records included).

- **Units.** In the daily settlement-parameter file (`jsYYYYMMDD.dat`) `TRADEFEERATIO` is in **per mille** (‰):
  fraction = value / 1000 (copper 0.05 → 0.00005). `TRADEFEEUNIT` is CNY per lot. Basis: the 2024-10-28 alumina notice
  ("交易手续费调整为成交金额的万分之三，套期保值交易手续费调整为成交金额的万分之一点五") against 0.3 / 0.15 in the 2024-10-30 file.
- **`TTRADEFEERATIO` / `TTRADEFEEUNIT` (present from 2024-07-22) are the hedge-position fee, not the close-today fee.**
  The same alumina notice set AO2501's close-today fee at 6/10000 while the file shows `TTRADEFEERATIO` 0.15; the
  2024-07-29 tin notice set a close-today fee of CNY 18 (hedge close-today CNY 9) while the file shows `TTRADEFEEUNIT`
  1.5. They serve as cross-checks only; no hedge-fee records.
- **Close-today fees come from notices only**: the daily file has no close-today field. An absolute value is taken as
  stated, "免收" is recorded as 0 (a sourced 0, not a default), and a multiple of the opening fee would be converted to an
  absolute value. These records are therefore `single-source`. A trading-fee record is `verified` when a notice and the
  daily file agree, and `single-source` from the daily file alone — including the values already in force before 2024
  whose real start was not found (clipped at 2024-01-01; the notes say so). Alumina starts at its real change, 2023-09-08.
- **Contract-level differences: contract selectors, never the mode.** SHFE often prices contracts apart (named
  contracts, month categories, tiers that roll as expiry approaches). A record without a selector exists only on days
  when **all listed contracts carry the same value**; where they differ, each tier is a record with a `contracts`
  selector (Schema 1.2 above) and a query must give the contract — the mode or the minimum is never substituted. A
  selector interval ends on the first trading day on which all listed contracts agree again (usually when the special
  contract expires). Trading days in the window on which every listed contract had the same opening /
  closing-earlier-position fee:

  | product | uniform days | structure |
  |---|---|---|
  | cu, al, zn, pb, sn | 684 / 684 (100%) | uniform |
  | ad | 340 / 340 (100%) | uniform from listing |
  | ni | 649 / 684 (94.9%) | named contract NI2409 CNY 6, the others 3 (2024-05-13 → 2024-07-02) |
  | ao | 559 / 684 (81.7%) | named contracts AO2402 / AO2403 raised (2024-01-05 → 2024-03-18), AO2509 raised (2025-05-26 → 2025-09-16) |
  | au | 0 / 684 | month-category tiers rolling towards expiry; in 2025 also named-contract and general raises |
  | ag | 0 / 684 | month-category tiers rolling towards expiry (0.01‰ / 0.05‰) |

  Selectors in use (trading fee):

  | product | interval | higher tier | lower tier |
  |---|---|---|---|
  | au | 2024-01-01 → 2024-05-31 | `months_to_delivery` ≤ 2 and even delivery month, or June / December: CNY 10 | the rest: CNY 2 |
  | au | 2024-05-31 → 2025-04-25 | `months_to_delivery` ≤ 2, or June / December: CNY 10 | CNY 2 |
  | au | 2025-04-25 → 2025-05-16 | AU2506 alone CNY 20; the near-three / June / December tier otherwise CNY 10 | CNY 2 |
  | au | 2025-05-16 → 2025-06-03 | `months_to_delivery` ≤ 3, or June / December: CNY 20 | CNY 10 |
  | au | 2025-06-03 → open | `months_to_delivery` ≤ 2, or June / December: CNY 20 | CNY 10 |
  | ag | 2024-01-01 → open | `months_to_delivery` ≤ 2, or June / December: 0.00005 | 0.00001 |
  | ni | 2024-05-13 → 2024-07-02 | NI2409: CNY 6 | other contracts: CNY 3 |
  | ao | 2024-01-05 → 2024-03-18 | AO2402, AO2403: 0.0004 | 0.0001 |
  | ao | 2025-05-26 → 2025-09-16 | AO2509: 0.0003 | 0.0001 |

  The gold and silver tier rules are read from the daily files (every listed contract on every trading day is explained
  by them); no tier-setting notice was located, so those records are `single-source`. Close-today notices that price
  named contracts are records with a `code` selector; the other contracts in those windows are gaps carrying a `none`
  selector, unless a notice prices every other contract too (tin under the 2025-03-31 fee table: CNY 3 for every other
  contract and later listings).
- **Gaps** (30: G-0352..G-0355 and G-0364..G-0389). Close-today fee: CU, AL, ZN, PB from 2024-01-01 (open) — no dated product-wide history
  was located; NI, AU, AG, SN and AO over the windows not priced by a notice, split around the named-contract records
  (14 of them carry a `none` selector: "every contract except the named ones"). No trading-fee gap remains for these ten<!-- docnum:products.shfe_fee1 -->
  products: every contract-day 2024-01-02 → 2026-11-18 has a record.

### SHFE exchange fees, second batch (2026.11.05): ferrous metals, energy and chemicals

Scopes `shfe_rb` `shfe_wr` `shfe_hc` `shfe_ss` `shfe_fu` `shfe_bu` `shfe_ru` `shfe_sp` `shfe_br` `shfe_op` (OP from its
listing day 2025-09-10), same rules, units and method as the first batch, with contract selectors from the start
(112<!-- docnum:records.shfe_fee2 --> records, 18<!-- docnum:records.shfe_fee2.verified --> `verified`, 88<!-- docnum:records.shfe_fee2.selector --> with a selector). Form: per lot for SS (CNY 2) and RU (CNY 3), turnover rate for the
others; no product changed form.

| product | days with one value across contracts | trading-fee structure |
|---|---|---|
| wr, ss, bu, ru, sp, br, op | 100% | uniform (BU 0.0001 → 0.00005 from 2024-04-26; SP, BR and OP cut in steps) |
| hc | 97 / 684 | uniform until 2024-05-31; then the near three calendar months and January / May / October contracts 0.0001, the other months 0.00002 (2024-05-29 notice) |
| rb | 0 / 684 | RB2410 / RB2501 at 0.0003 apart until 2024-08-28; from 2024-05-31 the same near-three / Jan-May-Oct tier as HC |
| fu | 15 / 684 | near months and January / May / September contracts 0.00005, the rest 0.00001; the near threshold alternated between one and two months in early 2024; 2026-03-11 one rate for all listed contracts, then the named FU2604–FU2703 (March 2026 notice) and FU2607 (June 2026) priced apart until 2026-07-01 |

The month tiers are read from the daily files and explain every listed contract on every trading day; the non-main-month
cut of 2024-05-29 (RB, HC, FU) is the only tier rule found as a notice. Initial records clipped at 2024-01-01 carry the
earliest 2023 file from which their own value holds without a break as `published_at`; the FU lower tier has none
(on 2023-12-29 FU2402 still paid the higher rate), so its `published_at` is null.

Close-today (notices only): BR and OP fully priced (BR 0.0001 → 0.00002 from 2024-04-26 with named-contract steps; OP
waived from 2025-11-10); BU waived from 2024-04-26; SP 0 for every contract from 2026-07-10; FU non-main months waived
from 2024-05-31 and the March / June 2026 notices; RB, WR, HC and RU for named contracts or month classes only. 35 gaps
(G-0390..G-0424, 25 with a `none` selector) cover the rest; SS has no located close-today notice in the window.

**Not yet encoded** (researched, no records):

- **Delivery fees** (`COMMODITYDELIVFEE*` in the daily file).
- **Hedge-position fees** (the `TTRADEFEE*` fields and the notices' 套期保值 rates).
- **Declaration fees** (申报费), charged per order message, not per fill.

## Rule names · INE commodity futures (2026.11.02)

Data file: `data/cn/ine_futures.yaml`. Market `XINE` (ISO 10383 MIC of the Shanghai International Energy Exchange, a
subsidiary of SHFE), asset class `commodity_futures`; one scope per product (5<!-- docnum:products.XINE -->), read from the contract code: `ine_sc`
(crude oil), `ine_lu` (low sulphur fuel oil), `ine_nr` (TSR 20 rubber), `ine_bc` (bonded copper), `ine_ec` (container
freight index, Europe line). **Coverage starts 2024-01-01**: earlier queries find no record (`KeyError`,
`OUT_OF_COVERAGE`). The margin and band records in force on 2024-01-01 start at the real change dates (crude oil and low
sulphur fuel oil 2023-12-28 / 2023-12-29; TSR 20 rubber and bonded copper 2023-10-09 / 2023-10-10), not at the floor;
for EC general months carried different levels from 2023-12-27 / 2023-12-28, so its first margin / band records start
2024-01-04 / 2024-01-05 (known gaps below). `session_schedule` and `min_holding_days` records start at the floor itself
(2024-01-01), except EC, whose records start at its listing day **2023-08-18** (INE listing notice of 2023-08-11).

Existing definitions apply: `margin_ratio` (here the **speculative**, 一般持仓 position margin), `price_limit_pct_of_prev_settlement`,
`session_schedule` (with the optional `night` and `day_call` keys above) and `min_holding_days`.

- **General months — INE's own delivery ladder, not "the two nearest expiries".** INE sets margin and band per contract.
  The product-level value is the **minimum** over the product's general contract months. For `margin_ratio` a contract is
  left out once INE's risk-control rules (风险控制管理细则) put it on the delivery-ladder margin, judged for the **next**
  trading day because a new standard is collected at the preceding settlement (art. 5): crude oil (art. 64) and low
  sulphur fuel oil (art. 68) from the first trading day of the month before the delivery month; TSR 20 rubber (art. 72)
  and bonded copper (art. 78) from the month before the delivery month (with a further step in the delivery month); the
  container freight index (art. 85) from the seventh trading day before the last trading day (20%, then 30% from the
  second), so its margin sample drops a contract from the settlement eight trading days before expiry. Exclusion is by
  calendar month, not by a fixed count of contracts, and contracts that hit a limit that day are also left out. For the
  band, one-sided-market contracts of the previous day and listing-day contracts are left out (交易细则 art. 27: the
  listing-day double band persists until the contract first trades; each is tracked to its first ordinary band and
  cross-checked as 2 × (its speculative margin − 2 percentage points)), and for EC also the ±20% band of the
  last trading day (风险控制管理细则 art. 86). If every eligible contract is left out (EC around some expiries), the
  previous observable value is carried; this does not claim the excluded contracts were charged that value. Not encoded
  (described in `notes`): the temporary raise on a one-sided-market day, the delivery-ladder raises and the listing-day band.
- **Night sessions.** Crude oil 21:00–02:30; bonded copper 21:00–01:00; low sulphur fuel oil and TSR 20 rubber
  21:00–23:00; each with `open_call` 20:55–21:00 and `day_call` 08:55–09:00 (交易细则 art. 19). The container freight
  index has **no night session** (`night: null`, `day_call: null`, `open_call` 08:55–09:00). Day session for all five
  09:00–10:15 / 10:30–11:30 / 13:30–15:00, no closing call. Holiday eves without a night session are in `notes` only.
- **Effective dates.** As for SHFE: a margin takes effect on the first trading day whose settlement-parameter file shows
  the new value; a band on the first trading day it applies to (the file's `TRADINGDAY`), one trading day later. The night
  session belongs to the next trading day. Conditional dates in holiday notices ("第一个未出现单边市的交易日") are fixed
  from the files, and the notes say so.
- **Sources.** INE notices (many republished on shfe.com.cn under the INE name, `hash_kind: text`), the daily
  settlement-parameter file (`https://www.ine.cn/data/tradedata/future/dailydata/jsYYYYMMDD.dat`, margin) and the daily
  trade-argument file (`https://www.ine.cn/data/busiparamdata/future/ContractDailyTradeArgumentYYYYMMDD.dat`, band), both
  `hash_kind: bytes`, and the INE trading rules and risk-control rules (2023-08-11 revision, official `.doc`, `hash_kind:
  bytes`; quotes are text extracted from the official `.doc`). The rules supply the sample method, not an independent
  check of the numeric rate.
- **Gaps.** Wherever general months carry two values at once, no record is made. `known_gaps.yaml` declares 32
  (G-0126..G-0157); queries inside them raise `KeyError` (`OUT_OF_COVERAGE` in `resolve()`).
  - Crude oil and low sulphur fuel oil (G-0126..G-0137): March 2026 named-contract levels (margin from 2026-03-04, band
    from 2026-03-05, a few days); the old near months keeping a higher band to expiry at the end of June 2026 (band
    [2026-06-26 / 06-29, 2026-07-01)); named contracts raised again from 2026-09-14 (margin [2026-09-14, 2026-09-30), band
    from 2026-09-15, open) and margin from 2026-10-12 (open).
  - TSR 20 rubber (G-0138..G-0141): already-listed vs new contracts, margin [2026-04-16, 2026-04-29) and [2026-05-06,
    2026-07-10), band [2026-04-22, 2026-04-30) and [2026-05-07, 2026-07-13); the Labour Day window was uniform.
  - Bonded copper (G-0142..G-0147): margin [2026-03-17, 2026-04-29), [2026-05-06, 2026-09-29) and [2026-10-08, open); band
    [2026-04-28, 2026-04-30), [2026-05-07, 2026-09-30) and [2026-10-09, open) — later than the margin because the new
    contracts kept the listing-day double band; the Labour Day and National Day windows were uniform.
  - Container freight index (G-0148..G-0157): margin [2023-12-27, 2024-01-04), [2024-02-27, 2024-04-29), [2024-05-06,
    2024-06-24), [2026-03-04, 2026-03-09) and [2026-05-26, open); band one trading day later in each case.
- **Exchange fees (2026.11.05)**, from 2024-01-01, same rules, units and method as the SHFE fee subsections (40<!-- docnum:records.XINE_fees --> records,
  8<!-- docnum:records.XINE_fees.verified --> `verified`, 31<!-- docnum:records.XINE_fees.selector --> with a contract selector). The INE daily file uses the SHFE fields: `TRADEFEERATIO` per mille and
  `TRADEFEEUNIT` CNY per lot (the 2026-03-09 notice and its attachment, "一般交易手续费率（‰）" / "一般交易手续费额（元/手）",
  against 40 and 0.1 in the 2026-03-11 file; CNY from the SC listing notice); `TTRADEFEE*` is the hedge fee (the same
  attachment lists general / hedge / close-today separately). SC is charged per lot (CNY 20), LU, NR, BC and EC on
  turnover (0.00001, 0.00002, 0.00001, 0.0006), uniform until 2026-03-11. From 2026-03-11 every already-listed SC / LU
  contract paid CNY 40 / 0.0001 while contracts listed later kept the old fee; the named higher-fee contracts were
  restored on 2026-05-19 and 2026-06-25, and the last one left the listing on 2026-07-01 (code selectors listing the
  named contracts). Close-today (notices only, `single-source`): SC and LU for the named contracts of the March, May and
  June 2026 notices; EC2504 and EC2506 at 0.0012 (2024 notices). 21 gaps (G-0425..G-0445, 15 with a `none` selector)
  cover the rest, including NR and BC close-today over the whole window.
- `session_schedule` and `min_holding_days` are `single-source` (undated trading-hours page, and for EC the listing
  notice; same-day round trip inferred from 风险控制管理细则 art. 15 "平当日新开仓位" and, for EC, the listing notice's
  close-today fee treatment), so a `verified` threshold returns `UNVERIFIED`. Six margin / band records whose value and
  date come from the daily files only (no matching notice located) are also `single-source`: EC margin 2024-01-04 and
  2024-06-24, EC band 2024-01-05 and 2024-06-25, SC and LU band 2026-07-01 (a specially set July contract left the
  sample).

## Rule names · CZCE commodity futures (2026.11.02; SO added 2026.11.23)

Data file: `data/cn/czce_futures.yaml`. Market `XZCE` (ISO 10383 MIC of the Zhengzhou Commodity Exchange), asset class
`commodity_futures`; one scope per product (28<!-- docnum:products.XZCE -->), read from the contract code (CZCE codes carry a three-digit year-month,
`AP505` → AP). Agricultural: `czce_ap` (apple), `czce_cf` (cotton), `czce_cj` (dried jujube), `czce_cy` (cotton yarn),
`czce_pk` (peanut kernel), `czce_sr` (white sugar), `czce_oi` (rapeseed oil), `czce_rm` (rapeseed meal), `czce_so` (sunflower seed oil, first in the daily file 2026-11-12). Chemicals and
building materials: `czce_ta` (PTA), `czce_ma` (methanol), `czce_sa` (soda ash), `czce_fg` (flat glass), `czce_ur` (urea),
`czce_pf` (polyester staple fiber), `czce_px` (paraxylene), `czce_sh` (caustic soda). Ferroalloys: `czce_sf`
(ferrosilicon), `czce_sm` (silicomanganese). Added later in the same release: `czce_pr` (PET bottle chip, listed
2024-08-30), `czce_pl` (propylene, first in the daily file 2025-07-22), and the thinly traded `czce_wh` (strong wheat),
`czce_rs` (rapeseed), `czce_pm` (common wheat), `czce_ri` (early indica rice), `czce_jr` (japonica rice), `czce_lr` (late
indica rice) and `czce_zc` (thermal coal). **Coverage starts 2024-01-01** (PET bottle chip from its listing day 2024-08-30,
propylene from 2025-07-22; sunflower seed oil from 2026-11-12, with its ordinary band from 2026-11-13; late indica rice ends 2026-01-19, the first daily file with no LR contract listed, which is
not claimed as a delisting date): earlier queries find no record (`KeyError`, `OUT_OF_COVERAGE`). The margin and band records in force on 2024-01-01 start at the real change dates where one was
observed in the daily files from 2023-01-03 (for example cotton yarn, peanut kernel, rapeseed oil, rapeseed meal, PTA and
polyester staple fiber margin 2023-10-09 / band 2023-10-10; flat glass 2023-09-05 / 2023-09-06), not at the floor; where
none was observed (ferrosilicon, silicomanganese, and strong wheat, rapeseed, common wheat, early indica rice, japonica
rice, late indica rice and thermal coal) the record starts at 2024-01-01 and the notes say so. Several products
start 2024 inside a gap (below). Where present, `session_schedule` and `min_holding_days` records start at the floor itself (2024-01-01; PET bottle chip, propylene and sunflower seed oil at
their first coverage day). Propylene and sunflower seed oil sessions remain known gaps.

Existing definitions apply: `margin_ratio` (here the **speculative**, 一般持仓 position margin), `price_limit_pct_of_prev_settlement`,
`session_schedule` (with the optional `night` and `day_call` keys above) and `min_holding_days`.

- **The daily settlement-parameter file.** `http://www.czce.com.cn/cn/DFSStaticFiles/Future/YYYY/YYYYMMDD/FutureDataClearParams.txt`
  (`hash_kind: bytes`) lists, per contract, `交易保证金率(%)` and `涨跌停板(%)` (`9` → 0.09, `±8` → 0.08), the one-sided-market
  flag and the fees. `quote` in older records may join the header line and one contract's row with ` … `. SO candidates use contiguous quotations: a contract row, and for `min_holding_days` a separate header quotation from the same file. The **margin** column applies
  from that day's settlement, so a margin's `effective_from` is the file date. The **price-limit** column is the band for
  the **next** trading day: the settlement price is the basis of the next trading day's limit (期货交易管理办法, 2023
  revision, art. 32), so a band's `effective_from` is the trading day after the file date (and its night session belongs to
  that trading day). Example: the 2024 National Day notice attachment ("9月27日结算时起") raised PTA and methanol to 10% /
  ±9; the 2024-09-27 file shows both, margin from 2024-09-27, band from 2024-09-30.
- **General months — CZCE's delivery ladder, not "the two nearest expiries".** The product-level value is the one shared
  by the product's general contract months. For `margin_ratio` a contract is left out once the delivery-ladder margin
  applies, judged for the **next** trading day because the new standard is collected from the preceding settlement
  (风险控制管理办法, 2018 revision, arts. 5, 7): for most products from the **16th calendar day of the month before
  delivery** (art. 5); for dried jujube (CJ) from the **1st** of that month. For dried jujube and peanut kernel no cited
  source quotes the boundary. Sparse delivery calendars are judged by the actual
  delivery month (an apple or peanut October contract is still a general month in June to August). For the band, contracts
  entering the delivery month on the next trading day, contracts flagged one-sided in the file (`U` or `D`) and listing-day
  contracts are left out (art. 15: the listing-day double band persists until the contract first trades; each is tracked
  from its first appearance to its first ordinary band). A record is made **only where all remaining contracts agree**;
  where they carry two values at once, no record is made and a known gap is declared (the minimum is not taken). If every
  eligible contract is one-sided, the previous observable value is carried; this does not claim the excluded contracts were
  charged that value. Not encoded (described in `notes`): the temporary raise on a one-sided-market day, the ladder raises
  and the listing-day band.
- **Thinly traded products: no band where every contract keeps the listing band** (maintainer decision 2026-11-03). Where
  every listed contract carries the doubled listing band throughout the window because it never trades (common wheat,
  early indica rice, japonica rice and late indica rice at ±14, thermal coal at ±20), the daily file shows no ordinary band
  at all. **No band record is made and a known gap covers the window**; an ordinary level stated in a notice before the
  window (for example the 2022 notice setting 7%) is not carried forward. Margin records are still made where the general
  months agree. Strong wheat is different: its ordinary 7% band is observed in the daily file (January to March 2023 and
  WH509 from 2025-08-15), so it has a band record, carried over the days on which every eligible contract keeps the listing
  band, as for one-sided days above.
- **Sessions.** Under the 2023 trading rules (arts. 26, 28, 30) the day session is 09:00–10:15 / 10:30–11:30 / 13:30–15:00;
  a product with a night session has its opening call in the five minutes before the night session, a product without one
  at 08:55–09:00. **CZCE has no separate day-session call auction for night-session products**: 08:55–08:59 only allows
  cancelling unfilled night-session orders, so `day_call` is `null`. No closing call. **Most CZCE `session_schedule`
  records are not yet present**: only polyester staple fiber and PET bottle chip have one (night 21:00–23:00 from their
  listing notices, `open_call` 20:55–21:00, `single-source`; PET bottle chip's listing day had a day session only, the night
  session belonging to the next trading day); for the other 26<!-- docnum:products.XZCE.no_sessions --> products no dated source giving the night-session product list and
  closing time for the coverage window was located, and each is a known gap rather than hours carried over from another
  exchange or product.
- **Sources.** The daily files (2023-01-03 onward), the official attachment to the 2024 National Day notice (`.docx`,
  `hash_kind: bytes`, no publication stamp, so `published_at` is null), the 2018 risk-control rules and 2023 trading rules
  (web.archive.org copies of czce.com.cn, `hash_kind: text`), and product materials from czce.com.cn. CZCE's notice pages
  block automated retrieval, so **most values are `single-source`** (value and date from the daily file only); the method
  articles support the sample selection, not an independent check of the numeric rate. The 27<!-- docnum:records.XZCE.verified --> `verified` records are the
  2024 National Day raises, where the attachment and the daily file agree.
- **Gaps.** `known_gaps.yaml` declares 130 (G-0158..G-0284 plus G-NEW-1..G-NEW-3; final IDs assigned on integration); queries inside them raise `KeyError` (`OUT_OF_COVERAGE` in
  `resolve()`). The band gap usually starts one trading day after the margin gap.
  - Agricultural (G-0158..G-0171, G-0178..G-0203): apple, cotton, dried jujube and cotton yarn carried contract-specific
    levels for months at a time (apple margin [2023-11-08, 2024-04-15), [2024-12-25, 2025-04-15) and [2026-02-24,
    2026-04-15); cotton and dried jujube from before the floor until 2024-04-15 / 2024-07-31, bands 2024-04-30 / 2024-09-02;
    cotton yarn [2024-09-02, 2025-01-15)); rapeseed oil and rapeseed meal in repeated windows between 2024-07 and 2026-04
    (13 gaps each). Peanut kernel and white sugar have no margin or band gap.
  - Chemicals and building materials (G-0204..G-0230, G-0237..G-0256): PTA, methanol and paraxylene mostly from 2026-02
    (PTA margin open from 2026-10-26, methanol from 2026-10-27, the three bands open from 2026-10-12), PTA and paraxylene
    also in 2025 and paraxylene's band in 2024-04 → 05; methanol's band [2023-10-10, 2024-01-02); urea in three windows
    2023-10 → 2024-09 and in 2026-03 → 04; soda ash 2026-03 → 04; flat glass 2025-04 and 2026-03 → 05; caustic soda bands
    2024-04 → 05 and 2026-03 → 07; polyester staple fiber [2026-02-24, 2026-08-14) (band [2026-02-25, 2026-09-01)).
    **Paraxylene and caustic soda have no margin records at all** ([2024-01-01, open)): no
    quotable source for their delivery-ladder boundary was obtained.
  - Ferroalloys (G-0257..G-0260): silicomanganese [2024-06-04, 2024-09-27) and [2024-10-08, 2024-12-13), band gaps starting one
    trading day later. Ferrosilicon has no margin or band gap.
  - Sessions (G-0172..G-0177, G-0231..G-0236, G-0261..G-0265; 17 gaps, [2024-01-01, open)): every product except polyester
    staple fiber.
  - PET bottle chip and propylene (G-0266..G-0271): **no margin records at all** (PET bottle chip [2024-08-30, open),
    propylene [2025-07-22, open)): no quotable source for their delivery-ladder boundary was obtained. Bands: PET bottle chip
    [2026-02-25, 2026-09-01), propylene [2026-03-11, 2026-09-01) and its first day [2025-07-22, 2025-07-23) (no listing notice
    giving the first-day ordinary band was obtained). Propylene session [2025-07-22, open).
  - Sunflower seed oil (G-NEW-1..G-NEW-3): margin [2026-11-12, open), because no quotable delivery-ladder boundary was obtained;
    ordinary band [2026-11-12, 2026-11-13), because the first daily file only establishes the next trading day;
    session [2026-11-12, open), because no citable dated product-session notice was obtained.
    Both URL spellings of all five supplied SO notice URLs returned empty CDX results on 2026-11-19; manual transcriptions are not sources.
  - Thinly traded products (G-0272..G-0284): bands for common wheat, early indica rice, japonica rice and thermal coal
    [2024-01-01, open) and late indica rice [2024-01-01, 2026-01-19) (rule above); late indica rice margin [2025-12-15,
    2026-01-19), when only the contract entering delivery remained; sessions for strong wheat, rapeseed, common wheat, early
    indica rice, japonica rice and thermal coal [2024-01-01, open) and late indica rice [2024-01-01, 2026-01-19). After
    2026-01-19 late indica rice has neither records nor gaps.
- **Exchange fees (2026.11.05; SO added 2026.11.23)**, 184<!-- docnum:records.XZCE_fees --> records (all `single-source`, 90<!-- docnum:records.XZCE_fees.selector --> with a contract selector), from 2024-01-01 (PR
  from 2024-08-30, PL from 2025-07-22, SO from 2026-11-12, LR until 2026-01-19). The daily file carries both fees per contract —
  `交易手续费` (opening and closing earlier positions) and `日内平今仓交易手续费` (close-today) — with `手续费收取方式`:
  `绝对值` = CNY per lot (`trans_fee_per_lot` / `close_today_fee_per_lot`), `比例值` = **1/10000 of turnover**
  (`trans_fee_rate` / `close_today_fee_rate` = value / 10000; basis: the 2024-08-16 PET bottle chip listing notice,
  "成交金额的万分之一", against 1.00 / 比例值 on 2024-08-30, cross-checked with the 2024-10-21 soda ash and 2025-03-12 bottle
  chip notices). Close-today values are therefore daily observations here, not notice-only as at SHFE and INE; no gap.
  Rate products: MA, SA, UR, PX, SH, PR, SO, and PL until 2026-06-08 (then CNY 3 / 0 per lot). Contract tiers (selectors)
  for CF, CJ, CY, OI, RM, SA, FG, UR, SF, SM and SH; the rest are uniform. Records stay `single-source`: the CZCE site
  answered the first request of the batch with HTTP 412, so its notices were read only as archived copies (Source
  policy above), which cannot raise a record to `verified`. Data uses four-digit codes (`sa2501`); callers may pass the
  exchange's three-digit code (`SA501`).
- `min_holding_days` 0 is `single-source`: inferred from the daily file publishing a close-today trading fee
  (`日内平今仓交易手续费`) for each product, so a `verified` threshold returns `UNVERIFIED`; it is not a claim of zero
  fees or unlimited opening.

## Rule names · GFEX commodity futures (2026.11.02; LI added 2026.12.07)

Data file: `data/cn/gfex_futures.yaml`. Market `GFEX` (ISO 10383 MIC of the Guangzhou Futures Exchange; MIC and
operating MIC are both `GFEX`), asset class `commodity_futures`; one scope per product (6<!-- docnum:products.GFEX -->), read from the contract code
(`SI2501` → SI): `gfex_si` (industrial silicon), `gfex_lc` (lithium carbonate), `gfex_ps` (polysilicon, listed
2024-12-26), `gfex_pt` (platinum) and `gfex_pd` (palladium), both listed 2025-11-27, and `gfex_li` (lithium hydroxide, listed
2026-11-26). **Coverage starts 2024-01-01**
(polysilicon from its listing day 2024-12-26, platinum and palladium from 2025-11-27, lithium hydroxide from
2026-11-26, each the date of the exchange's
listing notice and the first day the product appears in the settlement parameters): earlier queries find no record
(`KeyError`, `OUT_OF_COVERAGE`). Industrial silicon and lithium carbonate start 2024 inside a gap (margin until
2024-02-07, band until 2024-02-08): the settlement parameters show both raised from 2023-12-28, but no New Year notice
and restoration notice was located, so the observed level is not turned into a record. `min_holding_days` records start
at the floor itself (2024-01-01, or the listing day).

Existing definitions apply: `margin_ratio` (here the **speculative**, 投机 position margin of general months),
`price_limit_pct_of_prev_settlement` and `min_holding_days`. No `session_schedule` record is made (below).

- **Values come from notices.** Every margin and band record takes its value and date from a dated GFEX notice (holiday
  adjustments, product listings and ad-hoc adjustments). A margin applies from the settlement the notice names
  ("自…结算时起"), so its `effective_from` is that settlement day. The settlement price is the basis of the **next**
  trading day's limit, so a band set at the same settlement starts one trading day later. Conditional restorations
  ("恢复交易后，在…持仓量最大的合约未出现涨跌停板单边无连续报价的第一个交易日结算时起") are dated by the day the general-month
  margins return in the settlement parameters, and the notes say so. Example: the 2026 National Day notice raised the
  margin from the 2026-09-29 settlement and restored it after trading resumed on 2026-10-08; the band runs from 2026-09-30
  and from 2026-10-09.
- **The settlement-parameter page is a check, not a source.** The exchange's daily settlement parameters
  (`http://www.gfex.com.cn/gfex/rjscs/ywcs.shtml`) list each contract's speculative margin, but the data come
  from a POST-only endpoint whose response carries a server timestamp, so they cannot be cited with a stable content
  hash. They are used only to check every margin record day by day; gap evidence summarises what they showed. They do
  not publish the price band or a one-sided-market flag.
- **General months — GFEX's delivery ladder.** The product-level margin is the one shared by the product's general
  contract months. A contract is left out once the delivery-ladder margin applies, judged for the **next** trading day
  because a new standard is collected from the preceding settlement (风险管理办法 art. 9): for industrial silicon and for
  lithium carbonate contracts before LC2512 from the **15th trading day** of the month before delivery (10%; 20% in the
  delivery month; product rules art. 13); for LC2512 and later, polysilicon, platinum and palladium from the **10th
  trading day** (lithium carbonate art. 13 as revised 2024-12-06, applying to LC2512 and later contracts only; polysilicon,
  platinum and palladium art. 12). If the month before delivery has fewer trading days, no boundary is invented.
  Contracts on their listing day are left out, except on a product's first day where the listing notice sets the same
  ordinary margin. A `verified` margin record is made **only where every remaining contract equals the notice
  standard**; because no independent one-sided-market flag is available, days where they differ or sit above it are
  known gaps, not silently discarded contracts, and no temporary raise is recorded.
- **Bands.** The record holds the ordinary general-month band; delivery-month exceptions, one-sided-market widening and
  the doubled listing-day band are not encoded (polysilicon's 14% listing-day band is not a record; its ordinary 7%
  starts on the listing day). Bands are `single-source`: the value and date come from the notice only, because the
  settlement parameters do not publish the band; restoration dates are cross-checked against the return of the margins.
  For platinum and palladium no notice giving the band in force from listing was located, so their first weeks are
  gaps rather than the lowest contract-level value.
- **Sessions are gaps.** The 2024 trading management rules give the three day-session segments and the call-auction
  rules for products with and without a night session, but leave the night-session product list to separate notices.
  No dated chain giving each product's night-session status and hours over the window was located, so all six<!-- docnum:products.GFEX.no_sessions --> products
  have a session gap and neither a night session nor its absence is asserted.
- **Sources.** 28 web.archive.org `id_` copies of gfex.com.cn pages: notices (`hash_kind: text`), the product rules
  (current and earlier versions), the risk-management rules and the settlement rules, and three PDF / DOCX rule
  attachments (`hash_kind: bytes`; quotes are from the text layer). Rule texts carry no publication stamp in the source
  (`date: null`); `published_at` is the notice date.
- **Gaps.** `known_gaps.yaml` declares 60 (G-0285..G-0344); queries inside them raise `KeyError` (`OUT_OF_COVERAGE` in
  `resolve()`). The band gap usually starts one trading day after the margin gap. Three kinds: 36 windows with no
  complete dated notice chain (the settlement parameters changed, but are not a source), 19 windows where the remaining
  general months did not all equal the notice standard, and 5 session gaps.
  - Lithium carbonate (G-0285..G-0300): margin [2024-01-01, 2024-02-07), [2024-04-29, 2024-09-27), [2025-09-29,
    2025-12-30) and [2026-02-12, 2026-09-29), bands one trading day later; seven short non-uniform margin windows (one or two
    trading days) in 2025-07 → 08 and 2026-01 → 02; session [2024-01-01, open).
  - Palladium and platinum (G-0301..G-0310, G-0325..G-0334): margin [2025-11-27, 2025-12-30), [2026-01-13, 2026-02-05),
    [2026-02-12, 2026-03-24) and [2026-04-29, 2026-07-03), bands one trading day later, plus one non-uniform margin
    window around the 2026 New Year (palladium 2025-12-30, platinum [2025-12-30, 2026-01-05)); session [2025-11-27, open).
  - Polysilicon (G-0311..G-0324): margin [2025-09-29, 2025-12-30) and [2026-04-29, 2026-09-29), bands one trading day
    later; nine short non-uniform margin windows in 2025-07 → 09 and 2026-04 (PS2605 kept 15% until 2026-04-14 while the
    other general months were at 13%); session [2024-12-26, open).
  - Industrial silicon (G-0335..G-0344): margin [2024-01-01, 2024-02-07), [2024-04-29, 2024-06-06), [2025-09-29,
    2025-12-30) and [2026-02-12, 2026-09-29), bands one trading day later; one non-uniform margin day 2025-07-22; session
    [2024-01-01, open).
- **Exchange fees (2026.11.07)**, 101<!-- docnum:records.GFEX_fees --> records (all `single-source`, 80<!-- docnum:records.GFEX_fees.selector --> with a contract selector) and 67 gaps (G-0446..G-0512,
  49 with a contract selector), from 2024-01-01 (polysilicon from 2024-12-26, platinum and palladium from 2025-11-27).
  Same rules as the SHFE fee subsections, speculative only: `trans_fee_rate` (opening and closing earlier positions) and
  `close_today_fee_rate` (日内平今仓); every GFEX fee in the window is a share of turnover. **Values and dates come from
  notices**, as for margins: the listing notices (industrial silicon and polysilicon "成交金额的万分之一", lithium carbonate
  "成交金额的万分之零点八，平今仓交易暂免收交易手续费"), the 2023-03-30 notice waiving the industrial silicon close-today fee,
  and eight adjustment notices 2024-02-05 → 2026-07-07 that name contracts (selectors by `code`, the rest of the product
  as the complement). A change "自…交易时起" first shows in the settlement parameters on that same trading day. The
  settlement parameters (opening = closing = short-term opening fee on every contract-day, short-term closing = the
  close-today fee) check every listed contract on every trading day; where they changed and no notice was located, the
  contracts concerned are a gap, not a record: lithium carbonate's December 2023 raises (LC2401–LC2411 into 2024), LC2601
  from 2025-11-20, the 2026-01-15 and 2026-09-22 lithium carbonate changes, polysilicon at 5/10000 from 2025-12-29 to
  2026-04-03, the platinum and palladium fee from listing (only PT2606 and PD2606 at 1/10000 from 2026-04-27 to
  2026-06-15 have a notice), and contracts listed after a notice whose own fee chain was not located. All sources are
  web.archive.org copies, so records stay `single-source`.
- `min_holding_days` 0 is `single-source`: inferred from the settlement rules (结算管理办法 art. 46), which compute the
  profit and loss of closing a position opened the same day (平当日仓盈亏), so a `verified` threshold returns
  `UNVERIFIED`; it is not a claim of zero fees or unlimited opening.

## Rule names · Hong Kong equities (XHKG) (2026.11.02)

Data file: `data/hk/equity.yaml`; scope registry `data/hk/scopes.yaml`; known gaps `data/hk/known_gaps.yaml`. Market
`XHKG` (ISO 10383 MIC of the Stock Exchange of Hong Kong), asset class `equity`; ids `hk.<rule>.<scope>.<effective_from>`.
The first market outside mainland China, so it has its own registry directory (`market_prefix` `hk`):
`coverage()`, `gaps_for()` and `contract.resolve()` choose it from the market (`marina_rules.market_prefix_for`:
`XHKG` → `hk`, everything else → `cn`), and `scopes("hk")`, `known_gaps("hk")`, `capabilities("hk")` read it directly.
Gap ids use their own namespace `G-HK-NNNN`. **Coverage starts 2010-01-01**; earlier dates are out of scope.

Three scopes. `hk_stock` and `hk_etf` are selected by instrument type alone and exclude each other; only the ETF spread
table needs context (`spread_table`, Context keys above):

- `hk_stock` — ordinary shares on the Main Board and GEM, including H shares and red chips.
- `hk_etf` — exchange-traded funds, excluding leveraged and inverse products. For `tick_size_table` it requires
  `spread_table`: `part_a` before 2020-06-01, `part_d` from 2020-06-01 (`rule_asserts`); `part_b` is a contradiction.
- `hk_etf_part_b` — the same ETFs when traded on Part B of the Second Schedule (before 2020-06-01 fixed-income and
  currency ETFs; from 2020-06-01 fixed-income ETFs whose manager kept Part B). Requires `spread_table: part_b`; excludes
  `hk_stock` but not `hk_etf`, because it is selected for the spread table only: the same ETF's fees, sessions and VCM
  are asked under `hk_etf` (as A-share `stock` and the board scopes coexist).

Not covered (no scope, no record): REITs, derivative warrants, callable bull / bear contracts, inline warrants, equity
warrants and rights, debt securities, leveraged and inverse products. Board lot is not recorded; the spread table
(`tick_size_table`, below) is recorded for shares and ETFs.

New rules (amounts are fractions of the consideration unless a `unit` is given):

| rule | value | meaning |
|---|---|---|
| `transaction_levy_each_side` | fraction | SFC transaction levy on the consideration, charged separately to buyer and seller (rounded to the nearest cent). |
| `afrc_levy_each_side` | fraction | AFRC transaction levy on the consideration, charged separately to buyer and seller (rounded to the nearest cent). |
| `trading_fee_each_side` | fraction | Exchange trading fee on the consideration, charged to each side (rounded to the nearest cent). |
| `settlement_fee_each_side` | `{rate, min, max}` + `unit: HKD` | CCASS stock settlement fee per side of an ordinary, non-crossed Exchange Trade: `rate` × gross value, floored at `min` and capped at `max` (HKD; `null` = no floor / cap). Charged to clearing participants. |
| `trading_tariff_per_trade` | number + `unit: HKD` | Exchange trading-system tariff on each purchase or sale transaction. `0` = removed (a sourced fact, not a default). |
| `settlement_cycle_days` | integer | settlement days from trade date to scheduled CCASS settlement between Exchange Participants and the clearing house (T+2 = `2`; non-settlement days do not count). Client terms may differ. |
| `tick_size_table` | list of `{gt \| ge, le, tick}` + `unit: HKD` | Ordered minimum price-increment bands: a price p falls in the band with `gt` < p ≤ `le` (the first band has `ge` instead, `ge` ≤ p ≤ `le`, so it includes the lowest permissible price), and `tick` is the increment in the stated currency. Bands meet end to end (each `gt` equals the previous `le`; checked at load). Not `tick_size`: it has no tick family and `tick_size()` does not read it. |
| `closing_auction_limit_pct` | fraction | Symmetric outer CAS order-price limit as a fraction of the CAS reference price, conditional on CAS eligibility (the value describes CAS securities only). An intraday band, not a daily price limit: `limit_price()` does not use it. |
| `vcm_trigger_pct` | `{tier: fraction}` | Tier-specific fractional deviation from the last automatch traded price five minutes earlier that triggers a cooling-off period. A security in no listed tier is not subject to the VCM; tier membership on the trade date is the caller's (Marina stores no index constituents or VCM lists). |
| `investor_compensation_levy_each_side` | fraction | Investor Compensation Fund levy as a fraction of consideration charged separately to buyer and seller; zero denotes a sourced suspension. In [0, 1); checked at load. |
| `opening_auction_limit_pct` | fraction | Symmetric outer POS at-auction limit-order price band as a fraction of the POS reference price; narrower executable-order limits remain in notes. In (0, 1); checked at load (as is `closing_auction_limit_pct`). An intraday band, not a daily price limit: `limit_price()` does not use it. |
| `short_sale_price_test` | `{restriction, duration}` | Standing short-sale price test in continuous trading; auction-specific floors and exemptions are stated in notes. Exactly these two keys, each one of the values below (no `none`); checked at load for market `XHKG`. The same rule name has a different shape for US equities (US section); the loader checks each market's shape. Describes designated securities for short selling only; the designation and exemption lists are the caller's (Marina stores none). |
| `order_spread_limit` | `{max_spreads, wider_pct, reference}` | Passive-side CTS limit-order quotation boundary: `max_spreads` spread steps from `reference`, or, where `wider_pct` is set, the wider of that and the `wider_pct` alternative; empty-book and first-quotation fallbacks are specified in notes. Continuous trading only: auction orders are excluded (see `opening_auction_limit_pct` / `closing_auction_limit_pct`). Exactly these keys, each as below; checked at load, for market `XHKG` only. Not a daily price limit: `limit_price()` does not use it. |
| `order_price_multiple_limit` | `{max_multiple, reference}` | Exclusive upper and reciprocal lower multiplicative order-price thresholds; reject P >= N*R or P <= R/N when the prescribed reference is available (N = `max_multiple` > 1, R = the `reference` price; equality at either threshold is rejected). Exactly these two keys; checked at load, for market `XHKG` only. Not a daily price limit: `limit_price()` does not use it. |

Values of `short_sale_price_test` (Hong Kong):

| field | value | meaning |
|---|---|---|
| `restriction` | `not_below_best_ask` | Ordinary short-sale order price must be at or above the current best ask in continuous trading. |
| `restriction` | `exempt` | Eligible ETF short sales are exempt from the price tick test for all participants; designation, coverage and order-type requirements remain. |
| `duration` | `always` | The restriction or exemption is standing and requires no price-decline trigger; it does not mean trading is permitted in every session. |

Fields of `order_spread_limit` and `order_price_multiple_limit`:

| field | value | meaning |
|---|---|---|
| `max_spreads` | positive integer | Number of spread steps in the spread component (24); it is not an unconditional maximum distance once `wider_pct` is set. A spread is the minimum price change of the security's applicable spread table (`tick_size_table`) on the date. |
| `wider_pct` | `null` \| fraction in (0, 1) | Percentage alternative to `max_spreads`, as a fraction of the reference price: the boundary is whichever of the two is wider (the lower price below the reference, the higher above it), the percentage result rounded to a valid spread (rounded up below the reference, rounded down above it). `null` = spread component only. |
| `reference` (`order_spread_limit`) | `same_side_best_or_rule_fallback` | Current best bid for buys or best ask for sells when that side exists; otherwise the side-specific extreme of opposite quote, previous close and day low/high, with last-opposite-quote fallback when both queues are empty; first CTS quotations use previous close. |
| `max_multiple` | number > 1 | N in the multiplicative check. |
| `reference` (`order_price_multiple_limit`) | `nominal_or_previous_close_for_opening` | Rule 505A nominal price, except the first quotation governed by Rule 503 uses previous closing price; this is a legal-case selector, not a caller-selected reference. |

VCM tier keys (`vcm_trigger_pct`):

| key | securities |
|---|---|
| `hsi_hscei_constituents` | Constituents of the Hang Seng Index or Hang Seng China Enterprises Index (the original 2016 stock universe). |
| `hsci_largecap_constituents` | Constituents of the Hang Seng Composite LargeCap Index. |
| `hsci_midcap_constituents` | Constituents of the Hang Seng Composite MidCap Index. |
| `hsci_smallcap_constituents` | Constituents of the Hang Seng Composite SmallCap Index. |
| `vcm_eligible_etfs` | ETFs on the effective HKEX VCM list under the quarterly turnover / listing-age entry and retention criteria in ETP/001/22; excludes leveraged and inverse products. |

Existing rules with their usual meaning: `stamp_duty_buy` / `stamp_duty_sell` (ad valorem duty on the bought / sold
contract note), `price_limit_pct`, `session_schedule`, `min_holding_days`.

**Verification.** `verified` only where two independent publishers support value and date (Inland Revenue Department /
GovHK / the Government's press release on one side, HKEX on the other). HKEX and HKSCC are one group and count as one
publisher; a fee resting on HKEX / HKSCC texts alone is `single-source`; SFC texts available only as archived copies do
not count as a second publisher. 6<!-- docnum:records.XHKG.verified --> records are `verified` (stamp duty), 69<!-- docnum:records.XHKG.single-source --> `single-source` (the spread table,
closing-auction, VCM, pre-opening, short-selling, quotation-spread and multiple-check records rest on HKEX texts alone;
an HKEX circular stating that the SFC approved a rule change is not a second publisher's text; the Investor Compensation levy
records add a Government announcement, but the SFC's original 2005 exemption notice was not obtained). Many records have `published_at: null` (fee pages and FAQs carry no publication stamp), so `as_of`
queries on them are `UNKNOWN_PUBLICATION`.

Timelines (`hk_stock` and `hk_etf` share every fee record's value and sources unless stated):

- **Stamp duty**, both sides: 0.1% (record from 2001-09-01) → **0.13% from 2021-08-01** → **0.1% from 2023-11-17**
  (`hk_stock`; the 2021 and 2023 changes `verified`). The computed duty is rounded **up** to HKD 1 (notes); the
  consideration is not rounded up to HKD 1,000 in this window. `hk_etf`: **0 from 2015-02-13**, the statutory waiver for
  all ETFs (`verified`); before it the duty depended on the fund (G-HK-0002 / G-HK-0003).
- **SFC transaction levy**: 0.004% (record from 2006-12-01) → 0.003% from 2010-10-01 → 0.0027% from 2014-11-01.
- **AFRC transaction levy**: 0.00015% from 2022-01-01. The levy did not exist before; there is no record and no gap
  before commencement (as for a product before its listing day), so a query for 2021 is `OUT_OF_COVERAGE` without a gap id.
- **Trading fee** 0.005% → **0.00565% from 2023-01-01**; **trading tariff** HKD 0.50 per trade → **0 from 2023-01-01**.
  The pre-2023 values are stated by the 2022 circular as the existing structure; their original start was not located,
  so those records start at the coverage floor.
- **Settlement fee** `{rate: 0.00002, min: 2, max: 100}` → **`{rate: 0.000042, min: null, max: null}` from 2025-06-30**.
  Crossed trades (half the rate, floor and cap; 0.0021% from 2025-06-30) and eligible ETF market-maker trades (0.002% /
  0.001% crossed from 2025-06-30) differ and are in `notes`, not encoded; so are SI transactions.
- **Settlement cycle** T+2 and **same-day resale** (`min_holding_days` 0), both from the coverage floor, `single-source`:
  T+2 from the HKEX operations FAQ (ETPs also from the ETP trading-arrangements leaflet); day trading from the Stock
  Connect investor book (Southbound investors may day-trade Hong Kong stocks), applied to ETFs by analogy with HKEX's
  "ETFs trade like stocks". Neither permits naked short selling.
- **No daily price limit**: `price_limit_pct` is `unlimited` from 2010-01-01 for both scopes (`single-source`): HKEX states
  that securities listed on the Exchange are not subject to trading bands, and its 2016 announcement says the Volatility
  Control Mechanism must not be confused with the daily price limits of some markets. `limit_price()` returns `None`, as for
  A-share `unlimited` scopes. The **VCM** (from 2016-08-22, a cooling-off period on individual stocks) and the **closing
  auction's ±5% band** around the reference price are intraday mechanisms, recorded separately as `vcm_trigger_pct` and
  `closing_auction_limit_pct` (below), as is the pre-opening session's ±15% band (`opening_auction_limit_pct`, from
  2020-10-19); none changes `price_limit_pct` or `limit_price()`. The start is truncated at the
  coverage floor (no earlier text was cited).
- **Spread table** (`tick_size_table`, `hk_stock`, Part A of the Second Schedule, HKD; the same numbers apply to other
  quotation currencies, not recorded): from the coverage floor the 11-band table restated by HKEX's 2024 consultation
  (previous reform 2006-07-24; continuity to 2010 is an inference) → **phase 1 from 2025-08-04** (over 10 to 20: 0.02 →
  0.01; over 20 to 50: 0.05 → 0.02, a new band) → **phase 2 from 2026-08-03** (over 0.50 to 10: 0.01 → 0.005, merged with
  over 0.25 to 0.50). Every share table runs from 0.01 to 9,995. ETFs were excluded from both phases (ETF tables below).

  | price band (HKD) | to 2025-08-04 | 2025-08-04 | 2026-08-03 |
  |---|---|---|---|
  | 0.01 – 0.25 | 0.001 | 0.001 | 0.001 |
  | over 0.25 – 0.50 | 0.005 | 0.005 | 0.005 |
  | over 0.50 – 10 | 0.01 | 0.01 | 0.005 |
  | over 10 – 20 | 0.02 | 0.01 | 0.01 |
  | over 20 – 50 | 0.05 | 0.02 | 0.02 |
  | over 50 – 100 | 0.05 | 0.05 | 0.05 |
  | over 100 – 200 / 500 / 1,000 / 2,000 / 5,000 / 9,995 | 0.1 / 0.2 / 0.5 / 1 / 2 / 5 | same | same |

- **ETF spread tables** (`tick_size_table`, HKD, context `spread_table`): `hk_etf` **Part A** (the shares' 11-band table
  above) from the coverage floor to 2020-06-01 → **Part D from 2020-06-01** (ETP/004/20 of 2020-05-18; the current
  Second Schedule restates it; unchanged by the 2025 / 2026 share reductions, which exclude ETPs). `hk_etf_part_b`
  **Part B** from the coverage floor, open-ended: one band, HKD 0.05 from 0.50 to 9,999.95 (`{ge: 0.5, le: 9999.95,
  tick: 0.05}`; prices below 0.50 are outside it). Before 2020-06-01 the undated ETP trading-arrangements leaflet puts
  ordinary ETPs on Part A and fixed-income and currency ETPs on Part B; from 2020-06-01 Part B remains an option only for
  fixed-income ETFs at the manager's preference. Starts at the coverage floor are truncations; continuity is a
  single-publisher inference. Which Part an ETF used on a date is the caller's; Marina does not infer it.

  | price band (HKD) | Part D (from 2020-06-01) |
  |---|---|
  | 0.01 – 1 | 0.001 |
  | over 1 – 5 | 0.002 |
  | over 5 – 10 | 0.005 |
  | over 10 – 20 | 0.01 |
  | over 20 – 100 | 0.02 |
  | over 100 – 200 / 500 / 1,000 / 2,000 / 9,999 | 0.05 / 0.1 / 0.2 / 0.5 / 1 |

- **Closing auction price limit** (`closing_auction_limit_pct`, both scopes): **±5% of the CAS reference price from
  2016-07-25**, unchanged since (the 2016 rule and briefing already state ±5%; the 2017 phase-2 amendment keeps it). The
  reference price is the median of five nominal-price snapshots taken at 15-second intervals from 15:59:00 to 16:00:00;
  the band applies to order input 16:01–16:06, after which a possibly tighter band between the lowest ask and highest bid
  at 16:06 applies (in `notes`). No reference price → no CAS price limit that day. All ETFs were CAS securities from phase
  1; shares were phased in until 2019-10-08 (the value describes CAS securities only). No record and no gap before
  2016-07-25 (the mechanism did not exist).
- **VCM trigger** (`vcm_trigger_pct`): `hk_stock` **`{hsi_hscei_constituents: 0.1}` from 2016-08-22** (at most one
  trigger per stock per session) → **`{hsci_largecap_constituents: 0.1, hsci_midcap_constituents: 0.15,
  hsci_smallcap_constituents: 0.2}` from 2020-05-11** → same fractions from **2021-03-29**, when multiple triggers per
  session were allowed (a separate record so the notes match the mechanism). `hk_etf` **`{vcm_eligible_etfs: 0.05}` from
  2022-05-03**; ETFs were outside the VCM before, so there is no record and no gap. The reference is the last automatch
  traded price five minutes earlier; a five-minute cooling-off period restricts trading to the same band; no monitoring in
  POS or CAS, the first 15 minutes of the morning and afternoon sessions, or the last 20 minutes of the final session (in
  `notes`). The VCM has not been extended to the closing auction.
- **Investor Compensation Fund levy** (`investor_compensation_levy_each_side`, both scopes, secondary-market ETF units
  included): **0 from 2005-12-19**, when the SFC suspended the levy (unsuspended rate 0.002% per side, `0.00002`, rounded
  to the nearest cent; in `notes`); `published_at` 2005-11-11, the SFC exemption notice's date as reported by HKEX's
  CT/134/19 (the notice itself was not obtained). A same-value record from **2020-01-01**, when the suspension /
  reinstatement trigger levels of the fund's net assets rose from HKD 1.4 billion / 1 billion to HKD 3 billion / 2
  billion without affecting the suspension in force. The suspension lasts until the SFC publishes a termination notice,
  and reinstatement cannot take effect earlier than two months after it; no reinstatement was found before 2026-11-04.
- **Pre-opening price limit** (`opening_auction_limit_pct`, both scopes): **±15% from 2020-10-19** (POS enhancement,
  covering all equities and ETFs), the first-stage outer band for at-auction limit orders 09:00–09:15 around the POS
  reference price: the previous close, adjusted on ex-dates. ETFs on their listing day use the pre-listing NAV per unit as
  reference; ordinary IPO shares and securities resuming from suspension have no first-stage check (in `notes`). From
  09:15 to the random match (at the latest 09:22) new executable orders must lie between the lowest ask and highest bid
  recorded at 09:15 (the inner band, in `notes`; not encoded). A same-value record from **2026-11-02**, when the
  additional quotation check tightened from nine to five times the nominal price; the 15% band did not change. Before
  2020-10-19 the old POS had no fixed price range (only the nine-times rule): known gaps G-HK-0005 / G-HK-0006, not a
  value.
- **Short-selling tick rule** (`short_sale_price_test`): `hk_stock` `{restriction: not_below_best_ask, duration:
  always}` — a short sale of a designated security may not be made below the best current ask in continuous trading
  (Rule 563D, Eleventh Schedule (15)) — from the coverage floor (a truncation: the start of the regime was not
  established; HKEX stated the rule in 2001), with same-value records from **2017-07-24** (short-sale input in the closing
  auction at or above the CAS reference price), **2020-10-19** (input in the pre-opening session at or above the POS
  reference price) and **2023-06-19** (Dual Counter Market Maker short selling exempt from all three floors); the
  auction floors and the market-maker, index-arbitrage and hedging exemptions are in `notes`. `hk_etf` `{restriction:
  exempt, duration: always}` from **2002-03-25** (all ETFs exempt from the tick rule for all participants, HKEX's
  2002-03-28 status report; `published_at` null, the report is later than the start), with same-value records from
  **2017-07-24**, **2020-10-19** (CAS / POS input, still exempt) and **2024-11-01** (securities market makers may enter
  ETF market-making orders in POS and CAS). `exempt` lifts the price test only: designation, covering and order-type
  requirements remain, and naked short selling is prohibited (SFO s. 170(1)). Which securities are designated for short
  selling on a date is the caller's.
- **Quotation spread limit** (`order_spread_limit`, both scopes, `reference` `same_side_best_or_rule_fallback`): **24
  spreads from 2005-07-04** (eight → twenty-four spreads; HKEX's 2005-06-29 announcement and the rule-amendment register:
  a sourced start before the coverage floor, continuity to later restatements a single-publisher inference), `wider_pct`
  null → `hk_etf` **from 2023-03-20** the wider of 24 spreads or 3.5% (`wider_pct` 0.035; the dual-structure price limit
  for exchange traded products, ETP/001/23) → `hk_stock` **from 2025-08-04** the wider of 24 spreads or 5% (`wider_pct`
  0.05; introduced with the first minimum-spread reduction, LSD/030/2025, for all price bands). Under Rules 506A / 507A a
  limit buy may go down to the lower of 24 spreads or the percentage below the current bid (the percentage result rounded
  up to a valid spread), and a limit sell up to the higher of 24 spreads or the percentage above the current ask (rounded
  down). With both queues present a buy is bounded below by the best bid and above by the best ask, a sell above
  by the best ask and below by the best bid; the missing-queue and first-quotation fallbacks, the waiver of Rule 504 and
  the different enhanced / special limit order boundaries are in `notes`. Spreads are counted on the security's own spread
  table (an ETF on its Part A, B or D). Auction orders are excluded (Rule 505). The 2026-11-02 pre-trade reform did not
  change `max_spreads` or `wider_pct`.
- **Order-price multiple check** (`order_price_multiple_limit`, both scopes, `reference`
  `nominal_or_previous_close_for_opening`): reject a price P ≥ N × R or P ≤ R / N (both equalities rejected; not ±N%),
  where R is the nominal price (Rule 505A; POS: IEP, else previous close; CTS: last trade or previous close, replaced by a
  higher bid or a lower ask; CAS: IEP, else CAS reference price) or, for the opening quotation (Rule 503), the previous
  close. Applies in CTS and to priced at-auction limit orders in POS and CAS; unmatched POS at-auction limit orders are
  carried into CTS only if they pass it (Rule 501I). **N = 9 from the coverage floor** (a truncation: HKEX's 2008
  consultation describes the nine-times rule as an existing control; its original start was not found) → **N = 5 from
  2026-11-02** (pre-trade controls enhancements phase 1, Rules 501I, 503 and 505A; LSD/072/2026 of 2026-10-26 gives the
  effective date, CT/159/26 announced the launch, the rule-amendment register confirms it). Structured products keep nine
  times (outside both scopes). Phase 1 changed no other market-wide price or quantity parameter.

`session_schedule` (`hk_stock` only; Hong Kong time, ordinary full trading day):

| from | `open_call` | `continuous` | `close_call` |
|---|---|---|---|
| 2010-01-01 | 09:30–09:50 | 10:00–12:30, 14:30–16:00 | `null` |
| 2011-03-07 | 09:00–09:20 | 09:30–12:00, 13:30–16:00 | `null` |
| 2012-03-05 | 09:00–09:20 | 09:30–12:00, 13:00–16:00 | `null` (to 2016-07-25) |
| 2019-10-08 | 09:00–09:20 | 09:30–12:00, 13:00–16:00 | 16:01–16:10 |
| 2020-10-19 | 09:00–09:22 | 09:30–12:00, 13:00–16:00 | 16:01–16:10 |

- `open_call` is the pre-opening session's window in which auction orders may be entered, **up to the start of
  matching** (order input and pre-order matching / no-cancellation periods); order matching and the blocking period up
  to the open are excluded. Since 2020-10-19 matching starts randomly between 09:20 and 09:22; 09:22 is the latest end.
- `close_call` is the closing auction's **input window 16:01–16:10**: the reference-price fixing period 16:00–16:01 accepts
  no orders, and the auction closes randomly between 16:08 and 16:10 (in `notes`).
- Not modelled: half-day trading (Christmas, New Year and Lunar New Year eves), severe-weather trading (from 2024-09-23)
  and halts.
- The closing auction was phased in 2016-07-25 / 2017-07-24 for eligible securities only, so one schedule cannot describe
  all of `hk_stock` until it covered all equities on 2019-10-08: that window is gap G-HK-0001. `hk_etf` has no session
  record (G-HK-0004; rechecked in the second batch, still open).

**Gaps.** `data/hk/known_gaps.yaml` declares 6; queries inside them raise `KeyError` (`OUT_OF_COVERAGE` with the gap id in
`resolve()`):

- G-HK-0001 `hk_stock` / `session_schedule` [2016-07-25, 2019-10-08): closing-auction phase-in, CAS and non-CAS stocks in
  one scope. Phase 1 (2016-07-25): HSCI LargeCap and MidCap constituents, H shares with Mainland-listed A shares, all
  ETFs; phase 2 (2017-07-24): plus HSCI SmallCap constituents; all equities from 2019-10-08.
- G-HK-0002 / G-HK-0003 `hk_etf` / `stamp_duty_buy` / `stamp_duty_sell` [2010-01-01, 2015-02-13): before the all-ETF
  waiver some ETFs were taxed and others remitted (26 of 124 still taxed in 2015); no single rate covers the scope.
- G-HK-0004 `hk_etf` / `session_schedule` [2010-01-01, open): no complete, unambiguous ETF schedule history (the 2011 and
  2012 reforms limited extended morning trading to two designated ETFs, and the Rules still allow designation; no dated
  end of the distinction was found). POS and the all-ETF closing auction from 2016-07-25 are dated, but a partial schedule
  cannot fill the rule.
- G-HK-0005 / G-HK-0006 `hk_stock` / `hk_etf` / `opening_auction_limit_pct` [2010-01-01, 2020-10-19): the old
  pre-opening session (all securities, ETFs included) had "No fixed price range (except 9-times rule)" (HKEX's 2019
  consultation, Appendix 1). The nine-times quotation restriction is not a symmetric percentage band around a reference
  price, so the rule cannot encode it; 0, `unlimited` or 0.15 would each be wrong. (The nine-times check itself is
  recorded separately as `order_price_multiple_limit`.)

**Not yet encoded** (researched, no records):

- **Designated securities and per-security exemptions** (encoded: `short_sale_price_test`): the list of securities
  designated for short selling, the Commission-approved Market Making Securities, and which participants and accounts
  qualify for the market-maker, index-arbitrage, stock-futures, options and structured-product hedging exemptions are
  per-security, per-participant facts; Marina stores no list (the caller's, as for VCM tiers).
- **Statutory exceptions to the naked short-selling ban** (SFO s. 170 and its subsidiary legislation): described in
  `notes` only; not encoded.
- **Spread counting across price bands** (encoded: `order_spread_limit`): Rule 101 defines a spread by the Second
  Schedule, but no text located states how 24 spreads are counted when the range crosses a band boundary of the spread
  table; multiplying 24 by the starting tick is not established. The caller counts on `tick_size_table`.
- **Structured products' nine-times check**: from 2026-11-02 structured products keep N = 9 (Rules 503, 505A); they are
  outside this library's scope, so no record.
- **Maximum order size**: 3,000 board lots per order (raised from 600 with effect from 2007-03-26); not encoded (no rule
  name; board lots are not recorded).
- **Pre-trade controls phase 2** (securities market): no parameters or effective date published as of 2026-11-04; no
  record.
- **T+1 settlement**: HKEX's 2026-10-16 roadmap targets the second half of 2028, subject to market readiness and
  regulatory approval; not implemented, so `settlement_cycle_days` stays 2 (open-ended) and no future record is added.

**Fill checks.** `marina-check` composes A-share rules (tick family, band, stamp duty and transfer fee under scope `stock`)
and does not support Hong Kong: a row with market `XHKG` or scope `hk_stock` / `hk_etf` / `hk_etf_part_b` is reported as
`MARKET_UNSUPPORTED` and no other check runs on it.

## Rule names · US equities (XNYS, XNAS) (2026.11.02)

Data file: `data/us/equity.yaml`; scope registry `data/us/scopes.yaml`; known gaps `data/us/known_gaps.yaml`. Asset
class `equity`; markets are ISO 10383 MICs of the New York Stock Exchange (`XNYS`) and Nasdaq (`XNAS`). Its own
registry directory (`market_prefix` `us`): `market_prefix_for` maps `XNYS`, `XNAS` and `XNYS+XNAS` to `us`, so
`coverage()`, `gaps_for()` and `contract.resolve()` pick it from the market, and `scopes("us")`, `known_gaps("us")`,
`capabilities("us")` read it directly. Gap ids use their own namespace `G-US-NNNN`. **Coverage starts 2010-01-01**;
earlier dates are out of scope.

**Market = the security's primary listing exchange** (as `XSHG` / `XSHE` are for A shares). Two kinds of record:

- Federal and national-plan rules (Section 31, FINRA TAF, settlement, Rule 612, same-day resale, LULD, market-wide
  circuit breakers, the single-stock trading-pause pilot, CAT LLC fees, the Regulation SHO short-sale price test, FINRA's
  pattern-day-trader requirement) are identical on NYSE and Nasdaq and carry market `XNYS+XNAS`, so a query with `XNYS` or `XNAS`
  alone is answered by the same record. Ids `us.<rule>.<scope>.<effective_from>`.
- Exchange rules (`session_schedule`, `extended_hours`) are recorded per exchange, market `XNYS` or `XNAS`, ids
  `us.<rule>.<scope>.xnys|xnas.<effective_from>`. Such a record describes the securities **whose primary listing is
  that exchange**, as traded on that exchange: their trading sessions and opening / closing auctions. Trading of the same
  security on another exchange under unlisted trading privileges (UTP; NYSE's Tape B / C trading of non-NYSE-listed
  securities) is not modelled. A query with `XNYS+XNAS` finds no exchange-rule record (subset matching): the caller
  must name the listing exchange.

Two scopes, selected by instrument type alone (no context keys; they exclude each other):

- `us_stock` — exchange-listed NMS common stocks; ordinary secondary-market transactions.
- `us_etf` — exchange-listed ETFs that are NMS stocks; ordinary secondary-market share transactions, excluding creation
  and redemption baskets.

Not covered (no scope, no record): preferred shares, warrants, rights, closed-end funds, ETNs and other non-ETF
exchange-traded products, OTC equities, options; securities primary-listed on other exchanges (NYSE Arca `ARCX`, NYSE
American, Cboe, …), which is where most ETFs are listed.

New rules:

| rule | value | meaning |
|---|---|---|
| `sec_fee_rate_sell` | fraction | Exchange Act Section 31 transaction fee as a fraction of covered **sell** turnover. Statutorily payable by the exchanges and FINRA to the SEC; brokers commonly pass it on to the seller. Not a registration fee. |
| `finra_taf_sell` | `{per_share, max_per_trade}` + `unit: USD` | FINRA Trading Activity Fee on each sale of a covered equity security: `per_share` × shares sold, capped at `max_per_trade` per trade (USD). A member-level fee; a broker pass-through is not a separately mandated customer charge. |
| `min_quote_increment` | `{threshold, at_or_above, below}` + `unit: USD` | Regulation NMS Rule 612 minimum pricing increment for quotations and orders: `at_or_above` for prices ≥ `threshold`, `below` under it (USD). A quotation floor, not a trade-price increment; not `tick_size`. |
| `session_schedule` (US) | `{open_call: null, continuous: [[start, end]], close_call: null, open_cross, close_cross}` | Core continuous-trading hours and instantaneous opening / closing single-price crosses (auctions) at `open_cross` / `close_cross` (`HH:MM`, Eastern time); null call windows mean no separate call-auction session. Per exchange (market = primary listing exchange). |
| `extended_hours` | `{pre_market: [start, end], post_market: [start, end], overnight?: [start, end], overnight_start_weekdays?: [day, …]}` | Pre-market and post-market continuous-trading intervals on the named exchange, Eastern time, each half-open `[start, end)`. Optional `overnight` is a half-open Eastern-time interval that starts on the previous calendar day of its trade date; an end earlier than the start is on the next calendar day. `overnight_start_weekdays` names the evenings on which such a session starts (no session starts on an evening not listed). |
| `luld_band` | `{hours: [start, end], tier_1: [bracket, …], tier_2: [bracket, …]}` + `unit: USD` | Tier-specific intraday Limit Up-Limit Down price-band parameters: per price bracket (`gt` \| `ge` lower bound, `lt` \| `le` upper bound, USD; a missing bound = from 0 / unbounded) the percentage parameter `pct`, optional absolute cap `abs_cap` (the band is the lesser of `abs_cap` and `pct` × reference price) and `doubled`, the windows in which the parameters are doubled; `hours` = the Plan's operating hours. The brackets of a tier cover every positive price exactly once (checked at load). The tier (and a leveraged ETP's ratio) is the caller's. Not a daily price limit. |
| `luld_band_overnight` | `{hours, start_weekdays, phase, static, pct, reference_prices, minimum_width_by_closing_price, leverage_multiplier_applies_to, lower_price_floor, automatic_trading_pause}` + `unit: USD` | National-plan overnight overlay for both tiers, separate from and never a substitute for daytime `luld_band`. Eastern time; USD prices and widths. `hours`: Half-open Overnight Protected Hours `[21:00, 04:00)`, crossing midnight to the next calendar day. This overlay does not extend XNAS execution past 03:55 or create an XNYS night session. `start_weekdays`: Calendar weekdays on which the interval starts: Sunday through Thursday. A Sunday evening session belongs to Monday's trade date; holiday closures remain subject to the exchange rules in `notes`. `phase`: `1` identifies the initial overnight protections under Amendment 27. No Phase 2 values or implementation date are encoded. `static`: `true` means static overnight bands rather than a rolling five-minute reference price. Corrected or replacement bands may still be transmitted. `pct`: `0.2` is the percentage parameter for both tiers. Each side's width is `max(pct × that side's reference price, minimum dollar width)`. `reference_prices`: The two corporate-action-adjusted reference prices and how they select the lower and upper references; its six keys follow. `reference_prices.closing_price`: `primary_listing_market_official_close` selects the official Closing Price of the primary listing market. This price also selects the minimum-width bracket. `reference_prices.consolidated_price`: `consolidated_last_round_lot_sale` selects the last consolidated round-lot sale at or before the snapshot time. `reference_prices.consolidated_snapshot_et`: `19:30` is the Eastern-time snapshot under temporary Amendment 29. Coverage stops at the exclusive date boundary 2027-02-10, with no automatic reversion to 19:45. `reference_prices.corporate_action_adjusted`: `true` requires corporate-action adjustment of both reference prices. `reference_prices.lower_reference`: `min_of_two` uses the lesser of the two adjusted prices for the lower band. `reference_prices.upper_reference`: `max_of_two` uses the greater of the two adjusted prices for the upper band. `minimum_width_by_closing_price`: Brackets select the minimum dollar width per side from Closing Price: `lt: 1.0` means below USD 1 and `ge: 1.0` means at least USD 1. Their `min_abs_width` values are USD 1 and USD 3 respectively; these are minimum widths, not daytime absolute caps. `leverage_multiplier_applies_to`: A leveraged ETP multiplies both listed parameters, `pct` and `min_abs_width`, by its product leverage ratio. The caller supplies that ratio. `lower_price_floor`: `0.0` floors the calculated lower band at zero. `automatic_trading_pause`: `false` means touching a band does not start an automatic Trading Pause. Regulatory halts remain possible, as described in `notes`. |
| `mwcb_decline_levels` | `{reference, levels: [l1, l2, l3]}` | Market-wide circuit-breaker decline fractions (Levels 1–3) and the index reference used to calculate their thresholds (`reference` values below). Halt durations and cut-off times are in `notes`. |
| `single_stock_pause_pct` | `{<group>: [bracket, …], …, hours: [start, end], lookback_minutes}` + `unit: USD` | Group-specific percentage moves over a rolling lookback that trigger an individual-security trading pause, subject to qualifying-trade filters. Per security group (group keys below) a list of price brackets (`gt` \| `ge` lower bound, `lt` \| `le` upper bound, USD, as for `luld_band`; a group without price brackets is one `{gt: 0.0, pct}`) with the trigger fraction `pct`; `hours` = the monitoring window (Eastern time), `lookback_minutes` = the comparison window. Each group's brackets cover every positive price exactly once (checked at load). Group membership is the caller's; Marina stores no constituents. The pause length and venue-specific trade filters are in `notes`. Not a daily price limit or a LULD band. |
| `cat_fee_per_share` | USD number + `unit: USD` | CAT LLC prospective funding charge in USD per executed equivalent share, per Industry Member buyer or seller executing-broker role: charged once to the CAT Executing Broker for the Buyer and once to the one for the Seller (both roles to the executing broker where an off-exchange report names no Industry Member contra side). An Industry Member fee, not a legally mandated customer charge (brokers may pass it through). Dates are charged transaction months, not invoice dates. |
| `cat_historical_assessment_per_share` | USD number + `unit: USD` | CAT LLC historical-cost assessment in USD per executed equivalent share, per Industry Member buyer or seller executing-broker role; same liable brokers, units and dating as `cat_fee_per_share`, and charged alongside it (a separate rule, not part of it). Not FINRA's own Historical CAT Cost Recovery Assessment. |
| `short_sale_price_test` | `none` \| `{trigger_decline_pct, reference, restriction, duration}` | Federal short-sale price-test regime applicable to covered NMS securities, including trigger, reference price, execution/display restriction and duration. `trigger_decline_pct` is the decline fraction from `reference` (in (0, 1); reaching it triggers the test); `reference`, `restriction` and `duration` take the values below. Exactly these four keys; checked at load (for markets `XNYS`, `XNAS`, `XNYS+XNAS`). Exemptions (short exempt orders) are in `notes`. The Hong Kong rule of the same name has its own shape: see the Hong Kong section. |
| `pattern_day_trader_min_equity` | `{min_equity, day_trades, window_business_days}` + `unit: USD` | Special account-level minimum equity and trade-count criteria for pattern day traders in customer margin accounts: a customer who executes `day_trades` or more day trades within `window_business_days` business days is a pattern day trader and must hold at least `min_equity` (USD) in the account to day trade. `min_equity` > 0, the two counts positive integers, exactly these keys; checked at load. An account rule that applies to margin accounts only (cash accounts are not designated; they remain subject to payment with settled funds), not a per-security holding restriction; the 6% exception, designation on reasonable knowledge and day-trading buying power are in `notes`. |

`reference` values (`mwcb_decline_levels`):

| value | meaning |
|---|---|
| `djia_quarterly_points` | DJIA point thresholds fixed quarterly from the preceding month's average close and rounded to 50 points. |
| `sp500_prev_close` | Daily percentage declines relative to the previous trading day's S&P 500 closing value. |

Values of `short_sale_price_test`:

| field | value | meaning |
|---|---|---|
| (whole value) | `none` | No short-sale price test applies to any security (the former regime, after Rule 10a-1 was removed); locate, delivery, marking and other short-sale requirements remain. |
| `reference` | `prior_close` | The covered security's closing price determined by its primary listing market at the end of regular trading hours on the prior trading day. |
| `restriction` | `above_national_best_bid` | Trading-center policies and procedures must prevent execution or display of a triggered covered short-sale order at or below the current national best bid, except as permitted by Rule 201. |
| `duration` | `rest_of_day_and_next_day` | The restriction applies for the remainder of the trigger day and the following trading day while the national best bid is calculated and disseminated on a current and continuing basis. |

`pattern_day_trader_min_equity` has no `none` value: FINRA removed the special pattern-day-trader requirement with
effect from 2026-06-04, but members may move to the new intraday margin standards one by one until 2027-10-20, so the
interval is a known gap (below), not a `none` record.

Group keys (`single_stock_pause_pct`; membership is the caller's to determine):

| key | meaning |
|---|---|
| `sp500_constituents` | Securities that are constituents of the S&P 500 Index. |
| `russell1000_constituents` | Securities that are constituents of the Russell 1000 Index. |
| `specified_etps` | Exchange-traded products specifically designated for the pilot; only ETFs in the requested scope are included. |
| `other_nms_stocks` | NMS stocks outside both named indices and the designated ETP list. |

The two indices may overlap (both 10%); `other_nms_stocks` excludes all three named groups. An ETF that tracks an index
is not thereby a constituent of it.

Existing rules with their usual meaning: `settlement_cycle_days` (as for Hong Kong: business days from trade date to
regular-way settlement; T+1 = `1`), `min_holding_days`, `price_limit_pct`. `session_schedule` keys `open_cross` /
`close_cross` are optional (see Rule `session_schedule`); US records have no `night` / `day_call`.

**Verification.** `verified` only where two independent publishers support value and date. The SEC's orders and final
rules reproduced by the Federal Register / GPO (govinfo) are one publisher; FINRA, NYSE and Nasdaq are others. An
exchange's own rule filing (even as printed in the Federal Register) and its own notice count as one publisher; CAT
LLC is another publisher, but its fee alerts are cited from archived copies, which keeps a record `single-source`; the
SEC's approval of a FINRA filing and FINRA's own notice count as one publisher. 14<!-- docnum:records.us.verified --> records are `verified` (the T+2 and
T+1 switches, the Section 31 rates from 2010-01-15 and from 2026-04-04, the market-wide circuit-breaker levels from
2013-04-08, the trading-pause thresholds from 2011-08-08 and the Rule 201 short-sale price test from 2011-02-28), 97<!-- docnum:records.us.single-source -->
`single-source`.

Timelines (`us_stock` and `us_etf` share every record's value and sources unless stated):

- **Section 31 fee** (USD per million of covered sales; the value is that ÷ 1,000,000): 25.70 (record from the
  coverage floor; the 2009 start was conditional on appropriations and is not established) → **12.70 from 2010-01-15**
  (`verified`: FINRA's information notice states rate and date, and the SEC's 2010 mid-year order applies 12.70 to sales
  from 1/15/10 to 3/31/10) → 16.90 from 2010-04-01 → 19.20 from 2011-01-21 → 18.00 from 2012-02-21 → 22.40 from
  2012-04-01 → 17.40 from 2013-05-25 → 22.10 from 2014-03-18 → 18.40 from 2015-02-14 → 21.80 from 2016-02-16 → 23.10 from
  2017-07-04 → 13.00 from 2018-05-22 → 20.70 from 2019-04-16 → 22.10 from 2020-02-18 → 5.10 from 2021-02-25 → 22.90 from
  2022-05-14 → 8.00 from 2023-02-27 → 27.80 from 2024-05-22 → **0.00 from 2025-05-14** → **20.60 from 2026-04-04**
  (`verified`: SEC order and FINRA information notice). Each date is the one stated by the SEC order, including
  non-trading days. The conditional fiscal-2012 rate of 15.10 never took effect and has no record; the May 2026
  correction to the 2026 order changes only a sign in its computation appendix, not the rate.
- **FINRA TAF** (`per_share` / `max_per_trade`, USD): 0.000075 / 3.75 (record from the coverage floor; the original
  start was not located) → 0.000090 / 4.50 from 2011-07-01 → 0.000095 / 4.75 from 2012-03-01 → 0.000119 / 5.95 from
  2012-07-01 → 0.000130 / 6.49 from 2022-01-01 → 0.000145 / 7.27 from 2023-01-01 → 0.000166 / 8.30 from 2024-01-01 →
  0.000195 / 9.79 from 2026-01-01 → **0 / 0 from 2026-10-01 to 2027-01-01**: the temporary fee holiday for transactions
  from 2026-10-01 through 2026-12-31 ([SR-FINRA-2026-021](https://www.govinfo.gov/content/pkg/FR-2026-09-23/html/2026-19392.htm)).
  The resumption of the normal rates for January 2027 stated in the filing is not encoded: there is no record and no
  gap from 2027-01-01 (after the coverage window), so a query for 2027 raises `KeyError`. Values come from FINRA's
  official Schedule A revisions; exemptions in Schedule A Section 1(b)(2) and the execution-price-below-fee exemption
  are not modelled.
- **Settlement cycle**: T+3 (record from 1995-06-07, as recalled by the SEC's 2017 final rule) → **T+2 from
  2017-09-05** → **T+1 from 2024-05-28**, both changes `verified` (SEC final rules and FINRA notices 17-19 / 24-04).
  These are the compliance dates, not the rules' legal effective dates (2017-05-30, 2023-05-05). Rule 15c6-1 exceptions
  and expressly agreed alternative settlement are excluded.
- **Same-day resale** (`min_holding_days` 0) from the coverage floor, `single-source`: an inference from FINRA's
  recognition of same-day purchases and sales. Pattern-day-trader margin requirements (`pattern_day_trader_min_equity`,
  below) and cash-account settled-funds constraints are account rules, not a security-level holding period.
- **Rule 612** `{threshold: 1.0, at_or_above: 0.01, below: 0.0001}` from its compliance date **2006-01-31**. The 2024
  amendments (a half-cent increment for stocks with a time-weighted average quoted spread of at most USD 0.015) were
  legally effective 2024-12-09, but SEC exemptive orders deferred compliance to the first business day of November 2027
  ([2026 order](https://www.govinfo.gov/content/pkg/FR-2026-06-15/html/2026-11997.htm)), outside the window: not
  encoded. Exemptive retail programs and the 2016–2018 stock-by-stock Tick Size Pilot are outside this baseline.
- **Limit Up-Limit Down** (`luld_band`, `single-source`; the Plan text is in the SEC's
  [2012 approval](https://www.govinfo.gov/content/pkg/FR-2012-06-06/html/2012-13653.htm)). Brackets by reference
  price, both tiers: above USD 3 — Tier 1 5%, Tier 2 10%; USD 0.75 to 3.00 inclusive — 20%; below USD 0.75 — the lesser
  of USD 0.15 and 75%. Tier 1 = S&P 500 and Russell 1000 stocks and designated ETPs, Tier 2 = other NMS stocks; a Tier 2
  leveraged ETP's parameters are multiplied by its leverage ratio (both the caller's to apply). Phase-in from
  **2013-04-08** by batches of securities: known gaps G-US-0005 / G-US-0006 → all NMS securities from **2013-12-08**
  (the calendar date stated by the SEC, a Sunday), hours 09:30–15:45, doubled 09:30–09:45 and 15:35–15:45 → hours to
  **16:00 from 2014-02-24**, doubled 09:30–09:45 and 15:35–16:00 → **2020-02-24** (Amendment 18 in operation; the 2019
  approval that made the Plan permanent does not date the cutover): no opening doubling, and no closing doubling for
  Tier 2 above USD 3; the other brackets stay doubled 15:35–16:00. Before 2013-04-08 there is no record and no gap (the
  Plan did not exist). The 15-second limit state, the five-minute pause, reference-price computation and reopening
  are in `notes`; from 2026-12-06 the separate overnight overlay below leaves these daytime values unchanged.
- **Overnight Limit Up-Limit Down** (`luld_band_overnight`, both scopes, `single-source`): announced Phase 1
  from **2026-12-06** through **2027-02-09**, protected hours 21:00–04:00. Static bands use 20% and minimum
  widths of USD 1 / USD 3 below / at or above USD 1 Closing Price, the two adjusted reference prices, the
  temporary 19:30 snapshot, leverage adjustment and zero floor described above; touching a band does not
  automatically pause trading. This is an overlay, never a substitute for daytime `luld_band`, including for
  XNYS-listed securities trading at centers that operate overnight. The SEC temporary order expires on
  2027-02-10; its intraday cutoff is unspecified, so that date and later dates are gaps G-US-0016 / G-US-0017.
  <!-- overnight-date-convention -->
  Queries for `luld_band_overnight` use the **trading date**, not the calendar date on which the session starts.
  The last covered trading date is **2027-02-09**: the session starts on **2027-02-08 at 21:00 ET**
  and ends on **2027-02-09 at 04:00 ET**. Trading date **2027-02-10** is outside coverage.
  <!-- /overnight-date-convention -->
- **Market-wide circuit breakers** (`mwcb_decline_levels`): `{reference: djia_quarterly_points, levels: [0.1, 0.2,
  0.3]}` from the coverage floor (the old regime's start was not located; `single-source`; Level 1 halts one hour before
  14:00, 30 minutes 14:00–14:30, none after; Level 2 two hours before 13:00, one hour 13:00–14:00, the rest of the day
  after; Level 3 the rest of the day) → **`{reference: sp500_prev_close, levels: [0.07, 0.13, 0.2]}` from 2013-04-08**
  (`verified`: Nasdaq and NYSE notices and guidance): Levels 1 and 2 halt for 15 minutes only before 15:25, each once a
  day; Level 3 ends the day at any time. Date-qualified notes add FINRA Rule 6121.02's requirement from
  2026-12-06 to halt until 4:00 a.m. Eastern Time or later on the following trading day, preventing the
  intervening overnight session from reopening. Nasdaq and NYSE filings contain corresponding wording;
  their separate coordinated implementation notices were not found. Decline levels are unchanged, and
  the earliest resumption time does not override an exchange's own session hours.
- **Trading sessions** (`session_schedule`, `single-source`, from the coverage floor, open-ended; Eastern time,
  ordinary full trading day): `{open_call: null, continuous: [["09:30","16:00"]], close_call: null, open_cross: "09:30",
  close_cross: "16:00"}` for `us_stock` on `XNYS` (NYSE-listed, Tape A stocks: core session and the opening and closing
  auctions; auctions are exclusive to NYSE-listed securities), and for `us_stock` and `us_etf` on `XNAS` (Nasdaq-listed:
  regular session and the Opening and Closing Crosses). The core session and the auctions predate 2010; the start is
  truncated at the coverage floor, and continuity through the window is an inference from current exchange pages,
  2006–2013 rule texts and notices (no single dated text covers the window). Order-entry cut-offs are in `notes` only:
  NYSE MOC / LOC entry until 15:40, 15:45 from 2010-03-01, 15:50 from 2019-04-01; Nasdaq's current MOO 09:28 / LOO
  09:29:30 / MOC 15:55 / LOC 15:58 with earlier values whose deployment dates were not verified. Half days, holidays,
  IPO and halt auctions are not encoded. `us_etf` on `XNYS`: known gap G-US-0007.
- **Extended hours** (`extended_hours`, `XNAS`, both scopes, `single-source`): pre-market 07:00 and post-market to
  20:00 before 2013-03-18 are documented, but not the old regime's start (known gaps G-US-0003 / G-US-0004) →
  **`{pre_market: ["04:00","09:30"], post_market: ["16:00","20:00"]}` from 2013-03-18** (Nasdaq's production notice;
  the filing's 2013-03-05 operative date is not the go-live) → from **2026-12-06**, add
  **`overnight: ["21:00","03:55"]`** (sessions starting Sunday to Thursday evening, `overnight_start_weekdays`), leaving pre/post-market unchanged. All open orders are cancelled at
  03:55; 03:55–04:00 is a handoff, and the notice says the ending time may be revised. No trading occurs
  20:00–21:00. The session opening Sunday 2026-12-06 at 21:00 belongs to trade date 2026-12-07;
  `effective_from` records the announced civil launch date. XNYS itself has no night session; NYSE Arca is
  not XNYS. `XNYS`: known gaps G-US-0008 / G-US-0009 (NYSE-listed
  securities have pre-opening order entry only, the 2018 early session is for Tape B / C non-primary securities, and no
  text on a post-market session for NYSE-listed securities was found).
- **Single-stock trading pause** (`single_stock_pause_pct`; the pilot that preceded LULD): a five-minute pause after a
  move of at least the threshold within five minutes, monitored 09:45–15:35 (no pause outside these times; on early
  closes monitoring ends 25 minutes before the close). The pilot began 2010-06-11 with S&P 500 stocks (NYSE: five on
  June 11, a total of 54 on June 14; Nasdaq all its S&P 500 issues on June 14) and added Russell 1000 stocks and
  designated ETPs from 2010-09-14; activated security by security, so `us_stock` [2010-06-11, 2011-08-08) and `us_etf`
  [2010-09-14, 2011-08-08) are known gaps **G-US-0010** / **G-US-0012** → Phase III, all NMS stocks, from **2011-08-08**
  (`verified`: FINRA's filing and the NYSE Arca bulletin / NYSE notice):
  `{sp500_constituents: [{gt: 0.0, pct: 0.1}], russell1000_constituents: [{gt: 0.0, pct: 0.1}], specified_etps: [{gt:
  0.0, pct: 0.1}], other_nms_stocks: [{ge: 1.0, pct: 0.3}, {lt: 1.0, pct: 0.5}], hours: ["09:45", "15:35"],
  lookback_minutes: 5}` (the price bracket is set by the previous trading day's closing price, or the previous day's last
  consolidated sale if there is none). The record ends at **2013-04-08**: LULD replaced the pilot security by security
  until all NMS stocks were under LULD on 2013-12-08, known gaps **G-US-0011** / **G-US-0013**; from 2013-12-08 there is
  no record and no gap (the mechanism ended), and before each scope's start none either. NYSE's three-breach filter
  (from 2011-01-28) and Nasdaq's three-print / NBBO procedure are trade filters, not further groups (in `notes`); the
  2011-11-25 removal of rights and warrants does not change either scope.
- **CAT LLC fees** (`cat_fee_per_share`, `cat_historical_assessment_per_share`, USD per executed equivalent share per
  CAT Executing Broker role, `single-source`: FINRA's fee filings in the Federal Register and CAT LLC fee alerts in
  archived copies). Dated by the charged transaction month (the first invoice follows a month later). CAT Fee: 0.000035
  from **2024-09-01** (CAT Fee 2024-1) → 0.000022 from **2025-01-01** (2025-1) → 0.000009 from **2025-07-01** (2025-2) →
  **0 from 2025-12-01** (last invoices on November 2025 transactions after the 2025-07-25 court decision vacating the
  2023 funding model; December 2025 – April 2026 funded from the surplus reserve) → 0.000001 from **2026-05-01** (2026-1,
  under the revised model approved 2026-03-16), open. Historical CAT Assessment: 0.000013 from **2024-10-01**
  (Assessment 1) → **0 from 2025-12-01** → 0.000002 from **2026-05-01** (Assessment 1A, recovering what Assessment 1 left
  uncollected, not added to it), open. No record and no gap before the first billed month (earlier invoices were tests
  and not payable). The liable broker is the one named in the exchange's CAT order-trade data or FINRA's TRF / ORF / ADF
  executing / contra-side data, not automatically the clearing broker; brokers may, but need not, pass the fees to
  customers. Participant cost-recovery fees, exchange pass-throughs and FINRA's own Historical CAT Cost Recovery
  Assessment are not included.
- **Short-sale price test** (`short_sale_price_test`): `none` from the compliance date **2007-07-06** of the SEC's 2007
  final rule (former Rule 201(a): no short sale price test, including any SRO's, applies; Rule 10a-1 removed; the rule's
  legal effective date was 2007-07-03), `single-source` (the SEC rule and NYSE Arca's own system notice, which does not by
  itself establish both exchanges) → the Rule 201 circuit breaker from **2011-02-28** (`verified`: the SEC's 2010 final
  rule and compliance-date extension, FINRA Notice 10-48 and NYSE's implementation notice), open:
  `{trigger_decline_pct: 0.1, reference: prior_close, restriction: above_national_best_bid, duration:
  rest_of_day_and_next_day}` — a decline of 10% or more (equality included) from the prior close triggers it, and a
  further qualifying decline can retrigger it. The 2010 rule was legally effective 2010-05-10 with an original
  compliance date of 2010-11-10, which the SEC extended to 2011-02-28; the extension's DATES line says March 10 for
  effectiveness (the original publication date), not used. Later amendments (2018, 2021, 2024) renumber definitions and
  restate the primary listing exchange without changing the encoded terms.
- **Pattern day trader** (`pattern_day_trader_min_equity`, `single-source`: NASD / FINRA notices and SEC approvals of
  their filings count as one publisher): `{min_equity: 25000.0, day_trades: 4, window_business_days: 5}`, USD, from the
  NASD rule's implementation date **2001-09-28** (Notice to Members 01-26; the SEC approved it on 2001-02-27); the 2010-12-02
  consolidation of NASD Rule 2520 and NYSE Rule 431 into FINRA Rule 4210 did not change the values. The record ends at
  **2026-06-04**, when FINRA's intraday margin standards replaced the pattern-day-trader designation and the $25,000
  minimum (SEC approval 2026-04-14, Regulatory Notice 26-10); because members may phase the new standards in until
  2027-10-20, the broker decides which regime applies: known gaps **G-US-0014** / **G-US-0015** from 2026-06-04, no
  record. The ordinary margin minimum equity (generally USD 2,000), Regulation T and broker house requirements are not
  encoded.

`us_etf` and `us_stock` are equal for every encoded rule (the Nasdaq ETF session record also cites the Cross FAQ's ETP
passages); the trading-pause pilot started later for ETFs (2010-09-14), so their phase-in gaps differ. Not modelled for ETFs: creation and redemption (not a secondary-market sale; TAF exemptions there need their
own analysis), ETP-specific cross price thresholds and the closing-price fallback of an ETP without a closing cross (in
`notes`).

**Gaps.** `data/us/known_gaps.yaml` declares 17; queries inside them raise `KeyError` (`OUT_OF_COVERAGE` with the gap id in
`resolve()`):

- G-US-0001 / G-US-0002 `us_stock` / `us_etf` / `price_limit_pct` [2010-01-01, open): no official text was found that
  states the absence of a daily percentage price limit. LULD bands and market-wide circuit breakers are intraday
  mechanisms and do not establish an `unlimited` daily band, so no record is written.
- G-US-0003 / G-US-0004 `XNAS` `us_stock` / `us_etf` / `extended_hours` [2010-01-01, 2013-03-18): the 07:00 pre-market
  and 16:00–20:00 post-market are documented as the prior regime, but no complete applicability chain covers the
  interval: pre-2010 texts document 07:00 openings and 20:00 endings, some with a 16:15 regular-session end, routing
  availability does not establish trading sessions, and the 2013 notice does not settle the earlier chronology.
- G-US-0005 / G-US-0006 `us_stock` / `us_etf` / `luld_band` [2013-04-08, 2013-12-08): the Plan was introduced in
  per-security batches (Phase I from 2013-04-08, completed 2013-05-03; Phase II from 2013-08-05), so covered and
  uncovered securities coexist in one scope.
- G-US-0007 `XNYS` `us_etf` / `session_schedule` [2010-01-01, open): ETFs are almost all primary-listed on NYSE Arca
  (`ARCX`, not a market here); no separate text for ETFs primary-listed on NYSE was found.
- G-US-0008 / G-US-0009 `XNYS` `us_stock` / `us_etf` / `extended_hours` [2010-01-01, open): no dated applicability
  chain establishes the absence of both continuous extended sessions for NYSE-listed securities over the window. The
  2019 Pillar filing says Exchange-listed securities trade only in the Core Trading Session and the 2018 filing that
  there is no Late Trading Session, but neither dates the earlier history; Crossing Session II (aggregate-price coupled
  orders, decommissioned 2024-01-31) was not continuous trading; the 2007 Gold Shares early opening cautions against
  one historical ETF schedule. Neither windows nor null are recorded.
- G-US-0010 / G-US-0012 `us_stock` / `us_etf` / `single_stock_pause_pct` [2010-06-11, 2011-08-08) / [2010-09-14,
  2011-08-08): group membership is the caller's and not itself a gap (as for `luld_band` and Hong Kong
  `vcm_trigger_pct`); the gap is that the pilot was activated security by security (NYSE five S&P 500 stocks on
  2010-06-11, 54 on 2010-06-14, the completion date for all NYSE S&P 500 stocks not found; designated ETPs in batches on
  2010-09-14 / 2010-09-15), and no text states a day from which every group was fully in force. Re-researched in the
  fourth batch (NYSE's rollout schedule and eligibility lists are plans, not completion notices): unchanged.
- G-US-0011 / G-US-0013 `us_stock` / `us_etf` / `single_stock_pause_pct` [2013-04-08, 2013-12-08): LULD replaced the
  pilot in per-security batches (the window of G-US-0005 / G-US-0006), so the two mechanisms coexist in one scope.
- G-US-0014 / G-US-0015 `us_stock` / `us_etf` / `pattern_day_trader_min_equity` [2026-06-04, open): FINRA's amendments
  effective 2026-06-04 remove the day-trade-count definition and the $25,000 minimum in favour of an account-level
  intraday margin deficit calculation, but members may implement them one by one until 2027-10-20; until then a broker
  may still apply the old requirement. Marina holds no broker information, so no single value exists (the same kind of
  mixed applicability as a rule phased in security by security). After 2027-10-20 the special requirement is gone at
  every member, which is outside the window and not recorded.

- G-US-0016 / G-US-0017 `us_stock` / `us_etf` / `luld_band_overnight` [2027-02-10, open): no permanent
  approval of Amendment 29 or extension of the temporary 19:30 snapshot order was found by 2026-11-28.
  The order does not specify an intraday expiry time; the records stop at this exclusive date boundary,
  without assuming either reversion to 19:45 or removal of overnight protections.

**Not yet encoded** (researched, no records):

- **CAT** (encoded: `cat_fee_per_share`, `cat_historical_assessment_per_share`, above). Not encoded: Participant
  (exchange and FINRA) cost-recovery fees and their pass-throughs; FINRA's own Historical CAT Cost Recovery Assessment
  ([FINRA filing](https://www.govinfo.gov/content/pkg/FR-2024-09-23/html/2024-21625.htm)), which is not CAT LLC's
  Historical CAT Assessment and is not added to it; any customer rate (brokers set their own pass-through).
- **Single-stock trading pause pilot** (encoded: `single_stock_pause_pct` from 2011-08-08, above). Not encoded: the
  pilot phases 2010-06-11 → 2011-08-08 (known gaps G-US-0010 / G-US-0012: per-security activation) and the LULD
  migration 2013-04-08 → 2013-12-08 (G-US-0011 / G-US-0013).
- **Pattern day trader from 2026-06-04** (encoded: `pattern_day_trader_min_equity` 2001-09-28 → 2026-06-04): a known
  gap (G-US-0014 / G-US-0015), because members switch to the intraday margin standards broker by broker until
  2027-10-20; the new intraday margin deficit rules themselves are not encoded.
- **Rule 201 exemptions** (encoded: `short_sale_price_test`): the conditions under which a short sale may be marked short
  exempt (the broker-dealer above-NBB provision, delayed delivery, odd lots, domestic and international arbitrage,
  over-allotments and lay-off sales, riskless principal, VWAP) and venue-specific auction handling are in `notes` only;
  there is no blanket market-making exemption.
- **Overnight follow-up**: Nasdaq execution hours and Phase 1 national-plan bands announced for 2026-12-06
  are encoded above. The launch dates come from Nasdaq, FINRA and NYSE notices; the SEC order conditions the
  Nasdaq night session on consolidated-feed (SIP) readiness and a confirming Nasdaq filing. No document
  showing those conditions met was found by 2026-11-28; the records will be corrected if launch moves.
  NYSE Arca sessions are outside the dataset's markets. Phase 2 bands, post-expiry snapshot arrangements,
  and any overnight-specific Rule 201, quotation-increment or fee changes remain unencoded.

**Fill checks.** `marina-check` does not support US equities either: a row with market `XNYS` / `XNAS` or scope
`us_stock` / `us_etf` is reported as `MARKET_UNSUPPORTED` and no other check runs on it.

## Coverage targets (`coverage/cn_targets.yaml`)

The denominator for "how complete is Marina": China A-shares (XSHG, XSHE, BJSE) from 2006-07-01 (maintainer
decision 2026-10-25; CFFEX is not part of it). Not records — `records()` skips the file.

| field | meaning |
|---|---|
| `existence.<key>` | `date` a board / product / regime first existed + `source` URL, or `existence_source: TODO` |
| `targets[]` | `id` (`market:scope:rule`), `market`, `scope` (the scope the data records the rule under), `rule`, `start` = max(2006-07-01, existence date), optional `end` (exclusive), `applies_to` (registry scopes a family target answers for), `not_applicable: "<reason + url>"` (counts as covered) |
| `unresolved[]` | `target`, `from`, `to` (exclusive, `null` = open), `reason` — gaps accepted as unresolvable; still counted as not covered |
| `new_rules` | rule names targeted before their first record exists (e.g. `stamp_duty_buy`) |

`python scripts/coverage_report.py [--markdown|--json] [--brute] [--until D]` evaluates every target for every day
and exits 1 on any gap not listed in `unresolved`.

Current coverage: 162<!-- docnum:coverage.targets.2026-12-21 --> targets, 97.49%<!-- docnum:coverage.coverage_pct.2026-12-21 --> of target-days (839,793<!-- docnum:coverage.covered_days.2026-12-21 --> / 861,427<!-- docnum:coverage.target_days.2026-12-21 --> target-days to 2026-12-21; 150<!-- docnum:coverage.targets_complete.2026-12-21 --> targets complete).

## Fee rules (coverage step 2, 2026.10.26.7)

| rule | value | basis |
|---|---|---|
| `stamp_duty_buy` | fraction | stamp duty on **buy** turnover. Bilateral regime: 1‰ from 2005-01-24 (财税〔2005〕11号), 3‰ from 2007-05-30, 1‰ from 2008-04-24; **0** from 2008-09-19 (对受让方不再征税; Stamp Duty Law art.3 from 2022-07-01: 不对受让方征收). `0` is a sourced fact, not a default. |
| `transfer_fee_par_value` | fraction | SSE A-share transfer fee per side as a fraction of **traded par value** (成交面额), CSDC portion — XSHG 2006-07-01..2015-08-01 (0.5‰, 0.375‰ from 2012-06-01, 0.3‰ from 2012-09-01). A broker-retained part existed (CSDC 2012-08-02) but no official text states its size; it is not modelled. **Never multiply it by turnover**: a fill log does not carry par value, so `marina-check` leaves it out of the statutory fee floor (`statutory_fee_floor`). From 2015-08-01 SSE charges on turnover (`transfer_fee_each_side`). |

`transfer_fee_each_side` remains a fraction of **turnover**. Before 2015-08-01 it exists only for XSHE (0.0255‰,
collected by CSDC out of the SZSE handling fee — not a separate investor line item); for XSHG on those dates query
`transfer_fee_par_value`. Exactly one of the two answers each (market, day); `coverage/cn_targets.yaml` documents the
mapping.

Stock fee records are under scope `stock` and carry an explicit market where the exchanges differ. The stamp-duty and
commission texts name A股、B股 together; the handling-fee and regulatory-fee records are for A shares (B shares had
their own handling fee until 2015-08-01 and are not recorded). BJSE (from 2021-11-15) shares the XSHG+XSHE records wherever one official text
covers all three (records with `market: XSHG+XSHE+BJSE`); where its rate differed it has its own record under the
family scope `bse_stock` (Beijing Stock Exchange shares, no context required — like `stock`):
`cn.fee.transfer_fee_each_side.bjse.2021-11-15`, 0.025‰, 2021-11-15..2022-04-29.
For those dates, `resolve` / `rule_at` with `stock` + `BJSE` select that record through the all-rule
`lookup_candidates` declaration. Without a market the 0.000025 Beijing rate differs from the
0.00002 Shanghai/Shenzhen rate: `MARKET_REQUIRED`. From 2022-04-29 the national `stock` record
(XSHG+XSHE+BJSE) answers all three. The fee calculator retains its separate declared transfer selector.

`bse_stock` also holds the BSE-only `tick_size` 0.01, `min_holding_days` 1,
`session_schedule` and `limit_price_min_tick` false records from 2021-11-15.
The `stock` + `BJSE` candidates are unordered: the record intervals determine whether storage is
`stock` or `bse_stock`, with overlapping candidates rejected at load. Stock queries without a market
now combine Beijing's holding/session records with the Shanghai/Shenzhen records; matching values
return all source IDs. The explicit `price_lookup` orders for rounding and minimum bands remain separate.
Raw `record_at(..., "stock")` still reads that storage scope and is out of coverage where BJSE has
no record stored there. Missing exchanges are never filled with a different exchange's value.

Funds, REITs and convertible bonds have nine<!-- docnum:records.fee_zero --> explicit `0.0` records for `stamp_duty_sell`, `stamp_duty_buy`
and `transfer_fee_each_side`, on XSHG+XSHE: `convertible` and `etf` from 2006-07-01, `reits` from 2021-01-29.
Zero means **not levied / not charged on this instrument**, not missing data and not zero total trading cost:
brokers' commissions are another rule (recorded only where an official text states a cap), and the exchanges'
handling fee (经手费) and the securities regulatory fee (证管费) are separate rules, now recorded for stocks and
convertible bonds on SSE / SZSE, still not for funds or REITs. Their recorded waivers and exemptions do not make a
trade costless. BSE (stocks and convertibles), B shares, block trades and fixed-income-platform terms are also not
recorded or targeted for these two rules; Marina alone does not give the total cost of such a trade.
The three scopes have these zeros under `transfer_fee_each_side` for the whole interval; nothing is recorded for
them under `transfer_fee_par_value` (a rule of SSE A shares before 2015-08-01), so that name answers
`OUT_OF_COVERAGE`. For funds the zero is the fee on a secondary-market trade of units: the transfer of basket
securities on ETF creation / redemption is charged by CSDC and is not this rule. These records replace the 18 `not_applicable`
coverage declarations without changing the coverage denominator or covered days. All nine remain `single-source`
over their whole intervals: the CSDC tables of 2026 and the Stamp Duty Law (effective 2022-07-01) do not
establish the exclusion at its start. Transfer-fee history is explicitly an inference: no
official text found that ever introduced a trading transfer fee for this product. `published_at` is null (no document that announced the exclusion for the whole interval was located), so a
query with `as_of` answers `UNKNOWN_PUBLICATION` for these nine<!-- docnum:records.fee_zero --> records, and `min_verification="verified"` answers
`UNVERIFIED`: a caller guarding against look-ahead gets no value from them.
The CSDC tables of December 2025 first read are no longer retrievable; the tables cited are their replacements,
dated 2026-12-01, in which the rows relied on read as they did when the earlier tables were read.
Their PDF text extraction separates columns, so source quotations preserve intervening text and notes identify
the applicable row. Exchangeable-bond conversion into shares is a share transfer, distinct from trading bonds.

For China (`cn`) only, `resolve` does not require a scope's status context for `commission_cap`,
`commission_min_per_order_cny`, `stamp_duty_sell`, `stamp_duty_buy`, `transfer_fee_each_side`,
`transfer_fee_par_value`, `handling_fee_each_side` or `regulatory_fee_each_side`. Supplied context still must agree with the **asked scope's** `asserts`.
The shared `lookup_scope` routes these fees from `convertible_day1` to `convertible`, `reits_day1` to `reits`,
and `etf_20pct`, `etf_bond`, `etf_money`, `etf_gold`, `etf_commodity`, `etf_crossborder` to `etf`.
`session_schedule` follows those same mappings; `min_holding_days` maps only the two day-one scopes, preserving
fund-type holding rules. Where records are targeted, this matches `coverage/cn_targets.yaml`'s `applies_to`
declarations. The handling and regulatory fees have no fund / REIT records or targets: family routing returns `OUT_OF_COVERAGE`,
not zero, and the hint says the named rule is absent and points to `stock` and `convertible`.
`resolve`, `rule_at`, `rules_for` and `coverage` share this lookup; `record_at` remains an exact-scope API.
Decisions identify the actual family record. Board scopes such as `main_board` and `chinext` do not map to
`stock` for fees; ask stock fees under `stock`. Price-limit context and Hong Kong / US behaviour are unchanged.

Commission cap / minimum apply to funds and REITs (证券投资基金, 证监发〔2002〕21号
art. 1; scopes `etf`, `reits`); for convertibles the notice delegates to the exchanges (art. 2). The exchange-set convertible commission is recorded where an
official exchange text states it (SSE fee tables and notices 2006-07-01..2021-12-31; SZSE fee table 2006-12-30..2014-08-25 — the
older pages are cited as web.archive.org captures of sse.com.cn / szse.cn, hashed on the archived copy); the remaining periods and
the BJSE commission rule are unresolved. No official text found says either is uncapped, so `unlimited` is not used for
`commission_cap` (it would need such a text, like `unlimited` price limits do).

### Handling fee and regulatory fee

`handling_fee_each_side` (交易经手费) is the exchange handling fee; `regulatory_fee_each_side` (证管费) is the
securities trading regulatory fee collected for the CSRC. Both values are plain fractions of turnover, charged
on each side of an auction trade. Zero is a sourced waiver or exemption. Every recorded value is below 0.015%,
except the BSE and pre-2015 B-share handling fees, which stay below 0.051% (a test of the dataset; it catches a
per-mille figure typed as a percentage only for rates of 0.015‰ and above).

These fees are charged to the member through the clearing system. The investor pays them through the broker,
inside the commission or as a separate line as the brokerage contract provides. The 2002 commission rule
(`cn.fee.commission_cap.2002-05-01`) caps the A-share commission **including** these two fees and makes them its
floor. Do not add them on top of an all-in commission. Neither enters `statutory_fee_components()` or
`statutory_fee_floor()` / `marina-check`: the commission that carries them is contractual.

Recorded and targeted on SSE (`XSHG`) and SZSE (`XSHE`): A shares (`stock`), convertible bonds (`convertible`,
also queried under `convertible_day1`), listed funds (`etf` and its member scopes), REITs (`reits`, `reits_day1`)
and B shares (`b_share`, also queried under `st_b_share`). On the BSE (`BJSE`): the handling fee of shares
(`bse_stock`; `stock` asked with market `BJSE` reads the same records). **Not recorded:** the regulatory fee on BSE
trades — known gap **G-0532**, open-ended: no text read says whether, or at what rate, it is collected from
investors, and the SSE / SZSE rate is not carried over — and BSE convertible bonds, block-trade and
fixed-income-platform terms (no records, no targets). All thirty-nine<!-- docnum:records.handling_regulatory --> records are `single-source` (one publisher per
market, or archived copies) and answer `UNVERIFIED` when the caller requires `verified`. A record that starts on the
coverage floor 2006-07-01 is not a claim about when the fee was introduced. Stock board scopes do not inherit fee
lookups; ask under `stock`. A market-less stock handling-fee query refuses before 2012-06-01 because the exchanges
differ; the joint series answers from that date. The stock regulatory-fee records cover both exchanges throughout.

Scope lookup for these two rules differs from the other fee rules in three places (`lookup_scope`):
`etf_bond` and `etf_money` keep **their own** `handling_fee_each_side` records and never read the fund rate under
`etf` (their fee is waived by separate provisions; where no waiver is sourced the answer is `OUT_OF_COVERAGE`, not
the fund rate); `st_b_share` reads the `b_share` records; `stock` with market `BJSE` alone reads `bse_stock`. The
regulatory fee of every fund category is read under `etf`. `etf_bond` and `etf_money` have one handling-fee record
per exchange: agreeing values and units now produce a common answer with `record_ids`.

`published_at` in these series: the publication date of the notice where one was read; the table's own date where
a record starts on the date of the earliest fee table read (SZSE 2006-12-30, or a table's 更新日期); `null` where a
record starts on the coverage floor or on the BSE opening day and no text establishing that start was located — an
`as_of` query on such a record answers `UNKNOWN_PUBLICATION`.

Stock handling fee. SSE: 0.11‰ from the floor. SZSE: **0.122‰, the exchange's portion only** — the SZSE table of
the period prints 0.1475‰, which contains the 0.0255‰ CSDC transfer fee, already its own record
(`cn.fee.transfer_fee_each_side.szse.2006-07-01`): 0.000122 + 0.0000255 = 0.0001475. Then one joint series: 0.087‰
from 2012-06-01, 0.0696‰ from 2012-09-01, 0.0487‰ from 2015-08-01 and 0.0341‰ from 2023-08-28. On the SZSE the
0.087‰ and 0.0696‰ are likewise the exchange's portion, and the 0.0255‰ transfer-fee record runs beside them until
2015-08-01. That transfer fee was CSDC's share, collected from the member together with the handling fee: with an
all-in commission it is already inside the commission and must not be added on top, although `statutory_fee_floor`
counts it. For the SZSE the months 2006-07-01..2006-12-30 are extrapolated (the earliest table read is dated
2006-12-30).

The regulatory change of 2012 is retroactive: stocks go from 0.04‰ to 0.02‰ and bonds from 0.01‰ to exempt, with
`effective_from: 2012-01-01` and `published_at: 2012-07-13` (the notice is dated 2012-07-12). The SSE / CSDC notice
changed the clearing parameter on 2012-09-01 and announced a refund of the excess collected on trades through
2012-08-31; the refund notice was not read, and for the SZSE only the fee-table versions were read. The two fields
give the legal date and the publication date, not the cash charged on the day: for a stock trade on 2012-03-01,
no `as_of` or `as_of=2012-07-13` returns 0.00002, and `as_of=2012-03-01` or `2012-07-12` returns `NOT_YET_PUBLISHED`
— the predecessor is not substituted. A caller that needs the cash cleared on a trade from 2012-01-01 to 2012-08-31
uses the predecessor rate (stock 0.04‰, convertible 0.01‰) and says that a refund was announced.

SSE convertible handling fee: 0.04‰ from the floor, 0.01‰ from 2007-10-12, then a waiver for every participant
(`0`) from 2008-10-06 through 2009-11-30. **G-0526** covers `[2009-12-01, 2010-12-01)`: from 2009-12-01 the waiver
depends on the participant (the fifty most active of the preceding year), and a 2009 notice the 2010 notice names
was not read, so `resolve` returns `OUT_OF_COVERAGE` and names the gap. From 2010-12-01 the rate is 0.001‰. For
`[2018-08-01, 2022-08-01)` it also has a **CNY 100 per-trade cap**, which the value does not carry: above
CNY 100 million of turnover in one trade the fee is CNY 100, not rate × turnover. From 2022-08-01 the rate is 0.04‰
without a cap, forty times the earlier rate.

SZSE convertible handling fee: 0.04‰ from 2006-12-30, open; **G-0527** covers `[2006-07-01, 2006-12-30)`. The
record rests on **sampled fee tables, not a notice chain** (the table dated 2006-12-30, twenty archived captures to
2024 and the current page). A table shows the standard rate only: a temporary waiver or reduction by notice — as on
the SSE in 2008–2009, which the SSE table did not show — is not excluded for any date, nor is a different rate
between two captures. Read the record notes when using these series.

Listed funds (`etf`: closed-end funds, ETFs, LOFs). Regulatory fee: 0.04‰ from the floor, **exempt (`0`) from
2012-01-01** by the same retroactive notice as above (published 2012-07-13; cleared at 0.04‰ on the SSE through
2012-08-31, refund announced). Handling fee, SSE: 0.045‰ from the floor, 0.04‰ from 2021-07-19. SZSE: 0.0975‰ from
2006-12-30 (sampled tables; **G-0528** covers `[2006-07-01, 2006-12-30)`), 0.0487‰ from 2015-08-01, 0.04‰ from
2021-07-19 (one joint record from that date). These are standard rates. On the SSE, from about 2009 until
2015-08-01, part of the handling fee on ETF trades was returned to qualifying ETF agent brokers under a notice that
was not retrieved (上证产字〔2009〕1号; the 2015 notice ends the return): the rate applied to a trade is not shown
to have changed, and the return is not recorded. Whether the SZSE 0.0975‰ contained a CSDC share is not stated in
any text read; no trading transfer fee is recorded for fund units, so nothing is double-counted.

Bond ETFs (`etf_bond`) and money-market ETFs (`etf_money`): the handling fee is **waived (`0`)**, with no stated
end. `etf_bond`: SSE from 2013-02-08 (the bond ETF guide; the first bond ETF listed 2013-03-25), SZSE from
2013-08-01 (the fee table's own update date; first listing 2013-08-05). `etf_money`: both exchanges from
2015-08-01 — SSE by its fee notice, SZSE by the fee table version of that date. Before that, from the first
listings (SSE 2013-01-28, SZSE 2014-10-20), it is not established whether the fund rate was charged or waived:
**G-0530** and **G-0531**; the fund rate is not carried over. The SZSE waiver records rest on sampled tables.

REITs (`reits`): regulatory fee `0` from 2021-01-29 (read from the exemption of securities investment funds; no
text names REITs). Handling fee **waived (`0`)**: SZSE from 2021-01-29 (深证上〔2021〕144号, no nominal rate
stated), SSE from 2021-02-05 (上证发〔2021〕14号, nominal 0.045‰, waived for the initial period, resumption to be
announced; current SSE texts still list it as waived). The first REITs listed on 2021-06-21.

B shares (`b_share`): regulatory fee as A shares (0.04‰, then 0.02‰ from 2012-01-01, retroactive in the same
way). Handling fee: SSE 0.26‰ from the floor, SZSE 0.301‰ from 2006-12-30 (**G-0529** before it), then the
A-share rate on both exchanges — 0.0487‰ from 2015-08-01, 0.0341‰ from 2023-08-28. Fractions of turnover in the
currency of the trade. The other fees of B shares are still asked under `stock`.

BSE shares (`bse_stock`, market `BJSE`): handling fee 0.5‰ from the opening on 2021-11-15, 0.25‰ from
2022-12-01, 0.125‰ from 2023-08-28. The first value is read from CSDC's Beijing fee tables (archived copies), the
2022 date from an archived copy of the BSE announcement, the 2023 date from the CSRC statement; the BSE's own
notices were not retrieved.

## Coverage step 3 (2026.10.26.7)

### Context key `delisting_entry_before_2020_08_24`

| key | values | required by |
|---|---|---|
| `delisting_entry_before_2020_08_24` | `true` \| `false` | `delisting_chinext_pre0824` (asserts `true`), `delisting_chinext_post0824` (asserts `false`) |

深证上〔2020〕620号: between the ChiNext special rules (2020-08-24) and the December-2020 reform a ChiNext delisting stock's band
was 10% if it had entered the delisting period before 2020-08-24, 20% if it entered on or after (every day, the first included).
Records exist under the two split scopes for [2020-08-24, 2020-12-31) only; outside it use `delisting_chinext` / `delisting_day1`.
The context-free `delisting_chinext` deliberately has no record in that window (G-0016, status open — answerable via the split scopes). `delisting_day1` asserts
`board: main_board` there (`from`/`to` qualifier), because a ChiNext first day belongs to `delisting_chinext_post0824`.

### Coverage of the split window

`coverage/cn_targets.yaml` targets both split scopes for [2020-08-24, 2020-12-31) and keeps the `delisting_chinext` target whole;
its 2020-08-24..2020-12-31 window is listed under `unresolved` (answered by the split scopes, counted as not covered).

### Scope families for the new rules

`session_schedule` / `min_holding_days` / `tick_size` for convertibles are recorded under scope `convertible` (`convertible_day1` is
answered by the same records — `tick_size` maps it automatically, query the others under `convertible`); for REITs under `reits`;
for BJSE stocks under `stock` with `market: BJSE`. Convertible ticks before 2022-08-01 differ by exchange — pass `market`.

## as_of — "as officially published on" (2026.10.26.7)

`record_at`, `rule_at`, `coverage`, `contract.resolve`, and the composites that call them (`limit_price`, `tick_size`,
`min_tick_band`) take an optional keyword `as_of` (ISO `YYYY-MM-DD`; anything else is `ValueError`). It asks:
*answer using only rules that had been officially published on or before `as_of`.*

Exact semantics:

1. The record in force on `date` is found **exactly as without `as_of`** (same market matching, `strict`, conflicts,
   `KeyError` when nothing is in force).
2. It is **visible at `as_of`** iff `published_at` is not null and `published_at <= as_of`. Then the answer is the same
   as without `as_of`.
3. `published_at` is null → **unknown, not absent**: `record_at` / `rule_at` raise `PublicationUnknown` (a `KeyError`
   subclass; `.record` names it); `resolve` returns status `UNKNOWN_PUBLICATION` with `record_id` and a reason;
   `coverage` lists the range under `publication_unknown` and the status is not `complete`.
4. `published_at > as_of` → **not knowable at `as_of`**: `NotYetPublished` (a `KeyError` subclass; message names the
   record and its `published_at`); `resolve` returns `NOT_YET_PUBLISHED` with `result: null`; `coverage` lists the range
   under `not_yet_published`. Marina **does not fall back** to the predecessor record.
5. `as_of` before `date` is allowed (a forward-looking question). `as_of` before the record's `effective_from` is common
   — rules are announced in advance — and is fine as long as `published_at <= as_of`.
6. `as_of=None` (default): behaviour, return values and output keys are byte-for-byte unchanged. `resolve` adds an
   `as_of` key, and `coverage` adds `as_of` / `publication_unknown` / `not_yet_published`, only when `as_of` is given.
7. `limit_price(…, as_of=…)` requires every composed record (band, tick, one-tick floor) to be visible; a publication
   exception is never masked by the pre-2006 0.01 tick fallback or by the scope → `stock` floor fallback.

**Out of scope.** `as_of` does not answer "what would a trader standing at `as_of` have believed applied on `date`?"
— that would substitute the predecessor rule when the in-force one was not yet public (and must also reason about
rules repealed or superseded after `as_of`). It is a different question with a different answer; the caller decides
what to do with `NOT_YET_PUBLISHED`. Also out of scope: consultations / drafts (e.g. a public consultation before the
final notice) are not publication; `published_at` is the final notice's date. `recorded_at` plays no role in `as_of`.

**Data.** A record with `published_at: null` always yields `UNKNOWN_PUBLICATION` under `as_of`; the original notice was not located. Where a publication date comes from an official register or chronicle rather than the notice text itself (the 1996 band: 1996-12-13; A-share T+1: 1994-12-08), the record's notes say `published_at basis: official-register`.

## Tracking registry (`data/<prefix>/tracking.yaml`)

Not rules, and **not part of the dataset digest**: `_iter_files()` skips files named
`tracking.yaml`, so moving a tracking date forward with no rule change leaves `dataset_digest()` and every citation
unchanged. The diff tool reports tracking entries separately in `tracking_changes`, with their own hash and no rule-value re-run.
A moved date affects `(min(old,new), max(old,new)]`; entry arrival/removal follows the warning/refusal predicate
on answering records. Entry changes carry `cause: "tracking_entry"`; release-day changes affecting
untracked closed records carry `cause: "release_date"`, even with identical tracking files.
Release-date attribution holds tracking fixed to the new version on both sides and changes only
the release day, retaining only dates where the two actual versions also differ. This excludes
release effects canceled by tracking edits. Tracking-entry attribution is the actual changed-date set minus those release-date
dates. The two causes have disjoint intervals whose union is the actual changed-date set; empty
causes are omitted.
`intervals` contains the exact half-open runs, and `from`/`to` their envelope. `intervals: null` with null endpoints and a `note`
means a required release date is unknown, so affected dates of closed records cannot be bounded.
Git inputs without `data/VERSION` use the root `pyproject.toml` version only when `[project].name`
is `marina-rules` (the published pre-split layout); directory inputs without VERSION have an unknown
release day. The top-level `release_date: {from, to}` exposes unknown dates as null; text prints unknown.
The first introduction or complete removal of tracking files is reported once in `schema_migration`
(`files_added` or `files_removed`), without entry-level `tracking_changes`.
Upgrading an existing scope file does not itself create a schema migration: shared legacy
constraints are still compared, while fields introduced by the new schema start with that version.
`--scope X` follows each rule's declared lookup, price, candidate and statutory-transfer routes in
both versions, only within X's own markets. Routes select stored scopes in one hop, as product queries
do. `scope_filter.expanded` is `{rule: [storage scopes]}`; it lists only targets different from X and
omits rules with no such targets. With `--rule`, it lists only that rule. Global registry changes are
retained only for rules queried in X's markets; each market gets one requested-scope target in
`rerun_all_dates`, rather than one target per storage route. `scope_filter.notes` identifies versions
with no routing declaration, which contribute only the literal requested scope.
Adding or deleting a routing scope that stores no records appears only in `changes` and produces no re-run item.
Loaded by `tracking_registry()`; one file per market directory (`cn`, `hk`, `us`).

```yaml
schema: 1
tracking:
- market: XSGE                     # MIC as on records; 'XNYS+XNAS' covers each member
  scopes: [cffex_if, cffex_t*]     # optional: scope names or 'family_*' name-prefix patterns; absent = every scope
  tracked_through: '2026-11-02'    # last date for which the official sources were checked for rule changes
  basis: daily settlement parameters and notices, every trading day   # how (short, English)
  updated: '2026-11-14'            # when the entry was last written
```

**Meaning.** For a date on or before `tracked_through`, a record states what the sources said on that date. For a
later date its value is a **carry-forward** of the last checked rule, not a finding — for an open-ended record
(`effective_to: null`) and, since `marina-rules-core` 1.1.0, for a record whose `effective_to` lies after
`tracked_through` as well: that end is announced, and nobody has checked since whether the announcement still stands
(1.0.0 flagged open-ended records only). A market or scope with no entry is **untracked** — no date is defaulted, and
every open-ended answer on it is a carry-forward. A closed record on an untracked market or scope is also flagged
when its answering trade date is later than the release day in `data/VERSION`; `coverage()` splits at release day + 1.
Closed answers on or before that release day and all tracked-market boundaries are unchanged.

**Validated at load** (a bad file refuses to load): exactly the keys above; both dates valid ISO dates;
`tracked_through` ≤ `updated`; every market has records under `data/<prefix>/`; every scope (or pattern) names a scope in
that directory's `scopes.yaml`; no two entries cover the same (market, scope).

**Lookup.** `tracked_through(market, scope=None)` → ISO date or `None`. A '+' market takes the earliest of its members
and is `None` if any member is untracked; `scope=None` takes the earliest entry of the market, or `None` if some scope with
records has no entry; `market=None` → `None`. In `resolve()`, each selected exchange is tracked under its answering record's storage scope. Unspecified ranges over the scope's exchanges open on the query date; any member beyond its date makes the answer beyond tracking.

**Entries (2026-12-21).** `XSHG+XSHE` 2026-12-18 (weekly diff of the SSE, SZSE, CSDC and MOF listing pages; titles matching
rule keywords reviewed by title, not every notice read); `XSGE` 2026-12-18; `XINE` 2026-12-18 (daily files; notices from
2026-11-03 only as republished on shfe.com.cn); `XZCE`, `GFEX` 2026-12-18; `XHKG` 2026-12-18 (the SFC's own news list and
the text of HKEX circulars not read); `XNYS+XNAS` 2026-12-04 (NYSE Arca's overnight trading was seen to start on
2026-12-06; whether Nasdaq's night session opened was not observed); `BJSE` 2026-12-18 for its own stock-trading scopes only (`bse`, `st_bse`, `delisting_bse`,
`ipo_day1_bse`, `delisting_day1_bse`, `bse_stock`: the rules in force in BSE's trading-management column read in full).
Tracking uses the answering storage scope for each selected exchange. `CCFX` has no tracking entry; BJSE queries must inspect the selected storage scope rather than infer tracking from the requested scope name.

**Where it shows** (all additive; default return values and exceptions are unchanged):

| API | without opt-in | `require_tracked=True` |
|---|---|---|
| `contract.resolve()` | `tracking: {tracked_through, beyond}` on every decision (`beyond` = `trade_date` > `tracked_through`; both `null` when untracked; the market is the query's, else the answering record's). `warnings`: `CARRY_FORWARD_BEYOND_TRACKED` / `CARRY_FORWARD_UNTRACKED` on a DETERMINED answer for a date beyond tracking / from an open-ended record on an untracked market | that answer becomes status `BEYOND_TRACKING`: `result` null, `record_id` / evidence kept |
| `record_at()` / `rule_at()` | unchanged | `BeyondTracking` (subclass of `KeyError`; `record`, `date`, `tracked_through`, `market` - the exchange the answer was for) in the same case |
| `coverage()` | `tracking: {tracked_through, beyond: {from, to} \| null}` and `beyond_tracking` [{rule, from, to, record_ids}]: ranges answered after `tracked_through` (by an open-ended record anywhere when untracked); `status` unchanged | non-empty `beyond_tracking` → `partial` |
| `marina-check` | `tracking`: `rows_beyond_tracked_through`, `rows_untracked` (a row without a market counts as untracked), `tracked_through` per market; not findings, no effect on the stamp or exit code | — |
| capabilities | `tracking`: `entries`, `untracked_markets` | — |

`scripts/check_release_metadata.py` fails on a `tracked_through` or `updated` after today (Asia/Tokyo), and with
`--release data` (the release workflow, on a data tag) after the date of the version's CHANGELOG heading; it prints each entry's age. An old
date is not an error.

## Direct fill-log reading gate

`check_rows`, `marina-check` (without `--format`) and MCP `check_fills` use the same reading gate.
MCP `check_fills` reads a cell under an empty or blank column name by the same row rule: no cell when the value is
empty (null or an empty string), otherwise `unnamed_column` on that row; it does not fail the call.
An unread cell withholds **every** stamp for the run: `stamp` and `stamp_kind` are null and
`rules_verified` is false. Its row gets one `ROW_INVALID` with `unread` entries containing
`column`, `reason`, and a safe representation of the raw value (at most 64 characters);
unbounded integers and values whose representation fails use a placeholder. Other rows still run.
`unread_cells` groups reasons by affected row count and up to five first row numbers.
**Zero fills is not a pass:** an empty iterable, header-only CSV or zero-byte file returns
`NO_FILLS`, `rows: 0`, `clean: false`, and no stamp; the checker CLI exits 1.

Only ASCII space and tab are stripped at the ends of parsed text cells. Non-ASCII text is
`non_ascii`; this includes full-width digits and Unicode whitespace. Empty cells and Python
`None` mean “not given”; required cells must still be supplied. Free text and ignored named
columns are never inspected, and their cells cannot make a row invalid regardless of type. The existing NaN sentinel for free-text `row_error`
remains empty; a numeric NaN in any parsed cell is refused.

| Cell | Accepted grammar / Python values |
|---|---|
| `date` | Real calendar `YYYY-MM-DD`, optionally followed by `T` or one space and `HH:MM[:SS[.f]]` (1–6 fractional digits, HH 00–23, MM/SS 00–59). Optional text offset must be exactly `+08:00`, `+0800`, or `+08`; `Z` and other offsets are `foreign_offset`. No trailing text. Python `date` and naive `datetime` use their date; aware `datetime` converts to UTC+8 first. |
| `list_date` | Real `YYYY-MM-DD` or `YYYYMMDD`, with nothing after it; Python date/datetime follow the same timezone rule as `date`. |
| `price`, `prev_close`, `day_high`, `day_low`, `turnover`, `fee` | Text matches `(0\|[1-9][0-9]{0,11})(\.[0-9]{1,8})?` in full. No sign, exponent, leading zeros, separators, underscores, `nan`, `inf`, `.5` or `5.`. Python int (not bool), finite Decimal, and finite float (`Decimal(repr(value))`) are also accepted, then range checked. |
| Numeric ranges | Price and previous-close/day-range cells: `(0, 10^7]`; turnover: `(0, 10^13]`; fee: `[0, 10^11]`. The text grammar independently limits the integer part to 12 digits; the turnover upper endpoint is therefore available as a Python number, not text. |
| `decimals`, day indexes | Text matches `(0\|[1-9][0-9]{0,4})` in full, or Python int excluding bool. `decimals`: 0–8; listing/event/delisting day indexes: 1–99999. |
| Boolean context, including `st` / `st_status` | ASCII case-insensitive `true` / `false`, or Python bool. `1`, `0`, `yes`, `y`, `t`, `1.0` and integer 1 are refused. |
| `side` | ASCII case-insensitive `buy` / `sell`, canonical lower-case. |
| `code` | Six ASCII digits, optionally with a MIC prefix or suffix (`XSHG600001`, `600001.XSHG`). Exchange nicknames (`SH600001`, `sh.600001`, `600001.SH`) require the adapter; direct input refuses them with `exchange_alias_requires_adapter` and remedies for the row's own code and exchange. Python int (not bool) is accepted only from 100000 through 999999; no leading zeros are inferred. For recorded-but-unchecked HK/US markets/scopes, any str (including subclasses) or non-bool int is display-only: Unicode, spaces, controls and long tickers retain `MARKET_UNSUPPORTED`. Findings escape controls and show at most 64 characters. Empty/missing codes still produce `ROW_INVALID` as missing; other types produce `bad_type`. |
| `market` | One ASCII-letter MIC token, or tokens joined by `+`; no empty or duplicate segment, case-insensitive. Canonical upper-case retains segment order. This stage checks syntax only; market knowledge and joint-market rule selection are unchanged. |
| Enum context | Existing registry values, ASCII case-insensitive, canonical lower-case (e.g. board, issue regime, listing event, fund constituents/type). |

Cell refusals use `bad_date`, `bad_time`, `foreign_offset`, `trailing_text`, `bad_number`,
`bad_integer`, `out_of_range`, `bad_bool`, `bad_side`, `bad_code`, `bad_market`, `bad_enum`, `bad_type`, or
`non_ascii`. Numeric text `1e30` is `bad_number`; Python numeric `1e30` is `out_of_range`.
Unsupported Python cell types produce `bad_type` with their qualified type name; no caller display or
comparison methods are invoked. Accepted text/numeric/calendar subclasses use base operations; registered
numeric scalars use the explicit Integral/Real conversion protocol described above. Input conversion errors
become unread cells; internal reader errors, including TypeError, ValueError, AssertionError and RuntimeError, propagate.

Direct CSV is comma-delimited UTF-8 (BOM allowed). Duplicate non-empty headers after `column_signature` normalization (ASCII case folding, removal of whitespace,
hyphens and underscores, and removal of one trailing `s`), invalid UTF-8 and malformed CSV are file errors (CLI exit 2, stderr, no traceback).
Empty header names may repeat: columns under them are dropped when their cells are empty.
A non-empty cell under any empty header is `unnamed_column` at `<unnamed>` on that row.
Extra cells are row-level `overflow_cell` at `<overflow>`; missing cells are `short_row` at the
first missing header. An interpreted cell longer than 4096 characters is row-level `cell_too_long` (except display-only unsupported-market codes), including
when a process previously set a smaller CSV field limit; the reader restores that global limit.
`check_rows` accepts any iterable of mappings, including a generator or `csv.DictReader`, once.
Pass a `DictReader` with the default `restkey=None` and `restval=None`; custom values are a
file-level error. A list of dicts built by the caller (e.g. `list(csv.DictReader(...))`) has
already lost row-width information. Use `marina-check file.csv` or `read_csv_table` to check
the original widths and all cells under repeated empty headers.
Checker Decimal arithmetic uses a fixed local context (precision 28 and default traps),
independent of the caller's precision, rounding, exponent limits, flags, and traps.

Adapters trim outer Unicode whitespace on all consumed cells, including fee, turnover, market, context and
source `row_error`, only when a non-empty value remains. An originally non-empty cell that would become empty
is preserved verbatim, including U+3000, NBSP and mixed whitespace; it never becomes an absent fact.
Thus a value such as `　10　` may be respelled, but a cell consisting only of `　` remains unreadable. Only cells
the adapter computes or formats use checker-compatible spelling. Aware adapter datetimes convert
to UTC+8, and fill/join column discovery covers all rows. Fee/turnover signs and full precision
are preserved. Query argument admission and calculation arithmetic are unchanged.
The checker now uses fingerprint v4 below; every previous stamp changes.


## Knowledge registries (schema 1.3)

`data/SCHEMA` is 1.3 and `data/MIN_CODE_VERSION` is 1.2.0. Existing record
files retain their declared schema and every record value, date, ID and source.
The new registry documents are covered by [`registry.schema.json`](registry.schema.json).
Unknown keys at every structural level, invalid types and closed-domain values, dangling record/scope/gap references, and missing/unreadable registry files are errors. The runtime and JSON Schema share one grammar; validation requires no JSON-Schema dependency. A registry
prefix must be one of the registries declared by the markets file; an unknown
prefix is a Python `ValueError`, CLI exit 2, or MCP error.

* `data/markets.yaml`: MIC → `registry`, `kind` (securities/futures), `record`
  (an existing record naming that MIC), and `aliases`. Each alias has `token` and
  `accepted_by` profiles: `board_prefix`, `board_suffix`, `code_exchange`, `adapter`.
  Aliases are transcribed conventions, with `basis: convention`; no exchange source
  is claimed for these spellings. The union is stored, while profiles preserve
  historical entry-point differences. `selection` declares the existing unspecified,
  unknown and mixed-market registry policy, statutory-fee default market and default
  scope. These policies preserve current market-selection semantics.
* `data/cn/code_allocation.yaml`: `allocation` entries contain a quoted digit
  `prefix`, nullable `exchange` and `board`, `security_class`, nullable half-open
  `from`/`to`, and `basis: convention`. No date condition existed in the old table,
  so these bounds are null, including the legacy Beijing prefixes. The 1-prefix
  remains the coarse `fund_or_bond` class; no convertible-specific allocation is
  invented. Unrecognized codes raise `RegistryGap`. These conventions can refuse a
  conflicting scope; they never establish a verified fact or upgrade a stamp.
* Each `data/<registry>/scopes.yaml` adds `markets`, `security_class` and `lookup`
  to each scope. A lookup is `self`, another scope, or an explicit `scope` plus
  `by_market`/`by_registry` overrides. `default: self` is an explicit declaration,
  not an implicit loader fallback. Existing requires/asserts/excludes/rule_asserts
  are unchanged. `selected_by` declares event facts selecting a special scope.
  `expose_tick_family` preserves the explicit-family capability map.
* `price_lookup` declares a scope search order for each rounding/minimum-band rule:
  `{order: [self, stock], by_market: {BJSE: [self, bse_stock, stock]}}` where that
  matches the old algorithm. `self` means the requested scope. A scope whose tick
  family is BSE also declares `[self, bse_stock, stock]` for rounding without a market.
  Non-stock families do not acquire that rounding override just because BJSE is asked.
  `statutory_transfer_lookup` on stock declares `{order: [stock], by_market:
  {BJSE: [bse_stock, stock]}}`. These are declared search orders, not frozen results:
  the registry walks the order once while indexing, choosing the first scope with
  an applicable record on each date and market. Strict selection excludes unverified
  records before choosing. Conflicts and publication restrictions on the chosen scope
  propagate; they never cause a move to the next scope. Query-time lookup uses the
  compiled intervals and binary search. No record ID or record boundary is duplicated
  in these declarations, and new records take effect without editing scopes.yaml.
  `substitute.tick_size` holds `{value: 0.01, gap: G-0005, boundary: first_record}`;
  its exclusive date bound is the earliest stock tick record's `effective_from`,
  recomputed from the records. The gap ID is validated against known_gaps.yaml.
  This is a declared substitute, not a sourced tick record.
* Top-level `context_keys` declares type (`bool`, `int`, `enum`, `str`), enum `values`,
  integer `min`/`max`, and optional event metadata. Adapter-specific `adapter_min`
  `adapter_type` (the legacy `st` parser returns text),
  and `adapter_validate` preserve the old adapter's narrower validation. Unknown
  context keys are refused by Python, CLI and MCP, with the closest known names.
  Known keys keep existing value/constraint semantics. `adapter_output_fields`
  transcribes the existing adapter column order; event columns come from event keys.
* `data/cn/rules.yaml` is new: no rule-declaration file existed. It declares the
  global rule vocabulary, `group` (fee/trading_fee/family/scope), `context` (null
  means use the scope requirements; a list intersects those requirements), and
  explicit `context_by_registry` overrides. Rule-specific scope requirements are
  then added as before. Its location does not restrict its vocabulary to CN rules.

`marina_rules_core.registry` is the only interpreter of these new fields. Its
market/scope/code/context/rule values are immutable; lookups return a declared
answer or raise `RegistryGap`. Unknown scope names are refused. The decision API `resolve` keeps its documented
`OUT_OF_COVERAGE` envelope with no result at `_resolve` (conformance DSC-0007 and
CTX-0006); other public scope queries raise `RegistryGap` (`ValueError`). Unknown
rule names retain their established not-covered diagnostics. The registry is cached per dataset directory and
included in the precompiled payload (loader revision 4). All new YAML files enter
the dataset digest; tracking registries remain excluded as before.

When a fill's scope is inferred from its context, a known code allocation class
that differs from the scope's class produces `SCOPE_CONTEXT_CONFLICT` and withholds
the stamp. An entirely unknown allocation retains the previous inferred outcome;
this stage does not redefine stamps or market selection.

A refused inferred-scope row leaves the same-code, same-day comparison group,
just as a refused named-scope row does. Its neighbors can therefore lose
`ROWS_DISAGREE` and show their own `PRICE_OUTSIDE_BAND`, `RULE_MISSING`,
`MARKET_REQUIRED`, or no finding. The refused row still prevents every stamp.
A B-share code paired with the other exchange is `ROW_INVALID` on either path;
other allocation-class contradictions are `SCOPE_CONTEXT_CONFLICT`.

Except for that explicit `resolve` envelope, public scope queries refuse unknown names with `RegistryGap` (`ValueError`) rather
than returning a minimum-band boolean, empty collection or unchanged family name.
For valid declared orders only, `RecordLookupGap` is translated at `_min_tick_value`
to the documented absent floor (`None`, hence `min_tick_band=False`), at
`_rounding_record` to its documented `KeyError`, and at `_transfer_fee_record`
to the fee API's documented `KeyError`. Other registry errors propagate unchanged.


## Market selection and decision contract v2

<!-- decision-statuses -->
`DETERMINED`, `MISSING_CONTEXT`, `OUT_OF_COVERAGE`, `MARKET_REQUIRED`, `CONFLICT`, `UNVERIFIED`, `NOT_YET_PUBLISHED`, `UNKNOWN_PUBLICATION`, `BEYOND_TRACKING`
<!-- /decision-statuses -->

This is the complete decision-status list, also returned by capabilities and the
JSON Schema. `contract_version` is `"2"`.

A single MIC asks about that exchange. `A+B` asserts a common answer on every
named exchange. `None` / omitted market asserts a common answer on every
exchange in the scope registry's `markets` that is open on the query date,
including open exchanges for which no rule record exists. The scope determines the registry; omitting a market for an
HK or US scope never selects the China registry.

Each exchange uses its declared lookup scope and its own record. A joint record
can answer either of its single exchanges. Values **and units** must agree.
An exchange outside the scope gives `OUT_OF_COVERAGE` with
`reason_code: "NOT_FOR_SCOPE"` and the allowed markets. Missing exchanges give
`OUT_OF_COVERAGE` with `reason_code: "MISSING_EXCHANGE"`, sorted `missing_markets`
and `answered_markets`, and known gaps (no partial values). Naming an unopened exchange gives
`EXCHANGE_NOT_OPEN`, after the scope-membership check. Different values
give `MARKET_REQUIRED`, with `market_values` keyed by exchange: name one exchange
to continue. Multiple records in force on the same exchange remain `CONFLICT`.
Publication checks apply separately to each exchange.

When one record covers the entire range, `record_id` is that record's ID. When
several records agree, `record_id` is null and `record_ids` is a sorted list of
all contributing IDs; evidence is their union, the effective interval is their
intersection and verification is their weakest level. A common publication
date is the latest contributing publication date, or null if any is unknown.
`record_at` returns a common Record with the same null `id` and `record_ids`.

`record_at`, `rule_at` and `tick_size` raise `MarketRequired(LookupError)` for
differing values. Missing/out-of-scope answers raise `KeyError` subclasses;
`RuleConflict`, `NotYetPublished` and `PublicationUnknown` retain their meanings.
`limit_price` computes the entire old calculation separately on each exchange,
then compares the final up/down pair. Statutory fees compare component
(rule, rate, basis) lists; no market is silently substituted.

Tracking uses each answering record's storage scope. Any member beyond its
tracked-through date makes the answer beyond tracking. Coverage is complete
only when all exchanges in range are complete.

Registry code allocations use **longest active prefix wins**. Duplicate prefixes
and duplicate YAML mapping keys are load errors. No matching prefix returns
CodeInfo with null exchange, class and board. An invalid registry is never
converted into an unknown code. Scope markets must include every market named
by their records; a market provenance reference must refer to its own exchange.
`records.cache_clear()` invalidates registry derivations after records change.

The checker resolves an effective exchange before its checks. A single MIC
must agree with a known code allocation (`ROW_INVALID` on contradiction). A
joint or missing market needs a known code exchange, belonging to the joint set
when supplied; otherwise `MARKET_REQUIRED` prevents a stamp. Same-day consistency
uses code digits, effective exchange and trading day. Allocation remains a
convention; a fact or exchange inferred from it requires `as_inferred`, never `verified`.

The MCP limit-price result follows the same complete-pair comparison. If band or rounding parameters differ but the final prices agree, it returns the common prices, sets the non-common parameter to null, and supplies `price_limit_pct_by_exchange` or `rounding_by_exchange`, with the contributing record IDs.


### Exchange opening dates and storage candidates

A `markets.yaml` entry may declare `opened: 'YYYY-MM-DD'` and `opened_record` together; the cited record must name exactly that exchange and start on that date, and no record including the exchange may start earlier. Without these fields the exchange is always in range; an omitted market includes only exchanges open on the query date, while explicitly naming an unopened exchange refuses with `EXCHANGE_NOT_OPEN` (scope membership is checked first). Coverage uses `[start, end)`: it includes exchanges open before `end`, clips each exchange's start to its opening date, and refuses if none is in range.

A scope's optional `lookup_candidates` maps an exchange to unordered storage scopes (`self` means the asked scope), for all rules. The loader derives the storage scope from record intervals; candidates overlapping for the same rule/exchange refuse the dataset. No active candidate is a missing exchange under the asked scope; `price_lookup` remains a separate declaration.

Market-related `OUT_OF_COVERAGE` decisions carry `reason_code` from the closed set `NOT_FOR_SCOPE`, `EXCHANGE_NOT_OPEN`, `MISSING_EXCHANGE`. The last carries sorted `missing_markets` and `answered_markets` lists, without answered values; callers may name one exchange or a joint market of the answered ones. `markets.Missing` carries the corresponding tuples (also available as the cause of public Python `KeyError` wrappers); its reason and the decision's reason end with that action. `Record.record_ids` is an empty tuple on stored records and is omitted from stored-record wire serialization; a derived common answer carries its sorted source IDs.

### Date-dependent storage and opening ranges

`lookup_scope(rule, scope, market, date=...)` selects a dated storage scope. Without a date, multiple possible storage scopes (or no candidate record) refuse with a request for a date. Inventory APIs enumerate the declared candidates without selecting a winner.

Coverage of a named exchange (including a joint market) includes its pre-opening interval as an `EXCHANGE_NOT_OPEN` gap and reports `partial`. An omitted market includes each exchange only from its opening date, with no pre-opening gap.

Equal multi-exchange calculator components carry a null `record_id` and sorted `record_ids` when their source records differ. Refusal exceptions expose `reason_code`, `missing_markets` and `answered_markets`; CLI and MCP errors retain these fields.


Common-record fields are defined as follows: one contributing stored record is
returned unchanged, including its original market and scope. For several records,
`rule`, `value` and `unit` are the agreed fields; `id` is null, `record_ids` contains
all distinct IDs in sorted order, `market` joins the selected exchanges in sorted
order and `scope` is the scope asked. `effective_from` is the latest start;
`effective_to` is the earliest finite end (null if all are open-ended).
`published_at` is the latest publication date, or null if any is unknown;
`verification` is the weakest level (verified, single-source, unverified).
`sources` is the distinct union in record-ID order, preserving each record's source
order; decision `evidence_refs` projects url/publisher/date/kind/content_sha256
and de-duplicates those projections for a merged answer. `notes` is empty,
`file` and `recorded_at` are null, and `contracts` is retained only if all agree.
A decision exposes the corresponding complete result, provenance, tracking and
warnings; a refusal exposes no record or value except where its status specifies it.
When scope membership or an opening date prevents an exchange range from being
evaluated, the per-exchange tracking range is empty; the decision's tracking is
`{tracked_through: null, beyond: null}` and warnings are empty.

A `lookup_candidates` list need not include `self` and may be declared for any
exchange in the scope: only the listed scopes participate, and exactly one must
have a record in force for the rule, exchange and date.


## Standard fill log v1

UTF-8 (BOM accepted), comma-separated CSV; use lower-case headers. The known columns are exactly
`date, code, side, price, prev_close, market, scope, fee, turnover, day_high, day_low, list_date, decimals, row_error`
followed by **every key in the registry's `context_keys`** (all registries, sorted by name).
Cells follow the grammar of the direct fill-log reading gate above. Direct market cells accept MICs only; exchange aliases such as
SH / SSE belong to adapters. MIC affixes on codes remain accepted, but alias affixes such as `.SH` now require an adapter.
A code affix is not evidence that a single market cell was written. Code affix case is folded to upper case.
`XSHG600001` and `600001.XSHG` remain different rows as written and get different stamps.

Unknown columns are allowed, never used to select or check trading rules, and listed in sorted
`columns_not_interpreted`. Their names and raw cell text enter the fingerprint, including whitespace.
There is no `x_` requirement. `row_error` is a known standard column on every path: empty
means no diagnostic; nonempty text is reported as `ROW_INVALID` and prevents a stamp, including
a file written by `adapt -o`. It participates in the fingerprint like every known column and
is therefore empty in any stamped log. A present empty column differs from an absent column.
UTF-8-unencodable cells (including lone surrogates from JSON) are unread and prevent a stamp;
unencodable header names are file-level errors. A NUL byte anywhere in a CSV file makes the entire file unreadable (exit 2).
Python mapping cells retain unknown UTF-8 text, including NUL and long cells, exactly; known cells follow their own grammar and size limits.

Column ambiguity uses one function, `read.column_signature`: ASCII case folding, removal of all
whitespace and of `-` and `_`, then removal of one trailing `s`. For example `fees` resembles `fee`,
and `prev close`, `prev-close`, `PrevClose`, `prevclose` resemble `prev_close`.
Noncanonical aliases are derived from every adapter format mapping to a standard field (including exchange → market), using that same signature. An unknown name matching a canonical or adapter-alias signature produces file-level `COLUMN_NAME_AMBIGUOUS`, naming
both columns; row findings still follow. Duplicate nonempty signatures are file errors before
checking. Previously accepted known headers (Unicode `strip()` padding and case folding, e.g.
` Date ` → `date`) retain that acceptance. Unknown names retain their original case and padding.
Repeated empty header names with empty cells remain allowed; nonempty unnamed cells are refused.

### What the stamp promises

A non-empty direct log with no findings, unread cells or relaxing options gets the weakest basis among its checked rows (`rows_by_basis`). `verified` / `rules-verified@<data version>+core<core version>:<hash32>` means every fact needed by the checked rules was written in a row cell, with an explicit scope and single MIC, and agreed with that scope. `as_inferred` / `rules-checked-as-inferred@…` means a scope, listing-day index (including the 60-day `list_date` margin), board or exchange came from inference or code-allocation conventions. `as_declared` / `rules-checked-as-declared@…` means at least one fact rests only on naming a scope; it takes precedence over inference. Only `verified` sets `rules_verified: true`.

All three stamps concern the rows **as written**. They do not confirm that a listing date, ST status, board or code is true of the real security. They say nothing about look-ahead bias, survivorship, capacity or statistical validity, or checks that `fee_check` / `tick_check` mark as not performed. Read `declared_facts` and `--rows` fact bases (`supplied`, `code`, `list_date`, `declared`, `assumed`) to see which facts Marina did not read directly from the log. An unwritten scope or absent/joint market also requires inference. `supplied` means consistent with the row's scope, never independently confirmed.

V4 commits to the complete canonical table, including every context cell and every unknown column, row order, checking options, core version, data version and full dataset digest. The complete SHA-256 is `stamp_sha256`; the string contains its first 32 hexadecimal characters. Every old stamp changes. Reproduce it with the same input, options, core and data; see [Standard fill log v1](#standard-fill-log-v1).

Each read row retains direct/adapted provenance through iteration, indexing, slicing, generators,
list/tuple/comprehension, copy/deepcopy and pickle. Mixing provenances raises `ValueError`.
The explicit `.to_records()` and `[dict(r) for r in table]` exports produce plain records;
checking them rereads every field through the direct-input gate. The mapping's `keys()`,
`items()` and `__getitem__` expose the same fields. A refused row exports `row_error`; nothing else is promised about how a refused cell is written.
The guarantee is carried by the `row_error` column: a caller who removes or overwrites that column before
checking has removed it.
Every refusal, whether attached to a named column or structural (including overflow,
short row and unnamed column), contributes to the standard
`row_error` column: unique reason codes in lexical order, joined by `; `. If a `row_error`
cell already exists, its text comes first, followed by `; ` and those codes (an empty cell
adds no prefix; an unread cell contributes its stored raw diagnostic). `.to_records()` does
not raise for these rows. Re-reading reports `ROW_INVALID` and gives no stamp. `adapt -o`
uses the same record export when writing CSV. Exporting reader-refused rows cannot strengthen
the stamp, reduce the refused-row count or produce a stamp where there was none.
This holds both when passing exported objects back and when writing them with `csv.DictWriter`
and reading the resulting CSV text. The adapter report's `rows_refused.row_error` counts every
row with a written diagnostic: `rows` is the count, `first_rows` the first ten row numbers,
and `row_numbers` the complete list of one-based row numbers, including structural refusals.
`rows_refused.row_error` is a total: its rows also appear under the per-reason entries, so the entries do not add up.
Both record exports retain the complete canonical date/time used by the fingerprint, so a
clean direct table retains exactly the same stamp string after either export and re-read.
Hand-constructed ReadRow/Table objects are outside this reader guarantee.

Adapters convert and never stamp: `--format` and Python `adapt_rows` / `adapt_files` return adapted provenance and `stamp: null`. Write with `marina-rules adapt <source.csv> -o FILE`, then check FILE to obtain a stamp about that written file. It does not vouch for the original export. The adapter report's `source_sha256` traces each input file, `columns_not_used` lists unused columns, and `conversions` counts transformations. Fees and turnover retain their signs and precision; `fee=-5` is refused, not repaired. Unknown columns need no `x_` prefix; `columns_not_interpreted` lists them and their raw text is fingerprinted. Near-miss known names (such as `fees` or `prev-close`) are refused; existing known-header case/padding aliases remain accepted.

No stamp is emitted for zero rows, any finding, any unread cell, ambiguous columns, adapted
provenance, or a relaxing option. The single `read.CHECK_OPTIONS` table declares band tolerance
(positive), no-tick (`tick=false`), assume-seasoned and assume-not-st as relaxing; a row's
`decimals_override` also relaxes the run. A decimals cell equal to the recorded tick is not an override.
`strict` is a checking option and enters the hash. `per_row` and `top_codes` are display
options: they change the report, never the stamp. The report echoes all seven options; the
single `read.CHECK_OPTIONS` table classifies each as `checking` or `display`. Every clean
row must have a checked basis; an internal violation raises rather than guessing a stamp.
`INCOMPLETE` is not a public withheld reason: every reader refusal or early check exit
already produces a finding, and every successful check supplies a basis. `stamp_withheld` is null on a stamped
report, otherwise a reason code and sentence (for adapted input, the sentence says to write the table with the
adapter's `-o` option and check the written file).

### Fingerprint v4

```
sha256("marina-stamp/4\n"
       + "core=" + core_version + "\n"
       + "data=" + data_version + "\n"
       + "digest=" + full_dataset_digest + "\n"
       + "options=" + canonical_json(options) + "\n"
       + "kind=" + stamp_kind + "\n"
       + canonical_table_bytes)
```

All strings are UTF-8. Options JSON has sorted keys, no extra spaces, no ASCII escaping and no
NaN/Infinity. It contains only the five checking options (`strict`, `tick`,
`band_tolerance_pct`, `assume_seasoned`, `assume_not_st`). Numbers are normalized decimal JSON
tokens without an exponent: numeric objects `-0.0`, `0`, `0.0` and `Decimal("0e0")` all hash as `0`.
The shared checker option reader follows the Argument grammar above at Python, MCP and CLI
boundaries: text `-0`, `+0`, `020`, `0e0`, `1e-1` is refused; `top_codes` also refuses text
`1e1` and `20.0`. Numeric objects are admitted by value and canonicalised. Present known columns use the fixed order above then sorted
registry context keys, followed by unknown columns in UTF-8 byte order. The header and every row
end with LF. TAB separates cells. Within each name or cell, escape backslash as `\\`, TAB as
`\t`, LF as `\n`, and CR as `\r` (backslash first). This prefix code is uniquely decodable;
escaped separators can never be confused with field or row boundaries.

Empty cells are empty strings. Decimal numbers use `format(Decimal.normalize(), "f")`, with
negative zero rendered as `0`. Booleans are `true` / `false`; case-insensitive enums use registry
spellings; market members are sorted MICs. Dates are `YYYY-MM-DD`; timestamps are
`YYYY-MM-DDTHH:MM:SS.ffffff+08:00` (always six fraction digits). The checker still groups by
trade date, but the fingerprint preserves the time. An absent column differs from a present
empty column. Unknown cells are their raw text. File name, encoding BOM, CSV quoting, transport,
column order and platform line endings outside cells do not enter the fingerprint.

### Adapter transformations

No adapter emits a stamp. Output includes every standard column and every context key, plus
`row_error` to carry conversion contradictions. Recognized context names that cannot map are
errors; unused columns appear in `columns_not_used`. Failed conversions retain the source cell
for the checker to refuse. `conversions` counts actual transformations by kind; zero counts are
omitted. Whitespace is counted once per source cell (including joined tables); other conversions
are counted when the converted field is produced. Multiple kinds can apply to one cell.

| Kind | Input → output / operation |
|---|---|
| `header_normalization` | ` PRICE ` → `price` when matching a format column |
| `whitespace_trim` | `　10　` → `10` on all consumed fields; Unicode White_Space (the explicit set below, excluding U+001C–001F) is trimmed only if a non-empty value remains |
| `date_respell` | Dates become `YYYY-MM-DD`; timestamps retain hour/minute/second and six fractional digits with `+08:00`; aware datetime converted to UTC+8 |
| `side_alias` | `B`, `买入`, `BUY` → `buy`; format-defined `short` → `sell` only for vn.py |
| `side_from_sign` | backtrader `amount=-100` → `sell` (quantity magnitude used for derived turnover) |
| `code_split` | Exchange affixes become MICs; without a source exchange column, `600000.SH` / `sh600000` → `600000.XSHG` and market remains empty |
| `exchange_enum_prefix` | vn.py only: case-insensitive `Exchange.SSE/SZSE/BSE` enum strings; other dotted values are preserved |
| `exchange_alias` | `SH`, `SSE` → `XSHG`, through `registry.alias`; enum prefixes require the declaration below |
| `boolean_alias` | Exact case-insensitive tokens after whitespace trim: `1`, `1.0`, `t`, `true`, `y`, `yes` → `true`; `0`, `0.0`, `f`, `false`, `n`, `no` → `false`, for every carried boolean column (before 1.2.0 this table applied only to ST columns; from 1.2.0 it applies to every carried yes/no column; `1.0` / `0.0` is how pandas writes a float column). Any other text (`2`, `1.00`, `on`, `是`, `否`) is passed through raw and refused; the cell is matched as text, never parsed as a number. |
| `turnover_product` | no turnover, price `10`, quantity `-100` → `1000` |
| `fee_sum` | no total fee, commission `5` + tax `0.123456` → `5.123456` |
| `join_value` | missing field + matching bars/listing/ST table → supplied joined value |

ST joins require a matching source row. A security absent from an ST table stays unknown; absence never writes `st=false`.

An existing fee/turnover cell is never replaced by its absolute value and never rounded to four
decimals: `-5` stays `-5`, `5.123456` stays `5.123456`. An explicit signed quantity can determine
direction where the format defines it. UTF-8 BOM handling is a transport convention; CSV structure uses the direct reader
(strict quotes, row widths and normalized header uniqueness after explicitly selected decoding and splitting). Source file digests cover the original bytes.

### Three-row worked example

Input CSV (all facts supplied, one MIC per row):

```csv
date,code,side,price,prev_close,market,scope,board,listing_day_index,st_status
2024-06-03,600001,buy,10,10,XSHG,main_board,main_board,500,false
2024-06-03,600002,buy,10.5,10,XSHG,main_board,main_board,500,false
2024-06-03,600003,sell,9.5,10,XSHG,main_board,main_board,500,false
```

The complete hash input follows literally (TAB between table cells, LF after every line,
including the final row). The canonical table begins at the `date` header after `kind=verified`.

<!-- stamp-v4-example -->
```text
marina-stamp/4
core=1.2.1
data=2026.12.21
digest=b2fada0db93138f825b6cb72971e4c81d22ddc07bd6acb7e2c365931b7e54c47
options={"assume_not_st":false,"assume_seasoned":false,"band_tolerance_pct":0,"strict":false,"tick":true}
kind=verified
date	code	side	price	prev_close	market	scope	board	listing_day_index	st_status
2024-06-03	600001	buy	10	10	XSHG	main_board	main_board	500	false
2024-06-03	600002	buy	10.5	10	XSHG	main_board	main_board	500	false
2024-06-03	600003	sell	9.5	10	XSHG	main_board	main_board	500	false
```

Full SHA-256: `9ce0c3692e7d3043e56cca0dad6ee0666b43c835319be8eb4e602a66c9a640df`.

<!-- stamp-v4-sha256: 9ce0c3692e7d3043e56cca0dad6ee0666b43c835319be8eb4e602a66c9a640df -->

Stamp: `rules-verified@2026.12.21+core1.2.1:9ce0c3692e7d3043e56cca0dad6ee066`.

<!-- tracking-meaning -->
After tracked_through, every answering record is a carry-forward, including a closed record. On an untracked market or scope, open-ended answers remain flagged on every date; closed answers are also flagged after the data/VERSION release day. require_tracked refuses those carry-forwards.
<!-- /tracking-meaning -->

Coverage gap objects always contain `rule`, `market`, `reason_code`, `from`, `to`, `known_gap_ids` and `known`.
`reason_code` is `MISSING_EXCHANGE` when no record covers the interval, or `EXCHANGE_NOT_OPEN` before opening.
Python row dictionaries have no width; `None` means an empty cell (also JSON null / pandas missing values).
To check CSV width use `marina-check FILE` or `check_rows(read_csv_table(path))` (imports: `from marina_rules.check import check_rows`; `from marina_rules.read import read_csv_table`), not `list(csv.DictReader(f))`.
The shared precheck refusal set is `ROW_INVALID`, `SCOPE_UNDETERMINED`, `SCOPE_CONTEXT_CONFLICT`,
`ROWS_DISAGREE`, `MARKET_UNSUPPORTED`, `MARKET_REQUIRED`. These rows enter neither fee/tick counts nor `rows_by_basis`.
Adapter reader refusals are counted per reason under `rows_refused`; `row_error` counts their union with conversion conflicts and source diagnostics.
Text from the source's own `row_error` column is counted under the one key `source_row_error`, whatever it says; the reader's structural reasons written into that column keep their own keys.

Adapter CSV input uses the direct structural reader after explicit decoding and delimiter selection
(default UTF-8 comma CSV). Duplicate normalized headers are file errors except the rqalpha format's declared
identical datetime pair. Unclosed quotes are file errors; row-width errors survive in `row_error`.
Unread exchange cells survive in `market`, so an unsupported or misspelled exchange cannot become code inference.
Unused columns resembling a canonical name or a name declared by the selected format cause
`COLUMN_NAME_AMBIGUOUS` (exit 2; no output file). Names belonging only to another format remain in
`columns_not_used`: for example, generic does not interpret backtrader's `amount` column. Selecting a format
explicitly selects its readings; inspect this report before relying on the exported table.
Context integers require `numbers.Integral` (excluding `bool`) in Python/MCP and ASCII `-?[0-9]+` in CLI;
valid integers retain their existing scope semantics, including values outside registered bounds
(e.g. `listing_day_index=0` returns `MISSING_CONTEXT`). A maximum of 4096 significant decimal digits
(excluding sign and leading zeros) applies to integers in both transports. Context enums require an exact,
case-sensitive registered value. Python `None` / JSON `null` means the key was not supplied, before type
validation; required facts can therefore yield `MISSING_CONTEXT`. CLI has no null spelling:
`board=` remains an invalid empty argument.
Python/MCP context booleans require `bool`; convert `numpy.bool_` explicitly with `bool(x)`.


Adapter input transport is explicit: `--encoding utf-8|gb18030` (default `utf-8`) and
`--delimiter comma|tab` (default `comma`) apply to fills and all three joined tables together.
There is no encoding fallback or delimiter sniffing. A missing column is blamed on the delimiter only when the
header was evidently not split (one header cell containing a tab, comma or semicolon, or no header cell the format
reads); otherwise the message names the missing column and the `--map` option. GBK exports can be read with
`marina-rules adapt trades.csv --format rqalpha --encoding gb18030 -o fills.csv`; tab exports add `--delimiter tab`.
Alternatively, convert bytes first: `iconv -f GB18030 -t UTF-8 trades.csv > utf8.csv`.
Semicolon-delimited input must first be converted to comma CSV. `marina-check fills.csv --format generic` accepts
these options; direct checks always require UTF-8 comma CSV. Python `adapt_files(path, opts,
encoding="gb18030", delimiter="tab")` and `read_table` expose the same explicit choices.
Reports record each input's `source_encoding` and `delimiter` under `source_transport`;
`source_sha256` hashes original bytes.

`--map market=COLUMN` and `--map exchange=COLUMN` name the same field. Existing market/exchange
columns are compared even with a mapping. A signed quantity must agree with an existing side column.
`--map` selects a primary column; it cannot erase a conflicting canonical or unread alternative column.
`--ignore COLUMN` (repeatable; Python `adapt_rows(..., ignore=[...])`) explicitly excludes an unselected
column, such as a separate `time` beside `date`. A selected primary column or sign column cannot be ignored.
Ignored columns are reported in `columns_ignored`, omitted from output, and outside the stamp's scope.
`columns_used` records actual reads; `columns_compared` lists compared alternatives, which are not unused.
Incomplete fee components, or components beside an explicit total, have no total-fee reading and remain
in `columns_not_used`; mapping them explicitly is refused. A resolved unread quantity refuses the row even
without a fee. Partly empty commission/tax components refuse the row when no total can be formed.

The RQAlpha format declares exactly two identical-name `datetime` columns (index plus retained column),
whose cells must be byte-for-byte equal as decoded text. Different cells refuse the row; all other duplicate
headers remain file errors. This declaration is from the RQAlpha source, not from a generated file.
`trading_datetime`, when supplied, is compared with the fill timestamp; disagreement or an unread value
refuses the row. Night sessions with different trading dates are not converted into ordinary A-share fills.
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
too few cells or an unnamed cell refuses the table, with its row number. Join ambiguity checks cover only that table's supplied fields, declared aliases and source diagnostics;
Tushare stock_basic's unrelated `market` column is listed as unused.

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

Text context cells (such as `contract`) containing U+001C–001F are `bad_text`; those characters are neither whitespace nor admissible context text.
