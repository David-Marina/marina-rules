# 适配器：导出文件怎么读

检查器的 `--format` 选项和 `adapt` 命令背后的具体读取规则。适配器是做什么的、怎么运行，先看
[成交检查器](CHECKER.zh-CN.md)。English: [ADAPTERS.md](ADAPTERS.md).

## 编码和分隔符

适配器的传输格式须显式指定：`--encoding utf-8|gb18030`（默认 utf-8）、
`--delimiter comma|tab`（默认 comma），统一作用于成交表和三张联接表；不猜编码或分隔符。
只有表头明显没被切开（唯一一格里含制表符、逗号或分号，或者没有一格是该格式读的列名）时，缺列才提示检查分隔符；
否则报出缺的列并提示 `--map`。
GBK 文件用 `marina-rules adapt trades.csv --format rqalpha --encoding gb18030 -o fills.csv`，制表符文件再加
`--delimiter tab`；也可先运行 `iconv -f GB18030 -t UTF-8 trades.csv > utf8.csv`。
分号文件须先转换为逗号 CSV。`marina-check fills.csv --format generic` 同样支持；直接检查仍只收 UTF-8 逗号表。
Python 的 `adapt_files(path, opts, encoding="gb18030", delimiter="tab")` 和 `read_table` 同样可显式指定。
报告 `source_transport` 逐输入记录 `source_encoding`、`delimiter`，`source_sha256` 仍对原始字节计算。

## 列的映射和忽略

`market` 和 `exchange` 是同一字段（包括 `--map`），并存就比较；按数量符号定方向时也核对已有 side。
`--map` 只选主列，不能抹掉未读规范列或矛盾的替代列。`--ignore COLUMN` 可重复，明确排除未被选作主列或
符号列的列（例如 date 旁的独立 time）；报告列在 `columns_ignored`，输出不含它，章也不覆盖它。
实际读用的列才进入 `columns_used`；比较过的替代列列入 `columns_compared`，不列未使用。
整格空白不能被清成缺失；非空值外侧的 Unicode 空白仍可转换。
RQAlpha 仅允许恰好两个同名 datetime，格值须逐字一致；trading_datetime 也必须与成交时间一致，否则拒绝行。
依据来自 RQAlpha 源码，没有实际生成导出文件。Tushare stock_basic 的 market 为无关列。

## 联接表：bars、listing、ST

联接表（bars、listing、ST）的行分三类。全空行，以及代码为空（仅空白）或指向这些股票表不覆盖的证券（代码部分由
ASCII 字母和数字组成、可用单个连字符分段，由一个点连接一个由 ASCII 字母组成、不是 XSHG、XSHE、BJSE 任何写法的
前后缀，如 `00700.HK`、`HK.00700`、`AAPL.O`、`IF2406.CCFX`、`CI005001.WI`、`AAPL240621C00190000.US`、
`IO2406-C-3600.CCFX`）的行，跳过并在 `rows_skipped` 中计数（每格都空的行计 `empty_row`，其余计 `code_not_read`，
每格都是空白的行也计 `code_not_read`；附源文件行号）。可能是损坏的内地代码的不跳过：不看连字符时，代码部分恰有
一段不少于六位的数字、其余全是字母，且字母部分是：没有字母（`600000.XX`、`6000000.HK`、`HK.600000`、
`600-000.HK`）；只有一个字母（`600000A.X`、`A600000.X`、`600000-A.HK`）；一个内地交易所写法，在数字前或后
（`SH600000.X`、`X.SH600000`、`600000SH.X`）；或这样一个写法再加一个字母（`SH600000A.X`、`SHA600000.X`）。
两个字母而不是交易所写法（`CI005001.WI`）或有两段数字的照常跳过。这类代码，以及其余读不成证券的代码（如
`60000X.SH`、带 U+001C 的代码、配了适配器不认识的交易所的六位代码），使整张表被拒绝，报错写明行号和原文。bars 与 listing 中代码可读、日期（`trade_date`、`list_date`）读不了的行，
使该代码成为未决：`codes_unsettled` 列出它（按六位代码记，不分交易所），这张表不给该代码补任何事实，
但该代码可读的行仍与成交自带的值比较。ST 表没有未决状态：代码（含境外代码）、日期或状态读不了的非空行
都拒绝整张表。联接表不接受 `row_error` 列；联接表中多格、短行或无名列的行使整张表被拒绝，报错带行号。

