# User guide

[中文手册](usage.md) · [Project README](../README.en.md)

This guide covers running the demo, configuring log sources and interpreting the output. See the project README for the implementation design.

## Quick start

Requirements: Python 3.11 or later. The core demo uses only Python's standard library; no database server, network service or third-party Python package is required.

```bash
git clone https://github.com/SpringfiledBucks/log-analysis-toolkit.git
cd log-analysis-toolkit
python demo.py
```

The command runs the test suite, generates four synthetic log files in `output/demo-input/`, and writes the report to `output/report/`. A successful run prints `PASS` and saves a verification receipt at `output/receipt.json`. It replaces the demo's generated files on subsequent runs.

Open `output/report/report.html` in a browser with local JavaScript enabled. The current report interface and screenshots are in Chinese; the CSV and JSON exports can be inspected independently.

## Demonstration: checkout service incident

The included dataset is synthetic and contains 7,200 access requests. The checked run produced the following results.

| Metric | Result |
| --- | ---: |
| HTTP requests | 7,200 |
| HTTP 5xx responses | 142 (1.97%) |
| HTTP 504 responses | 134 |
| 5xx responses on `/api/checkout` | 138 |
| Peak error rate in a single minute | 30% at 10:27 (UTC+8) |
| Alert minutes | 6 |
| Automated tests | 22 passed |

![Incident overview showing error and latency trends, affected paths and alert criteria](../portfolio/overview.png)

The report narrows the investigation to the affected time window (10:25 through 10:30, inclusive) and the checkout endpoint. In the per-request view, example request `r003275` returned HTTP 504 after 4,800 ms. It has a linked application ERROR and a MySQL slow query lasting 4,500 ms. All three records have source file and line references.

![Request-level evidence, source references and association details](../portfolio/evidence.png)

The two durations may overlap. The report provides evidence for further investigation, not a definitive root-cause diagnosis based on timing alone.

For a second example, search for trace `t000103` in the request table to inspect a trace-only match. Search for `orphan01` in the data-quality view to confirm that an unmatched event was not assigned to a nearby request.

## Analyze your own files

First run the demo, then replay the generated logs without regenerating the input:

```bash
python -m logtool examples/demo.json -o output/replay
```

For other logs, copy [the example configuration](../examples/demo.json), set each source's file path and format, and update custom field mappings and time zones as needed. Paths are resolved relative to the configuration file. At least one Nginx access-log source is required.

| Source | Supported input |
| --- | --- |
| Nginx | Common/Combined access logs, optionally with request duration and ID fields |
| Application JSON | One JSON object per line; configurable field names and nested paths |
| Application text | Timestamped key-value records |
| MySQL | Slow-query blocks with ISO timestamps, query duration and optional request/trace IDs in comments |

Records are linked directly to access requests using a unique identifier match. Missing, ambiguous or conflicting identifiers are listed for review rather than matched by timestamp proximity. The tool also reports malformed and duplicate records. ### Field mappings and time zones

The `fields` object maps normalized field names to source field names, including nested JSON paths. The demo uses `context.rid` and `context.tid` for request and trace IDs.

```json
{
  "kind": "json",
  "file": "../output/demo-input/app.jsonl",
  "fields": {
    "time": "ts",
    "request_id": "context.rid",
    "trace_id": "context.tid",
    "duration_ms": "duration_ms"
  }
}
```

Supported field names are `time`, `status`, `path`, `level`, `request_id`, `trace_id`, `duration_s`, and `duration_ms`. Specify at most one duration unit. Nginx Common/Combined records use fixed positional fields and accept trailing key-value pairs; application text records use timestamped key-value pairs. MySQL slow-query blocks begin with `# Time:`, contain `# Query_time:` in seconds, and can include request and trace IDs in a block comment such as `/* request_id=r1 trace_id=t1 */`. Multiline application stack traces are not combined, and the tool does not parse arbitrary SQL or infer a query's request when IDs are absent.

Timestamps with an explicit offset preserve their absolute instant. Otherwise the source's `input_timezone` takes precedence over the global default (UTC). Set `timezone` for display. Fixed offsets and available IANA zone names are supported; ambiguous or nonexistent local times without explicit offsets are rejected.

### Correlation, quality and alerts

IDs are case-sensitive; empty strings, a dash, null and none are treated as absent. A unique candidate must not contradict another known identifier; if both identifiers have candidates, their intersection must be unique. Missing or conflicting records are reported without matching by time, address or path. Exact duplicates with an identifier are removed only within the same file; distinct requests with identical content but no identifier are retained. Remove overlapping access-log files before analysis.

The error rate is the 5xx count divided by the number of valid access entries. HTTP 504 is counted separately. Latency percentiles use valid non-negative samples and the nearest-rank definition; missing latency is not replaced with zero. Each absolute-time minute is a half-open interval. The default alert configuration is:

```json
{"min_requests": 20, "error_pct": 5, "p95_ms": 1000}
```

Error-rate and P95 checks independently require the respective minimum sample count. Alerts are for offline incident review.

For an optional local CLI installation, use a virtual environment with pip and setuptools >= 68 installed in advance (older build environments may also need wheel):

```bash
python -m pip install --no-index --no-build-isolation --no-deps .
log-analysis examples/demo.json -o output/replay
```

Always use a separate output directory. Exit code `0` means the run completed; `1` indicates one or more unavailable or unusable input sources (available results are still retained); `2` indicates a configuration, argument or output error.

## Outputs

- `report.html` and `report.json`: interactive incident report and structured data.
- `summary.csv`, `windows.csv`, `impact.csv`: overall metrics, minute-level alerts and affected endpoints.
- `requests.csv`, `evidence.csv`: one row per valid access request and associated source evidence, with source-line references.
- `sources.csv`, `review.csv`: input quality, unmatched records and exclusions.

The report can be opened locally without an internet connection. It omits raw log lines, SQL bodies, URL query strings and absolute source file paths, but may still contain paths, filenames and identifiers. Inspect exports before sharing; the public demonstration uses only synthetic data.

## Verification and limits

Run the automated tests separately:

```bash
python -m unittest discover -v
```

The [recorded acceptance results](acceptance.json) contain the input ground truth, test count, output row counts and screenshot checks. The [synthetic dataset notes](../portfolio/SYNTHETIC.md) explain the sample. Screenshots in this repository were captured from the generated report. To regenerate them, install Node.js, Playwright and its Chromium browser, then run `python demo.py --screenshots`. The recorded run used Playwright 1.62.1. Chinese fonts are required to reproduce the report's typography.

The implementation builds indexes in memory and embeds request details in one HTML file. Validation currently covers the included 7,200-request dataset, not large production logs or live monitoring. The tool does not determine root cause automatically.
