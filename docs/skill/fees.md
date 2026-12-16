# Costing a China A-share trade with Marina

A topic of the Marina usage notes for assistants ([SKILL.md](https://raw.githubusercontent.com/David-Marina/marina-rules/main/SKILL.md)).
The full record-by-record account, with sources, is in
[docs/SCHEMA.md, "Fee rules"](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#fee-rules-coverage-step-2-2026102607)
and ["Handling fee and regulatory fee"](https://github.com/David-Marina/marina-rules/blob/main/docs/SCHEMA.md#handling-fee-and-regulatory-fee).

## What makes up the cost

Cost an A-share trade as stamp duty + transfer fee (statutory, on the investor) + commission (the brokerage
contract; use the cap where recorded). `statutory_fee_floor` supplies only the turnover-based stamp duty and
transfer fee. `handling_fee_each_side` (经手费) and `regulatory_fee_each_side` (证管费) are available as separate
rules, normally inside the commission: add them separately **only when the caller's commission is quoted net
of them (规费另收)**. The 2002 commission cap includes these fees and makes them its floor (A shares; convertible
commission caps are separate records). Never add them to an all-in commission.

Statutory fees of an A-share stock fill: `mr.statutory_fee_floor(turnover, side, date, market)` returns stamp duty of
that side plus the transfer fee, in CNY; `mr.statutory_fee_components(...)` gives each amount with its record id. Use
them instead of adding the rates yourself (0.0005 + 0.00001 is 0.00051, and the transfer fee was charged on par value
on the SSE before 2015-08-01 — the function leaves that component out and says so). Commission is not included.
From a shell: `marina-rules fees 86420 sell 2023-08-28 XSHG`.

## Handling fee and regulatory fee: what is recorded

These two rules record auction trades on SSE / SZSE in A shares, convertible bonds, listed funds, REITs and
B shares, and the handling fee of BSE shares (`bse_stock`, or `stock` with market `BJSE`); every record is
`single-source`. Bond ETFs and money-market ETFs have handling-fee records of their own (waived, `0`): ask under
`etf_bond` / `etf_money` with the fund type known — the `etf` rate is the fund rate and does not answer for them.
`0` is a sourced waiver or exemption, never the cost of a trade. Not recorded: the regulatory fee on BSE trades
(known gap G-0532 — do not substitute the SSE / SZSE 0.02‰), BSE convertible bonds, block trades and
fixed-income-platform terms. A missing record or a known gap is not a free
trade and not the fund rate.

## Traps by date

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

## Convertibles, funds, REITs and commission caps

For convertible bonds, listed funds and REITs, stamp duty and the trading transfer fee are recorded as `0` = not
levied on that instrument. Commission caps exist only where an official text states them (convertibles: SSE
through 2021-12-30, i.e. `effective_to` 2021-12-31; SZSE cap through 2014-08-24); other dates are
`OUT_OF_COVERAGE`, which does not mean "no commission". Never present a total cost from Marina alone.

## Which scope to ask under

China fee lookups need no listing-day or fund-type context. `convertible_day1` maps to `convertible`, and fund /
REIT member scopes map to their families, but the handling and regulatory fees still return `OUT_OF_COVERAGE` for those absent
fund / REIT records. Supplied context must agree with the asked scope. Ask stock fees under `stock`, not a board scope.
