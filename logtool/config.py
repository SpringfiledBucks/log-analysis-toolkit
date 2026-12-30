"""Validate the small JSON contract before reading any logs."""
import json
import math
import re
from datetime import timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULTS = {"min_requests": 20, "error_pct": 5, "p95_ms": 1000}
FIELDS = {"time", "status", "path", "duration_s", "duration_ms", "level", "request_id", "trace_id"}


def zone(value):
    if not isinstance(value, str) or not value:
        raise ValueError("时区请使用 UTC、±HH:MM 或 IANA 名称")
    if value in {"UTC", "Z"}:
        return timezone.utc
    if m := re.fullmatch(r"([+-])([01]\d|2[0-3]):([0-5]\d)", value):
        delta = timedelta(hours=int(m[2]), minutes=int(m[3]))
        return timezone(delta if m[1] == "+" else -delta)
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"时区不可用 {value}，请检查名称或安装 tzdata") from exc


def check_keys(obj, keys, label):
    if not isinstance(obj, dict) or set(obj) - keys:
        raise ValueError(f"{label} 不是对象或含未知配置项")


def load_config(path: Path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    check_keys(data, {"title", "input_timezone", "timezone", "thresholds", "sources"}, "配置")
    title = data.get("title", "多源日志故障分析")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("请填写报告标题")
    tz = data.get("timezone", "UTC")
    output_zone = zone(tz)
    input_zone = zone(data.get("input_timezone", "UTC"))
    rules = data.get("thresholds", {})
    check_keys(rules, DEFAULTS.keys(), "thresholds")
    rules = DEFAULTS | rules
    if any(type(v) not in (int, float) or not 0 < v <= 1e12 or not math.isfinite(v)
           for v in rules.values()) or type(rules["min_requests"]) is not int or rules["error_pct"] > 100:
        raise ValueError("阈值须为正数，样本下限须为整数，错误率上限为 100")
    if not isinstance(data.get("sources"), list):
        raise ValueError("sources 须为数组")
    sources, used = [], set()
    for item in data["sources"]:
        check_keys(item, {"file", "kind", "fields", "input_timezone"}, "source")
        kind = item.get("kind")
        if kind not in ("nginx", "json", "text", "mysql"):
            raise ValueError("kind 仅支持 nginx/json/text/mysql")
        if not isinstance(item.get("file"), str) or not item["file"].strip():
            raise ValueError("缺少文件名")
        file = (path.parent / item["file"]).resolve()
        if file in used:
            raise ValueError(f"重复指定文件 {file.name}")
        used.add(file)
        fields = item.get("fields", {})
        check_keys(fields, FIELDS, "fields")
        if any(not isinstance(v, str) or not v.strip() for v in fields.values()) or (
                "duration_s" in fields and "duration_ms" in fields):
            raise ValueError("映射需要非空字段名，耗时单位只能选择一种")
        local = zone(item["input_timezone"]) if "input_timezone" in item else input_zone
        sources.append((file, kind, fields, local))
    if not any(s[1] == "nginx" for s in sources):
        raise ValueError("需要至少一个 nginx 入口来源")
    return title, tz, output_zone, rules, sources
