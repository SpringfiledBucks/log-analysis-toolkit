# Log Analysis Toolkit

[简体中文](README.md)

An offline, request-oriented log analyzer written in Python. It correlates Nginx access logs with application events and MySQL slow-query records, then generates an incident timeline, endpoint-level metrics and traceable request evidence.

## Quick start

Python 3.11+. The core implementation uses only the standard library.

```bash
git clone https://github.com/SpringfiledBucks/log-analysis-toolkit.git
cd log-analysis-toolkit
python demo.py
```

The demo generates synthetic logs and runs the tests. Open `output/report/report.html` to inspect the report (currently in Chinese). The run also writes a verification receipt at `output/receipt.json`.

To work with other logs, adapt the [JSON configuration](examples/demo.json). Replay the generated demo data without regenerating it:

```bash
python -m logtool examples/demo.json -o output/replay
```

## Architecture

```text
JSON config ──► parsers ──► analysis ──► export
                   │           │            ├── HTML
           normalized events   │            ├── JSON
                     request/trace indexes  └── CSV
```

- [`parsers.py`](logtool/parsers.py) parses Nginx Common/Combined, JSON Lines, application text and MySQL slow-query records. It normalizes timestamps, field names and duration units while retaining source file and line references.
- [`analysis.py`](logtool/analysis.py) indexes access requests by `request_id` and `trace_id`. A match must be unique and consistent across known identifiers. Duplicate, missing and unmatched records go into a separate quality report; downstream event counts do not change access-request metrics.
- [`config.py`](logtool/config.py) validates sources, field mappings, time zones and thresholds. Source-specific fields can be mapped without changing the parsers.
- [`export.py`](logtool/export.py) produces JSON, CSV and a standalone HTML report from one analysis result. Data, styling and JavaScript are embedded; no backend is needed to inspect the report.

Correlation does not fall back to timestamp proximity. HTTP error rates use valid access entries as the denominator; latency percentiles use nearest rank over valid duration samples. Minute buckets are based on absolute time, so a repeated local minute at a daylight-saving transition remains distinct.

## Example

The synthetic checkout incident includes 7,200 requests and 142 HTTP 5xx responses (1.97%). Of those errors, 138 affect the checkout endpoint; the highest one-minute error rate is 30%.

![Incident overview showing request failures, affected endpoints and alert intervals](portfolio/overview.png)

See the [request-level evidence view](portfolio/evidence.png) for related access, application and slow-query records, with matching identifiers and source-line references.

## Tests and documentation

```bash
python -m unittest discover -v
```

The [acceptance record](docs/acceptance.json) reports 22 passing automated tests. The current implementation builds indexes in memory and embeds request details in the HTML report. It has been validated against the included synthetic dataset; large production log workloads have not been benchmarked.

- [User guide](docs/usage.en.md): supported formats, field mappings, time zones, thresholds, exports and error handling.
- [Synthetic dataset notes (Chinese)](portfolio/SYNTHETIC.md)
