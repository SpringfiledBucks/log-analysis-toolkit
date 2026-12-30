import tempfile
import unittest
from datetime import timezone, timedelta
from pathlib import Path

from logtool.parsers import parse_file


class ParserTests(unittest.TestCase):
    def parse(self, content, kind, fields=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.log"
            path.write_text(content, encoding="utf-8")
            return list(parse_file(path, kind, fields or {}, timezone.utc,
                                   timezone(timedelta(hours=8))))

    def test_nginx_combined_and_common(self):
        rows = self.parse(
            '192.0.2.1 - - [30/Dec/2026:10:00:00 +0800] "GET /a?q=1 HTTP/1.1" '
            '504 10 "-" "demo" request_time=0.25 request_id=r1 trace_id=t1\n'
            '192.0.2.2 - - [30/Dec/2026:02:00:01 +0000] "GET /b HTTP/1.1" 200 12\n',
            "nginx")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["time"], "2026-12-30T10:00:00+08:00")
        self.assertEqual(rows[0]["path"], "/a")
        self.assertEqual(rows[0]["duration_ms"], 250)
        self.assertEqual(rows[0]["request_id"], "r1")
        self.assertEqual(rows[0]["trace_id"], "t1")
        self.assertTrue(rows[0]["valid"])
        self.assertTrue(rows[1]["valid"])
        self.assertIn("耗时缺失或无效", rows[1]["issues"])
        self.assertNotIn("原文", rows[0])

    def test_json_nested_mapping(self):
        rows = self.parse(
            '{"event":{"at":"2026-12-30T02:00:00Z","rid":"r2"},'
            '"http":{"code":503,"url":"/orders?token=synthetic"},'
            '"elapsed":0.4,"severity":"error"}\n', "json",
            {"time": "event.at", "request_id": "event.rid", "status": "http.code",
             "path": "http.url", "duration_s": "elapsed", "level": "severity"})
        row = rows[0]
        self.assertTrue(row["valid"])
        self.assertEqual(row["status"], 503)
        self.assertEqual(row["duration_ms"], 400)
        self.assertEqual(row["path"], "/orders")
        self.assertEqual(row["level"], "ERROR")
        self.assertEqual(row["request_id"], "r2")

    def test_text_naive_timezone_and_duplicates(self):
        line = '2026-12-30T02:00:00 warn status=200 path="/a" duration_ms=3 request_id=r\n'
        rows = self.parse(line + line + "broken\n", "text")
        self.assertEqual(rows[0]["time"], "2026-12-30T10:00:00+08:00")
        self.assertEqual(rows[0]["fingerprint"], rows[1]["fingerprint"])
        self.assertEqual(rows[2]["line"], 3)
        self.assertFalse(rows[2]["valid"])
        self.assertIn("日志格式无法识别", rows[2]["issues"])

    def test_mysql_multiline(self):
        rows = self.parse(
            "# Time: 2026-12-30T02:00:00.123456Z\n"
            "# User@Host: synthetic[synthetic] @ localhost []\n"
            "# Query_time: 1.25 Lock_time: 0.01 Rows_sent: 1 Rows_examined: 5\n"
            "SET timestamp=123;\nSELECT 1 /* request_id=r3 trace_id=t3 */;\n"
            "# Time: 2026-12-30T02:00:01Z\nSELECT 2;\n", "mysql")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["line"], 1)
        self.assertEqual(rows[1]["line"], 6)
        self.assertEqual(rows[0]["duration_ms"], 1250)
        self.assertEqual(rows[0]["request_id"], "r3")
        self.assertEqual(rows[0]["trace_id"], "t3")
        self.assertTrue(rows[0]["valid"])
        self.assertFalse(rows[1]["valid"])

    def test_malformed_and_missing_fields_are_retained(self):
        rows = self.parse(
            '{"time":"bad","status":999,"duration_ms":"NaN"}\n'
            '{bad json\n[]\n{}\n', "json")
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(not row["valid"] for row in rows))
        self.assertIsNone(rows[0]["status"])
        self.assertIsNone(rows[0]["duration_ms"])
        self.assertIsNone(rows[3]["request_id"])
        self.assertTrue(rows[1]["issues"])

    def test_invalid_nginx_status_and_unknown_kind(self):
        rows = self.parse(
            '192.0.2.1 - - [30/Dec/2026:10:00:00 +0800] "GET / HTTP/1.1" 999 1\n',
            "nginx")
        self.assertFalse(rows[0]["valid"])
        with self.assertRaises(ValueError):
            self.parse("", "unknown")

    def test_optional_application_fields_and_invalid_values(self):
        rows = self.parse(
            '{"ts":"2026-12-30T02:00:00Z","request_id":"null","trace_id":"None"}\n'
            '{"ts":"2026-12-30T02:00:00Z","duration_ms":true}\n'
            '{"ts":"2026-12-30T02:00:00Z","duration_s":1e308}\n'
            '{"ts":"0001-01-01T00:00:00+14:00"}\n', "json")
        self.assertTrue(rows[0]["valid"])
        self.assertEqual(rows[0]["issues"], [])
        self.assertIsNone(rows[0]["request_id"])
        self.assertIsNone(rows[0]["trace_id"])
        self.assertIsNone(rows[1]["duration_ms"])
        self.assertIsNone(rows[2]["duration_ms"])
        # Conversion to a negative offset would underflow year 1.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.log"
            path.write_text('{"ts":"0001-01-01T00:00:00Z"}\n', encoding="utf-8")
            row = next(parse_file(path, "json", {}, timezone.utc,
                                  timezone(timedelta(hours=-8))))
            self.assertFalse(row["valid"])

    def test_mysql_header_and_comment_cannot_override_metrics(self):
        rows = self.parse(
            '/usr/sbin/mysqld, Version: synthetic\n'
            'Tcp port: 3306  Unix socket: synthetic\n'
            'Time                 Id Command    Argument\n'
            '# Time: 2026-12-30T02:00:00Z\n'
            '# Query_time: 0.2 Lock_time: 0\n'
            'SELECT /* request_id=r1 time=bad duration_ms=999 */ 1;\n', "mysql")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["line"], 4)
        self.assertEqual(rows[0]["duration_ms"], 200)
        self.assertEqual(rows[0]["request_id"], "r1")
        self.assertTrue(rows[0]["valid"])


    def test_ambiguous_fields_never_pick_last_identifier(self):
        examples = {
            "json": '{"time":"2026-12-30T10:00:00Z","request_id":"a","request_id":"b"}',
            "text": "2026-12-30T10:00:00Z WARN request_id=a request_id=b",
            "mysql": "# Time: 2026-12-30T10:00:00Z\n# Query_time: 1\n"
                     "SELECT /* request_id=a */ /* request_id=b */ 1;"
        }
        for kind, raw in examples.items():
            with self.subTest(kind=kind):
                self.assertFalse(self.parse(raw, kind)[0]["valid"])

    def test_text_key_value_and_space_timestamp(self):
        first = self.parse('at=2026-12-30T02:00:00Z rid=r1 cost=0.5', "text",
                           {"time": "at", "request_id": "rid", "duration_s": "cost"})[0]
        second = self.parse('2026-12-30 02:00:00 [WARN] request_id=r1', "text")[0]
        self.assertTrue(first["valid"] and second["valid"])
        self.assertEqual(first["time"], second["time"])
        self.assertEqual(first["duration_ms"], 500)
        self.assertEqual(second["level"], "WARN")
        self.assertEqual(first["request_id"], second["request_id"])


if __name__ == "__main__":
    unittest.main()
