# 成交检查器：`marina-check`

检查器读什么、报什么、印章说明什么。单元格读取文法和印章公式见 [docs/SCHEMA.md](SCHEMA.md)（英文）；
回测引擎导出文件怎么读，见 [适配器读取规则](ADAPTERS.zh-CN.md)。全部选项和各类发现的含义以英文版
[CHECKER.md](CHECKER.md) 为准。

## 检查什么

逐笔核对回测或实盘的成交：买入价不高于涨停价、卖出价不低于跌停价、价格落在当日有效的最小报价单位上、费用不低于法定下限。目前只检查 A 股成交。`prev_close` 必须和成交价同一口径（都不复权；除权除息日用交易所公布的除权参考价）。

```bash
python -m marina_rules.check fills.csv
```

## 直接输入的读取文法

直接核验统一使用[单元格读取文法](SCHEMA.md)：CSV 只收 UTF-8（可有 BOM），
逗号分隔；只去掉单元格两端的 ASCII 空格和制表符。数值文本须为范围内的普通非负十进制数，
不收指数、正负号、千位分隔符、下划线、前导零或全角数字；布尔值只收 `true` / `false`，不收 `1` / `yes`。
日期须完整合法，`list_date` 只收 `YYYY-MM-DD` 或 `YYYYMMDD`；Python 带时区 datetime 先换算到 UTC+8。
任何未读懂的单元格都会产生带 `unread` 明细的 `ROW_INVALID`，在 `unread_cells` 汇总，整次核验不发任何章。
CSV 多格、缺格和超过 4096 字符的被解释单元格是行错误；重复表头、非法 UTF-8、含 NUL 字节和损坏的 CSV 是文件错误（退出码 2）。
**零笔成交不算通过**：空文件、仅表头和空列表统一返回 `NO_FILLS`、`clean: false`、无章，CLI 退出码 1。
所有旧章都会改变：v4 指纹覆盖完整规范表格、上下文、未知列原文、行顺序、所有选项、core 版本、数据版本和完整数据摘要。

Python 行对象没有行宽概念，`None` 是空单元格；检查 CSV 行宽用 `marina-check FILE` 或
`check_rows(read_csv_table(path))` （导入： `from marina_rules.check import check_rows`; `from marina_rules.read import read_csv_table`），不要先 `list(csv.DictReader(f))`。
`board_for_code` 读取纳入 digest 的 `data/cn/code_allocation.yaml`；代码段分配仍是推断。
适配器不把代码段推断的 board / market 写成单元格，并保留 UTC+8 的完整成交时间。

## 三种印章

直接输入、非空、零 finding、零未读单元格且未放宽的日志，按各行最弱依据发章：`verified`（`rules-verified@<数据版本>+core<代码版本>:<hash32>`）要求规则需要的事实、scope 和单一 MIC 都由该行写明且相互一致；`as_inferred`（`rules-checked-as-inferred@…`）表示 scope、上市日序号、板块或交易所依赖推断，包括 `list_date` 的 60 日余量和代码分配约定；`as_declared`（`rules-checked-as-declared@…`）表示至少一个事实仅由 scope 名称声明，优先级最弱。只有 `verified` 的 `rules_verified` 为 true。`rows_by_basis` 统计已进入检查的行；`declared_facts` 和 `--rows` 的 `facts` 说明未从日志直接读到的部分，依据值为 `supplied`、`code`、`list_date`、`declared`、`assumed`。

三种章都只描述**写下来的这些行**，不确认真实证券的上市日、ST 状态、板块或代码是否属实，也不保证不存在未来函数、幸存者偏差或过拟合。完整哈希为 `stamp_sha256`；v4 同时覆盖上下文和未知列，未知列不要求 `x_` 前缀，报告列在 `columns_not_interpreted`。`fees`、`prev-close` 等近似列名及适配器别名（如 `is_st`、`ipo_date`）会被拒绝；请改用规范列名或 `adapt` / `--format`，原来接受的大小写及首尾空白表头仍接受。重复归一化列名是文件错误。
`per_row` 和 `top_codes` 只影响展示，不进入指纹；报告仍回显全部选项。`row_error` 是已知列，非空则拒绝该行，写出适配文件再读取也不会丢掉拒绝信息。

