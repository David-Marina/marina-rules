# 查询参数、命令行和版本约定

Python、命令行和 MCP 三个入口怎样读取参数，退出码是什么，数据包和代码包怎样配套。英文的完整定义见
[docs/SCHEMA.md 的 Query argument boundary 一节](SCHEMA.md)；中文入门见 [README.zh-CN.md](../README.zh-CN.md)。

## 参数

- **查询日期与成交 date 共用完整语法**：`YYYY-MM-DD`，可加 `T` 或一个空格与合法 `HH:MM[:SS[.f{1,6}]]`，再可加且仅可加 `+08:00` / `+0800` / `+08`；两端 ASCII 空格和制表符会去除。Python `date`、`datetime` 及其子类可直接传入：无时区取日期；查询参数带时区时只接受偏移恰为 +08:00，取其本地日期，tzinfo 只收 datetime.timezone / zoneinfo.ZoneInfo。成交单元格仍换算到 UTC+8。拒绝垃圾尾巴、非法时间、外国文本时区（包括 `Z`）、紧凑日期及任意对象的字符串转换；不会截断尾巴。错误给出参数名、原因码和最多 64 字符的原值。
- **三个入口共用参数读取规则**：`side` 收 ASCII 大小写的 `buy` / `sell`，统一为小写；`short` 拒绝。价格和前收须有限且在 `(0, 10000000]`，成交额在 `[0, 1000000000000000]`；数值文本只收无符号普通十进制，成交额最多 16 位整数（价格 12 位）、8 位小数，不收指数、分隔符和前导零。检查选项 `band_tolerance_pct` 同样遵守该文本语法；`top_codes` 文本必须为 0…99999 的整数，`1e1`、`20.0` 均拒绝。`-0`、`+0`、`020`、`0e0`、`1e-1` 等文本在三个入口均拒绝；Python / JSON 的数值对象按值读取，浮点 `-0.0` 与 `0` 相同，整数值浮点 `20.0` 可作 `top_codes`。Python 布尔参数只收 `bool`，数值不收布尔。市场只校验字母与 `+` 的语法，不允许空段或重复，大小写规范化；省略市场和联合市场按决策协议 v2 的共同答案语义处理。
- **Python 类型**：字符串子类通过 `str.__str__` 读取；注册为 `numbers.Integral` / `numbers.Real` 的数值通过 `operator.index` / `float` 读取，转换失败则拒绝。`numpy.bool_` 不是 Python bool；`numpy.datetime64` 等仅可转成日期文本的对象仍拒绝。`round_half_up` 保留原运算：x 可为负数，绝对值不超过 1e15，decimals 为 -12…12 的整数（不收 bool 或 2.0）。
- **注册表名称**：scopes / capabilities 共用读取器，忽略 ASCII 大小写，只接受数据集实际存在的注册表；未知名称报错。必填 market 不收 null 或空串；Python coverage 允许 None，并检查该 scope 在区间内已开市的所有市场，MCP coverage 必须提供市场。
- **市场用 ISO 10383 代码**：上交所 `XSHG`、深交所 `XSHE`、北交所 `BJSE`、港交所 `XHKG`、纽交所 `XNYS`、纳斯达克 `XNAS`、中金所 `CCFX`、上期所 `XSGE`、上期能源 `XINE`、郑商所 `XZCE`、广期所 `GFEX`。写 `SZSE`、`SSE` 会被拒绝，报错里会列出正确的代码。

## 上下文（context）

查询 context 的命令行布尔值只接受小写文本 `true` / `false`；Python / MCP 只接受真正的 `bool`。
`1`、`TRUE`、`yes`、传给 Python 的字符串和整数均为参数错误。
context 整数在 Python/MCP 只收 numbers.Integral（排除 bool），CLI 只收 ASCII -?[0-9]+；枚举只收大小写一致的登记值。
Python 的 None / JSON 的 null 在类型检查前视为该键未提供；缺少必需事实时仍返回 MISSING_CONTEXT。
合法整数保留原有范围语义，即使超出登记范围也不由参数层拒绝（例如 listing_day_index=0 返回 MISSING_CONTEXT）。
两种入口的整数均最多 4096 位有效十进制数字（不计符号与前导零）。CLI 没有 null 写法，board= 空文本仍是参数错误。
布尔值只收 bool，numpy.bool_ 请用 bool(x) 转换。
未知 context 键会被 Python、CLI 和 MCP 拒绝，错误中列出最接近的已知键。

