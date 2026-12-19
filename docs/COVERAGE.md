# Coverage in detail

What Marina records per market, which gaps remain, and up to which date the official sources were checked. The record
counts per market are in the README's [Coverage](https://github.com/David-Marina/marina-rules/blob/main/README.md#coverage)
table; the known gaps of each registry are listed, with reasons, in `data/cn/known_gaps.yaml`, `data/hk/known_gaps.yaml`
and `data/us/known_gaps.yaml`.

## What each market records

| Market | Price limits | Fees | Sessions / auctions | Tick & lot | Settlement | Margin |
|---|---|---|---|---|---|---|
| China A-share (XSHG, XSHE, BJSE) | ✅ incl. B-share, ETF, convertible, delisting, REIT; one-tick floor per exchange (explicit `false` where none) | ✅ handling and regulatory fees for SSE / SZSE stocks, convertibles, funds, REITs and B shares and the handling fee of BSE shares; bond and money-market ETFs waived under their own scopes; not recorded for the BSE regulatory fee, BSE convertibles, block trades or fixed-income-platform terms; normally inside commission, excluded from the statutory floor; convertibles / funds / REITs: stamp duty and transfer fee recorded as not levied; stamp duty both sides from 2005-01-24, transfer fee incl. SSE par-value basis before 2015-08-01, commission cap/minimum for stocks, funds, REITs, SSE convertibles 2006-07-01..2021-12-31 and SZSE convertible cap 2006-12-30..2014-08-25; BJSE and later convertible commission unresolved | ✅ `session_schedule` per exchange since 2006 (stocks, funds, convertibles, REITs, BJSE) | ✅ tick (stocks, B shares, funds, convertibles, BJSE) | ✅ `min_holding_days` (stocks, B shares, BJSE, convertibles, REITs, fund types) | n/a |
| CFFEX stock-index futures (CCFX: IF, IH, IC, IM) | ✅ `price_limit_pct_of_prev_settlement` from each listing day (IF 2010-04-16), incl. the ±7% week of 2016-01 | ✅ `trans_fee_rate`, `close_today_fee_rate`, `delivery_fee_rate` (from 2015) | ✅ from listing | — | ✅ same-day round trip (`min_holding_days` 0) | ✅ non-hedge `margin_ratio` from 2015-09-07 |
| CFFEX treasury bond futures (CCFX: TF, T, TS, TL) | ✅ from each listing day (TF 2013-09-06) | ✅ `trans_fee_per_lot`, `delivery_fee_per_lot` | ✅ from listing | — | ✅ same-day round trip | ✅ non-hedge (TF 2015-03-16 → 2015-09-12 a known gap) |
| SHFE (XSGE: CU, AL, ZN, PB, NI, SN, AO, AD, AU, AG, RB, WR, HC, SS, FU, BU, RU, SP, BR, OP, CM) | ✅ from 2024-01-01 (AD, OP from listing; CM from its announced listing, 2026-12-18) | ✅ trading and close-today fees (rate or per lot; where contracts are priced apart, by `contract`, some intervals known gaps) | ✅ incl. night session (`night`, `day_call`) | — | ✅ same-day round trip | ✅ speculative, from 2024-01-01 |
| INE (XINE: SC, LU, NR, BC, EC) | ✅ from 2024-01-01 | ✅ trading and close-today fees (SC by `contract`) | ✅ incl. night session (EC: day only, from listing 2023-08-18) | — | ✅ same-day round trip | ✅ speculative, from 2024-01-01 |
| CZCE (XZCE: AP, CF, CJ, CY, PK, SR, OI, RM, TA, MA, SA, FG, UR, PF, PX, SH, SF, SM, PR, PL, SO, WH, RS, PM, RI, JR, LR, ZC) | ✅ from 2024-01-01 (PR from 2024-08-30, PL from 2025-07-22, SO ordinary band from 2026-11-13; thinly traded products partly known gaps) | ✅ trading and close-today fees (tiers by `contract`; SO from 2026-11-12) | PF and PR only | — | ✅ same-day round trip (SO from 2026-11-12) | ✅ speculative, from 2024-01-01; SO is a known gap |
| GFEX (SI, LC, PS, PT, PD, LI) | ✅ from 2024-01-01 (PS from 2024-12-26, PT and PD from 2025-11-27, LI ordinary band from 2026-11-27) | ✅ trading and close-today fee rates | — (not yet recorded) | — | ✅ same-day round trip | ✅ speculative, from 2024-01-01 |
| Hong Kong (XHKG: shares, ETFs) | ✅ none (`unlimited`); intraday pre-opening ±15% (`opening_auction_limit_pct`, from 2020-10-19; before it a known gap), closing-auction ±5% (`closing_auction_limit_pct`) and VCM triggers (`vcm_trigger_pct`) recorded as separate rules; the short-selling tick rule (`short_sale_price_test`) is a short-sale restriction, and the CTS quotation spread limit (`order_spread_limit`) and order-price multiple check (`order_price_multiple_limit`) are order-entry checks, not price limits | ✅ stamp duty both sides, SFC / AFRC levies, Investor Compensation levy (suspended: 0), trading fee, trading tariff, settlement fee (ETF stamp duty before 2015-02-13 is a known gap) | ✅ shares, ordinary full day (CAS phase-in 2016-07-25 → 2019-10-08 and ETFs are known gaps) | ✅ spread table (`tick_size_table`): shares; ETFs by Part (context `spread_table`; Part B ETFs under scope `hk_etf_part_b`); board lot not recorded | ✅ T+2 (`settlement_cycle_days`), same-day resale (`min_holding_days` 0) | n/a |
| US equities (XNYS, XNAS: common stocks, ETFs) | — (no record: known gaps G-US-0001 / G-US-0002); intraday LULD bands (`luld_band`; the overnight bands announced for 2026-12-06 as a separate rule, `luld_band_overnight`), market-wide circuit-breaker levels (`mwcb_decline_levels`) and single-stock trading-pause thresholds (`single_stock_pause_pct`, 2011-08-08 → 2013-04-08) recorded as separate rules; the Rule 201 short-sale price test (`short_sale_price_test`) is a short-sale restriction, not a price limit | ✅ SEC Section 31 fee, FINRA TAF (sells; fee holiday 2026-10-01 → 2027-01-01); CAT LLC fee and historical assessment per executed equivalent share (`cat_fee_per_share`, `cat_historical_assessment_per_share`, from September / October 2024) | ✅ per primary listing exchange: core session and opening / closing crosses (NYSE-listed stocks; Nasdaq-listed stocks and ETFs), Nasdaq `extended_hours` from 2013-03-18, with the night session announced for 2026-12-06 (`overnight`; NYSE ETFs and NYSE extended hours are known gaps) | ✅ Rule 612 minimum quotation increment (`min_quote_increment`) | ✅ T+3 → T+2 → T+1 (`settlement_cycle_days`), same-day resale (`min_holding_days` 0); account-level pattern-day-trader minimum (`pattern_day_trader_min_equity`, to 2026-06-04) | n/a |
| DCE (Dalian Commodity Exchange) | not covered | — | — | — | — | — |
| Crypto | not covered | — | — | — | — | — |