## `row_error` 和行结构

`row_error` 由程序写入，不由用户指定：禁止 `--map row_error=...`、`--map 字段=row_error` 和 `--ignore row_error`，
包括大小写、连字符、空格等同签名写法。Python 的 mapping/ignore 参数在读文件前做同样校验；mapping 的值必须是
非空列名；`ignore` 可以是一个列名（字符串）、列名的 list 或 tuple、或 None，其他值（数字、bytes、dict、set）
一律 ValueError。文件里有结构错误的行时，`read_table` 把读取器发现的结构原因（`overflow_cell`、`short_row`、
`unnamed_column`）写进行内：源文件有 `row_error` 列时接在原有内容之后（适配器写出时列名一律为 `row_error`，
不论源文件怎么拼写），没有就给每行写一个 `row_error` 键；该格已写有的原因不重复。行被复制成普通 dict、JSON 或
DataFrame 后拒绝信息仍在。适配报告把源文件自带 `row_error` 列里的内容计入 `rows_refused.source_row_error`，
原文留在该行的 `row_error` 里；但按 `; ` 切开后恰好是读取器自己写的四个结构原因之一（`overflow_cell`、`short_row`、`unnamed_column`、`duplicate_datetime_disagrees`）的那一段，计入该原因自己的键。`adapt_rows` 对直接传入的行用同样的行结构规则，与 `check_rows` 一致：原样传入的
`csv.DictReader` 保留每行宽度；任何 mapping 里 None 键下的值（超出表头的格）或去掉空白后为空的列名下的值都使
该行被拒绝（`overflow_cell`、`unnamed_column`）；这两处的 None 和空字符串不算格，None 键下的空列表也不算。mapping 没有宽度：值为 None 即空格，所以 `list(csv.DictReader(f))` 的短行
两个入口都看不出。

## 交易所写法

只有 vn.py 格式声明了 `Exchange.SSE`、`Exchange.SZSE`、`Exchange.BSE` 枚举写法，沿用大小写不敏感规则；
报告计入 `exchange_enum_prefix` 和 `exchange_alias`。其他带点交易所值（包括 `Exchange.XSHG`）原样保留并拒绝，
generic 不去枚举前缀。代码的 `600000.SH` 等前后缀写法仍须完整匹配。

## 空白、写法和数字

适配器只去首尾 Unicode White_Space：U+0009–000D、0020、0085、00A0、1680、2000–200A、
2028–2029、202F、205F、3000，不含 U+001C–001F。整格仅有这些空白时保留原文，不变成缺失。
这个字符集之外的字符（包括 U+FEFF）一律不从单元格中去掉，原样带出由检查器拒绝；单元格与声明写法
（方向、是否、交易所、代码前后缀）比对时只做 ASCII 大小写折叠，数字只读 ASCII 写法：数字加可选的正负号、小数点和指数（`+100`、`.5`、`1e2` 可读；不读 `1_000`、全角数字）。
成交表与三张联接表使用同一规则，直接检查仍采用更严格的单元格文法。

## 未决代码和联接歧义

上市日期表中，同一可读代码只要有一行日期不可读，就不为该代码补日期，与行顺序无关；成交自带的 `list_date`
仍与该代码可读的日期比较，不同则拒绝该行。`listing.rows_skipped` 计数，`listing.codes_unsettled` 列出代码和原因，
其他代码正常联接。bars 同样处理（`bars.codes_unsettled`）；未决代码的成交计入 `fills_without_a_bar`，bars 行每个值都为空或只有空白的成交也计入（只有空白的值仍按原样补进缺这个值的成交；成交已有这个值时与之比对，不同即拒绝该行；两种情况下含这种成交的日志都不盖章）；
`fills_with_a_bar` 与 `fills_without_a_bar` 之和等于成交数。被跳过的行不计入 `conversions`，`whitespace_trim` 也不计。成交里出现的证券在同一天有两行可读 bars 是文件错误，即使两行相同或只有其中一行值可读；
成交里出现的代码在上市日期表中有两个不同的可读日期也是文件错误。成交没有提到的证券，其行之间不做比较。GB18030 文件开头的 U+FEFF 与 UTF-8 BOM 一样移除。
