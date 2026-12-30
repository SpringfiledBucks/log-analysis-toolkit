"""Generate, analyze and independently verify the local synthetic demonstration."""
import argparse
import csv
import json
import os
import platform
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from logtool.cli import run
from logtool.config import load_config
from logtool.synthetic import generate

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
INPUT = OUT / "demo-input"
REPORT = OUT / "report"
CONFIG = ROOT / "examples/demo.json"


def check(actual, expected, label):
    if actual != expected:
        raise AssertionError(f"{label}: {actual!r} != {expected!r}")


def verify(report, truth):
    s = report["summary"]
    for key, value in truth.items():
        check(s[key], value, key)
    for key, value in {"requests": 7200, "errors": 142, "timeouts": 134, "alert_minutes": 6,
                       "p50_ms": 96, "p95_ms": 489, "p99_ms": 2920, "error_pct": 1.9722,
                       "with_app": 7054, "missing_id": 71, "linked_slow": 168,
                       "errors_with_slow": 135, "reviews": 245}.items():
        check(s[key], value, key)
    check([w["start"][11:16] for w in report["windows"] if w["alerts"]],
          [f"10:{i}" for i in range(25, 31)], "alert range")
    check(report["windows"][27]["error_pct"], 30, "peak")
    check(report["impact"][0]["errors"], 138, "checkout errors")
    check(report["reasons"]["未关联到应用记录"], 146, "app gaps")
    check(report["reasons"]["未找到对应入口"], 1, "orphan event")
    rows = report["requests"]
    check(all(any(x[k] and x[k] == e[k] for k in ("request_id", "trace_id"))
              for e in rows for x in e["events"]), True, "explicit evidence keys")
    check(sum(any(x["matched_by"] == "trace_id" for x in e["events"]) for e in rows),
          69, "trace-only requests")
    sample = max(rows, key=lambda e: e["duration_ms"])
    check((sample["request_id"], sample["status"], sample["duration_ms"]), ("r003275", 504, 4800), "sample")
    sources = {q["source"]: q for q in report["sources"]}
    locators = []
    for event in [sample, *sample["events"]]:
        name = sources[event["source"]]["file"]
        lines = (INPUT / name).read_text(encoding="utf-8").splitlines()
        start = event["line"] - 1
        block = lines[start:start + (3 if event["kind"] == "mysql" else 1)]
        check("r003275" in "\n".join(block), True, "source locator")
        locators.append({"file": name, "line": event["line"]})
    check(len(locators), 3, "3-source evidence")
    check(json.loads((REPORT / "report.json").read_text(encoding="utf-8")) == report, True, "JSON")
    html = (REPORT / "report.html").read_text(encoding="utf-8")
    embedded = html.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    check(json.loads(embedded) == report, True, "HTML data")
    counts = {}
    for name, expected in {"requests": 7200, "windows": 60, "impact": 4, "sources": 4,
                           "review": 245, "summary": 1, "evidence": 7200+7054+168}.items():
        with (REPORT / (name + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
            records = csv.DictReader(stream)
            if name == "requests":
                records = list(records)
                check(sum(int(r["status"]) >= 500 for r in records), 142, "CSV errors")
                check([r["request_id"] for r in records], [e["request_id"] for e in rows], "CSV order")
            counts[name] = sum(1 for _ in records)
            check(counts[name], expected, f"{name}.csv")
    return {"csv_records": counts, "sample_request": sample["request_id"], "locations": locators}


def main():
    parser = argparse.ArgumentParser(description="运行合成演示、自动测试及导出对账")
    parser.add_argument("--screenshots", action="store_true", help="使用本地 Node.js 和 Playwright 复核并更新作品截图")
    args = parser.parse_args()
    os.chdir(ROOT)
    start = time.perf_counter()
    inputs = [s[0] for s in load_config(CONFIG)[-1]]
    check(inputs, [INPUT / name for name in ("access.log", "app.jsonl", "app.log", "mysql-slow.log")],
          "demo only accepts its four generated files")
    tests = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
    results = unittest.TextTestRunner(verbosity=1).run(tests)
    if not results.wasSuccessful() or results.skipped or not results.testsRun:
        raise SystemExit(1)
    truth = generate(INPUT)
    report = run(CONFIG, REPORT, synthetic=True)
    audit = verify(report, truth)
    browser = None
    if args.screenshots:
        output = subprocess.check_output(["node", "screenshots.cjs"], timeout=80, encoding="utf-8")
        browser = json.loads(output)
    receipt = {"result": "PASS", "synthetic": True,
               "command": "python demo.py" + (" --screenshots" if args.screenshots else ""),
               "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "python": platform.python_version(), "platform": platform.system(),
               "elapsed_seconds": round(time.perf_counter()-start, 3),
               "tests_passed": results.testsRun, "fixture_truth": truth, "summary": report["summary"],
               **audit, "browser": browser}
    (OUT / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"PASS | {results.testsRun} tests | {truth['requests']} requests | {truth['errors']} HTTP 5xx")
    print("output/report/report.html\noutput/receipt.json")


if __name__ == "__main__":
    main()