## 什么情况下不发章、拒绝哪些行

`rules-verified` 印章不会建立在「仅凭声明」的事实、你自己改过的标准或读不出的输入上：`decimals` 与当日交易所最小报价单位不一致时，本次运行按放宽模式处理、不给印章；`scope` 与同一行的 ST / 板块 / 上市日信息或股票代码矛盾时报 `SCOPE_CONTEXT_CONFLICT`；同一行里两处说法不一致（`st` 与 `st_status`、`market` 与代码所属交易所），或 `fee`、`turnover`、`list_date` 填了但读不出（如 `nan`），报 `ROW_INVALID`；同一代码同一天的两行前收盘价不同，报 `ROWS_DISAGREE`。经适配器（`--format`）读入时，两列或两张表对同一项给出不同的值，也按 `ROW_INVALID` 拒绝，不替你挑一个（用 `--map 字段=列名` 指明用哪一列）；列名不区分大小写。费用只在 A 股股票、且同时给出 `fee` 和 `turnover` 的行上检查（基金、可转债、B 股的费用不检查），最小报价单位只在当日有记录的行上检查（没有记录时，A 股股票的涨跌停价按 0.01 取整，即 2006-07-01 之前，已知缺口 G-0005；基金和 B 股的行报 `RULE_MISSING`，不按 0.01 猜），输出里的 `fee_check`、`tick_check` 写明各检查了多少行、没检查多少行；检查器没有读的列列在 `columns_not_read` 里。

## 回测引擎的导出文件

回测引擎自己导出的成交记录不用手工改格式，直接读：

```bash
marina-check trades.csv --format rqalpha --bars daily.csv --bars-format tushare \
             --listing stock_basic.csv --listing-format tushare --st st_status.csv --st-format generic
marina-rules adapt --list-formats      # 全部格式、各自读哪些列、依据是什么
```

`--format` 支持 RQAlpha、vn.py、backtrader、掘金，以及按常见列名识别的通用表格（`generic`，列名不同时用 `--map 字段=列名` 指明）。成交记录里没有的前收盘价、ST 状态、上市日期，从行情数据源的表里补：`--bars`（Tushare `daily`、baostock、RQData 的日线）、`--st`、`--listing`。日线必须是不复权的；前收盘价只取数据源明确标为「前收盘」的那一列，不会用别的列推算。示例的 `st_status.csv` 明确列出 `code,date,st`，其中 st 为 true 或 false；Tushare 的 stock_st 格式只提供列出的 ST 证券。ST 表里没有列出的证券仍然是未知状态，不会自动写成非 ST。没有 ST 信息时这些行会报「范围无法确定」，加 `--assume-not-st` 可以按非 ST 检查，但那是放宽模式，不给验证印章。聚宽、米筐平台、PTrade、QMT 的导出格式没能从一手资料查实，暂时没有专门的格式，用 `generic` 加 `--map`。

适配器只转换：`--format`、Python `adapt_rows` / `adapt_files` 不发章。先 `marina-rules adapt <source.csv> -o FILE` 写成文件，再核验 FILE 可以发章，但只证明这个文件，不担保原始导出。适配报告的 `source_sha256` 追溯各输入文件，`columns_not_used` 列出未用列，`conversions` 计数转换。费用、成交额不再取绝对值或截小数，`fee=-5` 会被拒绝。零行、任何 finding、任何未读单元格、放宽选项或 decimals 覆盖均不发章，`stamp_withheld` 说明原因。

适配器显式选择编码和分隔符后与直接检查共用结构读取器（默认 UTF-8 逗号）；重复归一化表头除 rqalpha 声明的相同 datetime 对外都是文件错误，未闭合引号是文件错误，行宽错误保留在 row_error。编码、列映射、联接表哪些行跳过哪些行拒绝，见 [适配器读取规则](ADAPTERS.zh-CN.md)。
读不了的交易所原文保留在 market。未读取的列若近似规范列或所选格式的列名，文件级拒绝 COLUMN_NAME_AMBIGUOUS（退出 2，不写输出文件）。
仅属于其他格式的别名仍列在 columns_not_used；例如 generic 不读取 backtrader 的 amount。选格式就是选该格式声明的读法，请核对报告。
