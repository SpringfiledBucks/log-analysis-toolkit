# 离线多源日志分析工具

[English documentation](README.en.md)

用于服务故障复盘的离线 Python 工具。将 Nginx 访问日志、应用日志和 MySQL 慢查询按明确的请求或链路标识关联，生成可检索的 HTML 报告、CSV 证据明细和结构化 JSON，无需部署服务或连接数据库。

一份报告回答三个问题：故障从什么时候开始、影响了哪些业务接口、具体失败请求有哪些可以回查的证据。

## 演示结果

以下数据来自合成订单服务故障样例，不含客户或生产数据。

| 指标 | 结果 |
| --- | ---: |
| 请求总数 | 7,200 |
| HTTP 5xx | 142（1.97%） |
| HTTP 504 | 134 |
| 结算接口 `/api/checkout` 的 5xx | 138 |
| 单分钟最高错误率 | 30%（10:27，UTC+8） |
| 告警分钟数 | 6 |
| 自动化测试 | 22 项通过 |

报告将总体影响、逐请求证据及数据缺口分别展示，便于复核，不凭时间接近直接推断根因。

![合成订单服务故障总览，展示分钟趋势、影响路径及告警依据](portfolio/overview.png)

## 一键运行

安装 Python 3.11 或更高版本，在项目根目录运行以下命令。源码运行只依赖标准库，默认使用固定时区偏移，无需安装第三方包。

```bash
python demo.py
```

命令会运行测试，重新生成 `output/demo-input/` 下的四份样本并更新 `output/report/` 内的同名报告文件。成功时终端打印 `PASS`，本次回执在 `output/receipt.json`。直接双击 `output/report/report.html`，启用本地 JavaScript 即可检索。也可以只看 CSV。

1. 在「故障总览」展开逐分钟明细，检查 10:25 至 10:31 的 6 个告警分钟，结束时刻不计入。
2. 点「查看逐请求证据」。首条 `r003275` 的入口耗时为 4,800 ms，应用记录为 ERROR，关联慢查询耗时为 4,500 ms。三个时间不能直接相加。
3. 切换到「全部请求」并搜索 `t000103`，查看只有 trace_id 的应用记录如何关联。在「数据质量」搜索 `orphan01`，确认孤立记录没有被分配给相邻请求。

![逐请求证据，包含 HTTP 504、原始文件起始行、关联依据和推断边界](portfolio/evidence.png)

## 安装与单独分析

直接在项目目录执行模块命令即可。演示配置引用上一步生成的四份合成日志，路径相对配置文件解析。单独分析不会重新造数。

```bash
python -m logtool examples/demo.json -o output/replay
```

需要安装为命令行工具时，在已有 pip 和 setuptools ≥ 68 的虚拟环境中执行以下命令。较旧的构建环境还需预装 wheel。安装后可在其他目录使用 `log-analysis` 和配置文件路径。

```bash
python -m pip install --no-index --no-build-isolation --no-deps .
log-analysis examples/demo.json -o output/replay
```

输出目录请独立指定。重跑会替换同名产物，若与已配置的输入文件或配置文件路径冲突则拒绝写入。退出码 0 表示运行完成，部分坏记录仍需看质量页。退出码 1 表示存在缺文件、为空、读取失败或无有效记录的来源，仍会保留可用结果。退出码 2 提示参数、配置或输出错误。

## 格式与映射

复制 [examples/demo.json](examples/demo.json) 后修改配置。输入按 UTF-8 读取，支持 BOM。每个 `sources` 项指定 `kind`、`file`，可选 `fields` 和 `input_timezone`。至少需要一个 Nginx 入口。下面是演示中的嵌套 JSON 字段映射。

```json
{
  "kind": "json",
  "file": "../output/demo-input/app.jsonl",
  "fields": {
    "time": "ts",
    "request_id": "context.rid",
    "trace_id": "context.tid",
    "duration_ms": "duration_ms",
    "level": "level"
  }
}
```

