"""Deterministic, entirely synthetic log fixtures for the offline demonstration."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import random


def generate(folder: Path) -> dict[str, int]:
    """Write four shuffled log files and return independently counted ground truth."""
    folder.mkdir(parents=True, exist_ok=True)
    local = timezone(timedelta(hours=8))
    start = datetime(2026, 12, 30, 10, tzinfo=local)
    access, json_app, text_app, mysql = [], [], [], []
    truth = dict(requests=0, errors=0, timeouts=0, slow_queries=0, duplicates=0, invalid=0)
    paths = ("/api/checkout", "/api/orders", "/api/catalog", "/api/profile")
    # Number of checkout timeouts in each affected minute, out of 120 requests.
    wave = {24: 4, 25: 12, 26: 24, 27: 36, 28: 29, 29: 18, 30: 8, 31: 3}
    for minute in range(60):
        for slot in range(120):
            i = minute * 120 + slot
            t = start + timedelta(minutes=minute, milliseconds=slot * 490)
            rid, tid = f"r{i:06d}", f"t{i:06d}"
            # Half the traffic is checkout, with the rest divided across three APIs.
            path = paths[0] if slot < 60 else paths[1 + (slot - 60) % 3]
            timeout = slot < wave.get(minute, 0)
            status = 504 if timeout else (503 if i % 997 == 0 else 200)
            duration = (2400 + (slot % 12) * 130 if timeout else
                        350 + i % 240 if 22 <= minute <= 33 and path == paths[0] else
                        35 + (i * 17) % 110)
            if i == 27 * 120 + 35:
                duration = 4800
            slow = timeout or i % 211 == 0
            if slow and not timeout:
                duration = max(duration, 450)
            utc = t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            iso = t.isoformat(timespec="milliseconds")
            stamp = t.strftime("%d/%b/%Y:%H:%M:%S %z")
            # Documentation-only address range, no user agents from real clients.
            access.append(f'192.0.2.1 - - [{stamp}] "GET {path} HTTP/1.1" {status} 123 "-" "synthetic" request_time={duration/1000:.3f} request_id={rid} trace_id={tid}')
            truth["requests"] += 1
            truth["errors"] += int(status >= 500)
            truth["timeouts"] += int(status == 504)
            # Ensure the longest timeout has complete evidence across all three sources.
            if i == 27 * 120 + 35 or i % 97 != 0:
                level = "ERROR" if status >= 500 else "INFO"
                arid, atid = rid, tid
                if i % 101 == 0:
                    arid, atid = None, None
                elif i % 103 == 0:
                    arid = None
                if i % 2 == 0:
                    json_app.append(json.dumps({"ts": utc, "level": level, "duration_ms": duration,
                                                "context": {"rid": arid, "tid": atid}}, separators=(",", ":")))
                else:
                    ids = " ".join(x for x in (f"request_id={arid}" if arid else "",
                                                f"trace_id={atid}" if atid else "") if x)
                    text_app.append(f"{iso} {level} {ids} duration_ms={duration}")
            if slow:
                query_seconds = min(duration / 1000, 4.5) if timeout else 0.4 + (i % 20) / 100
                mysql.append(f"# Time: {utc}\n# Query_time: {query_seconds:.3f}  Lock_time: 0.000010 Rows_sent: 1 Rows_examined: 12\nSELECT /* request_id={rid} trace_id={tid} */ 1;")
                truth["slow_queries"] += 1
    # Orphan records carry valid identifiers absent from the access log.
    json_app.append(json.dumps({"ts": "2026-12-30T02:20:00Z", "level": "ERROR",
                                "duration_ms": 900, "context": {"rid": "orphan01", "tid": "ot01"}}, separators=(",", ":")))
    # Duplicate complete records, including one multi-line slow query.
    for records, count in ((access, 12), (json_app, 4), (text_app, 4), (mysql, 3)):
        records.extend(records[10:10 + count])
        truth["duplicates"] += count
    for records, bad in ((access, "invalid nginx record"), (json_app, "{broken json"),
                         (text_app, "invalid application record"), (mysql, "# Time: invalid\n# Query_time: invalid\nSELECT 1;")):
        records.append(bad)
        truth["invalid"] += 1
    rng = random.Random(741)
    for name, records in (("access.log", access), ("app.jsonl", json_app),
                          ("app.log", text_app), ("mysql-slow.log", mysql)):
        rng.shuffle(records)
        (folder / name).write_text("\n".join(records) + "\n", encoding="utf-8")
    return truth
