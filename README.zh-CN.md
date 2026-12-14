# Marina：交易制度历史数据（交易规则数据集）

**把 A 股、期货（中金所；上期所、上期能源、郑商所、广期所的商品期货自 2024 年起，大商所未覆盖）、港股、美股的交易制度做成按时间点可查的数据：涨跌停幅度、印花税和过户费、交易时段、最小报价单位、T+N 交收——每条规则从哪天起生效、依据哪份官方文件，都有记录。给回测引擎和 AI Agent 用。**

它的用处是让回测**可以被别人复核**：按成交日取当天的规则，而不是把今天的写死；`marina-check` 逐笔核对成交是否遵守当天的规则，没有放宽任何检查、且没有发现问题时给出一个印章，任何人拿着同一份成交记录、相同选项、同一版代码和数据都能重算出来；`citation()` 写明结果用的是哪一版规则。印章只说明成交遵守了这些规则，不说明回测没有未来函数、幸存者偏差或过拟合。事实、范围和单一市场均由行内提供时用 `rules-verified@…`；依赖推断时用 `rules-checked-as-inferred@…`；有仅凭声明的事实时用 `rules-checked-as-declared@…`。只写 `main_board` 而没有 ST、上市日信息的成交记录，现在得到的是 `rules-checked-as-declared@…`。三种印章都不代表 Marina 确认了上市日或 ST 状态：Marina 只有规则，没有个股资料；`rules-verified@…` 只说明成交记录自己给出的信息和所写类别一致。

A 股回测里最常见的一类错误不是策略写错，而是交易规则用错：把创业板涨跌幅写死成 20%（2020-08-24 之前是 10%），忘了 ST 股另有涨跌幅（主板 ST 在 2026-07-06 之前是 5%），用今天的印花税率算十年前的成交，或者用 `round()` 算涨跌停价（沪深交易所四舍五入；北交所规则没写取整方式，按价格不得超出涨跌幅推得向前收盘价方向取整；`round()` 两样都不是）。Marina 把这些规则连同生效日期和出处放进一张公开的表里，查询时按交易日返回当天实际有效的规则；查不到就报错，不猜。

可转债、上市基金和 REITs 的买卖印花税及交易过户费现有明确的 `0` 记录，表示该品种不征收，不表示交易总费用为零。经手费 `handling_fee_each_side` 和证管费 `regulatory_fee_each_side` 已收录沪深两所的 A 股、可转债、上市基金、REITs 和 B 股的竞价交易，以及北交所股票的经手费（范围 `bse_stock`，或用 `stock` 加市场 `BJSE` 查）。债券 ETF 和货币 ETF 的经手费是暂免的，单独记在 `etf_bond` / `etf_money` 下，值为 `0`；`etf` 下的费率是普通基金的费率，不能拿来回答这两类。北交所的证管费没有原文写明向投资者收不收，登记为缺口 G-0532，不能套用沪深的 0.02‰；北交所可转债、大宗交易和固定收益平台条款尚未收录。交易所经清算系统向会员收取，投资者通过券商承担；通常已含在佣金里，只有佣金报价明确为「规费另收」时才另加，不能在全包佣金上重复相加。这两项不进入 `statutory_fee_floor` 或 `marina-check` 的印花税加过户费底线。

深交所股票在 2015-08-01 之前的经手费记录只含交易所自留部分（2012-06-01 前 0.122‰，之后 0.087‰、0.0696‰），另有记录的过户费 0.0255‰ 与它并行；0.122‰ 加 0.0255‰ 才是旧收费表上的 0.1475‰。这笔过户费当时随经手费一起向会员收取，全包佣金里已经含了，不能再加一次（`statutory_fee_floor` 仍把它算在内）。2012 年证管费调整自 2012-01-01 追溯生效、2012-07-13 公布；之前的 `as_of` 查询回答 `NOT_YET_PUBLISHED`；要算 2012-01-01 到 2012-08-31 当天实际清算的金额，用旧费率（股票 0.04‰、可转债 0.01‰），并说明事后公告了清退。上交所可转债经手费从 2010-12 到 2022-07 为 0.001‰，此后为 0.04‰，相差 40 倍；2018-08-01..2022-08-01 另有单笔 100 元上限，标量费率不包含该上限。2009-12-01..2010-12-01 是 G-0526 缺口。深交所可转债从 2006-12-30 起记 0.04‰（此前为 G-0527 缺口），费率来自抽样收费表，不是完整通知链；收费表只印标准费率，不能排除期间有过临时减免。基金：证管费 2012-01-01 起免收（同样是追溯生效）；经手费沪市 0.045‰、2021-07-19 起 0.04‰，深市 0.0975‰（2006-12-30 起，此前为 G-0528 缺口）、2015-08-01 起 0.0487‰、2021-07-19 起 0.04‰。沪市 2009 年前后到 2015-08-01 曾按券商的 ETF 成交量返还一部分 ETF 经手费，原通知没有取到，返还没有入库，记录的是标准费率。货币 ETF 从首只上市（沪 2013-01-28、深 2014-10-20）到 2015-08-01 是否收取经手费没有查清，是 G-0530、G-0531 缺口，不沿用基金费率。REITs 的经手费自设立起暂免（深 2021-01-29、沪 2021-02-05），证管费为 0。B 股经手费沪市 0.26‰、深市 0.301‰（2006-12-30 起，此前为 G-0529 缺口），2015-08-01 起与 A 股相同；证管费与 A 股相同。北交所股票经手费 0.5‰（2021-11-15 开市起）、0.25‰（2022-12-01 起）、0.125‰（2023-08-28 起）。这两项费用的 39<!-- docnum:records.handling_regulatory --> 条记录全部是 `single-source`。

