"""Streaming, deliberately bounded-format log parsers. Raw lines are never returned."""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit


_NGINX = re.compile(
    r'^\S+\s+\S+\s+\S+\s+\[([^\]]+)\]\s+"([^"]*)"\s+(\S+)\s+(\S+)'
    r'(?:\s+"[^"]*"\s+"[^"]*")?(.*)$'
)
_PAIR = re.compile(r'([\w.-]+)=("[^"]*"|\'[^\']*\'|[^\s]+)')
_MYSQL_ID = re.compile(r'/\*\s*(.*?)\s*\*/', re.S)


def _unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data and data[key] != value:
            raise ValueError("同一字段包含冲突值")
        data[key] = value
    return data


def _pairs(value: str) -> dict:
    try:
        return _unique((m[1], m[2].strip("\"'")) for m in _PAIR.finditer(value))
    except ValueError:
        return {None: True}


def _lookup(data: dict, key: str | None):
    if not key:
        return None
    if key in data:
        return data[key]
    current = data
    for part in key.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def _time(value, input_tz: tzinfo, output_tz: tzinfo) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if ":" not in value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(value, "%d/%b/%Y:%H:%M:%S %z")
        except ValueError:
            return None
    try:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=input_tz)
            # A local wall time may be repeated or skipped at DST boundaries.
            if dt.utcoffset() != dt.replace(fold=1).utcoffset():
                return None
        return dt.astimezone(output_tz).isoformat()
    except (ValueError, OverflowError, OSError):
        return None


def _string(value) -> str | None:
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        value = str(value).strip()
        if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
            return None
        return value if value and value.lower() not in {"-", "null", "none"} else None
    return None


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) and number >= 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def _milliseconds(seconds) -> float | None:
    seconds = _number(seconds)
    return _number(seconds * 1000) if seconds is not None else None


def _path(value) -> str | None:
    value = _string(value)
    if not value:
        return None
    try:
        return urlsplit(value).path or None
    except ValueError:
        return None


def _record(line: int, raw: str, data: dict, fields: dict[str, str],
            input_tz: tzinfo, output_tz: tzinfo, kind: str, recognized: bool) -> dict:
    def get(name, defaults=()):
        if name in fields:
            return _lookup(data, fields[name])
        for key in defaults or (name,):
            value = _lookup(data, key)
            if value is not None:
                return value
        return None

    timestamp = _time(get("time", ("time", "timestamp", "ts")), input_tz, output_tz)
    status_raw = get("status", ("status", "status_code"))
    try:
        status = int(str(status_raw))
        if not 100 <= status <= 599:
            status = None
    except (ValueError, TypeError):
        status = None
    if "duration_ms" in fields:
        duration = _number(_lookup(data, fields["duration_ms"]))
    elif "duration_s" in fields:
        duration = _milliseconds(_lookup(data, fields["duration_s"]))
    elif data.get("duration_ms") is not None:
        duration = _number(data["duration_ms"])
    else:
        duration = _milliseconds(get("duration_s", ("duration_s", "request_time", "Query_time")))
    path = _path(get("path", ("path", "uri", "url")))
    level = _string(get("level", ("level", "severity")))
    issues = []
    if None in data:
        issues.append("字段重复且取值冲突")
        recognized = False
    if "\ufffd" in raw:
        issues.append("编码异常")
        recognized = False
    if not recognized:
        issues.append("日志格式无法识别")
    if timestamp is None:
        issues.append("时间缺失或格式无效")
    if status is None and (kind == "nginx" or (kind != "mysql" and status_raw is not None)):
        issues.append("状态码缺失或无效")
    if duration is None and (kind in {"nginx", "mysql"} or
                             get("duration_ms") is not None or get("duration_s") is not None):
        issues.append("耗时缺失或无效")
    if path is None and kind == "nginx":
        issues.append("路径缺失或无效")
    return {
        "line": line, "time": timestamp,
        "request_id": _string(get("request_id")), "trace_id": _string(get("trace_id")),
        "status": status, "path": path, "duration_ms": duration,
        "level": level.upper() if level else None, "issues": issues,
        "valid": recognized and timestamp is not None
                 and (kind != "nginx" or status is not None)
                 and (kind != "mysql" or duration is not None),
        "fingerprint": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    }


def _mysql(lines: Iterator[tuple[int, str]], fields: dict[str, str]) -> Iterator[tuple[int, str, dict, bool]]:
    aliases = {fields.get(k, k) for k in ("request_id", "trace_id")}
    start = None
    parts: list[str] = []
    data: dict = {}
    for number, line in lines:
        if start is None and (line.startswith("/usr/sbin/mysqld") or
                              line.startswith("Tcp port:") or
                              line.startswith("Time                 Id")):
            continue
        if line.startswith("# Time:") and start is not None:
            yield start, "".join(parts), data, bool(data)
            start, parts, data = None, [], {}
        if start is None:
            if not line.strip():
                continue
            start = number
        parts.append(line)
        if line.startswith("# Time:"):
            data["time"] = line.partition(":")[2].strip()
        if line.startswith("# Query_time:"):
            data.update({m[1]: m[2] for m in re.finditer(r'(\w+):\s*(\S+)', line)})
        for match in _MYSQL_ID.finditer(line):
            for key, value in _pairs(match[1]).items():
                if key is None:
                    data[None] = True
                elif key in aliases and key not in {"time", "Query_time", "duration_ms", "duration_s"}:
                    if key in data and data[key] != value:
                        data[None] = True
                    data[key] = value
    if start is not None:
        yield start, "".join(parts), data, bool(data)


def parse_file(path: Path, kind: str, fields: dict[str, str],
               input_tz: tzinfo, output_tz: tzinfo) -> Iterator[dict]:
    """Read UTF-8 logs; malformed records remain visible with issues and valid=False."""
    if kind not in {"nginx", "json", "text", "mysql"}:
        raise ValueError(f"不支持的日志类型：{kind}")
    with path.open(encoding="utf-8-sig", errors="replace") as handle:
        lines = enumerate(handle, 1)
        if kind == "mysql":
            for number, raw, data, recognized in _mysql(lines, fields):
                yield _record(number, raw, data, fields, input_tz, output_tz, kind, recognized)
            return
        for number, line in lines:
            raw = line.rstrip("\r\n")
            data: dict = {}
            recognized = False
            if kind == "nginx":
                match = _NGINX.match(raw)
                if match:
                    request = match[2].split()
                    data = _pairs(match[5])
                    data.update(time=match[1], status=match[3],
                                path=request[1] if len(request) >= 2 else None)
                    recognized = True
            elif kind == "json":
                try:
                    parsed = json.loads(raw, object_pairs_hook=_unique)
                    if isinstance(parsed, dict):
                        data, recognized = parsed, True
                except (ValueError, RecursionError):
                    pass
            else:
                # Accept either a timestamp and level prefix, or a mapped key=value line.
                normalized = re.sub(r"^(\d{4}-\d\d-\d\d) (?=\d\d:)", r"\1T", raw)
                pieces = normalized.split(None, 2)
                if pieces and "=" in pieces[0]:
                    data = _pairs(raw)
                    recognized = bool(data)
                elif len(pieces) >= 2:
                    data = _pairs(normalized)
                    data["time"] = pieces[0]
                    if "=" not in pieces[1]:
                        data["level"] = pieces[1].strip("[]")
                    recognized = True
            yield _record(number, raw, data, fields, input_tz, output_tz, kind, recognized)