| 来源 | 支持的结构与缺失处理 |
| --- | --- |
| `nginx` | Common / Combined，含英文月份和数值偏移。读取请求路径与状态，尾部可追加 `request_time=0.125 request_id=r1 trace_id=t1`。标准格式没有耗时或 ID 时仍保留有效请求，缺项列入待核。 |
| `json` | 每行一个对象，支持字面字段名或嵌套点路径。默认时间字段依次为 `time`、`timestamp`、`ts`。 |
| `text` | 如 `2026-12-30T10:00:00+08:00 ERROR request_id=r1 duration_ms=125`。也支持日期和时间之间用空格、纯 `key=value` 行。多行堆栈未合并。 |
| `mysql` | 以 `# Time:` 的 ISO 日期时间开块，以 `# Query_time:` 取秒数，支持多行 SQL。关联标识放在单行块注释中，如 `/* request_id=r1 trace_id=t1 */`。不解析任意 SQL 语法，不推断无注释的查询归属。 |

- `fields` 左侧是标准字段，右侧是源字段名。支持 `time / status / path / level / request_id / trace_id / duration_s / duration_ms`。按秒和毫秒的耗时映射只能选一个。Nginx 的位置字段按固定格式解析，自定义键值尾部可用 `{"request_id":"rid","duration_s":"rt"}`。MySQL 支持给注释中的标识取别名。
- 已带偏移的时间按原值换算。无偏移时先用来源的 `input_timezone`，再用全局同名设置，默认 UTC。报告时区由 `timezone` 指定，默认 UTC。支持 `UTC`、`+08:00` 等固定偏移及本机可用的 IANA 时区。缺少时区数据库时可预装 tzdata。夏令时重复或跳过的本地时刻若无显式偏移则判为无效。
- 应用与慢查询均直接匹配入口。同名 ID 区分大小写，剔除空值、短横线、null 和 none。一个键唯一且另一个键没有冲突才可关联。两键都有候选时要求交集唯一。多个候选、矛盾值、缺键或无对应入口均列出原因。不以时间、地址、路径或间接关系补配。
- 只在同一文件内排除有标识且完整内容相同的重复有效记录，保留首条及重复位置。内容相同的无标识行可能是不同请求，全部保留。多个文件覆盖同一批入口时须先排除重叠。缺少应用记录只在配置了应用来源时标记。没有慢查询并不代表该请求缺日志。

## 统计与交付文件

有效入口要求格式、时间及 100–599 状态有效。5xx 数除以有效入口数得到错误率，超时数单列 HTTP 504。耗时仅使用有效的非负样本，按升序第 `ceil(p × n)` 个值计算分位数。无样本时保留空值。每分钟按实际时间分桶，左闭右开，不为无记录的分钟补零。

默认 `thresholds` 为 `{"min_requests":20,"error_pct":5,"p95_ms":1000}`。错误率与 P95 分别检查入口数和有效耗时样本数。对应样本数达到下限且指标大于等于阈值即标记该分钟。告警仅用于离线复盘。

| 产物 | 内容 |
| --- | --- |
| `report.html`、`report.json` | 单文件交互报告与同一份结构化数据，JSON 的 `schema_version` 为 1 |
| `summary.csv`、`windows.csv`、`impact.csv` | 汇总、分钟区间与触发项、去除查询参数后的路径统计 |
| `requests.csv`、`evidence.csv` | 每个有效入口一行，以及入口和已关联事件逐行明细。用 `entry_source + entry_line` 回查入口 |
| `sources.csv`、`review.csv` | 来源编号、文件名和处理计数，以及待核和排除项的文件编号、起始行和原因 |

CSV 使用 UTF-8 BOM，可能被表格软件当成公式的文本加单引号，原字段值以 JSON 为准。报告省略原始行、SQL 正文、查询参数和源文件绝对路径，仍含路径、文件名及标识符。请只用合成样本展示。工具在内存中建立索引并嵌入全部请求，验收规模为 7,200 条入口，未验证超大日志或现场系统。

## 复核与作品材料

- [完整测试回执](docs/acceptance.json) 记录运行环境、样本真值、导出行数、原始行号与截图尺寸。只运行测试可执行 `python -m unittest discover -v`。
- [作品简介与两张高清原图](portfolio/README.md) 和 [合成数据说明](portfolio/SYNTHETIC.md) 可独立分发。
- 截图已随项目提供。需要重新生成时，在具备 Node.js、Playwright 和对应 Chromium 的环境中运行 `python demo.py --screenshots`。本次使用 Playwright 1.62.1。可选依赖的准备命令为 `npm install --no-save --package-lock=false playwright@1.62.1` 和 `npx playwright install chromium`，首次准备需有对应安装资源。截图脚本以断网模式直接打开本地文件，完成页面检查后更新两张 PNG。中文显示需要系统中文字体。