中国费用规则查询不要求上市日、基金类型等上下文，可转债首日映射到 `convertible`；基金和 REITs 的细分类别也映射到各自家族，但上述两项费用没有记录时仍为 `OUT_OF_COVERAGE`，不表示免费。已提供但与类别矛盾的信息仍被拒绝。股票费用用 `stock` 查询。佣金上限只在官方文本支持的区间回答，缺失不能理解为不收佣金。

覆盖测量（至 2026-12-14）：162<!-- docnum:coverage.targets.2026-12-14 --> 个目标，150<!-- docnum:coverage.targets_complete.2026-12-14 --> 个完整；目标日覆盖 838,743<!-- docnum:coverage.covered_days.2026-12-14 --> / 860,335<!-- docnum:coverage.target_days.2026-12-14 --> = 97.49%<!-- docnum:coverage.coverage_pct.2026-12-14 -->（`python scripts/coverage_report.py`），G-0526 的 365 天和 G-0527 的 182 天计为未覆盖。

完整说明、各市场的记录数和覆盖范围以英文版为准：[README.md](README.md)。本页是中文入门。

## 写死今天的规则，旧成交会算错

[`examples/hardcoded_vs_marina.py`](examples/hardcoded_vs_marina.py) 把下面几笔（外加一笔可转债）并排打印出来：左边是用今天的规则算出的数，右边是成交当天实际有效的规则。

| 成交 | 写死今天的规则 | 当天的规则 |
|---|---|---|
| 创业板，2020-08-21，前收盘 10.00：涨停价 / 跌停价 | 12.00 / 8.00 | 11.00 / 9.00 |
| 主板 ST 股，2024-06-14，前收盘 10.00 | 11.00 / 9.00 | 10.50 / 9.50 |
| 主板新股上市前五个交易日，2024-01-30 | 11.00 / 9.00 | 不设涨跌幅限制 |
| 2008-04-23 在深交所卖出 10 万元：印花税 + 过户费 | 51.00 | 302.55 |
| 2023-08-25 卖出 10 万元 | 51.00 | 101.00 |

```python
import marina_rules as mr                                # pip install marina-rules
mr.limit_price(10.00, "chinext", "2020-08-21", "XSHE")   # (11.0, 9.0)：当天是 10%，不是今天的 20%
mr.rule_at("stamp_duty_sell", "2023-08-25")              # 0.001：2023-08-28 起减半为 0.0005
```

有多常见？[`examples/fixed_parameters.py`](examples/fixed_parameters.py) 在日线上数：仓库自带的两只创业板股票、2020-08-24 之前的 786 根日线（两只股票合计）里，按当天 10% 有 7 天收在涨停、2 天收在跌停；涨跌幅固定成今天的 20%，这 9 天都被当成普通价格，单子照样成交。换成你自己的日线目录，数你自己的。


查询 context 的命令行布尔值只接受小写文本 `true` / `false`；Python / MCP 只接受真正的 `bool`。
`1`、`TRUE`、`yes`、传给 Python 的字符串和整数均为参数错误。
Python 行对象没有行宽概念，`None` 是空单元格；检查 CSV 行宽用 `marina-check FILE` 或
`check_rows(read_csv_table(path))` （导入： `from marina_rules.check import check_rows`; `from marina_rules.read import read_csv_table`），不要先 `list(csv.DictReader(f))`。
`board_for_code` 读取纳入 digest 的 `data/cn/code_allocation.yaml`；代码段分配仍是推断。
适配器不把代码段推断的 board / market 写成单元格，并保留 UTC+8 的完整成交时间。
`coverage()` 的每个缺口都有 `market` 和 `reason_code`（`MISSING_EXCHANGE` 或 `EXCHANGE_NOT_OPEN`）。
比较出现 `schema_migration.registry_answers_compared: false` 时，新引入的注册表没有参与比较；
依赖它们的答案可能改变，应查看新版 CHANGELOG。无变化的文本比较输出 `no changes`。

## 安装和查询

本版 core 需要 schema 1.3 或更高的数据集（datasets with schema 1.3 or later；当前支持 1.3）。旧 schema 在导入时抛出 `IncompatibleData`，提示 `pip install -U marina-rules`。**只固定旧版数据包不够**：2026.11.23 和 2026.12.07 两版数据接受 2 以下的任何 `marina-rules-core`，所以 `pip install "marina-rules==2026.12.07"` 会配上最新的 1.x 代码；新代码不读这两版数据，导入时就拒绝（`pip check` 不报错）。请把引用行里的两个版本都固定；没有引用行时，用 `marina-rules-core==1.1.0`。导入报错里两条路都写着。未知 context 键会被 Python、CLI 和 MCP 拒绝，错误中列出最接近的已知键。

