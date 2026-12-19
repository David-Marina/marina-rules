# Changelog

Every Marina release, newest first. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

How to read an entry:

- **Dataset** is the first 16 hex of the dataset digest — the `sha256:` in `mr.citation()`. Two results
  that cite the same digest ran against byte-identical rules. The release notes carry the full 64 hex.
- **Corrected (re-run needed)** lists every change `python -m marina_rules.diff <previous> <this>`
  classifies as `correction` (Marina was wrong about the past, or history was re-cut), with its
  interval, plus any behaviour change the diff cannot see. **Added** = `coverage_added` /
  `regime_change`; **Changed** = renames, bookkeeping, metadata, code and docs.
- **Two packages, two kinds of entry.** `## [YYYY.MM.DD]` is a release of `marina-rules`, the package
  you install and upgrade (`pip install -U marina-rules`): the dataset. `## [marina-rules-core X.Y.Z]`
  is a release of the code, `marina-rules-core`, which `marina-rules` depends on. They are released
  separately: a data release does not need a new code release, and the reverse; a data release that
  needs newer code says so and requires it. Entries up to and including 2026.11.16 are from before
  the split, when `marina-rules` carried the code too; their version names both.
- **Versions are names, not release dates.** The date after each heading is the release date in Asia/Tokyo.
- **Version scheme.** Data: `YYYY.MM.DD`, and `YYYY.MM.DD.N` for a further release on the same day — never a
  letter suffix, which PEP 440 reads as a pre-release (GOVERNANCE.md). Code: semantic versions from
  `1.0.0`. The release workflow refuses any tag that `packaging` reports as a pre/dev release.
- **Compatibility.** A code entry says which data it reads (the oldest data version and the data
  formats); a data entry that needs a newer code release says so.

## [2026.12.21] - 2026-12-21

**In three lines.** *Rules:* no recorded value changed, and no record was added or removed; the notes of the six
corrugated base paper records now say what was seen after the listing of 2026-12-18. *Tracking:* every tracked
market except the US moves from 2026-12-11 to 2026-12-18. *Code:* read by `marina-rules-core` 1.2.0 and by 1.2.1,
released the same day (below); `pip install -U marina-rules` installs the newer one.

Dataset: `sha256:b2fada0db93138f8` · 2947 records (1423 `verified`, 1523 `single-source`, 1 `unverified`).

### Corrected (re-run needed)
- None. `python -m marina_rules.diff 2026.12.14 2026.12.21` reports no `correction`: six `metadata` changes (the
  notes below), one changed gap entry (G-0530, below) and the tracking dates.

### Changed
- **SHFE corrugated base paper futures (CM) listed on 2026-12-18, as announced** (scope `shfe_cm`, six records; notes
  only). The records were written on 2026-12-01 from the listing notice and began "ANNOUNCED, NOT OBSERVED". SHFE's
  files of 2026-12-18 list eight contracts, CM2705 to CM2712, and print the recorded speculative margin (8%) and
  trading fee (0.05‰) for each. The band printed that day is 12%, the listing-day band, which the record's notes
  describe and its value (6%, the ordinary band) does not encode; the file of 2026-12-21 prints 6% for six of the
  contracts and still 12% for CM2709 and CM2711. The close-today fee, the trading sessions and the holding period
  have no field in the daily files and still rest on the notice; each record's notes now say which of the two it
  is. All six stay `single-source`: the notice and the files have one publisher. No value or date changed.
- **Known gap G-0530, the SSE handling fee of money-market ETFs from 2013-01-28 to 2015-08-01: what a second search
  found.** Four archived copies of the SSE fee table (2013-02-18 to 2015-04-16) print the fund rate and refer for
  ETF fee reductions to an SSE notice of 2009-01-06 (上证产字〔2009〕1号); none names money-market ETFs. The text of that
  notice was not found. The gap stays open, and its interval is unchanged.
- **Coverage statement: the ChiNext delisting window counts as covered.** The context-free scope `delisting_chinext`
  has no `price_limit_pct` record from 2020-08-24 to 2020-12-31: the band depended on the date the stock entered the
  delisting period (深证上〔2020〕620号; G-0016). The split scopes `delisting_chinext_pre0824` (10%) and
  `delisting_chinext_post0824` (20%) answer it. The 129 days stayed in the denominator as not covered; they now count
  as covered through a target field, `answered_by`, which credits a window only while every target it names (same
  market and rule, exactly that window) is complete. No record changed; a query under `delisting_chinext` in that
  window still finds no record. Coverage to 2026-12-21: 839,793 / 861,427 target-days (97.49%), 150 of 162 targets
  complete. The statement of 2026.12.14 read 97.48%, 149 targets complete.

### Announced, not yet in the data
- **CAT fees from January 2027.** As in 2026.12.14: no fee filing for CAT Fee 2027-1 or Historical CAT Assessment 2
  was in the Federal Register by the issue of 2026-12-18 (every SEC document read). The CAT plan's own alert pages
  could not be read this week. Not recorded.
- **Section 31 fee and FINRA trading activity fee for 2027.** Nothing in the Federal Register by 2026-12-18; the
  SEC's and FINRA's own pages were not read this week. The records in force carry forward.
