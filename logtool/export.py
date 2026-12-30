"""Render every export from one frozen analysis result."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory


def _cell(value):
    if isinstance(value, list):
        value = " / ".join(value)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _csv(path, rows, columns):
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        for row in rows:
            writer.writerow([_cell(row.get(k)) for k in columns])


def _events(entries):
    for entry in entries:
        for e in [entry, *entry["events"]]:
            yield {"entry_source": entry["source"], "entry_line": entry["line"], **e}


def _render(report, output):
    assets = Path(__file__).parent
    encoded = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    (output / "report.json").write_text(encoded + "\n", encoding="utf-8")
    page = (assets / "report.html").read_text(encoding="utf-8")
    for name in ("style.css", "view.js"):
        page = page.replace("{{" + name + "}}", (assets / name).read_text(encoding="utf-8"))
    # JSON lives in a non-executable script element. No literal closing tags from input.
    page = page.replace("{{data}}", encoded.replace("<", "\\u003c"))
    (output / "report.html").write_text(page, encoding="utf-8")
    common = "source line time request_id trace_id".split()
    metrics = "requests errors timeouts error_pct duration_samples p50_ms p95_ms p99_ms".split()
    _csv(output / "summary.csv", [report["summary"]], list(report["summary"]))
    _csv(output / "sources.csv", report["sources"], list(report["sources"][0]))
    _csv(output / "windows.csv", report["windows"], ["start", "end", *metrics, "alerts"])
    _csv(output / "impact.csv", report["impact"], ["path", *metrics])
    _csv(output / "review.csv", report["review"],
         [*common, "kind", "status", "duration_ms", "level", "path", "reasons"])
    _csv(output / "requests.csv", (e | {"linked_events": len(e["events"])} for e in report["requests"]),
         [*common, "path", "status", "duration_ms", "linked_events", "issues"])
    _csv(output / "evidence.csv", _events(report["requests"]),
         ["entry_source", "entry_line", *common, "kind", "path", "status",
          "duration_ms", "level", "matched_by", "issues"])


def export(report, output: Path, protected=()):
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as temp:
        stage = Path(temp)
        _render(report, stage)
        targets = [(p, output / p.name) for p in stage.iterdir()]
        for _, dest in targets:
            if dest.resolve() in protected or dest.is_symlink() or dest.is_dir():
                raise ValueError(f"输出路径冲突 {dest.name}")
        for src, dest in targets:
            src.replace(dest)