```bash
pip install marina-rules       # 规则数据，读数据的代码（marina-rules-core）作为依赖一起装上；运行时不联网
pip install -U marina-rules    # 以后每周升级这一个：规则更新；只有新数据需要时才会连带升级代码
pip install "marina-rules==2026.12.07" "marina-rules-core==1.1.0"   # 用旧版数据：代码也要一起固定（见下）
```

直接从源码仓库运行（git clone）时没有预编译数据，每个进程首次加载都会解析 YAML（通常几秒，慢机器更久）；`pip install marina-rules` 自带预编译文件。运行 `python scripts/vendor_data.py --data` 会生成 `packages/marina-rules/marina_rules/data/compiled.json`，将该文件复制到源码的 `data/compiled.json`，即可使用同样的快速加载路径；之后改动了 YAML，Marina 会给出警告并改读 YAML。

Marina 分成两个包，做法和时区数据库一样。**`marina-rules`** 是你安装和升级的那个：装的是规则数据，按日期编版本（`YYYY.MM.DD`），数据有变化就发，通常每周一次。**`marina-rules-core`** 是读数据的代码（查询接口、成交检查器、适配器、命令行），按语义化版本编号，只在新功能或修正做好时才发。`marina-rules` 依赖它，所以 `pip install marina-rules` 两个都装；想不等下一次数据发布就用上新代码，执行 `pip install -U marina-rules-core`。导入时一律写 `import marina_rules`。代码在导入时会检查装着的数据能不能读，读不了就直接报错并说明该装或该升级哪个包。拆分之前的版本是代码和数据合在一个包里，从那些版本 `pip install -U marina-rules` 照常升级即可。

```python
import marina_rules as mr

mr.rule_at("stamp_duty_sell", "2023-08-25")                      # 0.001   印花税减半之前
mr.rule_at("stamp_duty_sell", "2023-08-28")                      # 0.0005  减半当日起
mr.rule_at("price_limit_pct", "2020-08-21", "chinext", "XSHE")   # 0.1     创业板注册制改革前
mr.rule_at("price_limit_pct", "2020-08-24", "chinext", "XSHE")   # 0.2     改革当日起
mr.limit_price(10.00, "chinext", "2021-03-01", "XSHE")           # (12.0, 8.0)  按交易所的取整规则算出的涨跌停价
mr.limit_price(10.00, "ipo_first5_main", "2024-01-30", "XSHG+XSHE")   # None  新股上市前五日不设涨跌幅
mr.rule_at("stamp_duty_sell", "2005-01-01")                      # KeyError  没有记录就报错，从不给默认值
mr.statutory_fee_floor(86420.00, "sell", "2023-08-28", "XSHG")   # 44.0742  一笔卖出的印花税 + 过户费
mr.citation()   # 'rules: marina-rules@<数据版本> sha256:<16 位摘要> code: marina-rules-core@<代码版本>'
```

三点约定：

