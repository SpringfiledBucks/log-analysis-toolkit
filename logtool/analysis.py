"""Keep entry metrics independent of the number and order of downstream events."""
from collections import Counter, defaultdict
from datetime import datetime
from math import ceil
from pathlib import Path

from .config import load_config
from .parsers import parse_file

KEYS = ("request_id", "trace_id")
NO_KEY = "缺少 request_id 和 trace_id"
AMBIGUOUS = "标识对应多个入口，无法唯一关联"
CONFLICT = "request_id 与 trace_id 不一致"
NO_ENTRY = "未找到对应入口"
NO_APP = "未关联到应用记录"


def _time(e):
    return datetime.fromisoformat(e["time"]).timestamp()


def metrics(entries):
    total = len(entries)
    errors = sum(e["status"] >= 500 for e in entries)
    values = sorted(e["duration_ms"] for e in entries if e["duration_ms"] is not None)
    return {
        "requests": total, "errors": errors,
        "timeouts": sum(e["status"] == 504 for e in entries),
        "error_pct": round(100 * errors / total, 4) if total else None,
        "duration_samples": len(values),
        **{f"p{p}_ms": values[ceil(len(values) * p / 100) - 1] if values else None
           for p in (50, 95, 99)},
    }


def _windows(entries, rules, zone):
    # Bucket absolute time first. Repeated wall-clock minutes at DST fall-back stay distinct.
    bins = defaultdict(list)
    for e in entries:
        bins[int(_time(e) // 60) * 60].append(e)
    rows = []
    for start, bucket in sorted(bins.items()):
        m = metrics(bucket)
        flags = []
        if m["requests"] >= rules["min_requests"] and m["errors"] * 100 >= rules["error_pct"] * m["requests"]:
            flags.append("5xx")
        if m["duration_samples"] >= rules["min_requests"] and m["p95_ms"] >= rules["p95_ms"]:
            flags.append("P95")
        rows.append({"start": datetime.fromtimestamp(start, zone).isoformat(),
                     "end": datetime.fromtimestamp(start + 60, zone).isoformat(),
                     **m, "alerts": flags})
    return rows


def _match(event, index, entries):
    keys = [k for k in KEYS if event[k]]
    if not keys:
        return None, NO_KEY
    hits = [index[k].get(event[k], []) for k in keys]
    nonempty = [group for group in hits if group]
    if not nonempty:
        return None, NO_ENTRY
    candidates = min(nonempty, key=len)
    # Never discard contrary evidence just because one of the keys is unique.
    if len(nonempty) == 2:
        candidates = [i for i in candidates if all(entries[i][k] == event[k] for k in keys)]
        if not candidates:
            return None, CONFLICT
    if len(candidates) != 1:
        return None, AMBIGUOUS
    i = candidates[0]
    if any(entries[i][k] and entries[i][k] != event[k] for k in keys):
        return None, CONFLICT
    return i, "+".join(k for k in keys if entries[i][k] == event[k])


def analyze(config: Path, *, synthetic=False):
    title, tz, output_zone, rules, sources = load_config(config)
    quality, entries, downstream, review = [], [], [], []
    counts = Counter()

    def flag(event, reasons):
        if reasons:
            counts.update("完整重复" if r.startswith("完整重复，") else r for r in reasons)
            review.append({k: event.get(k) for k in ("source", "line", "time", *KEYS,
                                                    "kind", "status", "duration_ms", "level", "path")}
                          | {"reasons": reasons})

    for number, (file, kind, fields, input_zone) in enumerate(sources, 1):
        stats = dict(source=f"S{number}", file=file.name, kind=kind, records=0,
                     valid=0, invalid=0, duplicates=0, missing_id=0, linked=0, problem=None)
        quality.append(stats)
        seen = {}
        try:
            for event in parse_file(file, kind, fields, input_zone, output_zone):
                stats["records"] += 1
                event.update(source=stats["source"], kind=kind)
                valid = event.pop("valid")
                fingerprint = event.pop("fingerprint")
                if not valid:
                    stats["invalid"] += 1
                    flag(event, event["issues"] or ["记录无效"])
                    continue
                keyed = any(event[k] for k in KEYS)
                if keyed and fingerprint in seen:
                    stats["duplicates"] += 1
                    flag(event, [f"完整重复，保留第 {seen[fingerprint]} 行"])
                    continue
                if keyed:
                    seen[fingerprint] = event["line"]
                else:
                    stats["missing_id"] += 1
                stats["valid"] += 1
                if kind == "nginx":
                    entries.append(event)
                else:
                    downstream.append((stats, event))
        except OSError as exc:
            stats["problem"] = "文件不存在" if isinstance(exc, FileNotFoundError) else "文件读取失败"
        if not stats["records"] and not stats["problem"]:
            stats["problem"] = "文件无记录"
        if stats["problem"]:
            flag(stats, [stats["problem"]])

    entries.sort(key=_time)
    index = {key: defaultdict(list) for key in KEYS}
    for i, e in enumerate(entries):
        for key in KEYS:
            if e[key]:
                index[key][e[key]].append(i)
        e["events"] = []
    for stats, event in sorted(downstream, key=lambda pair: _time(pair[1])):
        i, reason = _match(event, index, entries)
        if i is None:
            event["issues"].append(reason)
        else:
            stats["linked"] += 1
            event["matched_by"] = reason
            entries[i]["events"].append(event)
        flag(event, event["issues"])
    expect_app = any(s[1] in ("json", "text") for s in sources)
    for e in entries:
        if not any(e[k] for k in KEYS):
            e["issues"].append(NO_KEY)
        elif all(len(index[k][e[k]]) > 1 for k in KEYS if e[k]):
            e["issues"].append("入口标识复用，请核对")
        if expect_app and not any(x["kind"] in ("json", "text") for x in e["events"]):
            e["issues"].append(NO_APP)
        flag(e, e["issues"])

    grouped = defaultdict(list)
    for e in entries:
        grouped[e["path"]].append(e)
    impact = [{"path": path, **metrics(group)} for path, group in grouped.items()]
    impact.sort(key=lambda g: (-g["errors"], -g["requests"], g["path"] or ""))
    windows = _windows(entries, rules, output_zone)
    summary = metrics(entries) | {
        "slow_queries": sum(q["valid"] for q in quality if q["kind"] == "mysql"),
        "linked_slow": sum(q["linked"] for q in quality if q["kind"] == "mysql"),
        "errors_with_slow": sum(e["status"] >= 500 and any(
            x["kind"] == "mysql" for x in e["events"]) for e in entries),
        "with_app": sum(any(x["kind"] in ("json", "text") for x in e["events"]) for e in entries),
        "alert_minutes": sum(bool(w["alerts"]) for w in windows),
        "reviews": len(review),
        **{key: sum(q[key] for q in quality) for key in ("duplicates", "invalid", "missing_id")},
    }
    return dict(schema_version=1, title=title, synthetic=synthetic, timezone=tz,
                thresholds=rules, summary=summary, sources=quality, windows=windows,
                impact=impact, requests=entries, review=review, reasons=dict(counts.most_common()))
