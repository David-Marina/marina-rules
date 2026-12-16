# Marina：交易制度历史数据（交易规则数据集）

**把 A 股、期货（中金所；上期所、上期能源、郑商所、广期所的商品期货自 2024 年起，大商所未覆盖）、港股、美股的交易制度做成按时间点可查的数据：涨跌停幅度、印花税和过户费、交易时段、最小报价单位、T+N 交收——每条规则从哪天起生效、依据哪份官方文件，都有记录。给回测引擎和 AI Agent 用。**

它的用处是让回测**可以被别人复核**：按成交日取当天的规则，而不是把今天的写死；`marina-check` 逐笔核对成交是否遵守当天的规则，没有放宽任何检查、且没有发现问题时给出一个印章，任何人拿着同一份成交记录、相同选项、同一版代码和数据都能重算出来；`citation()` 写明结果用的是哪一版规则。印章只说明成交遵守了这些规则，不说明回测没有未来函数、幸存者偏差或过拟合。事实、范围和单一市场均由行内提供时用 `rules-verified@…`；依赖推断时用 `rules-checked-as-inferred@…`；有仅凭声明的事实时用 `rules-checked-as-declared@…`。只写 `main_board` 而没有 ST、上市日信息的成交记录，现在得到的是 `rules-checked-as-declared@…`。三种印章都不代表 Marina 确认了上市日或 ST 状态：Marina 只有规则，没有个股资料；`rules-verified@…` 只说明成交记录自己给出的信息和所写类别一致。

A 股回测里最常见的一类错误不是策略写错，而是交易规则用错：把创业板涨跌幅写死成 20%（2020-08-24 之前是 10%），忘了 ST 股另有涨跌幅（主板 ST 在 2026-07-06 之前是 5%），用今天的印花税率算十年前的成交，或者用 `round()` 算涨跌停价（沪深交易所四舍五入；北交所规则没写取整方式，按价格不得超出涨跌幅推得向前收盘价方向取整；`round()` 两样都不是）。Marina 把这些规则连同生效日期和出处放进一张公开的表里，查询时按交易日返回当天实际有效的规则；查不到就报错，不猜。

费用：可转债、上市基金和 REITs 的印花税和过户费记为 `0`，表示该品种不征收，不表示交易总费用为零；没有记录或已知缺口也不表示免费。经手费和证管费通常已含在佣金里，只有佣金报价明确为「规费另收」时才另加，不进入 `statutory_fee_floor`。佣金是券商合同的事，Marina 不给交易总成本。哪些日期容易算错（上交所可转债 2022-08-01 起经手费是此前的 40 倍、2012 年证管费追溯调整、深交所 2015-08-01 前的过户费），见 [A 股费用细节](docs/FEES.zh-CN.md)。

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

## 安装和查询

```bash
pip install marina-rules       # 规则数据，读数据的代码（marina-rules-core）作为依赖一起装上；运行时不联网
pip install -U marina-rules    # 以后每周升级这一个：规则更新；只有新数据需要时才会连带升级代码
pip install "marina-rules==2026.12.07" "marina-rules-core==1.1.0"   # 用旧版数据：代码也要一起固定（见下）
```

Marina 分成两个包，做法和时区数据库一样。**`marina-rules`** 是你安装和升级的那个：装的是规则数据，按日期编版本（`YYYY.MM.DD`），数据有变化就发，通常每周一次。**`marina-rules-core`** 是读数据的代码（查询接口、成交检查器、适配器、命令行），按语义化版本编号，只在新功能或修正做好时才发。`marina-rules` 依赖它，所以 `pip install marina-rules` 两个都装；想不等下一次数据发布就用上新代码，执行 `pip install -U marina-rules-core`。导入时一律写 `import marina_rules`。代码在导入时会检查装着的数据能不能读，读不了就直接报错并说明该装或该升级哪个包。拆分之前的版本是代码和数据合在一个包里，从那些版本 `pip install -U marina-rules` 照常升级即可。**只固定旧版数据包不够**：请把引用行里的两个版本（数据和代码）都固定，原因见[版本约定](docs/ARGUMENTS.zh-CN.md)。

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

