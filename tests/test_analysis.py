import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from logtool.analysis import analyze, metrics
from logtool.cli import run


def entry(ids, code=200, sec="00", duration="0.01", path="/a"):
    timing = "" if duration is None else f"request_time={duration}"
    return (f'192.0.2.2 - - [30/Dec/2026:02:00:{sec} +0000] "GET {path} HTTP/1.1" '
            f'{code} 8 {timing} {ids}')


def app(**kwargs):
    return json.dumps({"time": "2026-12-30T10:00:00", **kwargs})


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cfg = self.root / "config.json"
        self.out = self.root / "out"
        self.data = {"input_timezone": "+08:00", "timezone": "UTC", "sources": [
            {"file": "access.log", "kind": "nginx"}, {"file": "app.log", "kind": "json"}]}

    def files(self, access, application):
        for name, rows in (("access.log", access), ("app.log", application)):
            if rows is not None:
                (self.root / name).write_text("\n".join(rows), encoding="utf-8")
        self.cfg.write_text(json.dumps(self.data), encoding="utf-8")
        return analyze(self.cfg)

    def test_no_join_by_time_or_by_crossed_identifiers(self):
        r = self.files([entry("request_id=a trace_id=b"), entry("request_id=c trace_id=d")],
                       [app(), app(request_id="b"), app(request_id="a", trace_id="d"),
                        app(request_id="c", trace_id="unknown"), app(trace_id="b")])
        self.assertEqual(r["summary"]["with_app"], 1)
        self.assertEqual(r["requests"][0]["events"][0]["matched_by"], "trace_id")
        self.assertEqual(r["requests"][0]["time"], r["requests"][0]["events"][0]["time"])
        self.assertEqual(r["reasons"]["request_id 与 trace_id 不一致"], 2)
        self.assertEqual(r["reasons"]["未找到对应入口"], 1)
        self.assertEqual(r["summary"]["missing_id"], 1)

    def test_shared_trace_requires_unique_selection(self):
        result = self.files([entry("request_id=a trace_id=t"), entry("request_id=b trace_id=t")],
                            [app(trace_id="t"), app(trace_id="t", request_id="a"),
                             app(request_id="a", level="INFO")])
        self.assertEqual(result["sources"][1]["linked"], 2)
        self.assertEqual(result["summary"]["with_app"], 1)
        self.assertEqual(result["reasons"]["标识对应多个入口，无法唯一关联"], 1)
        self.assertEqual(result["summary"]["requests"], 2)

    def test_no_merge_of_identical_unkeyed_entries(self):
        r = self.files([entry(""), entry(""), entry("request_id=u"), entry("request_id=u")],
                       [app(request_id="u"), app(request_id="u")])
        self.assertEqual(r["summary"]["requests"], 3)
        self.assertEqual(r["summary"]["duplicates"], 2)
        self.assertEqual(r["summary"]["missing_id"], 2)
        self.assertEqual(r["summary"]["with_app"], 1)

    def test_order_percentiles_missing_durations_and_inclusive_thresholds(self):
        self.data["thresholds"] = {"min_requests": 2, "error_pct": 50, "p95_ms": 10}
        r = self.files([entry("request_id=x", 499, "33", None), entry("request_id=y", 500)],
                       [app(request_id="y")])
        self.assertEqual([e["request_id"] for e in r["requests"]], ["y", "x"])
        self.assertEqual(r["windows"][0]["alerts"], ["5xx"])
        self.assertEqual(r["summary"]["duration_samples"], 1)
        self.assertEqual(r["summary"]["p95_ms"], 10)
        self.assertEqual(r["summary"]["error_pct"], 50)
        r = self.files([entry("request_id=x"), entry("request_id=y")], [])
        self.assertEqual(r["windows"][0]["alerts"], ["P95"])
        values = metrics([{"status": 200, "duration_ms": n} for n in range(1, 101)])
        self.assertEqual([values[f"p{n}_ms"] for n in (50, 95, 99)], [50, 95, 99])

    def test_missing_files_and_invalid_denominators(self):
        r = self.files(["broken", entry("request_id=z", 999)], None)
        self.assertIsNone(r["summary"]["error_pct"])
        self.assertIsNone(r["summary"]["p50_ms"])
        self.assertEqual(r["summary"]["invalid"], 2)
        self.assertEqual(r["sources"][1]["problem"], "文件不存在")
        self.assertEqual(r["windows"], [])
        result = subprocess.run([sys.executable, "-m", "logtool", str(self.cfg), "-o", str(self.out)],
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 1)
        self.assertTrue((self.out / "report.html").is_file())

    def test_cli_output_and_safe_strings(self):
        self.data["title"] = "</script><b>synthetic</b>"
        self.files([entry("request_id==demo", path="/a?discard_me=1")], [app(request_id="=demo")])
        result = subprocess.run([sys.executable, "-m", "logtool", str(self.cfg), "-o", str(self.out)],
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        html = (self.out / "report.html").read_text(encoding="utf-8")
        self.assertNotIn(self.data["title"], html)
        self.assertNotIn("discard_me", html)
        self.assertNotIn(str(self.root), html)
        with (self.out / "requests.csv").open(encoding="utf-8-sig", newline="") as f:
            self.assertEqual(next(csv.DictReader(f))["request_id"], "'=demo")
        report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["requests"][0]["request_id"], "=demo")

    def test_invalid_config_rejected(self):
        for patch in ({"thresholds": {"min_requests": 2.2}}, {"timezone": "+89:00"},
                      {"sources": []}, {"thresholds": {"error_pct": 0}},
                      {"sources": self.data["sources"] * 2}, {"timeznoe": "UTC"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.cfg.write_text(json.dumps(self.data | patch), encoding="utf-8")
                analyze(self.cfg)

    def test_output_never_overwrites_input(self):
        self.data["sources"][0]["file"] = "requests.csv"
        path = self.root / "requests.csv"
        path.write_text(entry("request_id=only"), encoding="utf-8")
        self.files([], [])
        with self.assertRaises(ValueError):
            run(self.cfg, self.root)
        self.assertEqual(path.read_text(encoding="utf-8"), entry("request_id=only"))

    def test_mapping_and_single_source(self):
        self.data["sources"] = [{"file": "access.log", "kind": "nginx",
                                 "fields": {"request_id": "rid", "duration_ms": "ms"}}]
        r = self.files([entry("rid=custom ms=600")], None)
        self.assertFalse(r["review"])
        self.assertEqual(r["summary"]["p99_ms"], 600)
        self.assertEqual(r["requests"][0]["request_id"], "custom")

    def test_mysql_aliases_and_multiple_slow_statements(self):
        self.data["sources"][1] = {"file": "app.log", "kind": "mysql",
                                   "fields": {"request_id": "rid"}}
        queries = [f"# Time: 2026-12-30T02:00:00Z\n# Query_time: {n}\nSELECT /* rid=a */ 1;"
                   for n in (1, 2)]
        r = self.files([entry("request_id=a", 504)], queries)
        self.assertEqual(r["summary"]["errors_with_slow"], 1)
        self.assertEqual(r["summary"]["linked_slow"], 2)
        self.assertEqual(r["summary"]["requests"], 1)