- **查询日期与成交 date 共用完整语法**：`YYYY-MM-DD`，可加 `T` 或一个空格与合法 `HH:MM[:SS[.f{1,6}]]`，再可加且仅可加 `+08:00` / `+0800` / `+08`；两端 ASCII 空格和制表符会去除。Python `date`、`datetime` 及其子类可直接传入：无时区取日期；查询参数带时区时只接受偏移恰为 +08:00，取其本地日期，tzinfo 只收 datetime.timezone / zoneinfo.ZoneInfo。成交单元格仍换算到 UTC+8。拒绝垃圾尾巴、非法时间、外国文本时区（包括 `Z`）、紧凑日期及任意对象的字符串转换；不会截断尾巴。错误给出参数名、原因码和最多 64 字符的原值。
- **三个入口共用参数读取规则**：`side` 收 ASCII 大小写的 `buy` / `sell`，统一为小写；`short` 拒绝。价格和前收须有限且在 `(0, 10000000]`，成交额在 `[0, 1000000000000000]`；数值文本只收无符号普通十进制，成交额最多 16 位整数（价格 12 位）、8 位小数，不收指数、分隔符和前导零。检查选项 `band_tolerance_pct` 同样遵守该文本语法；`top_codes` 文本必须为 0…99999 的整数，`1e1`、`20.0` 均拒绝。`-0`、`+0`、`020`、`0e0`、`1e-1` 等文本在三个入口均拒绝；Python / JSON 的数值对象按值读取，浮点 `-0.0` 与 `0` 相同，整数值浮点 `20.0` 可作 `top_codes`。Python 布尔参数只收 `bool`，数值不收布尔。市场只校验字母与 `+` 的语法，不允许空段或重复，大小写规范化；省略市场和联合市场按决策协议 v2 的共同答案语义处理。
- **Python 类型**：字符串子类通过 `str.__str__` 读取；注册为 `numbers.Integral` / `numbers.Real` 的数值通过 `operator.index` / `float` 读取，转换失败则拒绝。`numpy.bool_` 不是 Python bool；`numpy.datetime64` 等仅可转成日期文本的对象仍拒绝。`round_half_up` 保留原运算：x 可为负数，绝对值不超过 1e15，decimals 为 -12…12 的整数（不收 bool 或 2.0）。
- **注册表名称**：scopes / capabilities 共用读取器，忽略 ASCII 大小写，只接受数据集实际存在的注册表；未知名称报错。必填 market 不收 null 或空串；Python coverage 允许 None，并检查该 scope 在区间内已开市的所有市场，MCP coverage 必须提供市场。
- **命令行**：带值选项可用 `--as-of DATE` 或 `--as-of=DATE`。`--strict`、`--require-tracked` 等开关不带值；`--require-tracked=true` 报错。上下文布尔文本为 `true` / `false`。未知选项、多余参数、重复的不可重复选项、缺值或坏 `--context key=value`：stderr 报错，退出 2，stdout 无答案。query / fees 的结构化决定均退出 0（必须读 `status`）；rules / scopes / capabilities / schema / skill / version / adapt / diff 成功为 0；check 为 0 无发现、1 有发现、2 输入错误；MCP 正常关闭为 0，坏参数或缺 SDK 为 2。
- `--map` 可重复合并不同字段；同字段重复（含单个值内部）、`--side-values` 重复 buy/sell 均退出 2；`--ignore COLUMN` 也可重复；其他选项不重复。空或仅空白的 market 一律拒绝；只有允许省略的参数才接受 None/null/省略。Python、CLI、MCP 的 context 键都必须是无空白字符串。`--context` 只给一次，逗号分隔；键不能有空白，日序号只收 ASCII `-?[0-9]+`，最多 4096 位有效十进制数字（不计符号和前导零），合法整数的范围由 scope 语义决定，未知键会拒绝并提示最接近的已知键。
- **版本互锁**：数据包的 `data/MIN_CODE_VERSION` 用无前导零的 ASCII `X.Y.Z` 整数及恰好一个 LF 换行声明最低核心版本，依赖与 MCP extra 下限必须与其相等。两个包的导入入口都检查；不兼容时抛出 `IncompatibleData` 并提示升级核心，导入始终抛出该异常（`ImportError`），不延迟处理。控制台入口和 `python -m …` 以退出码 1 结束，显示 Python 的正常 traceback，最后一行为 IncompatibleData 和升级提示；通过 runpy 导入也照常抛出异常。文件不计入规则摘要；旧数据没有该文件表示未声明最低版本。已发布旧核心的直接导入无法被追溯保护，请通过 `import marina_rules` 使用数据包自带的护栏。
- **市场用 ISO 10383 代码**：上交所 `XSHG`、深交所 `XSHE`、北交所 `BJSE`、港交所 `XHKG`、纽交所 `XNYS`、纳斯达克 `XNAS`、中金所 `CCFX`、上期所 `XSGE`、上期能源 `XINE`、郑商所 `XZCE`、广期所 `GFEX`。写 `SZSE`、`SSE` 会被拒绝，报错里会列出正确的代码。
- **一只股票属于哪个范围（scope）由你提供**。主板、创业板、科创板、北交所、ST、新股上市前五日、退市整理期、主板恢复上市首日（`resumed_listing_day1_main`）、重新上市首日（`relisted_day1_main`）及未完成股改 S 股普通交易日（`s_unreformed_main`）各是不同的 scope。Marina 只存规则，不存某只股票哪天是 ST、哪天上市；它不会替你推断。新 scope 的 `listing_event`、`event_day_index`、`share_reform_completed` 必须由调用者提供；事件日序号从该事件起算。代码不能判断 S 股或重新上市日；只写 `main_board` 会按普通涨跌幅检查，除非行内带有上述事实字段，否则不会提示特殊身份。

## 先问有什么，再问值是多少

规则只按它登记的名字回答。名字不要猜，先查：

```python
mr.scopes()                         # 全部 scope：说明，以及各自需要你提供的上下文（"hk" / "us" 查港股、美股）
mr.rules_for("chinext", "XSHE")     # 这个 scope 有哪些规则，各自的生效区间
```

```bash
marina-rules scopes
marina-rules rules chinext XSHE
marina-rules query price_limit_pct 2024-06-14 st_main XSHE --context board=main_board,st_status=true
marina-rules fees 86420 sell 2023-08-28 XSHG
```

查不到时，报错信息会说明这个 scope 实际有哪些规则、哪些名字相近、这条规则有哪些区间。相近的名字是另一条规则（股票的 `price_limit_pct` 以前收盘价为基准，期货是 `price_limit_pct_of_prev_settlement`，以前结算价为基准），先看定义再用。

## 回测前先预检整个区间

```python
mr.coverage("XSHE", "chinext", ["price_limit_pct"], "2019-01-01", "2026-10-19")
# {'status': 'complete', 'gaps': [], 'required_context': ['board', 'st_status', 'listing_day_index'], ...}
```