- **Holiday closures for 2027** (SHFE, INE, CZCE and GFEX notices of 2026-12-18; NYSE's of 2026-12-14). Marina
  records no holiday calendar. SHFE and INE hold no night session on the evenings of 2026-12-31 and 2027-02-04,
  which the `session_schedule` notes already state as the general rule for the evening before a holiday.
- **Consultations, not in force:** as in 2026.12.14 (GFEX, SHFE, INE and CZCE, all of 2026-12-11). No final text was
  seen.
- **Hong Kong settlement on half-day trading days, 2027-01-29.** Unchanged from 2026.12.14.

### Tracked through
- SHFE (XSGE), INE (XINE), CZCE (XZCE), GFEX: 2026-12-11 → 2026-12-18. Every trading day's settlement and trading
  parameters were compared with the records: no difference in margins or fees outside the listed gaps. The 2712
  contracts listed on CZCE and GFEX on 2026-12-15 carry the recorded margins and fees. On CZCE, the bands of newly
  listed contracts that had not traded and of the day after a one-sided market are wider than the records, as in
  earlier weeks: the records hold the ordinary band. CZCE's notice page answered with an access challenge, so its
  notices of 2026-12-12 to 2026-12-18 were read by title only (none names a margin, a band or a fee).
- China A-shares (XSHG, XSHE) and BSE (BJSE) stock-trading scopes: 2026-12-11 → 2026-12-18. The weekly listing check
  of 2026-12-19 found one new title matching rule keywords, a CSDC notice that its online service halls are
  suspended on 2026-12-19, and no new document in BSE's trading-management column.
- Hong Kong (XHKG): 2026-12-11 → 2026-12-18. HKEX's rule, fee, trading-hours, spread, short-selling and
  trading-mechanism pages are unchanged; the settlement-cycle page added an industry briefing and still targets the
  second half of 2028. Circulars of 2026-12-14 to 2026-12-18 read by title (none on fees, hours, stamp duty,
  spreads, the closing auction or settlement of the securities market; the planned initiatives for 2027, of
  2026-12-18, were not read).
- US (XNYS, XNAS): stays at 2026-12-04. Every SEC document in the Federal Register to the issue of 2026-12-18 and
  NYSE's trader updates to 2026-12-18 were read; no value changed. A CTA alert of 2026-12-17 speaks of "the start of
  the Overnight Trading Session starting this evening" without naming an exchange. No document written after
  2026-12-06 was found that says Nasdaq's night session opened, so the date does not move.

### Known issues
- **Pinning only an older dataset installs a core that refuses it.** `pip install "marina-rules==2026.12.07"` (or
  `2026.11.23`) alone installs marina-rules-core 1.2.x, which reads datasets from 2026.12.14 on and stops at import
  with the way back. Pin both versions the citation names: `pip install "marina-rules==2026.12.07"
  "marina-rules-core==1.1.0"`. Released wheels cannot be changed.

## [marina-rules-core 1.2.1] - 2026-12-21

**In three lines.** *Code:* the error for a dataset this code cannot read now says how to keep that dataset; two
additions, the usage notes by topic and a list of what a version comparison did not cover. *Behaviour:* no answer, no
refusal and no finding of the checker changed. *Compatibility:* reads the same datasets as 1.2.0 (data schema 1.3,
from 2026.12.14); every documented call written for 1.2.0 works as before.

Compared with 1.2.0 on the same data by `scripts/compare_contract.py` (below): the decision schema, every public name,
3306 answers and the checker's reports on the two example logs (the version in a stamp set aside) are the same, apart from the new optional argument of `skill_text`.

### Added
- **The usage notes by topic.** `marina-rules skill <topic>` and `marina_rules.skill_text("<topic>")` print one of the
  detail pages that SKILL.md lists under "Read on demand"; they ship in the package and need no network; the MCP server
  offers each as the resource `marina-rules://skill/<topic>`. An unknown
  topic is refused with the list of topics (`ValueError`; exit status 2).
- **`diff` says what it did not compare.** The result of `diff_rules` has `layers` (`records`, `registry`, `tracking`,
  `core_behaviour`, each `compared` or `needs_review` with a reason) and `needs_review`, the names of the latter; the
  text output ends with them. The behaviour of the code is never compared by this tool and is always listed, with the
  oldest code each dataset accepts (`min_code_version`). All earlier fields are unchanged. A data directory whose `MIN_CODE_VERSION` is malformed is
  now refused; the file was ignored.

### Fixed
- **A dataset older than this code reads now names the way back.** The datasets 2026.11.23 and 2026.12.07 accept any
  marina-rules-core below 2, so `pip install "marina-rules==2026.12.07"` alone installs the newest code, which refuses
  that dataset at import (`pip check` reports nothing). The error said only to upgrade the data; it now also says how
  to keep the dataset: install the code its citation names, or, without a citation, `marina-rules-core==1.1.0`.
  Released packages cannot be changed, so pinning only an older dataset still ends in this error: pin both versions.
- **`skill_text()` reads only Marina's own notes.** Installed with `pip install --target <project>/lib`, it returned a
  `SKILL.md` lying in `<project>`, if there was one.

### Changed
- **SKILL.md, the notes an assistant loads first, is about a fifth of its former length.** The rules for when to stop
  stay in it; details moved to the topics above.
- **The package is divided into more modules.** Lookups, prices, fees, tracking and contract selection left
  `marina_rules_core/__init__.py` for modules whose names begin with an underscore. Import from `marina_rules` as
  before; results pickled by 1.2.0 load.
- A few names that `marina_rules.check`, `.contract`, `.cli`, `.diff` and `.equity` imported and did not use are gone
  from those modules (for example `marina_rules.check.record_at`). They were never documented; use
  `marina_rules.record_at`.

### Documentation and development
- [docs/MIGRATING-DECISIONS-V2.md](docs/MIGRATING-DECISIONS-V2.md): four worked cases for programs that read decisions
  and were written for 1.1.0 or earlier.
- A [verification queue](https://david-marina.github.io/marina-rules/verify/index.html): every record below `verified`,
  with the sources it has; CONTRIBUTING.md says how to check one, and there is an issue form for the result.
- `examples/markets.py`: questions on futures, Hong Kong and US instruments, with invented prices.
- The READMEs are shorter; the checker, coverage, adapters, arguments and (Chinese) fees have pages of their own.
- `scripts/compare_contract.py` compares the code with an earlier release on the same data, before a release. CI also
  runs Python 3.14 and a lint check, with fixed versions of its tools.

## [2026.12.14] - 2026-12-14

**In three lines.** *Rules:* no recorded value changed, and no record was added or removed; the notes of four US
records about the overnight session of 2026-12-06 were brought up to date (Nasdaq's confirming filing has been
published; NYSE Arca's overnight trading started). *Format:* the first dataset in data schema 1.3 - the exchange
registry, the code-prefix allocation and which scope answers which rule are now data (`data/markets.yaml`,
`data/cn/code_allocation.yaml`, `data/cn/rules.yaml`). *Code:* needs `marina-rules-core` 1.2.0, released the same
day (below), and no older one reads it; `pip install -U marina-rules` upgrades both.

Dataset: `sha256:f2b4568f41524166` · 2947 records (1423 `verified`, 1523 `single-source`, 1 `unverified`).

### Corrected (re-run needed)
- None. `python -m marina_rules.diff 2026.12.07 2026.12.14` reports no `correction`; it reports the move to data
  schema 1.3 as a schema migration and does not compare the registry files it introduces. Two declarations in them
  differ from what 1.1.0 knew and change the dataset digest: `BJSE` has `opened: 2021-11-15`, and `stock` on `BJSE`
  looks up the Beijing scope for the rules it holds (see marina-rules-core 1.2.0). No rule record changed.

### Changed
- **US overnight session, 2026-12-06** (`us.extended_hours.us_stock.xnas.2026-12-06`,
  `us.extended_hours.us_etf.xnas.2026-12-06`, `us.luld_band_overnight.us_stock.2026-12-06`,
  `us.luld_band_overnight.us_etf.2026-12-06`; notes only). Nasdaq's confirming rule change for its night session
  (SR-NASDAQ-2026-108) was published in the Federal Register on 2026-12-09 (2026-24965); the SEC designated it
  operative on 2026-12-06. Nasdaq had said it would withdraw the filing if the consolidated feeds were not ready on
  2026-12-05; no withdrawal was found. NYSE Arca's overnight trading started on 2026-12-06: ICE's news release of
  2026-12-07 says it "successfully launched extended trading hours". The two Nasdaq records stay "ANNOUNCED, NOT
  OBSERVED": no document written after 2026-12-06 saying that Nasdaq's night session opened was found. The two
  overnight-band records now begin "ANNOUNCED; OVERNIGHT TRADING OBSERVED ON NYSE ARCA"; the bands themselves were
  not observed in operation. No value or date changed.

### Announced, not yet in the data
- **CAT fees from January 2027.** As in 2026.12.07: CAT Fee Alert 2026-3 (USD 0.000008 per executed equivalent
  share) and CAT Fee Alert 2026-4 (Historical CAT Assessment 2, USD 0.000021) announce fees subject to fee filings;
  no such filing was in the Federal Register by the issue of 2026-12-11 (every SEC document read). Not recorded.
- **SHFE corrugated base paper futures (CM), listing 2026-12-18.** SHFE's preparatory notices of 2026-12-11 (delivery
  fees and storage rent, supplementary delivery rules, market makers) set no margin, band or trading fee and do not
  move the listing day; the six records written from the listing notice stay "ANNOUNCED, NOT OBSERVED".
- **Consultations, not in force:** GFEX on three business rules including its trading-management rules (2026-12-11);
  SHFE and INE on market-making rules (2026-12-11, comments until 2026-12-18); CZCE on futures companies'
  market-making and hedging rules (2026-12-11).
- **Hong Kong settlement on half-day trading days, 2027-01-29.** Unchanged from 2026.12.07.

### Tracked through
- SHFE (XSGE), INE (XINE), CZCE (XZCE), GFEX: 2026-12-07 → 2026-12-11. Every trading day's settlement and trading
  parameters were compared with the records: no difference outside the listed gaps. GFEX set the trading fees of
  PS2712 and LC2712 on 2026-12-10; they equal the records, and their close-today fees fall in the known gaps.
  CZCE amended its methanol rules (in force from the listing of contract 2712) and its dried red jujube rules; the
  amended texts were not read, so whether they touch a rule Marina records is not known (the daily parameters to
  2026-12-11 show no change).
- China A-shares (XSHG, XSHE) and BSE (BJSE) stock-trading scopes: 2026-12-04 → 2026-12-11. The weekly listing check
  of 2026-12-13 found no new title matching rule keywords and no new document in BSE's trading-management column.
- Hong Kong (XHKG): 2026-12-04 → 2026-12-11. HKEX's rule, fee, trading-hours, spread, short-selling and
  settlement-cycle pages are unchanged; circulars of 2026-12-07 to 2026-12-11 read by title (none on fees, hours,
  stamp duty, spreads, the closing auction, settlement or holidays).
- US (XNYS, XNAS): stays at 2026-12-04. Every SEC document in the Federal Register to the issue of 2026-12-11 and
  NYSE's trader updates to 2026-12-11 were read; no value changed. The date does not move past the overnight
  session of 2026-12-06 until a document written after it shows Nasdaq's night session opened.

## [marina-rules-core 1.2.0] - 2026-12-14

**In three lines.** *Code:* every cell of a fill log and every argument of a query - from Python, the command line
or the MCP tools - is read through one gate that returns either a definite value or "not read". *Behaviour:* a log
with any cell the gate cannot read, or with no fills at all, gets no stamp of any kind; a call with an argument the
gate cannot read is refused instead of answered. What the code knew about exchanges, code prefixes and which scope
answers which rule has moved into the dataset. A query that names several exchanges, or none, is answered only
with what all of them share, and otherwise refused with each exchange's value. *Compatibility:* **reads only
datasets in data schema 1.3**, the first of which is marina-rules 2026.12.14; with an older dataset the import
fails with `IncompatibleData` and says to upgrade `marina-rules`. Upgrade both packages together
(`pip install -U marina-rules` does). **Every stamp string changes**: a stamp now says how much of what was
checked was written in the log, and no stamp issued by an earlier version is reproduced.

### Corrected (re-run needed)
- **A cell is read whole or not at all.** Under 1.1.0 and earlier several cells were read by their first characters
  or with a lenient parser, and the rest was ignored: `2024-06-03T25:99:99` was read as 2024-06-03, a `list_date`
  as its first ten characters, a code in full-width digits passed the same-day and fund checks unrecognised, and a
  number such as `1e30` raised an internal error. Each of these now marks its row `ROW_INVALID` with an `unread`
  list (column, raw text, reason); the report carries `unread_cells` and **no stamp**. Re-run any log that contained
  timestamps or listing dates with trailing text, non-ASCII digits, numbers with signs, exponents or thousands
  separators, or boolean spellings other than `true` / `false`. The grammar of every column is in docs/SCHEMA.md.
- **Row width is checked when reading CSV files.** A file row with more cells than the header, or fewer, is refused; 1.1.0 ignored the extra
  cell and stamped the log. A `csv.DictReader` with a custom `restkey` / `restval` is a file-level error.
- **Zero fills is not a pass.** An empty log (header only, an empty list, an empty MCP array) returns `NO_FILLS`,
  `clean: false`, no stamp, and exit status 1. 1.1.0 stamped it `rules-verified@...`.
- **Adapter, Python entry point.** A timezone-aware datetime is converted to UTC+8 before its date is taken (1.1.0
  took the date in the datetime's own zone); fill and join columns are discovered over all rows, not the first 50.
  Re-run adapted logs built from aware datetimes or from tables whose columns first appear after row 50.

- **A `contract` cell containing one of the control characters U+001C-001F is not read**: the row is
  `ROW_INVALID`. It was accepted as text.
- **A scope taken from `board` is checked against what the code is.** A fill with no `scope`, whose scope Marina
  infers from `board` and the other context columns, was checked under the stock rule whatever the security: an ETF
  (159919) or a B share (900901) with `board: chinext` was checked against the 20% band and the log stamped. Such a
  row now gets `SCOPE_CONTEXT_CONFLICT`, as it always did when the scope was named, and the log gets no stamp.
  A refused row also leaves its same-day group, so other rows of that security on that day may show their own
  finding in place of `ROWS_DISAGREE`. Re-run logs that leave `scope` empty and contain funds, bonds or B shares.
- **Fee functions: a `side` that is not `buy` or `sell` is refused.** The Python fee functions treated every `side`
  other than lower-case `sell` as a buy: `statutory_fee_floor(100000, "Sell", ...)` returned the buy-side floor
  (1.0 instead of 51.0). `buy` / `sell` are now read without regard to ASCII case; anything else (`short`, `b`, an
  empty string) raises `ValueError`. Re-run fee computations made through the Python functions with a `side` not
  written in lower case.
- **`marina-rules query` no longer ignores options it does not know.** `--as-of=DATE` (with the equals sign),
  `--require-tracked=true` and any misspelt option were dropped and the query answered as if they were absent. An
  unknown option, a value on a switch, an extra argument or the same option given twice now ends with a message on
  stderr and exit status 2; `--as-of=DATE` is honoured. Re-run command-line queries that used `--as-of=`.
- **Nothing after a date is ignored.** A query date is a date, or a date with a complete time (`2020-01-02T09:30:00`,
  optionally `+08:00`), a `date`, or a `datetime`; text after it that is not such a time (`2020-01-02junk`, an hour
  25, `Z` or another offset) is refused where it used to be cut off. A timezone-aware `datetime` is accepted only
  with offset +08:00 - it was converted or read by its own calendar date before, which for a US or Hong Kong
  question is a guess.

### Changed (adapters: what `marina-rules adapt` and `marina-check --format` may do)
An adapter rewrites spellings. It does not settle a fact the source did not state, and it does not drop anything the
direct check would read or refuse: a file the direct check refuses is not stamped after `adapt -o` either. The
exceptions are the conversions the selected format declares (date layouts, side and yes / no aliases, code
suffixes, exchange names; each is counted under `conversions`), columns the format does not read (listed in
`columns_not_used`), columns you exclude with `--ignore` (listed in `columns_ignored`), and facts you supply from
another table with `--bars`, `--listing` or `--st`. Re-run conversions made with 1.1.0; the points below are where
the output differs.
- **Nothing inferred is written.** A board or exchange that could only be derived from the code prefix is left
  empty, and an exchange given as a code affix stays on the code; only what a source column states is written. A
  security that is absent from an ST table gets no `st` value: absence is not `false`, only a row of the table
  supplies a status (see Known issues).
- **The time of day is kept**, converted to UTC+8. A timestamp with seven or more fractional digits (a pandas
  nanosecond timestamp) is not read; it is passed through as written and refused by the check.
- **Encoding and delimiter are stated, not guessed.** Input is UTF-8 and comma-separated unless you say
  `--encoding gb18030` or `--delimiter tab` (one setting for the fills and every joined table). The fallback to
  GB18030 and the delimiter detection of 1.1.0 are gone: a file that relied on them now ends with exit status 2 and
  a message naming the option to add. The report records both per input file (`source_transport`);
  `source_sha256` is still of the original bytes. A UTF-16 file is reported as `not UTF-8 (UTF-16?)`.
- **The same file rules as the direct check.** Two header names that are the same after normalisation, an unclosed
  quote or a NUL byte are file errors. In the fills, a row with too many or too few cells is converted with the
  reason in `row_error`, so the written file is not stamped; in a joined table such a row ends the run. Rows
  passed to `adapt_rows` get the same structure: a `csv.DictReader` passed as it is keeps its row widths, and in
  any dictionary a value under the key `None` (cells beyond the header) or under a column name that is empty after
  blanks are removed is `overflow_cell` / `unnamed_column`, as `check_rows` reads it (an unnamed cell was listed in
  `columns_not_used` and stamped). A `csv.DictReader` passed as it is follows the header rules of a file: a header
  that names a column twice ends the run (except the columns the selected format declares twice, such as the two
  `datetime` columns of `rqalpha`), and so does a reader with a custom `restkey` or `restval`. A row that is
  not a mapping (a list of key-value pairs) ends the run. A dictionary has no width: a `None` value is an empty cell, so a short row of
  `list(csv.DictReader(f))` is seen by neither `check_rows` nor `adapt_rows`.
- **Column names that are nearly a known one are refused.** A column the format does not read whose name differs
  from a canonical column, or from a name of the selected format, only by case, blanks, `-` / `_` or a plural `s`
  ends the run with `COLUMN_NAME_AMBIGUOUS` before anything is written; the message lists the declared spellings.
  Names that belong only to another format (`amount` under `generic`) are left in `columns_not_used`.
  `--ignore COLUMN` (repeatable; `ignore=` in Python) excludes a column the format does not read; what it held is
  outside the stamp of the written file and the report says so.
- **Every column the format reads is read on every row.** `market` and `exchange` are one field (`--map market=`
  and `--map exchange=` are the same). When two source columns state the same thing - two exchange columns, a date
  and a timestamp, a `side` beside a signed quantity under `--side-from-sign` or backtrader - they are compared
  (`columns_compared`) and a row on which they disagree is refused; `--side-from-sign` no longer overrides a
  written `side`. A cell that cannot be read is written as it stands for the check to refuse, including an exchange
  cell (it was dropped and the exchange taken from the code). An unreadable quantity, or a commission / tax pair
  with one part missing, refuses the row even where no fee is checked. `columns_used` lists the columns actually
  read.
- **A cell that is not empty is never written empty.** Outer blanks are removed from a value, but a cell holding
  only blanks (a full-width space, a no-break space) is written as it stands and refused. Blanks are the Unicode
  White_Space characters (U+0009-000D, U+0020, U+0085, U+00A0, U+1680, U+2000-200A, U+2028, U+2029, U+202F, U+205F,
  U+3000). Nothing else is removed from a cell: the control characters U+001C-001F and a byte order mark
  (U+FEFF) inside a cell are kept, and the check refuses them.
- **Spellings are matched in ASCII.** Side, yes / no, exchange and code-affix spellings are compared without
  regard to ASCII case only (`ſh` is not `SH`), and a number is written in ASCII: digits with an optional sign,
  decimal point and exponent (`+100`, `.5` and `1e2` are read; `1_000` and full-width digits are passed through as
  written and refused).
- **`row_error` belongs to the program.** A column of that name (in any case, with `-`, a blank or a plural `s`)
  cannot be either side of `--map` or be named in `--ignore`: exit status 2 before any input is read. What a
  `row_error` column of the fills holds is written to `row_error`, followed by the reasons the reader adds (row
  width, an unnamed column). In Python, when a file has such rows, `read_table` appends the reasons to the
  source's own `row_error` column under the spelling the source uses, or adds a `row_error` key to every row when
  the source has none; a row copied into a plain dictionary or through JSON is still refused. A file without them
  gets no added key. The report counts what the source's column held under `rows_refused.source_row_error`,
  (the text stays in the row's `row_error`), except a part, between `; ` separators, that is exactly one of the four reasons the reader writes itself (`overflow_cell`, `short_row`, `unnamed_column`, `duplicate_datetime_disagrees`): that part is counted under the reason's own key. A
  joined table may not have such a column.
- **Exchange names.** `Exchange.SSE`, `Exchange.SZSE` and `Exchange.BSE` are read by the `vnpy` format only
  (`exchange_enum_prefix`). Any other dotted value (`XSHE.XSHG`, `FOO.XSHG`) is not an exchange: 1.1.0 read the
  part after the last dot.
- **RQAlpha.** The `rqalpha` format declares the two `datetime` columns of a trades file written with its index;
  their cells must be identical on every row. `trading_datetime` is compared with `datetime`, and a row on which
  they differ (a night session) is refused unless the column is excluded with `--ignore`. The declaration was taken
  from the RQAlpha source, not from a generated file. In every other format, and for any other name, a repeated
  header remains a file error.
- **Joined tables (`--bars`, `--listing`, `--st`).** Blank rows are skipped and counted (`rows_skipped`). In a
  bars or listing table two more kinds of row are skipped and counted under `code_not_read`: a row whose code is
  empty or blanks only while other cells are not (a row of blank cells included), and a row for a security these
  stock tables do not cover - a ticker of ASCII letters and digits, in parts joined by single hyphens, joined by one
  dot to an affix of ASCII letters that is not a spelling of XSHG, XSHE or BJSE (`00700.HK`, `AAPL.O`,
  `IF2406.CCFX`, `CI005001.WI`, `AAPL240621C00190000.US`, `IO2406-C-3600.CCFX`). A ticker that could be a
  damaged mainland code is not skipped: with hyphens disregarded, one run of six or more digits and otherwise only
  letters, where the letters are none (`6000000.HK`, `HK.600000`), one letter (`600000A.X`, `600000-A.HK`), a
  mainland exchange spelling before or after the digits (`SH600000.X`, `X.SH600000`, `600000SH.X`), or such a
  spelling and one more letter (`SH600000A.X`, `SHA600000.X`); two letters that are not such a spelling
  (`CI005001.WI`) or two runs of digits are skipped. A ticker of that kind, and any other code that cannot be
  read, end the run with the row number. A row whose code is read
  and whose date is not leaves that code unsettled (`bars.codes_unsettled`, `listing.codes_unsettled`; by six-digit
  code, whatever the exchange): the table supplies nothing for that code, whatever its other rows say, while a
  `list_date` or previous close written in the fills is still compared with the rows that were read; such a fill
  is counted in `bars.fills_without_a_bar`, as is a fill whose bar has every value empty or blanks only (a blank value is still written into a fill that lacks it, as it stands, and compared with a value the fill has, which then differs and the row is refused; either way a log with such a fill gets no stamp).
  Skipped rows add nothing to `conversions`, `whitespace_trim` included. For the securities in the fills the table must say one thing: two
  readable bars for one security and day of the fills end the run even when they are identical, and two different readable listing dates for one code end the run; rows of securities the fills do
  not name are not compared. In an ST table every row must be read: a code of another market, an unreadable date
  or status ends the run. The name check uses each table's own fields, so the unrelated
  `market` column of Tushare `stock_basic` is accepted.
- **Python.** `adapt_rows`, `adapt_files` and `read_table` refuse a `mapping` key that is not a field, or a
  value that is not a column name, with the message the command line gives. `ignore` takes one column name, a
  list or tuple of names, or `None`; any other value (a number, bytes, a dictionary, a set, an iterator or
  generator, a `range`) is a `ValueError`.
- **Hints.** A missing column is reported with the columns found and `--map`; the delimiter is suggested only
  when the header was evidently not split.

### Changed (which exchange answers; re-run needed)
A query names one exchange (`XSHG`), several (`XSHG+XSHE`), or none. Under 1.1.0 several and none were answered
from whichever exchange's record came first. From 1.2.0 the three mean three things, in every query function, in
`resolve`, on the command line and in the MCP tools:
- **one exchange**: that exchange's answer, as before;
- **several**: the answer all of them share. If their answers differ, the query is refused with the value of each
  (`MarketRequired` in Python, status `MARKET_REQUIRED` with `market_values` in `resolve`); if one of them has no
  record, it is refused with `reason_code: MISSING_EXCHANGE` and the lists `missing_markets` / `answered_markets`;
- **none**: every exchange the scope trades on, by the same rule.
A shared answer built from more than one record has `record_id: null` and the sorted list `record_ids`; its
tracking is that of the least-tracked exchange. `contract_version` is now `"2"`.

What this changes in practice:
- **`limit_price` with `XSHG+XSHE` no longer applies the Shanghai rule.**
  `limit_price(0.04, 'main_board', '2020-06-01', 'XSHG+XSHE')` returned `(0.04, 0.04)`, Shanghai's; Shenzhen's is
  `(0.05, 0.03)`. It now raises `MarketRequired` with both. Where the two agree it answers, including with no
  market: `limit_price(0.04, 'main_board', '2024-06-14')` raised `ValueError` and now returns `(0.05, 0.03)`.
  Re-run limit prices computed with a joint market for low-priced securities between 2011-02-28 and 2023-04-09.
- **`stock` with no market includes the Beijing exchange from 2021-11-15.** `resolve('handling_fee_each_side',
  '2024-06-03', 'stock')` answered 3.41e-05 (Shanghai and Shenzhen); Beijing charges 0.000125, so it is now
  `MARKET_REQUIRED`. `commission_cap` and `regulatory_fee_each_side` have no Beijing record and are refused with
  `MISSING_EXCHANGE`. `min_holding_days`, `session_schedule`, `tick_size` and the stamp duties, which agree, are
  answered. Name the exchange to get the old answer. Re-run `stock` queries made without a market for dates from
  2021-11-15.
- **`stock` on `BJSE` finds the Beijing records**: `min_holding_days` and `session_schedule` were `OUT_OF_COVERAGE`
  and are answered.
- **A B share's tick with no market** was `CONFLICT` (two records in force); it is `MARKET_REQUIRED` with both
  values (0.001 USD in Shanghai, 0.01 HKD in Shenzhen).
- **Refusals say why.** `OUT_OF_COVERAGE` carries `reason_code`: `NOT_FOR_SCOPE` (the scope is not traded on that
  exchange), `EXCHANGE_NOT_OPEN` (the date is before the exchange opened; Beijing opened 2021-11-15) or
  `MISSING_EXCHANGE`. In Python these are `KeyError`s with the same fields.
- **The lowest price band before 2006-07-01.** Whether a band narrower than one tick was widened to one tick is
  not recorded before the first rule Marina holds. `min_tick_band` answered `False` for such a date and is now
  refused; `limit_price` is refused only where the answer depends on it (prices of a few cents) and the checker
  reports those rows `RULE_MISSING`. Other prices are unaffected.
- **`coverage` gaps name the exchange and the reason** (`market`, `reason_code`); the days before a named exchange
  opened are a gap with `EXCHANGE_NOT_OPEN`.
- **Checker: one security on one day is one group, however the rows spell the market.** Rows of `600000` with
  `XSHG` on one and `XSHG+XSHE` on another and different previous closes were stamped; they now get
  `ROWS_DISAGREE`. A row whose code does not tell the exchange, with several exchanges or none named, gets
  `MARKET_REQUIRED` where the exchanges' rules differ, and the log gets no stamp; name the exchange on the row.
- `lookup_scope` and `tick_family` without a date are refused where the answer depends on the date.
- The text of refusal messages changed throughout; match on the exception type and `reason_code`, not on the text.

### Changed (what a stamp promises; every stamp string changes)
Under 1.1.0 a log was stamped `rules-verified` when nothing was found wrong with it. From 1.2.0 a stamp says how
much of what the check rested on was written in the log, and its hash covers everything that was read. **No stamp
issued by an earlier version is reproduced by this one**; stamps stored in reports or CI must be regenerated.
- **Three kinds.** `rules-verified@...`: every fact the checked rules needed was written in a cell of the row and
  agrees with the row's written scope and single market. `rules-checked-as-inferred@...`: something was inferred -
  the scope was not written, the market was not written or names several exchanges, the board was taken from the
  code, or the listing-day index was derived from `list_date`. `rules-checked-as-declared@...`: as in 1.1.0, a fact
  was only declared by naming a scope. A log gets the weakest kind any of its rows needs; `rows_by_basis` counts
  the rows of each kind and `rules_verified` is true only for the first. Most logs that were `rules-verified`
  under 1.1.0 and leave `scope`, `market`, `board` or `listing_day_index` unwritten are now
  `rules-checked-as-inferred`; write those columns to get `rules-verified`.
- **No stamp** (`stamp: null`, and `stamp_withheld` says why): no fills; any finding; any cell that was not read; a
  relaxing option; a column name that resembles a known column; input converted by an adapter.
- **Fingerprint v4.** `rules-verified@<data version>+core<code version>:<32 hex>`; the full hash is in
  `stamp_sha256`. It covers the code version, the data version and digest, the options that change what is checked,
  the kind, and every cell of the log as read - including the time of day, empty known columns and columns Marina
  does not interpret. It does not change with what the grammar discards (outer blanks, `1.50` against `1.5`, the
  case of `BUY`, the order of columns) or with the display options (`--rows`, the number of codes listed). The
  formula, with a worked example a test recomputes with `hashlib` alone, is in docs/SCHEMA.md.
- **Columns.** A column Marina does not know is allowed, is never interpreted, is listed in
  `columns_not_interpreted`, and its name and cells are part of the stamp. A name that differs from a known column
  only by case, blanks, `-` / `_` or a plural `s`, or is a noncanonical adapter alias (`is_st`, `ipo_date`, `trade_date`), is refused:
  `COLUMN_NAME_AMBIGUOUS`, no stamp. Two columns whose names are the same after that normalisation (`fee` and
  `Fee`) are a file-level error even when their values agree.
- **Adapters convert; they do not stamp.** `marina-check --format ...`, `check_rows(adapt_rows(...)[0])` and every
  other way of checking converted input report findings as before and never stamp. To stamp, write the converted
  log with `marina-rules adapt -o FILE` and check `FILE`; that stamp is about the rows in `FILE`, not about the
  original export (the adapter's report carries the `source_sha256` of each input file).
- **The adapters no longer rewrite values.** A negative fee or turnover is passed through and refused (it was made
  positive and could be stamped); amounts keep their precision (they were cut to four decimals); `--format generic`
  keeps `listing_day_index`, `issue_regime` and every other context column (it dropped them, so an IPO-day fill was
  checked as an ordinary one). Each kind of conversion an adapter performs is listed in docs/SCHEMA.md and counted
  in its report (`conversions`).
- **One table of yes / no spellings in the adapters.** `1`, `1.0`, `t`, `true`, `y`, `yes` and `0`, `0.0`, `f`,
  `false`, `n`, `no` (any case, outer blanks ignored) are converted for every yes / no column an adapter carries;
  before, only the ST columns were converted and the others were refused or dropped. Anything else (`1.00`, `2`,
  `on`) is passed through and refused by the check. The direct path still accepts `true` / `false` only.
- **A row the adapter could not convert stays refused.** The `row_error` column written by `adapt -o` is a known
  column: a row that carries it is `ROW_INVALID` when the file is checked, so the log is not stamped. Every export
  of a table (`adapt -o`, `.to_records()`, `dict(row)`) writes `row_error` for a row with any refusal; the
  guarantee ends if the column is removed or overwritten afterwards. The adapter's report lists those rows under
  `rows_refused.row_error`, a total that overlaps the per-reason entries.
- **A code with an exchange nickname is for the adapters.** `600001.SH` and `sh600001` were accepted by the direct
  path; they are now refused with the ways out: `600001` with `market: XSHG`, `600001.XSHG`, or
  `marina-rules adapt`. `XSHG600001` and `600001.XSHG` are different rows as written and get different stamps.
- **Python.** The table readers and `adapt_rows` / `adapt_files` return an immutable `Table` of read rows that
  remembers where it came from; slicing, copying or listing it keeps that. `.to_records()` gives plain dictionaries.
- **Options are read with the same grammar as cells.** As text, a numeric option takes plain decimals only (`0.05`;
  not `+0.05`, `5e-2`, `.05`, `005`), and `top_codes` an integer; as a number it is taken by value (`-0.0` is `0`).
  Two spellings of one value give one stamp.
- One path: Python, the command line and the MCP tool read options and rows through the same readers and call the
  same `check_table`; the report is byte-identical between them.

### Changed (a market without a tracking date, after the release date; answers change)
On a market or scope that has no tracking date, a trade date later than the release date of the dataset
(`data/VERSION`) is now beyond what was checked, whether or not the record has an end date: the answer carries
`CARRY_FORWARD_UNTRACKED`, `require_tracked=True` refuses it, and `coverage()` lists it under `beyond_tracking`
from the day after the release date. Until 1.1.0 only open-ended records were treated this way, so a record with an
end date in the future answered as if it had been checked. In the data of 2026.12.07 this concerns five CFFEX
delivery-fee records that run to 2027-01-01 (`delivery_fee_per_lot` for `cffex_t`, `cffex_tf`, `cffex_tl`,
`cffex_ts`; `delivery_fee_rate` for `cffex_index_futures`). Trade dates up to the release date, open-ended
records, and markets with a tracking date are unchanged. No conformance vector changed.

### Changed (`python -m marina_rules.diff`)
- **Where it runs.** Git tags are resolved in the clone that contains the current directory, or in the clone named
  with `--repo PATH` (`diff_rules(..., repo=...)`), also when the package is installed elsewhere. Tags from before
  the split into two packages (2026.11.13, 2026.11.16) are read with their release date.
- **Inputs it does not understand are refused**, not compared as "no change": a directory with no rule records,
  an empty or unknown YAML file, a registry or tracking entry with an unknown key, a missing tracking file where
  others exist, an unknown `--rule` or `--scope`. Exit status 2 and one line, no traceback.
- **Re-run intervals are the dates on which the answer differs**, not the validity of the edited record. Closing
  one record and opening its successor no longer asks for a re-run from the start of the first one (XNAS
  `extended_hours` in 2026.12.07: from 2026-12-06, not 2013-03-18). Units, verification level and publication
  cut-offs are compared as well as values; a record moved to another scope or exchange is a removal and an
  addition, not a rename.
- **Registries are compared entry by entry.** `rerun_all_dates` names only the changed entries whose effect cannot
  be bounded by dates. Edits to known gaps are listed and ask for no re-run. A registry file kind the older
  version did not have is reported once, in `schema_migration`.
- **Tracking is reported separately**, in `tracking_changes`, never in the re-run lists: each item has a `cause`
  (`tracking_entry` or `release_date`), exact half-open `intervals` and their envelope `from` / `to`; `intervals`
  is `null` when a release date is unknown. Moving a tracking date forward changes no value, only which dates
  carry a warning or are refused under `require_tracked`.
- **`--scope X` follows the routes X is read through**, per rule and within X's own exchanges, so a change to a
  record stored under `stock` appears under `--scope st_main` when `st_main` reads it. `scope_filter` in the
  output shows what was followed. Versions older than data schema 1.3 declare no routes and are filtered by the
  literal scope.
- New keys in the JSON output: `rerun_all_dates`, `tracking_changes`, `schema_migration`, `release_date`,
  `scope_filter`, `publication_policy`, `tracking_sha256`; new change kinds `publication`, `verification`,
  `scope_constraints`, `context_keys`, `exchanges`, `rule_registry`, `code_allocation`, `gaps`. The seven summary
  keys of 1.1.0 keep their meaning.
- Classifications of published pairs that differ under this version: `2026.11.13` to `2026.11.16` reports the
  unit added to `cn.fee.commission_min_per_order_cny.2002-05-01` (none, then `CNY`) as a `correction`; the
  entry of 2026.11.16 below called it a metadata change. The value did not change.

### Changed (now refused)
Arguments that were accepted, with whatever Python made of them, and are now refused (`ValueError` in Python, exit
status 2 on the command line, an error result from the MCP tools):
- numbers that are not finite, are negative, or lie outside the range of their quantity (prices and previous closes
  up to 1e7; amounts and turnovers 0 to 1e15); on the command line also `.5`, `1e-3`, `03` and more than eight
  decimal places. `bool` is not a number. numpy scalars and other types registered with `numbers.Integral` /
  `numbers.Real` are accepted;
- context booleans other than lowercase `true` / `false` on the command line, or an actual `bool` in Python and
  the MCP tools (`numpy.bool_` is not one: pass `bool(x)`);
- context integers that are not integers: in Python and the MCP tools anything that is not `numbers.Integral`
  (`6.0`, `'6'`, `True`), on the command line anything but ASCII `-?[0-9]+`, and more than 4096 significant
  digits. An integer of the right type keeps the meaning it had, also outside the registered range
  (`listing_day_index=0` is still `MISSING_CONTEXT`). `None` / JSON `null` means the key was not given;
- context enumerations not written exactly as registered (`MAIN_BOARD` for `main_board`);
- stand-ins for booleans (`strict=1`, `require_tracked=None`): a boolean argument is a `bool`;
- an empty or blank `market` (it is neither a market nor "no market given": pass `None` or leave it out), market
  text with an empty or repeated segment (`XSHG+`, `XSHG+XSHG`);
- objects that only look like a date when printed (`numpy.datetime64`): convert them to `date` first;
- a registry that does not exist (`scopes('xx')`, `capabilities`, `known_gaps`, `tracking_registry`, `gaps_for`,
  `coverage`, `resolve` with `market_prefix='xx'`): an empty result was returned;
- a scope that does not exist, in the Python query functions (`min_tick_band('foo', ...)` answered `True`);
  `resolve` and the command line still answer `OUT_OF_COVERAGE` for it;
- a context key Marina does not know (`--context bogus=1`): it was ignored and the question answered without it.
  The message names the closest known keys;
- context keys with spaces; on the command line a repeated `--context` key, and in `marina-rules adapt` the same
  field mapped twice in `--map` or `--side-values` (the last one won);
- `limit_price` with `decimals` outside 0 to 8; `round_half_up` with `decimals` that is not an integer from -12 to
  12; a `MIN_CODE_VERSION` file (below) that is not exactly `X.Y.Z` and a newline.
Usage errors are written to stderr, not stdout. `marina-check` with no file is a usage error (it printed the help
and returned 0).

### Added
- **`data/MIN_CODE_VERSION`: a dataset states the oldest code it may be read with.** `import marina_rules` and
  `import marina_rules_core` raise `IncompatibleData` (an `ImportError`) when the installed `marina-rules-core` is
  older; the message says `pip install -U marina-rules-core`. The dependency of `marina-rules` on
  `marina-rules-core` carries the same lower bound. A dataset without the file (every one published so far) declares
  no minimum. The file is not part of the dataset digest. Not covered: `marina-rules-core` 1.0.0 and 1.1.0 do not
  know the file, so a direct `import marina_rules_core` there is not stopped.

### Changed
- **One source of knowledge.** Exchange spellings, the allocation of code prefixes to exchanges, boards and
  security classes, the scope whose records answer each rule, the context each rule needs and the selection of
  event scopes are read from the dataset (`data/markets.yaml`, `data/cn/code_allocation.yaml`,
  `data/cn/rules.yaml`, new fields of `scopes.yaml`; docs/SCHEMA.md) through `marina_rules_core.registry`; the
  tables that repeated them in the code are gone. Checked against 1.1.0 over 4.2 million scope / rule / market /
  date combinations: no answer changed. Code-prefix allocation is recorded as a convention, without a source; it
  can refuse a fill, it is never the ground for a `rules-verified` stamp.
- A file that cannot be read as CSV / UTF-8 exits with status 2 and a one-line message, without a traceback.
- `check_rows` accepts any iterable of rows, including a generator. A six-digit integer code is accepted.
- Checker arithmetic uses a fixed decimal context, independent of the caller's.
- Python, the command line and the MCP tool pass the same rows through the same gate and return the same report.
  A cell under an empty or blank column name in MCP `check_fills` is read as `check_rows` reads it (no cell when it
  is empty, otherwise `unnamed_column` on its row), not as a reason to fail the call.
- The data formats are unchanged apart from the files named above. Two registry declarations changed and the
  dataset digest with them: `BJSE` has `opened: 2021-11-15`, and `stock` on `BJSE` looks up the Beijing scope for
  the rules it holds. No rule record changed.
- A registry file that declares a lookup the code cannot follow (an unknown scope, a candidate list that names the
  same scope twice) is refused when the dataset is loaded, by every loader.
- `BeyondTracking` names the exchange the answer was for (`market`), not every exchange the record covers.
- **Limit prices are computed in decimal arithmetic.** The return type is unchanged (`float`). Compared with
  1.1.0 over 219,532 inputs, 2,317 results differ and each new one equals the exact result; every one of them has
  a previous close that is off the tick or is 100,000 or more. No result differs for an on-tick previous close
  below 100,000, and no conformance vector changed. `limit_price` takes about 5 microseconds longer per call.
- The numbers in README, SKILL and docs/SCHEMA.md (records, scopes, vectors, coverage) are computed from the data
  by a test; several that had gone stale were corrected.

- **Coverage, reports and the text output of `diff`.** Every `coverage` gap carries `market` and `reason_code`.
  The checker's pre-check counts include `MARKET_REQUIRED`. The text output of `python -m marina_rules.diff`
  labels the exchange, merges identical changes and shows only the keys that changed. A scope that is new and
  only excludes securities asks for no re-run of earlier queries. `schema_migration` states that registry answers
  were not compared (`registry_answers_compared: false`).
- **Start-up.** `IncompatibleData` is raised as an ordinary exception everywhere: a command ends with exit status
  1 and a traceback whose last line is the exception. `marina-rules` with no arguments prints the help and
  returns 0. A CSV file containing a NUL byte is a file error (exit status 2) on every supported Python. The
  source distributions no longer contain the tests.

### Known issues

A stamp is about the rows as written: it does not confirm that a listing date, an ST status or a code is true of
the real security. Open in 1.2.0:

- **An ST list that names only ST securities does not show that the others are not ST.** A security absent from
  the table gets no status, the check reports the fact as missing and the log is not stamped. Supply a table with
  an explicit `true` / `false` row per security and day, or check with `--assume-not-st` (a relaxing option: no
  stamp). There is no option yet to declare a list complete.
- **The adapters keep their own spellings** (dates such as `2021/03/01`, side aliases, yes / no aliases). They
  convert and never stamp; a stamp is obtained only by checking the file written with `adapt -o`.
- **A joined table with a rare foreign code of one letter and six digits is refused whole.** The rule that keeps a
  damaged mainland code from being skipped also catches real codes of that shape from other markets
  (`A005930.KS`, `M202409.DCE`, `C202412.CBOT`): the run ends with the row number instead of skipping the row.
  Remove such rows from the bars or listing table to proceed; the fills are not affected.

## [2026.12.07] - 2026-12-07

**In three lines.** *Rules:* no recorded value in force on 2026.11.23 changed; sixty-eight records were added - thirty-nine handling / regulatory fee records, nine zero-valued non-levy fee records, five main-board listing-event / S-share records, GFEX lithium
hydroxide futures (listed 2026-11-26), SHFE corrugated base paper futures (announced for 2026-12-18) and the US
overnight session announced for 2026-12-06 (Nasdaq's night session, the overnight Limit Up-Limit Down bands as a new
rule, `luld_band_overnight`, and how long a Level 3 circuit-breaker halt lasts). *Announced, not observed:* the US records carry the date in the exchanges' and FINRA's notices; the SEC made the
night session conditional on the consolidated feeds being ready and on a confirming Nasdaq filing, and no document showing
that was found by 2026-11-28.
*Code:* `marina-rules-core` 1.1.0 is released the same day (below); this dataset reads with 1.0.0 as well.

Dataset: `sha256:345148f8c2073c7a` · 2947 records (1423 `verified`, 1523 `single-source`, 1 `unverified`).

### Corrected (re-run needed)
- None. `python -m marina_rules.diff 2026.11.23 2026.12.07` reports no `correction`.

### Added
- **China exchange handling fee and securities regulatory fee** (`handling_fee_each_side`, `regulatory_fee_each_side`):
  39 records, all `single-source`, and seven known gaps (G-0526 to G-0532). Fractions of turnover on each side of an
  auction trade, for A shares, convertible bonds, listed funds, REITs and B shares on SSE / SZSE and for the handling
  fee of BSE shares; the regulatory fee on BSE trades is a known gap (G-0532: no text says what investors are
  charged), and BSE convertible bonds, block trades and fixed-income-platform terms are not recorded or targeted. Stock handling fee: SSE 0.11‰ and SZSE 0.122‰
  from the coverage floor, then 0.087‰ (2012-06-01), 0.0696‰ (2012-09-01), 0.0487‰ (2015-08-01), 0.0341‰
  (2023-08-28). The SZSE figures until 2015-08-01 are the exchange's portion: the separate 0.0255‰ transfer-fee record
  runs beside them (0.122‰ + 0.0255‰ is the 0.1475‰ the old table printed). Regulatory fee: stocks 0.04‰, then
  0.02‰; convertible bonds 0.01‰, then exempt — a retroactive change, effective 2012-01-01, published 2012-07-13,
  cleared at the old rate on the SSE until 2012-08-31. SSE convertible handling fee: 0.04‰, 0.01‰ (2007-10-12),
  waived for every participant (2008-10-06 to 2009-11-30), unknown for a year (G-0526), 0.001‰ (2010-12-01; with a
  CNY 100 per-trade cap from 2018-08-01 that the value does not carry), 0.04‰ (2022-08-01). SZSE convertible
  handling fee: 0.04‰ from 2006-12-30, read from sampled fee tables, not from a notice chain (G-0527 before the
  earliest table). These fees are normally inside the contractual commission and do not enter the statutory floor.
  Listed funds: regulatory fee 0.04‰, exempt from 2012-01-01 (the same retroactive notice); handling fee SSE 0.045‰,
  SZSE 0.0975‰ (from 2006-12-30, G-0528 before it) then 0.0487‰ (2015-08-01), both 0.04‰ from 2021-07-19 — standard
  rates: a return of part of the SSE ETF handling fee to agent brokers between about 2009 and 2015-08-01 is not
  recorded (the notice was not retrieved). Bond ETFs and money-market ETFs are waived and recorded under `etf_bond`
  / `etf_money` (bond: SSE 2013-02-08, SZSE 2013-08-01; money-market: both 2015-08-01, with G-0530 / G-0531 from the
  first listings to that date); they never read the fund rate. REITs: regulatory fee `0`, handling fee waived (SZSE
  2021-01-29, SSE 2021-02-05). B shares: regulatory fee as A shares; handling fee SSE 0.26‰, SZSE 0.301‰ (from
  2006-12-30, G-0529 before it), the A-share rate from 2015-08-01. BSE shares: handling fee 0.5‰ (2021-11-15),
  0.25‰ (2022-12-01), 0.125‰ (2023-08-28).
  Coverage measured to 2026-12-07: 162 targets, 97.48% of target-days (837,564 / 859,243; 149 targets complete).
- **Convertible bonds, listed funds and REITs: no stamp duty or trading transfer fee.** Nine `0.0`
  records on XSHG+XSHE, from 2006-07-01 for convertibles/funds and 2021-01-29 for REITs, replace
  18 coverage-only declarations; all are `single-source` for the whole historical interval and have no
  `published_at` (a query with `as_of` answers `UNKNOWN_PUBLICATION`). Zero means not levied on that instrument,
  not a costless trade: handling and regulatory fees are now recorded for SSE / SZSE stocks and convertibles,
  still not for funds / REITs, BSE, B shares, block trades or fixed-income-platform terms (no targets for those);
  convertible commission caps remain `OUT_OF_COVERAGE` where no official text states
  one (SSE from 2021-12-31, SZSE from 2014-08-25). CSDC republished its fee tables on 2026-12-01; the tables of
  December 2025 read earlier are no longer retrievable. In the new tables the rows Marina relies on read as before:
  A-share transfer fee 0.01‰ each side; stamp duty 1‰ on the seller, halved. The weekly source watch now reads
  CSDC's fee-table column as well as its notice list: the tables are replaced in place, with no notice.
- **Main-board resumed-listing and relisting first days** (`resumed_listing_day1_main`, `relisted_day1_main`;
  four `single-source` records). SSE/SZSE 2006 Trading Rules through SSE 2020 / SZSE March 2021 support resumed
  listing until 2023-04-10; SSE's 2023 list omits it, while SZSE's 2023 text was not obtained. SSE's 2012 amendment
  (effective 2013-01-01) and 2026 rules, and SZSE's 2026 rules (effective 2026-07-06), support relisting. G-0518..G-0521
  declare the intervals no text supports; notes identify unread intermediate texts. The lists do not single out
  stocks under risk warning, and no text read says which prevails for an ST stock on such a day. Still without a
  scope, so that the ordinary band can flag a real fill: the first day after a follow-on offering (增发上市, in the SSE
  list until 2023-04-10 and the SZSE list until 2011-02-28), share-reform resumption days, share-exchange mergers,
  ordinary 复牌; ChiNext and STAR are not covered by these scopes.
- **Unreformed main-board S shares** (`s_unreformed_main`; one `single-source` record). SZSE 深证会〔2007〕1号
  sets 5% from 2007-01-08; the thirteenth repeal announcement/catalogue ends the record on 2022-03-25, the latest
  date by which it no longer applied. ST is a separate fact. G-0522..G-0525 cover SSE (press report only), both
  exchanges before 2007-01-08 and SZSE after repeal; no ordinary band is inferred.

- **Nasdaq night session from 2026-12-06** (`us.extended_hours.us_stock.xnas.2026-12-06`, and the same for `us_etf`;
  `single-source`). The value of `extended_hours` gains two optional keys: `overnight: ["21:00", "03:55"]`, Eastern time,
  starting on the calendar day before its trade date, and `overnight_start_weekdays` (Sunday to Thursday: no session
  starts on a Friday or Saturday evening). The session that opens on Sunday 2026-12-06 at 21:00 belongs to trade date
  2026-12-07. Pre-market (04:00-09:30) and post-market (16:00-20:00) are unchanged; nothing trades from
  20:00 to 21:00; all open orders are cancelled at 03:55 (the end has been 03:55 in Nasdaq's alerts since 2026-11-06 at
  the latest - the alert of 2026-08-17 said 04:00 - and is marked as subject to revision). The two records of 2013-03-18 end on 2026-12-06 (`regime_change` in the
  diff). **NYSE itself (XNYS) has no night session**: the one on NYSE Arca is another exchange's and is not recorded.
- **Overnight Limit Up-Limit Down bands, a new rule** (`luld_band_overnight`, `us_stock` and `us_etf`, market
  `XNYS+XNAS`, 2026-12-06 to 2027-02-10, `single-source`): Phase 1 of Amendment 27 to the Plan (SEC, 2026-08-05). For
  21:00-04:00 the band is static: 20% below the lesser and above the greater of two reference prices (the primary
  listing market's official close and the last consolidated round-lot sale at 19:30, both adjusted for corporate
  actions), never narrower per side than USD 1 (closing price under USD 1) or USD 3, never below zero, multiplied by
  the leverage ratio for a leveraged product; touching a band does not start a trading pause. It is an overlay for
  the overnight hours and never a substitute for `luld_band`, whose daytime values are unchanged. The 19:30 reference
  time rests on a temporary order that lapses no later than 2027-02-10; from that date the rule is a declared gap
  (G-US-0016, G-US-0017) until a further order is found; the session starting on 2027-02-09 is the last one covered.
- **Level 3 circuit-breaker halts** (`us.mwcb_decline_levels.*`, notes and sources; values unchanged): from 2026-12-06
  FINRA Rule 6121.02(c)(2) keeps off-exchange trading halted "until 4:00 a.m. Eastern Time or later on the following
  trading day", so the intervening overnight session does not reopen. Nasdaq's and NYSE's filings carry the same
  wording; their own implementation notices were not found. There is no new overnight trigger: the decline is still
  measured from 09:30 to 16:00.
- **The condition on all of the above.** The date 2026-12-06 is the one in the notices of Nasdaq, FINRA and NYSE Arca.
  The SEC's approval (Federal Register 2026-07259) lets the night session start only once the consolidated data plans
  have said they are ready and Nasdaq has filed to confirm it. No document showing those conditions met was found by
  2026-12-07 in Nasdaq's alerts (to no. 2026-77) or in the Federal Register (every SEC document to the issue of
  2026-12-07). What was found points the same way: Nasdaq's fee filing for the night session (Federal Register
  2026-24296, 2026-11-30) says it "will not commence until December 6, 2026", and its Equity Trader Alert 2026-77
  (2026-12-04) repeats that trading "will commence at 9 p.m. on Sunday evening"; NYSE's trader updates of 2026-12-02
  give 21:00 ET on 2026-12-06 for its trade reporting facility and NYSE Arca, with a final test with the SIPs on
  2026-12-04/05; FINRA Regulatory Notice 26-25 (2026-11-30) extends the trade reporting facilities' hours from the
  same day. All of it was written before the launch: by the evening of 2026-12-07 (Tokyo) no notice of a launch, a
  delay or a failure had been found. The notes of the records begin with "ANNOUNCED, NOT
  OBSERVED", and the records are `single-source`. `luld_band_overnight` has an end date: with `marina-rules-core`
  1.1.0 an answer from it for a date after the tracked-through date carries `CARRY_FORWARD_BEYOND_TRACKED` like any
  other (1.0.0 gives no warning for a record with an end date: read its notes). If the launch moves, the records will be corrected in the first release
  after the change is known and listed under "Corrected"; 2026-12-14 is the first weekly release that can confirm the
  launch. (The CAT fee below is not recorded although it too is announced: its own alert makes it "subject to fee
  filings", whereas these notices state their date without reservation.)
- **GFEX lithium hydroxide futures** (scope `gfex_li`, listed 2026-11-26; 5 records, all `single-source`). From the
  listing notice 广期所公告〔2026〕71号 of 2026-11-13: margin 11%, trading fee 0.01% of turnover and no close-today fee
  from 2026-11-26 (same-day closing, as for the other GFEX products, is read from the settlement rules); daily band 9% from 2026-11-27 (the notice makes 9% conditional on the contract
  having traded on the listing day, and the exchange's daily quotes show volume in all six listed contracts). The
  listing day's band, 18% of the listing benchmark price, is a declared gap (G-0516), as is the session schedule
  (G-0517, like the other GFEX products). The notice was read on the exchange's own site, which refuses scripted
  requests; no archive copy existed on 2026-11-28, so the hash recorded is that of the page text as read that day.

- **SHFE corrugated base paper futures, announced for 2026-12-18** (scope `shfe_cm`; 6 records, all `single-source`,
  notes beginning "ANNOUNCED, NOT OBSERVED"). From the listing notice 上期发〔2026〕414号 of 2026-11-27: margin 8%,
  ordinary daily band 6%, trading fee 0.005% of turnover, no close-today fee, day sessions and a night session
  21:00-23:00, same-day closing (read from the fee waiver and the risk-control rules). As for the other SHFE products
  the band record is the ordinary band: on the listing day, and for a contract that has not yet traded, the band in
  force is twice that (12%) and is not encoded. The hedging fee discount to 2026-12-31 is not recorded. No daily file
  with a CM contract exists before the listing, so nothing here has been compared with the exchange's parameters; an
  answer for 2026-12-18 or later carries `CARRY_FORWARD_BEYOND_TRACKED`.

### Corrected (documentation)
- README's coverage table gave 146 records (114 / 31 / 1) for China A-shares and 1044 (846 / 198 / 0) for SHFE in
  2026.11.23; the dataset had 147 (116 / 30 / 1) and 1045 (846 / 199 / 0). The totals in the status line were right.
  A test now adds the table up against the dataset.

### Announced, not yet in the data
- **CAT fee, January 2027.** Still as in 2026.11.23: CAT Fee Alert 2026-3 announces USD 0.000008 per executed
  equivalent share from January 2027, subject to fee filings; no such filing was in the Federal Register by the issue
  of 2026-12-07 (every SEC document read). Separately, the SEC proposed on
  2026-11-24 to take over the CAT and change how it is funded (Federal Register 2026-23951, comments until 2027-01-25);
  a proposal changes no fee. And an SEC order of 2026-11-20 (Federal Register 2026-23950) lets the plan participants
  recover part of the costs of the plan's fourth implementation period from industry members. CAT Fee Alert 2026-4
  (2026-12-02) announces it as Historical CAT Assessment 2: USD 0.000021 per executed equivalent share, charged on
  transactions from January 2027 (first invoice February 2027), in addition to any other CAT fee, until
  USD 259,946,926 has been collected (estimated at about a year). The participants "will file fee filings to implement"
  it; none was in the Federal Register by 2026-12-07. Neither fee is recorded: no filing, so no rate and no date.
- **Hong Kong settlement on half-day trading days, 2027-01-29.** HKEX announced on 2026-11-27 that regular settlement
  services will run on half-day trading days from 2027-01-29: "These half-days will be treated as normal settlement
  days". `settlement_cycle_days` stays T+2; which days count is a matter for a trading calendar, which Marina does not
  hold. The circulars themselves have not been read.

### Tracked through
- SHFE (XSGE), INE (XINE), CZCE (XZCE): 2026-11-18 → 2026-12-07. Every trading day's settlement and trading parameters
  were compared with the records: no difference outside the listed gaps. CZCE contracts that have not traded since
  listing still show the doubled listing band (strong wheat, three cotton yarn months); the records hold the
  ordinary band. INE notices were again read only where shfe.com.cn republishes them.
- GFEX: 2026-11-18 → 2026-12-07 (daily settlement parameters and the notice list; apart from the new listing, the
  only changes are a hedging margin and the delivery-month margins of the 2612 contracts, which Marina does not
  record).
- BSE (BJSE), stock-trading scopes: 2026-11-18 → 2026-12-04. One document was added to the trading-management column,
  the margin-financing ratio notice of 2026-11-22 (in force 2026-11-30); it is not a rule Marina records. The weekly
  source watch now follows this column document by document (its listing page carries no links) and reports every
  new document, with or without a rule keyword; until now it was read by hand.
- US (XNYS, XNAS): 2026-11-17 → 2026-12-04. NYSE trader updates and FINRA regulatory notices, not read before, were
  screened for trading hours, price bands, circuit breakers and fees, and every SEC document in the Federal Register
  from 2026-11-20 to 2026-12-07 was read by title. Nasdaq equity trader alerts were read to no. 2026-77 (2026-12-04).
- Hong Kong (XHKG): 2026-11-18 → 2026-12-04. No amendment to the Rules of the Exchange after the one in force on
  2026-11-16; fees, spreads and trading hours on HKEX's pages equal the records. HKEX published a discussion paper on
  longer trading hours on 2026-12-03 (comments until 2027-01-29); it proposes no date, and nothing is recorded. Read
  by title only: HKEX circulars of 2026-11-19 to 2026-12-07. Not read: the SFC's own news list.
- China A-shares (XSHG, XSHE): 2026-11-20 → 2026-12-04. The weekly listing check of 2026-11-30 found no new title
  matching rule keywords on the SSE, SZSE, CSDC and MOF listing pages; that of 2026-12-07 found one, CSDC Shenzhen's
  revised bond registration and settlement guide (2026-12-04, in force 2026-12-07). Its notice concerns the
  listing-registration service; the guide itself was not read.

## [marina-rules-core 1.1.0] - 2026-12-07

**In three lines.** *Code:* the fill checker distinguishes facts derived from the code, supplied by the log,
and merely declared by naming a scope. *Behaviour:* a clean log that rests on declared facts gets a different
stamp. *Compatibility:* reads marina-rules 2026.11.23 or later (data schemas 1, 1.1 and 1.2); data, versions,
canonical fill logs and stamp hashes are unchanged.

### Changed (behaviour)
- **Fee questions under China scopes no longer require the scope's status context, and are answered under member
  scopes.** The six fee rules (commission cap and minimum, stamp duty on each side, the two transfer-fee rules) no
  longer ask for `listing_day_index`, `fund_constituents` and the like; a supplied value that contradicts the asked
  scope is still a conflict. Asked under `convertible_day1`, `reits_day1` or an `etf_*` scope they are answered from
  the `convertible`, `reits` and `etf` records; `session_schedule` likewise, and `min_holding_days` for the two
  day-one scopes. A query that answered `MISSING_CONTEXT` before may now answer the value or `OUT_OF_COVERAGE`.
  Board scopes are not mapped: a stock's fees are asked under scope `stock`. Hong Kong and US are unchanged.

- **A log whose rows rest on declared scope facts no longer gets `rules-verified@…`.** It gets
  `rules-checked-as-declared@…`, with the same hash and `rules_verified: false`: the fill respected the named
  scope's rule, but Marina did not check those facts about the security. This includes ordinary logs that name
  `main_board` with no ST and no listing information: such a log, stamped `rules-verified@…` before, now gets
  `rules-checked-as-declared@…`. Neither stamp confirms a listing date or ST status: Marina holds rules, not
  security histories. Supply the context columns (such as
  `st` / `st_status`, `listing_day_index`, `issue_regime`), `list_date` when it places the trade clearly inside or outside the IPO window,
  or `--st` / `--listing` tables through `marina-rules adapt` to get `rules-verified@…` on a clean, unrelaxed run. The hash does not
  cover those context columns: verify a stamp by re-running the same file and comparing the whole string.
  Supplied facts mean stated by the log and consistent with the scope, not confirmed by Marina. `--strict`
  and exit codes are unchanged; relaxed or failing runs remain unstamped.
- **An answer for a date after `tracked_through` is a carry-forward whether or not the record has an end date.**
  Until now only an open-ended record (`effective_to` null) carried `CARRY_FORWARD_BEYOND_TRACKED`, on the reasoning
  that a closed record's end is sourced. But an end announced for a date nobody has checked yet is an announcement:
  the overnight Limit Up-Limit Down bands (to 2027-02-10), the Nasdaq hours record that ends on 2026-12-06 and the
  FINRA fee holiday (to 2027-01-01) were answered without a warning for dates after the last check. Now `resolve`
  warns, `require_tracked=True` refuses (`BEYOND_TRACKING`, `BeyondTracking`) and `coverage` lists the range under
  `beyond_tracking`, for every record in force after `tracked_through`. Unchanged: a record answering a date on or
  before `tracked_through` is never flagged; on an untracked market only open-ended records are. Six records are
  affected in this dataset. Conformance vectors TRK-0006 and TRK-0007 state the new behaviour and carry
  `code_version_min: "1.1.0"` (`conformance/run.py` skips them on 1.0.0); TRK-0015 and TRK-0016 keep the checked-date
  case.
- **A `listing_day_index` cell the calendar rules out is `ROW_INVALID`.** It still takes precedence over the
  `list_date` heuristics (a stock suspended inside its first trading days), but on the listing date it must be 1,
  and d calendar days later at most d + 1; before, an impossible cell was taken as given.

### Added

- `handling_fee_each_side` and `regulatory_fee_each_side` are China fee rules like the others: no status context is
  required, and `convertible_day1` is answered from `convertible`. Three lookups are their own (`lookup_scope`):
  `etf_bond` and `etf_money` keep their own handling-fee records instead of reading `etf`; `st_b_share` reads
  `b_share` for both rules; `stock` asked with market `BJSE` alone reads `bse_stock`. The loaders are unchanged (same precompiled
  revision); the records' range is a test of the dataset, not a load-time check.

- Checker/adapter context columns `listing_event`, `event_day_index` and `share_reform_completed` support the three
  new main-board scopes of dataset 2026.12.07. A row whose own cells state event day 1 or an unreformed share under
  a scope that does not assert that fact is `SCOPE_CONTEXT_CONFLICT` (also `st_main` with
  `share_reform_completed: false`); with an empty scope nothing is derived; one of `listing_event` /
  `event_day_index` without the other is `ROW_INVALID`. `resolve` applies the same to price-limit rules (a
  `context_conflicts` entry; values are typed, numpy scalars accepted) and leaves fees, ticks and sessions alone.
  Missing cells remain declared facts, agreeing cells supplied facts. Rows that carry none of the three columns are
  classified as before; a log that already had a column of one of these names with other values (`ipo`, `none`) is
  now `ROW_INVALID`. The `requires` and `asserts` of existing scopes and the stamp formula are unchanged (the
  `excludes` of the main-board scopes gained the three names). **This protection needs 1.1.0:** core 1.0.0 reads the
  new records but knows nothing of the conflict rule.


- `declared_facts`: row counts, counts by fact and scope, the first 20 row indexes, and an explanation, always
  present in `check_rows` output. `stamp_kind`: `verified`, `as_declared`, or null.
- `facts` in `row_status`: each applicable asserted key's basis (`code`, `supplied`, `declared`, or `assumed`).
- MCP `limit_price` returns `scope_basis: "declared"` and `scope_note`; its caller-chosen scope is not checked
  against a security history. The Python tuple API is unchanged.
- `tracked_scopes(market)` exposes scope-level tracking dates (including BJSE); the checker's output lists them
  under `tracking.tracked_scopes` for a market without whole-market tracking (`tracking.tracked_through` keeps its shape). Row counters already used the scope's tracking date.
- Source distributions include `CHANGELOG.md` in both packages and `conformance/` (runner and vectors) in
  the data package, generated by `scripts/vendor_data.py`.

## [2026.11.23] - 2026-11-23

**In three lines.** *Rules:* no recorded value in force on 2026.11.16 changed; six records were added (SHFE bitumen margin
from 2026-11-17, where 2026.11.16 had a gap, CZCE sunflower seed oil futures, listed 2026-11-12, and how BSE
rounds its limit prices) and two were
raised to `verified`. *Packaging:* the code
moved into its own package, `marina-rules-core` 1.0.0, which this release requires; `pip install -U marina-rules`
installs both, and `import marina_rules`, the three commands and the MCP server work as before. *Corrections:* in the
data, the publication date of three BSE records (one day early); in the code, the fill checker issued its stamp in
cases it should not have, `limit_price` rounded funds and B shares before 2006-07-01 on a grid Marina has no record
of, and **BSE limit prices were rounded half up and were CNY 0.01 off on about half of the days (re-run any BSE limit
price)**; what to re-run is under marina-rules-core 1.0.0 below.

Dataset: `sha256:3e159d81e1175d71` · 2879 records (1423 `verified`, 1455 `single-source`, 1 `unverified`).

### Corrected (re-run needed)
- **`published_at` of three BSE price-limit records was one day early** (`cn.limit.st_bse.2021-11-15`,
  `cn.limit.delisting_bse.2021-11-15`, `cn.limit.delisting_day1_bse.2021-11-15`): 2021-11-01 → 2021-11-02, the date
  on the announcement (北证公告〔2021〕15号) and on its page. Values and the effective date (2021-11-15) are unchanged.
  Re-run only a query that passes `as_of` 2021-11-01 for these scopes: it was answered as already published and is
  now `NOT_YET_PUBLISHED`.

The other corrections of this week are in the code: see
[marina-rules-core 1.0.0](#marina-rules-core-100---2026-11-23).

### Added
- **SHFE bitumen margin from 2026-11-17** (`cn.futures.margin_ratio.shfe_bu.2026-11-17`, 0.12, `single-source`). The
  general months had been split since 2026-10-12 (gap G-0107, where Marina does not answer) because BU2612 and BU2701
  carried a raised level; BU2611 left the file after 2026-11-16, the two raised contracts became the two nearest
  expiries, which the sample leaves out, and every general month carries 0.12. G-0107 now ends on 2026-11-17. A query
  for `margin_ratio` / `shfe_bu` from that date gets 0.12 instead of `OUT_OF_COVERAGE`.

- **How BSE rounds its limit prices** (`cn.limit.rounding.bse.2021-11-15`, `limit_price_rounding` =
  `toward_prev_close`, `single-source`): limit-up rounded down and limit-down rounded up to CNY 0.01, so that neither
  exceeds the 30% band. The BSE rules give the formula and make any order beyond the band invalid, and - unlike the SSE
  and SZSE rules - say nothing about rounding; the value is read from that, which is why it is `single-source`. The
  exchange's published daily limit prices from 2021-11-15 follow it. Until now Marina had no BSE rounding record and
  `limit_price` rounded BSE prices half up anyway; see marina-rules-core 1.0.0.
- **CZCE sunflower seed oil futures** (scope `czce_so`, listed 2026-11-12; 4 records, all `single-source`):
  trading fee and close-today fee 0.01% of turnover and same-day closing from 2026-11-12, daily band 7% from
  2026-11-13. The values and dates are those of the daily settlement table. CZCE's notice pages cannot be fetched in a
  form that can be hashed and no archived copy exists yet, so what only the listing notice states is a declared gap
  and not a record: the margin (the table shows 8% on every contract, but no citable text fixes where the delivery
  ladder starts; G-0513), the band of the listing day (G-0514) and the session schedule, night session included
  (G-0515).

### Re-verified
- **STAR growth-tier risk disclosure** (`cn.suitability.star_growth_new.2025-07-13`,
  `cn.suitability.star_growth_legacy.2025-07-13`): `single-source` → `verified`. The SSE notice (上证函〔2025〕2218号) is
  the rule text and states the requirement, the exemption and the start date itself; it was re-read on 2026-11-19. The
  records had been held at `single-source` because both texts came from one publisher, which is stricter than the
  definition every other record is held to. A query with `--min verified` now gets these two.
- **Sources added, level unchanged.** The BSE trading rules themselves (北证公告〔2021〕15号, articles 3.3.11 and
  3.3.12) are now cited by the two BSE price-limit records that rested on the exchange's Q&A and drafting note
  (`cn.limit.bse`, `cn.limit.ipo_day1.bse`), and the notice that the risk-warning provisions took effect on
  2026-08-31 (北证公告〔2026〕43号) by `cn.limit.st_bse`. The
  2013 SSE notices behind the bond-ETF and money-market-ETF same-day records (上证基字〔2013〕86号, 上证发〔2013〕9号)
  are no longer on sse.com.cn; they are cited from archived copies of the SSE pages, so the two records stay
  `single-source`. The note of `cn.limit.st_b_share.1998-04-22` now says which of the two start dates in its sources
  is used.
- **Checked, nothing to change.** The 30 China A-share records that were not `verified` were searched again for an
  official text that would settle them. Two were raised (above); for the other 28 no further official text was found,
  and nothing found contradicts a value or a date. The SZSE convertible-bond tick of 2011-02-28 to 2012-12-10
  (`cn.tick.convertible.szse.2011-02-28`) stays `unverified`: the 2011 trading rules (0.001 for bonds) and the 2008
  convertible-bond rules (0.01) still disagree, and no text naming convertible bonds for that period was found.

### Tracked through
- China A-shares (XSHG, XSHE): 2026-11-13 → 2026-11-20. The weekly listing check of 2026-11-23 found three new
  titles matching rule keywords — the exchanges' change to the margin-financing ratio (2026-11-20) and two CSDC waivers
  of bond registration and settlement fees (2026-11-13, 2026-11-20); none is a rule Marina records.
- SHFE (XSGE) and INE (XINE): 2026-11-02 → 2026-11-18. Every trading day's settlement and trading parameters were
  compared with the records: no difference outside the listed gaps. The INE notice list refused automated access, so
  INE notices after 2026-11-02 were read only where shfe.com.cn republishes them.
- Hong Kong (XHKG): 2026-11-03 → 2026-11-18. The only rule amendment in the window (uncertificated securities market,
  2026-11-16) restates T+2. The SFC's own news list and HKEX circulars outside the CT series were not read.
- **BSE (BJSE) is tracked for the first time, for its stock-trading scopes** (`bse`, `st_bse`, `delisting_bse`,
  `ipo_day1_bse`, `delisting_day1_bse`, `bse_stock`), through 2026-11-18: the 25 rules in force in BSE's
  trading-management column were read in full and both editions of the trading rules compared article by article;
  no value in the data differs. An open-ended answer for these scopes on or before that date is no longer flagged
  `CARRY_FORWARD_UNTRACKED`. Not covered: superseded editions other than the 2021 trial rules, BSE notices outside
  that column and BSE fee notices; the stamp duty and transfer fee records (scope `stock`, market
  `XSHG+XSHE+BJSE`) stay untracked for a BJSE query.
- US equities (XNYS, XNAS): 2026-11-03 → 2026-11-17. Read: SEC fee-rate advisories (no Section 31 advisory since
  2026-02-27), the FINRA trading-activity-fee page, CAT fee alerts, Nasdaq equity trader alerts and the SEC documents
  in the Federal Register for the window. Not read: NYSE trader updates and FINRA regulatory notices.
- CZCE (XZCE) and GFEX: 2026-11-02 → 2026-11-18. Every trading day's settlement parameters were compared with the
  records: the only changes are the temporary ones Marina does not encode (the day after a one-sided market, the
  ladder before delivery, the doubled band of a newly listed contract). Their notice lists were read for the window.
- Unchanged: CFFEX not tracked.
- **Announced, not yet in the data — US, 2026-12-06.** Overnight ("23/5") trading is scheduled to start on
  2026-12-06: LULD overnight price bands (static, 20%), the Level 3 market-wide halt resuming at 04:00 the next day,
  and a Nasdaq night session 21:00–04:00 (Nasdaq Equity Trader Alert 2026-46 of 2026-08-17 gives 2026-12-06; the
  rule makes the start depend on the consolidated feed being ready). Marina's
  `luld_band` and `extended_hours` records describe the sessions that exist today and cannot yet express an overnight
  session; until they can, an answer for a date from 2026-12-06 is a carry-forward of today's rules.
- **Announced, not yet in the data — GFEX lithium hydroxide futures, 2026-11-26.** Listing notice of 2026-11-13
  (广期所公告〔2026〕71号): margin 11%, band 9% (18% of the benchmark price on the listing day), trading fee
  0.01% of turnover, no close-today fee. No scope exists for it yet; a query is `unsupported`, not answered.
- **Announced, not yet in the data — CAT fee, January 2027.** CAT Fee Alert 2026-3 (2026-11-12) announces CAT Fee
  2027-1 at USD 0.000008 per executed equivalent share for transactions from January 2027 (today 0.000001), subject
  to fee filings that had not been made on 2026-11-19. As with earlier CAT fees, the record is added when the filing
  is published; until then `cat_fee_per_share` for a 2027 date is a carry-forward.

### Changed

- **Two packages.** `marina-rules` (this package, date versions) now holds the dataset and the module
  `marina_rules`, which forwards to the code in `marina-rules-core` (semantic versions; a dependency,
  `marina-rules-core>=1.0.0,<2`). Data releases stay weekly; the code is released when it changes. Nothing to change
  in your code: the import name, the commands `marina-rules`, `marina-check` and `marina-rules-mcp`, `python -m
  marina_rules`, the extra `marina-rules[mcp]` and the MCP registry entry are the same. `marina_rules.__version__` is
  now the code version (`1.0.0`); `marina_rules.VERSION` stays the data version.
- **The citation names both.** `mr.citation()` is `rules: marina-rules@2026.11.23 sha256:3e159d81e1175d71 code:
  marina-rules-core@1.0.0`. To reproduce a result, pin both (`pip install "marina-rules==2026.11.23"
  "marina-rules-core==1.0.0"`). A citation without `code:` comes from a release up to 2026.11.16, which carried its own
  code: `marina-rules==<version>` alone still installs and runs it, also next to a newer `marina-rules-core`.
- `marina_rules` is now a forwarding module: reading, setting and deleting an attribute (`setattr`,
  `monkeypatch.setattr`, `mock.patch`) act on `marina_rules_core`, and `marina_rules.check is marina_rules_core.check`.
  Two things differ from 2026.11.16: writing into its `__dict__` directly (`vars(mr)[...] = …`) has no effect, and
  classes name their new module (`Record.__module__` is `marina_rules_core`), so objects pickled by this release load
  under an older one only where `marina-rules-core` is installed too. Objects pickled by an older release load here.
- A stamp names the data version (`rules-verified@2026.11.23:…`). The hash after the colon covers the dataset digest,
  which changed with the six added records, so the same log gets a different hash than under 2026.11.16; a stamp is
  recomputed with the release it names.
- **Finding it.** The README opens with the table of hard-coded versus rule-of-the-day values and three lines of code;
  the Chinese README has the same table; more search words on PyPI (ChiNext, STAR Market, 涨停板, 跌停板, 过户费, 佣金,
  创业板, 科创板, 北交所 …); a line to put in an `AGENTS.md` / `CLAUDE.md`. The rule pages gain eighteen question pages
  in English and Chinese (`q/`, `zh/q/`), each opening with an answer composed from the records, a Chinese landing page
  (`zh/`) and `lastmod` dates in `sitemap.xml`. No rule or value changed with any of this.

### Known issues

What a user of this release should know, in one place.

- **Fixed here, present in 2026.11.13 and 2026.11.16** (neither release is withdrawn; see marina-rules-core 1.0.0):
  stamps issued for logs the checker had not fully checked or whose cells contradicted each other; `limit_price` for
  funds and B shares before 2006-07-01; BSE limit prices CNY 0.01 off on about half of the days (rounded half up).
- **Fixed in 2026.11.16, present in 2026.11.13:** a date not written `YYYY-MM-DD` selected the wrong rule (in
  practice the newest), and `tick_size` answered 0.01 for instruments without a tick record.
- A-share stocks before 2006-07-01: the tick is not sourced and `limit_price` rounds at 0.01 (known gap G-0005) —
  the only value Marina substitutes.
- **A `scope` cell is checked against what the row says, not against what it leaves out.** A row with
  `scope=main_board` and no ST cell is checked as a non-ST stock; a row with `scope=ipo_first5_main` (no price
  limit) and no listing information is checked as inside its first five days. Nothing in the output marks such a
  row. Give the context you have (`st`, `listing_day_index`, `list_date`) so that the scope can be contradicted —
  or leave the scope cell empty and let the checker choose it from the context, which refuses to guess.
- **`list_date` settles the listing window only at its two ends**: on the date itself (listing day 1) and more than
  60 calendar days after it (past every window). In between, Marina has no trading calendar and a suspension can
  stretch the first five trading days, so a first-five-days scope there is taken as given; `listing_day_index`
  settles it.
- `marina-check` on a log you write yourself reads no quantity, so it cannot reconcile `turnover` with price ×
  quantity (through `--format` the adapter does). A run without `--strict` (the default) uses `unverified` records
  too and is stamped, with a stamp that differs from the `--strict` one.
- Through `--format`, what the adapter reads rests on column names. Two columns it can read as the same field and
  that differ are refused, but a column it does not recognise is not read at all: check `adapter.columns_used` and
  `adapter.columns_not_used` in the output.
- **Two kinds of A-share day have no scope yet**, found by comparing `limit_price` with the limit prices the
  exchanges published from 2018 to 2026 (every other band agreed row for row):
  - *Shares of a company that never completed the 2005–2006 split-share reform* (names prefixed S): SZSE set their
    band at 5% from 2007-01-08 (深证会〔2007〕1号; repealed 2022-03-25, none being left), and the SSE still applies
    5% to the last such stock. Marina answers them as ordinary main-board stocks (10%).
  - *A first trading day that is not an IPO*: a listing by share-swap merger, a listing resumed after suspension, a
    relisting. The trading rules list these among the days with no band, or leave them to the exchange; Marina's
    `ipo_day1_main` (+44% / −36% of the offer price) is for IPOs only, and `listing_day_index` cannot tell them apart.
  Both are planned for a coming release. Until then, do not pass such a row as `main_board` or `ipo_day1_main`.
- Fees: only the statutory floor of A-share stocks (stamp duty and transfer fee) is checked; funds, convertible bonds
  and B shares are not fee-checked.
- Coverage: the Dalian Commodity Exchange (DCE) is not covered; CZCE, GFEX, Hong Kong and US records are mostly
  `single-source`. `coverage()` and `known_gaps()` list every gap Marina knows of.

## [marina-rules-core 1.0.0] - 2026-11-23

**In three lines.** *Code:* the first release of the code as its own package — the functions, checker, adapters,
command line and MCP server of marina-rules 2026.11.16, as the module `marina_rules_core` (and, through marina-rules,
`marina_rules`). *Corrections:* `marina-check` withheld its stamp too rarely, and `limit_price` substituted a tick
where it has none and rounded BSE prices the SSE way; **re-run** any log stamped by 2026.11.13 or 2026.11.16 that one of the items below touches.
*Compatibility:* reads the dataset marina-rules 2026.11.23 or later (data schemas 1, 1.1 and 1.2; releases up to
2026.11.16 carry their own code and are not read by this one; they also lack the BSE rounding record); additive, except
that the checker now refuses rows it used to stamp, `limit_price` raises for funds and B shares before 2006-07-01 and gives
BSE limit prices rounded toward the previous close, and
the fee of a fund, convertible bond or B-share row is no longer checked.

### Corrected (re-run needed)

`marina-check` / `check_rows` issued a `rules-verified` stamp in cases where it should have withheld it. Three were
reported by an outside tester; two independent reviews of the fix found more of the same kind. All of them are
present in 2026.11.13 and 2026.11.16. The principle behind every item: a changed standard, inputs that contradict each
other, and input that cannot be read never get the stamp a complete, valid check gets. **Re-run** any log those
releases stamped; a stamp from them is not evidence of compliance where one of the cases below applies.

*Limit prices*

- **BSE limit prices were rounded half up, with no record behind it, and were wrong by CNY 0.01 on about half of
  the trading days.** `limit_price` rounded every market half up; only SSE and SZSE have a rounding record. It now
  reads `limit_price_rounding` for the market (BSE: toward the previous close, `cn.limit.rounding.bse.2021-11-15`)
  and raises `KeyError` where none is in force. Example: previous close 12.86 gives 16.71 / 9.01 (was 16.72 / 9.00).
  **Re-run** any BSE limit price taken from `limit_price`, and any `marina-check` run on BSE fills: a fill at the old
  limit-up price was passed and is now flagged (`PRICE_OUTSIDE_BAND`; a buy also
  `LIMIT_BUY_ABOVE_UP`), and so is a fill at the old limit-down price (9.00 against 9.01; a sell also `LIMIT_SELL_BELOW_DOWN`). The MCP tool `limit_price`
  now names the rounding it applied (`rounding`, `rounding_record_id`, `rounding_verification`); its note said
  "half away from zero" for every market.

*The standard of the check*

- **A `decimals` cell replaced the exchange's tick and the run was still stamped.** `price=10.001` on a main-board
  stock is `PRICE_OFF_TICK`; with `decimals=3` in the row it passed, stamped. A `decimals` cell now counts as the
  exchange's grid only when 10^-decimals equals the tick recorded for the row's scope, date and market — or, for an
  A-share stock on a date before its first tick record, equals 0.01, the grid the limit prices are rounded at in
  that case. Any other value (finer, coarser, given where the tick differs by exchange and the row names no market,
  or given for a fund, B share or convertible bond that has no usable tick record on that date) is still used
  for the row's checks, but makes the run relaxed: `rules_verified` false, no stamp, `stamp_withheld` says why, and
  the new `decimals_override` counts such rows (`row_status` marks them). A `decimals` that is not an integer from 0
  to 8 is `ROW_INVALID` (a large value used to raise `OverflowError`).
- **Rows whose price grid was not checked looked the same as rows where it was.** Where no tick is recorded for a
  row (dates before 2006-07-01; in a strict run also the SZSE convertible-bond tick of 2011-02-28 to 2012-12-10,
  whose record is `unverified`), the tick check is skipped. The output now says so: `tick_check` counts
  `rows_checked` and `rows_not_checked` (`row_status` marks the latter `tick_not_checked`), and a stamp says nothing
  about the price grid of those rows.
- **`limit_price` rounded funds and B shares at 0.01 where it had no tick for them.** With no `tick_size` in force
  and no `decimals` given, the limit prices were rounded at 0.01 for every instrument. That substitution is
  documented for A-share stocks only (known gap G-0005: their tick before 2006-07-01 is not sourced, and 0.01 is
  the only value it ever had); for scopes `etf`, `b_share` and `st_b_share` on dates before 2006-07-01 — whose
  bands are recorded from 1996 / 1998 and whose ticks were 0.001 or differed by exchange — it produced limit
  prices on the wrong grid, and `marina-check` judged and stamped such rows against them.
  `limit_price(1.234, "etf", "2006-06-30", "XSHG")` returned `(1.36, 1.11)`; it now raises `KeyError`, which names
  the instrument family and the dates that do have a record (the MCP tool `limit_price` reports "not answered";
  `marina-check` reports `RULE_MISSING` for the row, so the log is not verified). Pass `decimals` only
  if you know the grid the exchange used — in `marina-check` that makes the run relaxed. The 0.01 substitution now
  applies to an A-share stock scope on a date before the first stock tick record, and to nothing else. From
  2006-07-01 one call changed: with a market naming both exchanges, `limit_price(…, "b_share", …, "XSHG+XSHE")`
  also fell back to 0.01 — right for Shenzhen (0.01 HKD), wrong for Shanghai (0.001 USD) — and now raises
  `RuleConflict`, which says to name one exchange; where both exchanges record the same tick (funds, stocks) the
  combined market is answered as before. **Re-run** anything that took fund or B-share limit prices before
  2006-07-01, or B-share limit prices under a combined market, from Marina.

*Inputs that contradict each other*

- **An explicit `scope` overrode what the row itself said about the instrument.** A row with `scope=main_board` and
  `st_status=true` was checked against the ordinary 10 % band and stamped, although `resolve()` refuses the same
  context. A row that names a scope is now compared with that scope's `asserts` in the registry, using the context
  cells the row supplies (every key a scope requires or asserts, the fund keys such as `fund_constituents`
  included), `list_date` where it decides the listing-day index, and the board of a recognised A-share stock code
  when the row has no `board` cell (`scope=ipo_first5_main` on a ChiNext code). A contradiction is the new finding
  `SCOPE_CONTEXT_CONFLICT` and no other check runs on the row. A key the row leaves out is not demanded.
  The same finding covers the kind of instrument: a recognised A-share stock code under a scope that is not a stock
  scope (`600000` with `scope=convertible` was checked against the convertible band — unlimited before 2022 — and
  stamped), a 900… / 200… B-share code under a scope that is not a B-share scope, and a fund or bond code (5xxxxx,
  1xxxxx) under a stock scope (`510300` with `scope=main_board` had its limits rounded at 0.01 instead of 0.001).
  A `list_date` close to the trade also counts where it settles the matter without a calendar: a day after it is
  not listing day 1, so a listing-day scope is refused, and a registration-regime main-board row two to four days
  after its `list_date` cannot be `scope=main_board`.
- **Two cells of one row that state different things.** Columns `st` and `st_status` with different values (the
  later column used to win); a `market` or `board` cell that names another exchange or board than a recognised
  stock code (`600000` with `market=XSHE`), or another exchange than a 900… / 200… B-share code (in any
  spelling: `900901`, `sh900901`, `900901.SH`); a code whose own suffix or prefix names another exchange than its
  digits or than the `market` cell (`600000.SZ`, `510300.SZ` with `market=XSHG`); a trade dated before its own
  `list_date`. All are `ROW_INVALID`. A `market` cell is read in any case (`xshg`).
- **The adapter settled such contradictions before the checker saw them.** Through `--format` (and
  `marina-rules adapt`), a table with two columns for one field — an `st` and an `is_st`, a `prev_close` and a
  `pre_close`, a `date` and a `trade_date`, a `price` and a `trade_price`, a `fee` and a `fees`, vn.py's `symbol`
  and `vt_symbol`, or one name in two spellings (`prev_close` and `PREV_CLOSE`) — was read from the first of the
  two and stamped; a value in the fills silently won over a different one in the `--bars`, `--st` or `--listing`
  table; a code suffix that named another exchange than the exchange column was counted but the row went on; a
  turnover that was not price × quantity was taken as written, which lowers the fee floor the row is held to. The
  adapter now writes the reason into a new output column, `row_error`, which the checker reports as `ROW_INVALID`;
  the adapter's report counts these rows under `rows_refused` and lists the columns it did not read under
  `columns_not_used`. `--map field=COLUMN` says which of two columns a field is. Two cells that say the same thing
  in another spelling (`0` / `false`, `SSE` / `XSHG`, `20000101` / `2000-01-01`), a quantity in lots of 10 or 100,
  and a second column that cannot be read as the field at all (a `market` column holding a board name) are not a
  conflict. A file that names a column twice (RQAlpha writes `datetime` twice) is refused row by row where the two
  cells differ.
- **A joined table that did not say one thing was used anyway.** An `--st` table with a row that could not be read
  still counted its day as covered, so the security came out "not ST"; with two answers for one security and day,
  or a `--listing` table with two dates for one security, the last row won. Each now stops the run (exit code 2),
  as two bars for one security and day already did. A bar's ST cell that cannot be read is passed through, not
  dropped. Bars of the same six digits on two exchanges (`000001.SH` the index, `000001.SZ` the stock) are two
  securities instead of an error.
- **Rows of one code on one day that disagree** on the previous close or the scope: the later row gets the new
  finding `ROWS_DISAGREE`. `600000`, `600000.SH`, `sh600000` and `SHSE.600000` are one code for this purpose; a row
  that names no market is compared with the others of its digits, and rows that name different markets are
  different instruments.

*Input that cannot be read*

- **An unreadable `fee` or `turnover` skipped the fee check.** `fee=0` is `FEE_BELOW_STATUTORY`, but `fee=nan`,
  `inf` or any text was read as "no fee given" and passed, stamped; so did `turnover=nan`. A cell that is present
  but not a finite number (and a negative turnover) is now `ROW_INVALID`. The adapter (`--format`,
  `marina-rules adapt`) used to drop such a cell before the checker saw it; it now passes an unreadable fee,
  turnover, ST or listing-date cell through as written and counts it under `cells_not_read`. An absent cell still
  means no fee check, and the output now says so: `fee_check` counts `rows_checked` and `rows_not_checked`, and a
  stamp says nothing about the fees of the latter. Behind the adapter the same applies to the quantity: when the
  turnover has to be formed from price × quantity and the quantity cell cannot be read, the row is refused
  (`row_error`) instead of losing its fee check.
- **A column whose name had a space around it, or was written in another case, was not read.** A header written
  `fee `, ` turnover`, `Fee` or `ST` was ignored by the checks — `fee=0` under it passed, stamped; the space
  variants were not even listed in `columns_not_read`. Column names are now read in any case and without
  surrounding white space; two columns that are one name by that rule and both hold a value, a different one each,
  are `ROW_INVALID` (where one of them is empty the other is the value). The MCP tool `check_fills` merged such
  columns before the checker saw them, the last one winning; it now passes them on as written.
- A `price` or `prev_close` that is zero or negative (a zero price against a zero previous close used to pass), an
  empty `code`, a `list_date` that is not a date, and a `date` with anything but a time after the day
  (`2024-03-01XYZ`, `2024-03-01 XYZ`, `2024-03-01Tjunk`) are `ROW_INVALID` — also behind the adapter, whose date
  reader accepted any tail and handed the checker a clean date. The time is exchange time: a UTC offset other than
  `+08:00` (`…T20:31:00-05:00`, `…Z`) could put the trade on another day there and is refused. A row without a date
  is `ROW_INVALID` too (with scope context and no scope it used to raise `ValueError`). In Python, a `float('nan')`
  in `fee` or `turnover` — what `DataFrame.to_dict("records")` gives for a missing value — is such an unreadable
  cell: write `None` or leave the key out for "no fee given"
  (`df.astype(object).where(df.notna(), None).to_dict("records")`, for `check_rows` and `adapt_rows` alike).
- `marina-check FILLS.csv` refuses a header that names a column twice (exit code 2): the second `fee` column
  silently replaced the first.

Stamps of logs that none of the above touches are unchanged: the canonical form and its version are the same.

**Not changed, so that it is not mistaken for checked:** on a log you write yourself `turnover` is not reconciled
with price × quantity (the checker reads no quantity; the adapter does); a column the checker does not read
(`is_st`, `note`) is ignored, and is now listed in `columns_not_read`; a run without `--strict` (`strict=False`,
the default) can still be stamped, with a stamp that differs from the `--strict` one; a `scope` cell is compared
with the context the row gives, and a row that gives none is taken at its word (see Known issues above).

### Changed

- The MCP tools' titles name what they are about ("Trading rule in force on a date (A-share, futures, HK, US)",
  "A-share limit-up / limit-down price on a date" …), so that an assistant choosing among many tools finds them; the
  registry description says what it is for (backtests). Names, inputs and outputs are unchanged.
- A trade dated on its `list_date` is listing day 1 (`listing_index_from_list_date` returns 1): with
  `issue_regime` given, such a row gets its listing-day scope instead of `SCOPE_UNDETERMINED`.
- `fee_check` counts a row as checked only when the statutory floor for its date was found; `tracking` counts only
  rows the checks ran on. A B-share row without a market is `MARKET_REQUIRED` instead of an uncaught `RuleConflict`.
- The fee floor is applied to A-share stock scopes only. It is the stamp duty and transfer fee of stocks, and was
  also held against funds, convertible bonds and B shares, which pay other charges: an ETF sale with a correct fee
  was `FEE_BELOW_STATUTORY`. Such rows are now counted in `fee_check.rows_not_checked`.
- A row whose `market` cell names both exchanges (`XSHG+XSHE`) and whose code is a recognised stock code is checked
  under the code's own exchange (a 900… / 200… B-share code included). The one-tick floor differs by exchange
  before 2023-04-10, and the combined cell was read as the Shanghai rule, so a valid Shenzhen fill at a very low
  price could be reported as beyond its limit. On a code that does not say which exchange it is, a combined cell is
  `MARKET_REQUIRED` where the tick differs by exchange (B shares; convertible bonds before 2022-08-01): such a row
  used to pass with its price grid unchecked.
- Rule pages (the generated site) can be found in Chinese. Every page has a Chinese name in its title, its
  description and a line under the heading — `创业板涨跌幅限制：10%→20%，2020-08-24 起 · price_limit_pct · chinext …`
  — and the family tables list each scope's Chinese name. The names are display names kept in
  `scripts/site_zh.json`; the values in that line are the page's own record values in `effective_from` order,
  written only where the records are plain values in an unbroken series that is still in force — one series, or
  one per exchange (237 of 479 pages; 230 of them have one series and carry the value in the title) — with the
  exchanges named at each step when a rule was later extended to another exchange. The line says where the records
  begin; a title gives a date only for a change of value. Each page also carries Open Graph tags, and the
  index and every rule page a schema.org `Dataset` description (JSON-LD: name, description, licence, version,
  temporal coverage, the official source URLs under `isBasedOn`). The pages still run no script. `llms.txt` lists
  the Chinese name after each link, and each `.md` page repeats the Chinese line.
- `README.md` opens with the Chinese summary (it is the PyPI project description); `CITATION.cff` added.

## [2026.11.16] - 2026-11-16

**In three lines.** *Rules:* none changed — no record's value or interval differs from 2026.11.13.
*Corrections:* two defects in the code of 2026.11.13 returned wrong answers for some calls; see "Corrected" for
what to re-run. *Compatibility:* additive (new functions, options and output keys), except that a query date not written
`YYYY-MM-DD` now raises instead of answering, `tick_size` refuses where it used to answer for instruments without a
tick record, and one refusal changed status (below).

Dataset: `sha256:80188ec249ce22ae` · 2873 records (1421 `verified`, 1451 `single-source`, 1 `unverified`), the
same records as 2026.11.13; two bookkeeping edits (under "Changed") moved the digest.

### Corrected (re-run needed)
No record was corrected. `python -m marina_rules.diff 2026.11.13 2026.11.16` lists one metadata change.

**Behaviour** (invisible to the diff — code that changes an existing call):

- **A date not written `YYYY-MM-DD` selected the wrong rule.** Dates were compared as text without being checked,
  so `"20200102"`, `"2020/01/02"`, `"2020-1-2"`, an integer, `None` or any other string was not refused: it sorted
  after every ISO date of its year and was answered with a later interval — in practice the newest rule.
  `rule_at("price_limit_pct", "20200102", "chinext", "XSHE")` returned 0.2 for a day on which the band was 0.1;
  `limit_price`, `tick_size`, `coverage`, `resolve` (status `DETERMINED`) and `marina-check` behaved the same way.
  Every entry point now accepts an ISO `YYYY-MM-DD` string (a time may follow), a `date` / `datetime`, or an object
  whose `str()` is one, and raises `ValueError` for anything else, naming the ISO form; `marina-check` reports such
  a row as `ROW_INVALID`; the command line exits 2. **Re-run** anything computed with 2026.11.13 or an earlier
  release from dates in another spelling — `YYYYMMDD`, the usual data-vendor format, above all.
- **`tick_size` answered 0.01 for instruments that have no tick record.** A scope outside the tick-family table
  fell back to the A-share `stock` family, so a futures, Hong Kong or US scope asked without a market got the
  A-share tick: `resolve("tick_size", d, "cffex_if")` was `DETERMINED` 0.01, `coverage(None, "cffex_if",
  ["tick_size"], …)` was `complete`, `tick_size("hk_stock" | "us_stock", d)` returned 0.01. The fallback now applies
  to mainland securities scopes only; the others are refused (`KeyError` / `OUT_OF_COVERAGE`). With a market given
  the answer was already a refusal. **Re-run** anything that took a tick from Marina for a futures, Hong Kong or US
  scope.
- **A rule the scope does not hold is `OUT_OF_COVERAGE` even when context is missing** (was `MISSING_CONTEXT`, a
  request for context that could never help): `resolve("price_limit", d, "chinext", "XSHE")`.
- **`rule_at("tick_size", d, <board scope>)` answers** with the tick of the scope's instrument family, as
  `tick_size()` and `resolve()` already did (it raised `KeyError` and pointed to scope `stock`). `record_at` still
  reads exactly the scope it is given.

### Added
- **Tracking registry** (`data/<prefix>/tracking.yaml`): the last date for which each market's official sources
  were checked for rule changes. `tracked_through(market, scope)`, `tracking_registry()`; every decision carries
  `tracking {tracked_through, beyond}` and, for an open-ended record asked beyond that date, a `warnings` entry
  (`CARRY_FORWARD_BEYOND_TRACKED` / `CARRY_FORWARD_UNTRACKED`); `require_tracked=True` refuses such an answer
  (`BEYOND_TRACKING`, `BeyondTracking`). `marina-check` counts the rows it affects. Not part of the dataset digest.
- **Finding out what can be asked.** `rules_for(scope, market)`, `markets_recorded(scope)`; a refusal says what
  exists instead — the `KeyError` text and the new optional decision key `alternatives` (`scope_rules`,
  `similar_rules`, `rule_intervals`, `similar_scopes`, `markets`): names only, never a value. A market code the
  dataset does not use (`SZSE`, `SSE`) is named as such.
- **Statutory fees of a fill**: `statutory_fee_floor(turnover, side, date, market)` and
  `statutory_fee_components(...)` (per rule, with record ids).
- **One command line**, `marina-rules` (= `python -m marina_rules`): `query`, `rules`, `scopes`, `fees`, `check`,
  `adapt`, `mcp`, `capabilities`, `schema`, `skill`, `version`. `SKILL.md` ships in the wheel (`marina_rules.skill_text()`).
- **`marina-check`**: `--no-tick`, `--band-tolerance-pct`, `--assume-seasoned` (relaxed runs: no stamp), `--rows`,
  `--top-codes`; the scope may be left empty and chosen from `board`, `st`, `listing_day_index` / `list_date`
  (`board_for_code` fills the board from the code); optional `day_high` / `day_low` add `PRICE_OUTSIDE_DAY_RANGE`;
  `hints` for price-basis mismatches; `summary` by scope, year, side and code.
- **MCP server** for AI assistants: `pip install "marina-rules[mcp]"` (Python 3.10+), then `marina-rules-mcp` (or
  `marina-rules mcp`). Read-only tools `resolve`, `limit_price`, `statutory_fees`, `coverage`, `list_scopes`,
  `list_rules`, `check_fills`, `citation`; every answer carries the citation, and a refusal is returned as an error
  that says what to ask instead. Nothing changes for code that does not use it.
- **Engine exports** — `marina-rules adapt`, and `marina-check FILE --format NAME`: reads the trades of RQAlpha,
  vn.py, backtrader, 掘金 gm or any table with common column names (`generic`; `--map`, `--side-values`,
  `--side-from-sign`, `--date-format`), and joins what an engine does not export — previous close, day high / low,
  ST status, listing dates — from tables in the layout of Tushare, baostock or RQData (`--bars`, `--st`,
  `--listing`). Each format is a declared reading of named columns and states what it rests on (`--list-formats`);
  no row is dropped and nothing is computed or guessed. The formats were written from the engines' source code and
  the vendors' documentation; they have not yet been run against exports from a live installation of each engine.
  `marina-check` gains `--assume-not-st` (a row without ST information is taken as not ST when its scope cannot be
  chosen otherwise; a relaxed run, no stamp); its output gains `assumed_not_st`, `options.assume_not_st` and, for an
  adapted run, `adapter`.
- **Faster first load.** The wheel carries a precompiled copy of the dataset (`data/compiled.json`), so the first
  `records()` call no longer parses YAML: about 3 s before, about 0.03 s now (one machine, Python 3.12). The copy is
  used only when it matches the YAML beside it and the loader that wrote it; otherwise the YAML is loaded as before,
  with a warning. A source checkout always reads the YAML.
- **`README.zh-CN.md`**, a Chinese entry page; **`llms.txt`**, a short entry page for machines: what the package
  is, how to install and ask, what it does not contain.
- **Erratum E-0003**: reorganisation conversions use an issuer-specific ex-rights formula.
- **Conformance vectors**: 590 (was 559) — tracking (TRK), discovery (DSC), date formats (DAT); a vector may now
  expect a refusal (`expect.error`).
- **`evals/`**: 14 tasks for testing an assistant that has only the installed package, with expected answers
  generated from the library and a grader.
- **Rule pages**: `scripts/build_site.py` generates one static page per (market family, scope, rule) from the
  data — every record with its interval, value, sources and quotes — and they are published at
  <https://david-marina.github.io/marina-rules/>, rebuilt at each release.
- **`examples/hardcoded_vs_marina.py`**: six fills at rule changes, each computed with today's rule and with the
  rule of the trade date.

### Changed
- Bookkeeping: `cn.fee.commission_min_per_order_cny.2002-05-01` gained `unit: CNY` (the value is unchanged; `diff`
  does not compare `unit` and so does not list it); `hk.order_spread_limit.hk_stock.2025-08-04` listed one source
  twice.
- README, PyPI summary and llms.txt lead with what the package is for — making a backtest checkable by someone else
  (rules by trade date, fill checks with a recomputable stamp, a pinned citation, `as_of`) — and say what a stamp does
  not certify.
- Issue forms for a wrong rule, a missing rule and a rule an exchange has changed; each asks for the official source.
- README states up front that maturity differs by market (A-share, CFFEX, SHFE and INE mostly `verified`; CZCE,
  GFEX, Hong Kong and US mostly `single-source`); more PyPI keywords.
- The weekly source watch checks listing pages only.
- Packaging: the licence metadata names both licences (`MIT AND CC0-1.0`; it said MIT only); the summary, keywords,
  classifiers and project links say what the package covers, in English and Chinese; README links are absolute so
  that they work on the PyPI page.
- Command line: `marina-rules scopes <unknown registry>` exits 2 (it printed `{}`); `marina-rules rules <board
  scope>` adds `see_also` pointing to scope `stock`, where an A-share stock's fees, sessions and holding period are
  recorded; `python -m marina_rules.diff` outside a clone says that it needs one instead of a traceback;
  `marina-check --help` prints the canonical-form lines literally. The command is written `marina-check` throughout
  (some texts said `marina check`, which does not exist).
- **Earlier releases.** 2026.11.13, the first release from this repository, stays on PyPI; its two defects above
  are fixed here, so upgrade unless you are reproducing a result that cites it. 2026.10.26.5 and the releases before
  it are no longer on PyPI, so results that cite them cannot be re-run from there. From now on a published version
  is not deleted.

## [2026.11.13] - 2026-11-13

First release from this repository. The previous release on PyPI was **2026.10.26.5** (since removed from PyPI);
everything below is measured against it. 2026.10.26.6, 2026.10.26.7 and 2026.11.02 were prepared in the previous repository but
never published — their content ships here, and their entries are kept in
[docs/history/CHANGELOG-through-2026.11.02.md](https://github.com/David-Marina/marina-rules/blob/main/docs/history/CHANGELOG-through-2026.11.02.md).

Dataset: `sha256:a66ca0e3fe8e3659` · 2873 records (1421 `verified`, 1451 `single-source`, 1 `unverified`):

| market group | records | `verified` | `single-source` | `unverified` |
|---|---:|---:|---:|---:|
| China A-share (XSHG, XSHE, BJSE) | 146 | 114 | 31 | 1 |
| CFFEX stock-index futures (IF, IH, IC, IM) | 67 | 62 | 5 | 0 |
| CFFEX treasury bond futures (TF, T, TS, TL) | 61 | 53 | 8 | 0 |
| SHFE commodity futures | 1044 | 846 | 198 | 0 |
| INE commodity futures | 281 | 233 | 48 | 0 |
| CZCE commodity futures | 872 | 27 | 845 | 0 |
| GFEX commodity futures | 220 | 66 | 154 | 0 |
| Hong Kong equities (XHKG) | 75 | 6 | 69 | 0 |
| US equities (XNYS, XNAS) | 107 | 14 | 93 | 0 |

`python -m marina_rules.diff <2026.10.26.5 data> <2026.11.13 data>` (88 → 2873 records; 2026.10.26.5 is
`sha256:4b17aa985fe49ae7`) reports **18 `correction`**, 0 `regime_change`, 0 `removed`, **2770 `coverage_added`**,
0 `rename`, 0 `bookkeeping` and **18 `metadata`**. Either argument may be a directory holding the data, e.g. the
`marina_rules/data` directory of the 2026.10.26.5 wheel.

No value that 2026.10.26.5 returned changed: each of its 88 records still gives the same answer for each of its
markets on its first day, last day and every boundary of the new records in its interval. Every correction below
is a date range where 2026.10.26.5 had **no record** (`KeyError` / `OUT_OF_COVERAGE`), or a record extended to
BJSE. What does change for existing calls is listed under *Behaviour*.

### Corrected (re-run needed)
Re-run anything that touched these intervals if you substituted something for the missing rule
(`market / scope / rule [from, to)`; `to` open = still in force):

- `cn.fee.stamp_duty_sell.2005-01-24` — XSHG+XSHE / stock / `stamp_duty_sell` [2005-01-24, 2007-05-30): no record → 0.001.
- `cn.fee.stamp_duty_sell.2007-05-30` — XSHG+XSHE / stock / `stamp_duty_sell` [2007-05-30, 2008-04-24): no record → 0.003.
- `cn.fee.stamp_duty_sell.2008-04-24` — XSHG+XSHE / stock / `stamp_duty_sell` [2008-04-24, 2008-09-19): no record → 0.001.
- `cn.fee.stamp_duty_sell.2008-09-19` — XSHG+XSHE / stock / `stamp_duty_sell` [2008-09-19, 2023-08-28): `effective_to`
  2023-08-28 → 2021-11-15; the same 0.001 continues as the next record. Same value for XSHG and XSHE on every date.
- `cn.fee.stamp_duty_sell.2021-11-15` — XSHG+XSHE+BJSE / stock / `stamp_duty_sell` [2021-11-15, 2023-08-28): 0.001,
  now also for BJSE (no BJSE record before).
- `cn.fee.stamp_duty_sell.2023-08-28` — stock / `stamp_duty_sell` [2023-08-28, open): market XSHG+XSHE → XSHG+XSHE+BJSE
  (0.0005 now also answers for BJSE; the MOF notice is national).
- `cn.fee.transfer_fee_each_side.2022-04-29` — stock / `transfer_fee_each_side` [2022-04-29, open): market XSHG+XSHE →
  XSHG+XSHE+BJSE (0.00001 now also answers for BJSE).
- `cn.fee.transfer_fee_each_side.szse.2006-07-01` — XSHE / stock / `transfer_fee_each_side` [2006-07-01, 2015-08-01):
  no record → 0.0000255 of turnover (inside the SZSE handling fee). SSE charged by par value before 2015-08-01: new rule
  `transfer_fee_par_value`.
- `cn.limit.min_tick.sse.2006-07-01` — XSHG / stock / `limit_price_min_tick` [2006-07-01, 2023-04-10): no record →
  `false` (no one-tick floor). `limit_price()` is unchanged.
- `cn.limit.min_tick.szse.2006-07-01` — XSHE / stock / `limit_price_min_tick` [2006-07-01, 2011-02-28): no record →
  `false`. `limit_price()` is unchanged.
- `cn.settle.etf_money.sse.2013-01-28` — XSHG / etf_money / `min_holding_days` [2013-01-28, 2013-12-09): no record → 1 (T+1).
- `cn.settle.etf_money.szse.2013-11-30` — XSHE / etf_money / `min_holding_days` [2013-11-30, 2013-12-09): no record → 0.
- `cn.settle.etf_money.2013-12-09` — XSHG+XSHE / etf_money / `min_holding_days` [2013-12-09, 2015-01-19): no record → 0.
- `cn.settle.etf_bond.sse.2013-03-15` — XSHG / etf_bond / `min_holding_days` [2013-03-15, 2013-08-05): no record → 0.
- `cn.settle.etf_bond.2013-08-05` — XSHG+XSHE / etf_bond / `min_holding_days` [2013-08-05, 2015-01-19): no record → 0.
- `cn.settle.etf_gold.sse.2013-07-27` — XSHG / etf_gold / `min_holding_days` [2013-07-27, 2013-11-30): no record → 0.
- `cn.settle.etf_gold.2013-11-30` — XSHG+XSHE / etf_gold / `min_holding_days` [2013-11-30, 2015-01-19): no record → 0.
- `cn.limit.delisting_day1.szse.2020-08-24` — XSHE / delisting_day1 / `price_limit_pct` [2020-08-24, 2020-12-31): no
  record → 0.1, main board only. ChiNext stocks in that window use the new scopes `delisting_chinext_pre0824` (10%) /
  `delisting_chinext_post0824` (20%), selected by context key `delisting_entry_before_2020_08_24` (深证上〔2020〕620号).

**Behaviour** (invisible to the diff — code, registry or new records that change an existing call):

- **Convertible tick.** `tick_size('convertible' | 'convertible_day1', …)` used to fall through to the stock tick 0.01.
  Convertibles now have their own records: 0.001 on both exchanges from 2022-08-01; SSE 0.01 before; SZSE 0.01 from
  2006-07-01, 0.001 from 2011-02-28 (2011-02-28 → 2012-12-10 is `unverified`: two official SZSE texts disagree, so
  `resolve` refuses it at the default `min_verification`). `limit_price` on convertibles from 2022-08-01 now rounds to
  0.001 (prev close 100.003 → 120.004 / 80.002; was 120.00 / 80.00), and `marina check` flags off-tick convertible
  prices. **Re-run** convertible results from 2022-08-01 that used `limit_price` or the tick.
- **Contradictory or null context → `MISSING_CONTEXT`.** Scopes now carry declarative `asserts` (`data/cn/scopes.yaml`,
  published in `capabilities.json`): the board must match the scope, ordinary boards exclude the IPO window, IPO scopes
  require their day range and issue regime, `etf_20pct` requires all-20%-band constituents, convertible day 1 vs later,
  delisting / REIT day 1 vs later, `bse` not ST, and a key passed as `null` counts as missing; cross-border funds under
  `etf` require `underlying_t0`. Such calls returned `DETERMINED` before.
- **Lookups without a market.** `rule_at` / `record_at` with `market=None` now raise `RuleConflict` where
  per-exchange records are in force: `limit_price_min_tick` / stock from 2011-02-28 (SSE `false` vs SZSE `true`
  until 2023-04-10, then a separate `true` record per exchange) and `price_limit_pct` / delisting_day1
  2020-08-24 → 2020-12-31 (SSE vs SZSE). Pass `market=`; no answer with a market changed.
  `limit_price(…, market=None)` now succeeds when every in-force tick agrees.
- **`marina check`.** New finding `PRICE_OFF_TICK`; a non-finite price or prev_close is `ROW_INVALID` also for unlimited
  scopes; the statutory fee floor uses the fill's side (`stamp_duty_buy` for buys) and market; Hong Kong and US rows are
  `MARKET_UNSUPPORTED`. The stamp now commits to every column a check uses (canonical form `marina-check-canon/2`):
  **stamps issued by 2026.10.26.5 are not comparable — recompute them.**
- `scripts/audit_bars.py` picks the IPO regime from each board's switch date (main board 2023-04-10, ChiNext
  2020-08-24): results for main-board listings 2023-02-17 … 2023-04-09 and ChiNext / STAR listing windows changed.
- `record_at` / `coverage` treat records whose market sets intersect (`XSHG+XSHE` vs `XSHE`) as overlapping (exact
  string comparison before). The data has no such overlap.

### Added
2770 records with no counterpart in 2026.10.26.5:

- **China A-share**, 43: sessions for BJSE, convertibles and REITs; convertible and BJSE ticks; BJSE T+1, convertible
  same-day rotation and REIT T+1; buy-side stamp duty (bilateral 2005-01-24 → 2008-09-19, 0 after); the SSE par-value
  transfer fee before 2015-08-01 and the BJSE transfer fee 2021-11-15 → 2022-04-29; commission cap / minimum for funds,
  REITs and convertibles (SSE 2006-07-01 → 2021-12-31, SZSE 2006-12-30 → 2014-08-25); the ChiNext delisting split
  (2 records); the SSE STAR growth-tier risk disclosure requirement from 2025-07-13 (new rule
  `retail_risk_disclosure_required`, 2 records).
- **CFFEX stock-index futures** (IF, IH, IC, IM), 67: margin, trading / close-today / delivery fees, daily price limits,
  sessions and same-day round trips.
- **CFFEX treasury bond futures** (TF, T, TS, TL), 61: price limits, margin, sessions, per-lot trading and delivery
  fees, same-day round trips, each from its listing day (TF 2013-09-06).
- **SHFE**, 1044: 20 products (CU, AL, ZN, PB, NI, SN, AO, AD, AU, AG, RB, WR, HC, SS, FU, BU, RU, SP, BR, OP) —
  speculative margin, daily price limits, sessions with night session, same-day round trips and exchange trading /
  close-today fees, from 2024-01-01 (AD, OP from listing).
- **INE**, 281: SC, LU, NR, BC, EC — the same rules and fees, from 2024-01-01 (EC from listing 2023-08-18).
- **CZCE**, 872: 27 products — speculative margin, daily price limits, same-day round trips and exchange fees from
  2024-01-01; sessions for PF and PR only; most values from the daily settlement-parameter file alone (`single-source`).
- **GFEX**, 220: SI, LC, PS, PT, PD — speculative margin, daily price limits, same-day round trips and exchange fees
  from 2024-01-01 (PS from 2024-12-26, PT and PD from 2025-11-27); no sessions yet.
- **Hong Kong** (XHKG shares and ETFs), 75: stamp duty, SFC / AFRC levies, trading fee and tariff, settlement fee,
  Investor Compensation levy (suspended: 0), no daily limit (`unlimited`), sessions (shares), same-day resale, T+2,
  spread tables, pre-opening and closing-auction price limits, VCM triggers, the short-selling tick rule, the
  quotation spread limit and the order-price multiple check.
- **US equities** (XNYS, XNAS stocks and ETFs), 107: SEC Section 31 fee, FINRA TAF, settlement cycle, same-day resale,
  Rule 612 increment, LULD bands, market-wide circuit-breaker levels, 2011–2013 single-stock pause thresholds, CAT fee
  and historical assessment, Regulation SHO price test, pattern-day-trader minimum, sessions per primary listing
  exchange and Nasdaq extended hours. No daily price limit (a known gap).
- Where values differ by contract, or a period could not be pinned to one product-level value, the interval is a
  **known gap** with an id instead of a guess.

New rules: `margin_ratio`, `price_limit_pct_of_prev_settlement`, `trans_fee_rate`, `trans_fee_per_lot`,
`close_today_fee_rate`, `close_today_fee_per_lot`, `delivery_fee_rate`, `delivery_fee_per_lot`, `stamp_duty_buy`,
`transfer_fee_par_value`, `retail_risk_disclosure_required`, `transaction_levy_each_side`, `afrc_levy_each_side`,
`investor_compensation_levy_each_side`, `trading_fee_each_side`, `trading_tariff_per_trade`, `settlement_fee_each_side`,
`settlement_cycle_days`, `tick_size_table`, `opening_auction_limit_pct`, `closing_auction_limit_pct`, `vcm_trigger_pct`,
`short_sale_price_test`, `order_spread_limit`, `order_price_multiple_limit`, `sec_fee_rate_sell`, `finra_taf_sell`,
`cat_fee_per_share`, `cat_historical_assessment_per_share`, `min_quote_increment`, `luld_band`, `mwcb_decline_levels`,
`single_stock_pause_pct`, `pattern_day_trader_min_equity`, `extended_hours` (definitions in docs/SCHEMA.md).

### Changed
- **Metadata** (18 records, no value or date changed): 5 raised `single-source` → `verified` (SZSE commodity-futures ETF
  T+1 / T+0, SSE B-share tick, SZSE REIT bands); 8 `published_at` dates found; sources and notes on the rest.
- **Schema 1.2 — futures contract selectors.** A record or known gap may carry `contracts: {any | none: [clause]}`
  (`code`, `delivery_month`, `months_to_delivery`); files that use it declare `schema: 1.2`. `record_at` / `rule_at` /
  `coverage` take `contract=`, `resolve` reads `context["contract"]`; where values differ by contract and none is
  given: `ContractRequired` (a `KeyError`) / `MISSING_CONTEXT` (`contract`). Without a selector a record covers every
  contract, as before; 1.1 files load unchanged.
- **Per-market data directories.** `data/cn/`, `data/hk/`, `data/us/`, each with its own `scopes.yaml` and
  `known_gaps.yaml`. `coverage()`, `gaps_for()` and `contract.resolve()` pick the registry from the market
  (`market_prefix_for`: `hk` for XHKG, `us` for XNYS / XNAS, `cn` otherwise), so China answers are unchanged. Gap ids
  may carry a market namespace (`G-HK-0001`, `G-US-0001`). New `capabilities-hk.json` and `capabilities-us.json`
  (`python -m marina_rules.contract --capabilities hk` / `us`); the release JSON / SQLite export covers all three.
- **New context keys**: `contract` (futures), `star_growth_tier`, `delisting_entry_before_2020_08_24`, `spread_table`
  (Hong Kong ETFs).
- **`as_of`** (bitemporal) on `record_at`, `rule_at`, `coverage`, `contract.resolve`, `limit_price`, `tick_size`,
  `min_tick_band` and the CLI (`--as-of`): answer only from rules published on or before that date. New statuses
  `NOT_YET_PUBLISHED` and `UNKNOWN_PUBLICATION` (decision schema and capabilities). `as_of=None` behaves as before.
- `session_schedule` gains optional keys `night` and `day_call`; the loader validates band tables, LULD tiers,
  trading-pause groups, short-sale tests, order-entry checks and fee fractions (docs/SCHEMA.md).
- **Dataset digest** walks the data files in relative-path order across directories (with several market directories the
  order came from the filesystem before). The digest of a one-directory dataset such as 2026.10.26.5 is unchanged.
- Coverage targets for China A-shares (`coverage/cn_targets.yaml`, `scripts/coverage_report.py`): 137 targets, 97.25%
  of target-days from 2006-07-01; CI fails on any gap not listed as `unresolved`.
- Conformance vectors: 559 (166 in 2026.10.26.5).
- Project home and the decision schema's `$id` moved to this repository.
- **CI no longer fetches source pages.** The check that requested every source URL of every record on each push was
  removed: at 2873 records it would send several thousand requests to exchange websites per run. Sources are
  verified when a record enters (content hash and quote, enforced at load); page changes are watched by the weekly
  `scripts/source_watch.py` run.

### Method
Candidate records were researched with automated agents. Before entry the maintainer re-fetched every source,
recomputed its content hash and checked every quote against the fetched text.

## Earlier releases

Releases up to 2026.11.02 (and the never-published 2026.10.26.6 and 2026.10.26.7) are recorded in
[docs/history/CHANGELOG-through-2026.11.02.md](docs/history/CHANGELOG-through-2026.11.02.md).