**一只股票属于哪个范围（scope）由你提供**。主板、创业板、科创板、北交所、ST、新股上市前五日、退市整理期、主板恢复上市首日（`resumed_listing_day1_main`）、重新上市首日（`relisted_day1_main`）及未完成股改 S 股普通交易日（`s_unreformed_main`）各是不同的 scope。Marina 只存规则，不存某只股票哪天是 ST、哪天上市；它不会替你推断。新 scope 的 `listing_event`、`event_day_index`、`share_reform_completed` 必须由调用者提供；事件日序号从该事件起算。代码不能判断 S 股或重新上市日；只写 `main_board` 会按普通涨跌幅检查，除非行内带有上述事实字段，否则不会提示特殊身份。

## 命令行

- 带值选项可用 `--as-of DATE` 或 `--as-of=DATE`。`--strict`、`--require-tracked` 等开关不带值；`--require-tracked=true` 报错。上下文布尔文本为 `true` / `false`。未知选项、多余参数、重复的不可重复选项、缺值或坏 `--context key=value`：stderr 报错，退出 2，stdout 无答案。query / fees 的结构化决定均退出 0（必须读 `status`）；rules / scopes / capabilities / schema / skill / version / adapt / diff 成功为 0；check 为 0 无发现、1 有发现、2 输入错误；MCP 正常关闭为 0，坏参数或缺 SDK 为 2。
- `--map` 可重复合并不同字段；同字段重复（含单个值内部）、`--side-values` 重复 buy/sell 均退出 2；`--ignore COLUMN` 也可重复；其他选项不重复。空或仅空白的 market 一律拒绝；只有允许省略的参数才接受 None/null/省略。Python、CLI、MCP 的 context 键都必须是无空白字符串。`--context` 只给一次，逗号分隔；键不能有空白，日序号只收 ASCII `-?[0-9]+`，最多 4096 位有效十进制数字（不计符号和前导零），合法整数的范围由 scope 语义决定，未知键会拒绝并提示最接近的已知键。
- `coverage()` 的每个缺口都有 `market` 和 `reason_code`（`MISSING_EXCHANGE` 或 `EXCHANGE_NOT_OPEN`）。

## 版本

本版 core 需要 schema 1.3 或更高的数据集（datasets with schema 1.3 or later；当前支持 1.3）。旧 schema 在导入时抛出 `IncompatibleData`，提示 `pip install -U marina-rules`。**只固定旧版数据包不够**：2026.11.23 和 2026.12.07 两版数据接受 2 以下的任何 `marina-rules-core`，所以 `pip install "marina-rules==2026.12.07"` 会配上最新的 1.x 代码；新代码不读这两版数据，导入时就拒绝（`pip check` 不报错）。请把引用行里的两个版本都固定；没有引用行时，用 `marina-rules-core==1.1.0`。导入报错里两条路都写着。

- **版本互锁**：数据包的 `data/MIN_CODE_VERSION` 用无前导零的 ASCII `X.Y.Z` 整数及恰好一个 LF 换行声明最低核心版本，依赖与 MCP extra 下限必须与其相等。两个包的导入入口都检查；不兼容时抛出 `IncompatibleData` 并提示升级核心，导入始终抛出该异常（`ImportError`），不延迟处理。控制台入口和 `python -m …` 以退出码 1 结束，显示 Python 的正常 traceback，最后一行为 IncompatibleData 和升级提示；通过 runpy 导入也照常抛出异常。文件不计入规则摘要；旧数据没有该文件表示未声明最低版本。已发布旧核心的直接导入无法被追溯保护，请通过 `import marina_rules` 使用数据包自带的护栏。

直接从源码仓库运行（git clone）时没有预编译数据，每个进程首次加载都会解析 YAML（通常几秒，慢机器更久）；`pip install marina-rules` 自带预编译文件。运行 `python scripts/vendor_data.py --data` 会生成 `packages/marina-rules/marina_rules/data/compiled.json`，将该文件复制到源码的 `data/compiled.json`，即可使用同样的快速加载路径；之后改动了 YAML，Marina 会给出警告并改读 YAML。

比较两版数据（`python -m marina_rules.diff <旧版本> <新版本>`）出现 `schema_migration.registry_answers_compared: false` 时，新引入的注册表没有参与比较；
依赖它们的答案可能改变，应查看新版 CHANGELOG。无变化的文本比较输出 `no changes`。