`coverage()` 回答「这段时间、这个 scope、这些规则，Marina 是否每一天都答得上」：`complete`、`partial`（附具体缺口）或 `unsupported`。已知答不上的地方列在各市场的 `known_gaps.yaml` 里，每条都有原因，所以「不支持」可以被引用，而不是被悄悄绕过去。

## 给 Agent 和其他语言：统一的判定结果

```python
from marina_rules.contract import resolve
resolve("price_limit_pct", "2024-06-14", "st_main", "XSHE", {"board": "main_board", "st_status": True})
# {'status': 'DETERMINED', 'result': {'value': 0.05, ...}, 'record_id': 'cn.limit.st_main.1998-04-22', ...}
```

`resolve()` 不抛数据类异常，只返回一个带 `status` 的字典：`DETERMINED`（有答案）、`MISSING_CONTEXT`（缺你该提供的上下文）、`OUT_OF_COVERAGE`（没有覆盖，附 `alternatives` 说明有什么）等。只有 `DETERMINED` 才有值；其他状态一律停下来，不要自己补一个数。给 Agent 的使用说明在 [SKILL.md](SKILL.md)，安装后可用 `marina-rules skill` 或 `mr.skill_text()` 读到；能问什么由 `marina-rules capabilities` 列出。

数据本身是 [`data/`](data/) 下的 YAML 文件，不装 Python 包也能用任何语言读。

## 在 AI 助手里查：MCP 服务

