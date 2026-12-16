# Adapters: how an export is read

The exact reading rules behind the checker's `--format` option and the `adapt` command. For what adapters are for and how to
run them, start with the README section "Check a fill log". 中文：[ADAPTERS.zh-CN.md](ADAPTERS.zh-CN.md).

## Encoding and delimiter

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

## Mapping and ignoring columns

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

## RQAlpha: duplicate `datetime` columns

The RQAlpha format declares exactly two identical-name `datetime` columns (index plus retained column),
whose cells must be byte-for-byte equal as decoded text. Different cells refuse the row; all other duplicate
headers remain file errors. This declaration is from the RQAlpha source, not from a generated file.
`trading_datetime`, when supplied, is compared with the fill timestamp; disagreement or an unread value
refuses the row. Night sessions with different trading dates are not converted into ordinary A-share fills.

## Joined tables: bars, listing, ST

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

## `row_error` and row structure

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

## Exchange spellings

Only vn.py declares the case-insensitive enum spellings `Exchange.SSE`, `Exchange.SZSE`, and
`Exchange.BSE`. The `exchange_enum_prefix` conversion records their use (alongside `exchange_alias`).
Other dotted exchange cells, including `Exchange.XSHG`, remain unreadable; generic does not strip enum
prefixes. Code affixes such as `600000.SH` retain their separate, complete-match grammar.

## Blanks, spellings and numbers

Adapter trimming uses the Unicode White_Space property: U+0009–000D, U+0020, U+0085, U+00A0,
U+1680, U+2000–200A, U+2028–2029, U+202F, U+205F, U+3000. It excludes U+001C–001F.
A non-empty cell consisting entirely of those whitespace characters is preserved, not made absent.
Characters outside that set, U+FEFF included, are never removed from a cell: it is passed through as written for
the checker to refuse. A cell is matched against a declared spelling (side, yes/no, exchange, code affix) with
ASCII case folding only, and numbers are read in ASCII only: digits with an optional sign, decimal point and
exponent (`+100`, `.5`, `1e2`; not `1_000`, not full-width digits).
This applies to fills and all joined tables; direct checking keeps its stricter cell grammar.

## Unsettled codes and ambiguous joins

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
