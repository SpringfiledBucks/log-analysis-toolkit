# 多源日志分析工具

[English](README.en.md)

基于 Python 的离线日志分析工具，从 Nginx 访问日志、应用日志与 MySQL 慢查询中提取结构化事件，以访问请求为基准关联下游记录，生成故障时间线、影响接口统计及可回查的请求级证据。

## 快速开始

Python 3.11+，核心代码仅依赖标准库。

```bash
git clone https://github.com/SpringfiledBucks/log-analysis-toolkit.git
cd log-analysis-toolkit
python demo.py
```

演示会生成合成日志并运行测试。打开 `output/report/report.html` 查看报告，`output/receipt.json` 保存本次验收结果。可单独重放已生成的演示日志，无需重新造数：

```bash
python -m logtool examples/demo.json -o output/replay
```

实际日志通过 [JSON 配置](examples/demo.json) 指定来源与字段映射。

## 处理流程

```text
JSON config ──► parsers ──► analysis ──► export
                   │           │            ├── HTML
           normalized events   │            ├── JSON
                     request/trace indexes  └── CSV
```

- [`parsers.py`](logtool/parsers.py)：逐条解析 Nginx Common/Combined、JSON Lines、应用文本和 MySQL 慢查询，统一时间、字段与耗时单位，保留来源文件及起始行号。
- [`analysis.py`](logtool/analysis.py)：按 `request_id` 和 `trace_id` 建立索引，仅接受唯一且无冲突的匹配；重复、缺失和无法关联的记录独立进入质量清单。入口指标不受下游事件数量影响。
- [`config.py`](logtool/config.py)：校验源文件、字段映射、时区和告警阈值；不同来源的自定义字段通过配置适配。
- [`export.py`](logtool/export.py)：从同一分析结果生成 JSON、CSV 和内嵌样式、脚本与数据的单文件 HTML，报告无需后端服务即可检索。

不按时间邻近关系猜测请求归属。5xx 以有效入口为分母，P50/P95/P99 使用有效耗时样本的最近秩法；按绝对时间分桶，避免夏令时重复时刻混淆。

## 演示

合成订单系统的一小时内共 7,200 次请求、142 次 5xx（1.97%），其中 138 次集中于结算接口，单分钟错误率最高为 30%。

![故障趋势、影响接口与告警区间](portfolio/overview.png)

报告可以进一步查看 [单条请求的访问、应用和慢查询证据](portfolio/evidence.png)，包括关联依据和日志行号。

## 测试与文档

```bash
python -m unittest discover -v
```

[验收记录](docs/acceptance.json)中的 22 项自动化测试全部通过。当前分析在内存中建立索引并将请求明细嵌入报告，已针对上述合成数据规模验证；尚未进行超大日志或生产环境性能验收。

- [使用手册](docs/usage.md)：日志格式、字段映射、时区、阈值、输出文件及错误处理。
- [合成数据说明](portfolio/SYNTHETIC.md)