`pip install "marina-rules[mcp]"`（MCP 服务需要 Python 3.10+）后运行 `marina-rules-mcp`，AI 助手就能通过 Model Context Protocol 直接查询，不用写代码。在客户端配置里加 `{"mcpServers": {"marina-rules": {"command": "marina-rules-mcp"}}}`。工具有 `resolve`（某日某规则的判定）、`limit_price`（涨跌停价）、`statutory_fees`（印花税和过户费）、`coverage`、`list_scopes`、`list_rules`、`check_fills`（内联传入的成交，最多 500 笔）和 `citation`；每个结果都带引用行，查不到或参数不对时返回错误说明，不会补数。它只读、不联网，只含规则，不含行情、ST 名单和交易日历。详见英文版的 [Ask from an AI assistant](README.md#ask-from-an-ai-assistant-the-mcp-server)。

## 检查一份成交记录

直接核验统一使用[单元格读取文法](docs/SCHEMA.md)：CSV 只收 UTF-8（可有 BOM），
逗号分隔；只去掉单元格两端的 ASCII 空格和制表符。数值文本须为范围内的普通非负十进制数，
不收指数、正负号、千位分隔符、下划线、前导零或全角数字；布尔值只收 `true` / `false`，不收 `1` / `yes`。
日期须完整合法，`list_date` 只收 `YYYY-MM-DD` 或 `YYYYMMDD`；Python 带时区 datetime 先换算到 UTC+8。
任何未读懂的单元格都会产生带 `unread` 明细的 `ROW_INVALID`，在 `unread_cells` 汇总，整次核验不发任何章。
CSV 多格、缺格和超过 4096 字符的被解释单元格是行错误；重复表头、非法 UTF-8、含 NUL 字节和损坏的 CSV 是文件错误（退出码 2）。
**零笔成交不算通过**：空文件、仅表头和空列表统一返回 `NO_FILLS`、`clean: false`、无章，CLI 退出码 1。
所有旧章都会改变：v4 指纹覆盖完整规范表格、上下文、未知列原文、行顺序、所有选项、core 版本、数据版本和完整数据摘要。

```bash
python -m marina_rules.check fills.csv
```

直接输入、非空、零 finding、零未读单元格且未放宽的日志，按各行最弱依据发章：`verified`（`rules-verified@<数据版本>+core<代码版本>:<hash32>`）要求规则需要的事实、scope 和单一 MIC 都由该行写明且相互一致；`as_inferred`（`rules-checked-as-inferred@…`）表示 scope、上市日序号、板块或交易所依赖推断，包括 `list_date` 的 60 日余量和代码分配约定；`as_declared`（`rules-checked-as-declared@…`）表示至少一个事实仅由 scope 名称声明，优先级最弱。只有 `verified` 的 `rules_verified` 为 true。`rows_by_basis` 统计已进入检查的行；`declared_facts` 和 `--rows` 的 `facts` 说明未从日志直接读到的部分，依据值为 `supplied`、`code`、`list_date`、`declared`、`assumed`。

三种章都只描述**写下来的这些行**，不确认真实证券的上市日、ST 状态、板块或代码是否属实，也不保证不存在未来函数、幸存者偏差或过拟合。完整哈希为 `stamp_sha256`；v4 同时覆盖上下文和未知列，未知列不要求 `x_` 前缀，报告列在 `columns_not_interpreted`。`fees`、`prev-close` 等近似列名及适配器别名（如 `is_st`、`ipo_date`）会被拒绝；请改用规范列名或 `adapt` / `--format`，原来接受的大小写及首尾空白表头仍接受。重复归一化列名是文件错误。
`per_row` 和 `top_codes` 只影响展示，不进入指纹；报告仍回显全部选项。`row_error` 是已知列，非空则拒绝该行，写出适配文件再读取也不会丢掉拒绝信息。


适配器只转换：`--format`、Python `adapt_rows` / `adapt_files` 不发章。先 `marina-rules adapt <source.csv> -o FILE` 写成文件，再核验 FILE 可以发章，但只证明这个文件，不担保原始导出。适配报告的 `source_sha256` 追溯各输入文件，`columns_not_used` 列出未用列，`conversions` 计数转换。费用、成交额不再取绝对值或截小数，`fee=-5` 会被拒绝。零行、任何 finding、任何未读单元格、放宽选项或 decimals 覆盖均不发章，`stamp_withheld` 说明原因。

逐笔核对回测或实盘的成交：买入价不高于涨停价、卖出价不低于跌停价、价格落在当日有效的最小报价单位上、费用不低于法定下限。目前只检查 A 股成交。`prev_close` 必须和成交价同一口径（都不复权；除权除息日用交易所公布的除权参考价）。`rules-verified` 印章不会建立在「仅凭声明」的事实、你自己改过的标准或读不出的输入上：`decimals` 与当日交易所最小报价单位不一致时，本次运行按放宽模式处理、不给印章；`scope` 与同一行的 ST / 板块 / 上市日信息或股票代码矛盾时报 `SCOPE_CONTEXT_CONFLICT`；同一行里两处说法不一致（`st` 与 `st_status`、`market` 与代码所属交易所），或 `fee`、`turnover`、`list_date` 填了但读不出（如 `nan`），报 `ROW_INVALID`；同一代码同一天的两行前收盘价不同，报 `ROWS_DISAGREE`。经适配器（`--format`）读入时，两列或两张表对同一项给出不同的值，也按 `ROW_INVALID` 拒绝，不替你挑一个（用 `--map 字段=列名` 指明用哪一列）；列名不区分大小写。费用只在 A 股股票、且同时给出 `fee` 和 `turnover` 的行上检查（基金、可转债、B 股的费用不检查），最小报价单位只在当日有记录的行上检查（没有记录时，A 股股票的涨跌停价按 0.01 取整，即 2006-07-01 之前，已知缺口 G-0005；基金和 B 股的行报 `RULE_MISSING`，不按 0.01 猜），输出里的 `fee_check`、`tick_check` 写明各检查了多少行、没检查多少行；检查器没有读的列列在 `columns_not_read` 里。全部选项和各类发现的含义见英文版的 [Check a fill log](README.md#check-a-fill-log)。

回测引擎自己导出的成交记录不用手工改格式，直接读：

```bash
marina-check trades.csv --format rqalpha --bars daily.csv --bars-format tushare \
             --listing stock_basic.csv --listing-format tushare --st st_status.csv --st-format generic
marina-rules adapt --list-formats      # 全部格式、各自读哪些列、依据是什么
```

`--format` 支持 RQAlpha、vn.py、backtrader、掘金，以及按常见列名识别的通用表格（`generic`，列名不同时用 `--map 字段=列名` 指明）。成交记录里没有的前收盘价、ST 状态、上市日期，从行情数据源的表里补：`--bars`（Tushare `daily`、baostock、RQData 的日线）、`--st`、`--listing`。日线必须是不复权的；前收盘价只取数据源明确标为「前收盘」的那一列，不会用别的列推算。示例的 `st_status.csv` 明确列出 `code,date,st`，其中 st 为 true 或 false；Tushare 的 stock_st 格式只提供列出的 ST 证券。ST 表里没有列出的证券仍然是未知状态，不会自动写成非 ST。没有 ST 信息时这些行会报「范围无法确定」，加 `--assume-not-st` 可以按非 ST 检查，但那是放宽模式，不给验证印章。聚宽、米筐平台、PTrade、QMT 的导出格式没能从一手资料查实，暂时没有专门的格式，用 `generic` 加 `--map`。

适配器显式选择编码和分隔符后与直接检查共用结构读取器（默认 UTF-8 逗号）；重复归一化表头除 rqalpha 声明的相同 datetime 对外都是文件错误，未闭合引号是文件错误，行宽错误保留在 row_error。
读不了的交易所原文保留在 market。未读取的列若近似规范列或所选格式的列名，文件级拒绝 COLUMN_NAME_AMBIGUOUS（退出 2，不写输出文件）。
仅属于其他格式的别名仍列在 columns_not_used；例如 generic 不读取 backtrader 的 amount。选格式就是选该格式声明的读法，请核对报告。
context 整数在 Python/MCP 只收 numbers.Integral（排除 bool），CLI 只收 ASCII -?[0-9]+；枚举只收大小写一致的登记值。
Python 的 None / JSON 的 null 在类型检查前视为该键未提供；缺少必需事实时仍返回 MISSING_CONTEXT。
合法整数保留原有范围语义，即使超出登记范围也不由参数层拒绝（例如 listing_day_index=0 返回 MISSING_CONTEXT）。
两种入口的整数均最多 4096 位有效十进制数字（不计符号与前导零）。CLI 没有 null 写法，board= 空文本仍是参数错误。
布尔值只收 bool，numpy.bool_ 请用 bool(x) 转换。

## 覆盖范围

| 市场 | 记录的规则 | 起始 |
|---|---|---|
| A 股（上交所、深交所、北交所） | 涨跌幅限制（含 ST、新股、退市整理期、B 股、ETF、可转债、REITs）、印花税、过户费、佣金上限与最低佣金、交易时段与集合竞价、最小报价单位、最短持有期（T+1 / T+0） | 2006-07-01 |
| 中金所股指期货（IF、IH、IC、IM） | 涨跌停板、手续费、保证金、交易时段 | 各品种上市日（IF 为 2010-04-16） |
| 中金所国债期货（TF、T、TS、TL） | 同上 | 各品种上市日（TF 为 2013-09-06） |
| 上期所、上期能源、郑商所、广期所商品期货 | 保证金、涨跌停板、手续费（含平今）、日内回转 | 2024-01-01；后上市品种按各自覆盖起点，SO 手续费及日内回转自 2026-11-12、普通涨跌停自 2026-11-13，保证金和交易时段为已知缺口 |
| 港股（股票、ETF） | 收市竞价与开市前时段价格限制、市调机制、印花税与交易费用、交易时段、价位表、T+2 交收、沽空价格规则 | 2010 |
| 美股（股票、ETF） | LULD 涨跌幅区间、全市场熔断、SEC 与 FINRA 费用、交易时段、最小报价单位、交收周期（T+3 → T+2 → T+1）、沽空价格测试 | 2010 |
| 大商所、加密货币 | 未覆盖 | — |

各市场的成熟度不同：A 股、中金所、上期所、上期能源的记录多数是 `verified`，郑商所、广期所、港股、美股多数是 `single-source`，属于初步覆盖。每个市场的记录数、已知缺口和「核对到哪一天」见英文版的 [Coverage](README.md#coverage)。空着的格子是有意空着：缺的规则会报 `KeyError`，不会返回一个猜测值。

## 每条记录可信到什么程度

每条记录都带验证级别，写在数据里：

| 级别 | 含义 |
|---|---|
| `verified` | 至少一个官方一手来源（交易所、部委、登记结算机构）写明了这个值和日期，或至少两个独立的权威来源一致。每个来源都附原文引文和所抓取文件的内容哈希 |
| `single-source` | 只有一个来源，或官方来源里的日期或数值需要推断 |
| `unverified` | 只有二手来源，或来源之间有分歧（分歧记在 `notes` 里） |

API 里传 `strict=True` 会拒绝 `unverified` 的记录。

## 引用和复现

把 `mr.citation()` 的输出写进你发布的每一份结果。这一行写明数据版本（`marina-rules@…`，即 `mr.VERSION`，也就是 `marina-rules` 包的版本）、数据摘要（`sha256:…`，对规则文件本身计算）和读取它的代码版本（`code: marina-rules-core@…`，即 `mr.__version__`）：带着它，任何人都能用字节完全相同的规则重跑；不带它，结果无法复现。命令行 `marina-rules version` 输出同一行。

该用哪个版本，看用途（详见英文版的 [Which version to use](README.md#which-version-to-use)）：

- **要发表的研究**：把引用行里的两个版本都固定下来（`pip install "marina-rules==<数据版本>" "marina-rules-core==<代码版本>"`），把 `mr.citation()` 写进结果。引用行里没有 `code:` 的，来自拆分之前代码和数据合一的版本，只固定 `marina-rules==<版本>` 即可。
- **每天都在跑的东西**（模拟盘或实盘 Agent、每晚的回测）：每周升级（`pip install -U marina-rules`），并打开 `require_tracked=True`，超过维护者核对日期的查询会被拒绝，而不是沿用最后一条已知规则。
- **代码**：`pip install -U marina-rules` 只在新数据需要时才升级代码。想早点用上新功能或修正，执行 `pip install -U marina-rules-core`；CHANGELOG 里 `## [marina-rules-core X.Y.Z]` 一节写明改了什么、哪些答案会变。只升级代码的前提是装着的数据新代码能读（导入时会检查，读不了就报错并给出两条路）。
- **每次升级数据之后**：用 `python -m marina_rules.diff <旧数据目录> <新数据目录>` 查看哪些规则变了、哪些回测需要重跑，做法见英文版的 [Upgrading](README.md#upgrading-diff_rules)。

### 统一市场语义（decision contract 2）

单一 MIC 只问该交易所；`XSHG+XSHE` 要求沪深共同答案；不写市场则要求
scope 登记且在查询日已开市的全部交易所共同答案。显式指定尚未开市的交易所，
返回 `OUT_OF_COVERAGE` / `EXCHANGE_NOT_OPEN`。有一家缺记录则返回
`OUT_OF_COVERAGE` / `MISSING_EXCHANGE`，并提供排序后的 `missing_markets`
和 `answered_markets`，不提供其他交易所的值。
各家值不一致则返回 `MARKET_REQUIRED`，调用方必须指定一家交易所。
同一家内部记录冲突才是 `CONFLICT`。不同记录给出相同值时，`record_id`
为 null，`record_ids` 列出全部来源。港美股不写市场也按自己的登记表查询。
限价逐交易所完整计算后比较最终上下限，费用比较逐项费率和计费基础。
完整状态列表及字段见 [SCHEMA](docs/SCHEMA.md)。

## Marina 不包含什么

只收「影响订单能否成交、以什么价格成交、成本多少」的规则。成分股名单、ST 名单、停牌名单、行情、复权因子都不收——那些是数据，有归属和授权问题；Marina 只存规则。它也不是权威解释，规则本身以交易所公告为准。

## 许可

数据（`data/`、`docs/`，在 `marina-rules` 包里）：[CC0 1.0](LICENSE-DATA)，不保留任何权利。代码（`src/`、`scripts/`、`tests/`，即 `marina-rules-core` 包和 `marina_rules` 模块）：[MIT](LICENSE)。

欢迎补充和纠错：每个合并请求一条记录，附一手来源链接。见 [CONTRIBUTING.md](CONTRIBUTING.md)。


适配器的传输格式须显式指定：`--encoding utf-8|gb18030`（默认 utf-8）、
`--delimiter comma|tab`（默认 comma），统一作用于成交表和三张联接表；不猜编码或分隔符。
只有表头明显没被切开（唯一一格里含制表符、逗号或分号，或者没有一格是该格式读的列名）时，缺列才提示检查分隔符；
否则报出缺的列并提示 `--map`。
GBK 文件用 `marina-rules adapt trades.csv --format rqalpha --encoding gb18030 -o fills.csv`，制表符文件再加
`--delimiter tab`；也可先运行 `iconv -f GB18030 -t UTF-8 trades.csv > utf8.csv`。
分号文件须先转换为逗号 CSV。`marina-check fills.csv --format generic` 同样支持；直接检查仍只收 UTF-8 逗号表。
Python 的 `adapt_files(path, opts, encoding="gb18030", delimiter="tab")` 和 `read_table` 同样可显式指定。
报告 `source_transport` 逐输入记录 `source_encoding`、`delimiter`，`source_sha256` 仍对原始字节计算。

`market` 和 `exchange` 是同一字段（包括 `--map`），并存就比较；按数量符号定方向时也核对已有 side。
`--map` 只选主列，不能抹掉未读规范列或矛盾的替代列。`--ignore COLUMN` 可重复，明确排除未被选作主列或
符号列的列（例如 date 旁的独立 time）；报告列在 `columns_ignored`，输出不含它，章也不覆盖它。
实际读用的列才进入 `columns_used`；比较过的替代列列入 `columns_compared`，不列未使用。
整格空白不能被清成缺失；非空值外侧的 Unicode 空白仍可转换。
RQAlpha 仅允许恰好两个同名 datetime，格值须逐字一致；trading_datetime 也必须与成交时间一致，否则拒绝行。
依据来自 RQAlpha 源码，没有实际生成导出文件。Tushare stock_basic 的 market 为无关列。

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

只有 vn.py 格式声明了 `Exchange.SSE`、`Exchange.SZSE`、`Exchange.BSE` 枚举写法，沿用大小写不敏感规则；
报告计入 `exchange_enum_prefix` 和 `exchange_alias`。其他带点交易所值（包括 `Exchange.XSHG`）原样保留并拒绝，
generic 不去枚举前缀。代码的 `600000.SH` 等前后缀写法仍须完整匹配。

适配器只去首尾 Unicode White_Space：U+0009–000D、0020、0085、00A0、1680、2000–200A、
2028–2029、202F、205F、3000，不含 U+001C–001F。整格仅有这些空白时保留原文，不变成缺失。
这个字符集之外的字符（包括 U+FEFF）一律不从单元格中去掉，原样带出由检查器拒绝；单元格与声明写法
（方向、是否、交易所、代码前后缀）比对时只做 ASCII 大小写折叠，数字只读 ASCII 写法：数字加可选的正负号、小数点和指数（`+100`、`.5`、`1e2` 可读；不读 `1_000`、全角数字）。
成交表与三张联接表使用同一规则，直接检查仍采用更严格的单元格文法。

上市日期表中，同一可读代码只要有一行日期不可读，就不为该代码补日期，与行顺序无关；成交自带的 `list_date`
仍与该代码可读的日期比较，不同则拒绝该行。`listing.rows_skipped` 计数，`listing.codes_unsettled` 列出代码和原因，
其他代码正常联接。bars 同样处理（`bars.codes_unsettled`）；未决代码的成交计入 `fills_without_a_bar`，bars 行每个值都为空或只有空白的成交也计入（只有空白的值仍按原样补进缺这个值的成交；成交已有这个值时与之比对，不同即拒绝该行；两种情况下含这种成交的日志都不盖章）；
`fills_with_a_bar` 与 `fills_without_a_bar` 之和等于成交数。被跳过的行不计入 `conversions`，`whitespace_trim` 也不计。成交里出现的证券在同一天有两行可读 bars 是文件错误，即使两行相同或只有其中一行值可读；
成交里出现的代码在上市日期表中有两个不同的可读日期也是文件错误。成交没有提到的证券，其行之间不做比较。GB18030 文件开头的 U+FEFF 与 UTF-8 BOM 一样移除。