Blank cells are blank on purpose. A missing rule raises `KeyError`; it does not return a guess.

- **China A-share** also records the SSE STAR growth-tier risk disclosure requirement (`retail_risk_disclosure_required`,
  from 2025-07-13; the caller supplies `star_growth_tier`).
- **Futures**: Marina records the product-level speculative (non-hedge) margin, the ordinary-day band and the exchange's
  own fees. Where one product carried different values for different contracts, the record carries a contract selector
  (pass `contract`) or the interval is a known gap — never one value for all. The share of `single-source` records
  differs a lot by exchange (CZCE almost all, GFEX most); each record's `notes` say why. Commodity
  futures coverage starts 2024-01-01.
- **DCE is not covered**: no Dalian Commodity Exchange product has a record or a coverage target.

## China A-share gaps that remain

Every gap that remains is listed as `unresolved` in
[`coverage/cn_targets.yaml`](https://github.com/David-Marina/marina-rules/blob/main/coverage/cn_targets.yaml) and
counts as **not covered**:
convertible-bond commission cap — SZSE 2006-07-01 → 2006-12-30 and 2014-08-25 → open, SSE 2021-12-31 → open — and minimum —
SZSE 2006-07-01 → open, SSE 2021-12-31 → open (no official text states a level, or says there is none, for those periods); BJSE
stock commission cap / minimum 2021-11-15 → open (no official text sets one);
convertible handling fee — SSE 2009-12-01 → 2010-12-01 (G-0526, 365 days), SZSE 2006-07-01 → 2006-12-30 (G-0527, 182 days);
SZSE fund and B-share handling fee 2006-07-01 → 2006-12-30 (G-0528, G-0529); money-market ETF handling fee from the first
listing to 2015-08-01 — SSE from 2013-01-28 (G-0530), SZSE from 2014-10-20 (G-0531).
CI fails on any gap not so listed. The context-free ChiNext delisting scope has no record from 2020-08-24 to 2020-12-31
(the band depended on the entry date, G-0016); those days count as covered because the split scopes
`delisting_chinext_pre0824` / `delisting_chinext_post0824` answer them, and only while both are complete (`answered_by`).
Coverage targets exist for China A-shares only; for the other markets the table above and
each market's `known_gaps.yaml` are the statement.

## Tracked through

The last date for which the official sources were checked for rule changes (`data/<prefix>/tracking.yaml`). What it
means for an answer: [dates and tracking](https://github.com/David-Marina/marina-rules/blob/main/docs/skill/dates-and-tracking.md).

| Market group | `tracked_through` | Checked against |
|---|---|---|
| China A-share (XSHG, XSHE) | 2026-12-18 | listing pages of SSE, SZSE, CSDC and MOF rules and notices, diffed weekly; new titles matching rule keywords reviewed by title |
| SHFE (XSGE) | 2026-12-18 | notices and daily settlement parameters, every trading day from 2024-01-02 |
| INE (XINE) | 2026-12-18 | daily settlement and trading parameters, every trading day from 2024-01-02; notices from 2026-11-03 only as republished on shfe.com.cn |
| CZCE (XZCE), GFEX | 2026-12-18 | daily settlement parameters, every trading day from 2024-01-02; notice lists read for the window (attachments of four CZCE rule amendments not read) |
| Hong Kong (XHKG) | 2026-12-18 | HKEX register of rule amendments, fee, trading-hours and minimum-spread pages, HKEX news releases and circular titles; government press releases and stamp-duty rate page. The SFC's own news list and the circulars themselves were not read |
| US equities (XNYS, XNAS) | 2026-12-04 | SEC fee-rate advisories, FINRA trading-activity-fee page, CAT fee alerts, Nasdaq equity trader alerts; NYSE trader updates and FINRA regulatory notices screened for hours, bands, circuit breakers and fees; every SEC document in the Federal Register. NYSE Arca's overnight trading was seen to start on 2026-12-06; whether Nasdaq's night session opened was not observed, so the date stays before it |
| BSE (BJSE), stock-trading scopes | 2026-12-18 | the rules in force in BSE's trading-management column, read in full; superseded editions, other BSE notices and fee notices not read |
| BJSE under scope `stock` (stamp duty, transfer fee), CFFEX (CCFX) | not tracked | open-ended answers are flagged on every date; closed answers are also flagged after the `data/VERSION` release day |
