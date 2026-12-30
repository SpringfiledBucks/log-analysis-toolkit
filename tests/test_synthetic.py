"""Tests for reproducible synthetic log generation."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from logtool.synthetic import generate


class SyntheticTests(unittest.TestCase):
    def test_reproducible_and_counts(self):
        with TemporaryDirectory() as a, TemporaryDirectory() as b:
            first = generate(Path(a))
            second = generate(Path(b))
            self.assertEqual(first, second)
            self.assertEqual(first["requests"], 7200)
            self.assertEqual(first["timeouts"], sum((4, 12, 24, 36, 29, 18, 8, 3)))
            self.assertGreater(first["errors"], first["timeouts"])
            self.assertGreater(first["slow_queries"], first["timeouts"])
            self.assertEqual(first["duplicates"], 23)
            for name in ("access.log", "app.jsonl", "app.log", "mysql-slow.log"):
                self.assertEqual((Path(a) / name).read_bytes(), (Path(b) / name).read_bytes())
            access = (Path(a) / "access.log").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(access) - len(set(access)), 12)
            self.assertEqual(sum(" 504 " in line for line in set(access)), first["timeouts"])

    def test_missing_and_orphan_identifiers(self):
        with TemporaryDirectory() as temp:
            generate(Path(temp))
            rows = [json.loads(line) for line in (Path(temp) / "app.jsonl").read_text(encoding="utf-8").splitlines()
                    if line.startswith("{") and line != "{broken json"]
            self.assertTrue(any(r["context"]["rid"] is None and r["context"]["tid"] is None for r in rows)
                            or "request_id=" not in (Path(temp) / "app.log").read_text(encoding="utf-8"))
            self.assertTrue(any(r["context"]["rid"] == "orphan01" for r in rows))


if __name__ == "__main__":
    unittest.main()