几条约定（完整规则见[查询参数、命令行和版本约定](docs/ARGUMENTS.zh-CN.md)）：

- **日期**写 `YYYY-MM-DD`（可带时间和 `+08:00`）；紧凑日期（如 `20230828`）、`Z` 等外国时区和任意对象一律拒绝，不会截断或猜测。
- **市场用 ISO 10383 代码**：上交所 `XSHG`、深交所 `XSHE`、北交所 `BJSE`、港交所 `XHKG`、纽交所 `XNYS`、纳斯达克 `XNAS`、中金所 `CCFX`、上期所 `XSGE`、上期能源 `XINE`、郑商所 `XZCE`、广期所 `GFEX`。写 `SZSE`、`SSE` 会被拒绝，报错里会列出正确的代码。
- **Python、命令行和 MCP 用同一套参数规则**：`side` 只收 `buy` / `sell`；上下文布尔值在命令行写 `true` / `false`，在 Python / MCP 里必须是真正的 `bool`；未知选项和未知 context 键会被拒绝。query / fees 对每个结构化结果都退出 0，要读 `status`；check 为 0 无发现、1 有发现、2 输入错误。
- **一只股票属于哪个范围（scope）由你提供**。主板、创业板、科创板、北交所、ST、新股上市前五日、退市整理期、主板恢复上市首日、重新上市首日和未完成股改的 S 股各是不同的 scope。Marina 只存规则，不存某只股票哪天是 ST、哪天上市；它不会替你推断。代码看不出 S 股或重新上市日。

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

```bash
python -m marina_rules.check fills.csv
marina-check trades.csv --format rqalpha --bars daily.csv --bars-format tushare \
             --listing stock_basic.csv --listing-format tushare --st st_status.csv --st-format generic
```

逐笔核对 A 股成交：买入价不高于涨停价、卖出价不低于跌停价、价格落在当日的最小报价单位上、费用不低于法定下限。`--format` 读 RQAlpha、vn.py、backtrader、掘金和通用表格的导出，前收盘价、ST 状态、上市日期从数据源的表里补，不推算、不猜；`prev_close` 必须和成交价同一口径（都不复权）。

直接输入、非空、没有发现、没有读不懂的单元格且未放宽的日志才发章：事实、范围和单一市场都由行内写明时为 `rules-verified@…`，依赖推断时为 `rules-checked-as-inferred@…`，有仅凭 scope 名称声明的事实时为 `rules-checked-as-declared@…`。三种章都只描述**写下来的这些行**，不确认真实证券的上市日、ST 状态或板块，也不说明回测没有未来函数、幸存者偏差或过拟合。放宽选项（`--no-tick`、容差、`--assume-seasoned`、`--assume-not-st`、与当日最小报价单位不一致的 `decimals`）、适配器读入和零笔成交都不发章；放宽模式下退出码 0 不算验证。费用和最小报价单位只在具备条件的行上检查（看 `fee_check`、`tick_check`）；港股、美股的行只报告、不检查。不要自己把没有 ST 记录的行写成非 ST。

全部规则见[成交检查器](docs/CHECKER.zh-CN.md)，导出文件怎么读见[适配器读取规则](docs/ADAPTERS.zh-CN.md)；英文版的 [Check a fill log](README.md#check-a-fill-log) 指向完整的英文参考。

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

各市场的成熟度不同：A 股、中金所、上期所、上期能源的记录多数是 `verified`，郑商所、广期所、港股、美股多数是 `single-source`，属于初步覆盖。每个市场的记录数见英文版的 [Coverage](README.md#coverage)，各市场记录了什么、已知缺口和「核对到哪一天」见 [docs/COVERAGE.md](docs/COVERAGE.md)（英文）。空着的格子是有意空着：缺的规则会报 `KeyError`，不会返回一个猜测值。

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
